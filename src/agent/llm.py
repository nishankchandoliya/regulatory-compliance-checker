"""The only place that talks to a language model

Everything else calls call(role, prompt, data=...). Which provider and model a role uses is in
configs/settings.yaml, so moving a role to another model is a config change

Order of checks in every call: free-only guard, data guard, cache, then (for a real call)
rate limiter, retries and the context guard for the local model

python -m src.agent.llm "say hello" --role extract
"""
import argparse
import hashlib
import json
import logging
import os
import random
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from pydantic import ValidationError

from src.agent import tracing
from src.config import ROOT, settings

cfg = settings["llm"]
CACHE_DIR = ROOT / "data" / "cache" / "llm"
log = logging.getLogger("llm")
RETRY_CODES = {429, 500, 502, 503, 504}

_log_lock = threading.Lock()
_limiter_lock = threading.Lock()
_tokenizer_lock = threading.Lock()
_limiters = {}
_tokenizer = None


class LLMError(RuntimeError):
    pass


class GuardError(LLMError):
    """a call we refuse to make: paid model, data that may not leave the mac, prompt too long"""

class CutError(LLMError):
    pass      # the answer was longer than max_tokens


# ---- guards

def check_free(model):
    price = cfg["free_models"].get(model)
    if price is None:
        raise GuardError(f"{model} is not in llm.free_models, refusing to call it")
    if price["price_in"] != 0 or price["price_out"] != 0:
        raise GuardError(f"{model} has a price above 0, refusing to call it")


def check_data(provider, data):
    if data not in ("synthetic", "public", "private"):
        raise GuardError(f"data must be synthetic, public or private, got {data!r}")
    if data not in cfg["allowed_data"].get(provider, []):
        raise GuardError(f"{data} data may not be sent to {provider}")



# ---- rate limiter

class Limiter:
    """requests per minute, input tokens per minute, requests per day. waits instead of failing.
    the state is kept in a file, so a script started right after another one does not begin at zero"""

    def __init__(self, rpm, tpm, rpd, path=None, clock=time.time, sleep=time.sleep):
        self.rpm, self.tpm, self.rpd = rpm, tpm, rpd
        self.path, self.clock, self.sleep = path, clock, sleep
        self.lock = threading.Lock()
        self.events, self.day, self.day_count = [], "", 0   # events: [time, tokens]
        if path and path.exists():
            s = json.loads(path.read_text())
            self.events, self.day, self.day_count = s["events"], s["day"], s["day_count"]

    def _save(self):
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            state = {"events": self.events, "day": self.day, "day_count": self.day_count}
            self.path.write_text(json.dumps(state))

    def _wait_needed(self, now, tokens):
        # how long until this request fits in both one-minute windows
        self.events = [e for e in self.events if now - e[0] < 60]
        wait = 0.0
        if len(self.events) >= self.rpm:
            wait = self.events[len(self.events) - self.rpm][0] + 60 - now
        total = sum(e[1] for e in self.events) + tokens
        for t, n in self.events:       # oldest first: drop events until the tokens fit
            if total <= self.tpm:
                break
            total -= n
            wait = max(wait, t + 60 - now)
        return wait

    def take(self, tokens):
        """blocks until the request is allowed. returns (event, seconds waited)"""
        if tokens > self.tpm:
            raise GuardError(f"a request of about {tokens} tokens can never fit in {self.tpm:.0f} a minute")
        waited = 0.0
        while True:
            with self.lock:
                now = self.clock()
                #the daily count resets at midnight pacific time
                day = datetime.fromtimestamp(now, ZoneInfo("America/Los_Angeles")).date().isoformat()
                if day != self.day:
                    self.day, self.day_count = day, 0
                if self.day_count >= self.rpd:
                    raise LLMError(f"daily limit of {self.rpd:.0f} reached, resets at midnight Pacific")
                wait = self._wait_needed(now, tokens)
                if wait <= 0:
                    event = [now, tokens]
                    self.events.append(event)
                    self.day_count += 1
                    self._save()
                    return event, waited
            self.sleep(wait + 0.05)
            waited += wait + 0.05

    def correct(self, event, tokens):
        # we only guess the token count before the call, the reply has the real one
        with self.lock:
            event[1] = tokens
            self._save()


def limiter_for(provider, model):
    p = cfg.get(provider, {})
    if "rpm" not in p:
        return None      # local model, no limits
    key = (provider, model)
    with _limiter_lock:       # two threads at the same moment would make two, each with the full limit
        if key not in _limiters:
            h = p.get("headroom", 1.0)
            _limiters[key] = Limiter(max(1, int(p["rpm"] * h)), p["tpm"] * h, p["rpd"] * h,
                                     CACHE_DIR / f"limits_{safe(model)}.json")
    return _limiters[key]



# ---- backends. each takes the request dict and returns text, tokens_in, tokens_out, finish

def get_tokenizer():
    global _tokenizer
    with _tokenizer_lock:       # two threads that import transformers at once can get an ImportError
        if _tokenizer is None:
            from transformers import AutoTokenizer
            o = cfg["ollama"]
            _tokenizer = AutoTokenizer.from_pretrained(o["tokenizer"], revision=o["tokenizer_revision"])
    return _tokenizer


def count_tokens(messages, think=False):
    # same chat template ollama applies, so the two counts can be compared
    text = get_tokenizer().apply_chat_template(messages, tokenize=False, add_generation_prompt=True,
                                               enable_thinking=think)
    return len(get_tokenizer()(text, add_special_tokens=False)["input_ids"])


def messages_of(req):
    msgs = [{"role": "system", "content": req["system"]}] if req["system"] else []
    return msgs + [{"role": "user", "content": req["prompt"]}]


def call_ollama(req):
    o = cfg["ollama"]
    msgs = messages_of(req)
    ours = count_tokens(msgs, o["think"])
    if o["check_before"] and ours + req["max_tokens"] > req["num_ctx"]:
        raise GuardError(f"prompt has {ours} tokens + {req['max_tokens']} for the answer, "
                         f"num_ctx is {req['num_ctx']}")
    body = {"model": req["model"], "messages": msgs, "stream": False, "think": o["think"],
            "keep_alive": o["keep_alive"],
            "options": {"num_ctx": req["num_ctx"], "num_predict": req["max_tokens"],
                        "temperature": req["temperature"], "seed": req["seed"]}}
    if req["schema"]:
        body["format"] = req["schema"]
    r = httpx.post(f"{o['base_url']}/api/chat", json=body, timeout=o["timeout_s"])
    r.raise_for_status()
    d = r.json()

    seen = d.get("prompt_eval_count", 0)
    if seen < ours - o["count_tolerance"]:   #ollama cuts a long prompt from the front and only logs it
        raise GuardError(f"ollama read {seen} tokens but we sent {ours}, the prompt was cut")
    return {"text": d["message"]["content"], "tokens_in": seen, "tokens_out": d.get("eval_count", 0),
            "finish": d.get("done_reason", ""), "counted": ours}


def call_gemini(req):
    g = cfg["gemini_free"]
    key = os.environ.get(g["key_env"], "")
    if not key:
        raise LLMError(f"{g['key_env']} is empty, put the key into .env")
    gen = {"temperature": req["temperature"], "seed": req["seed"], "maxOutputTokens": req["max_tokens"],
           "thinkingConfig": {"thinkingLevel": g["thinking"]}}
    prompt = req["prompt"]
    if req["schema"] and g["structured"] == "schema":
        gen["responseMimeType"] = "application/json"
        gen["responseJsonSchema"] = req["schema"]
    elif req["schema"]:
        prompt += "\n\nReply with one JSON object that follows this schema:\n" + json.dumps(req["schema"])
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": gen}
    if req["system"]:
        body["systemInstruction"] = {"parts": [{"text": req["system"]}]}

    # the key goes in a header, never in the url (urls end up in logs and error messages)
    r = httpx.post(f"{g['base_url']}/models/{req['model']}:generateContent", json=body,
                   headers={"x-goog-api-key": key}, timeout=cfg["timeout_s"])
    r.raise_for_status()
    d = r.json()
    if not d.get("candidates"):
        raise LLMError(f"no answer from {req['model']}: {d.get('promptFeedback')}")
    c = d["candidates"][0]
    parts = c.get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    u = d.get("usageMetadata", {})
    return {"text": text, "tokens_in": u.get("promptTokenCount", 0),
            "tokens_out": u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0),
            "finish": c.get("finishReason", "")}


BACKENDS = {"ollama": call_ollama, "gemini_free": call_gemini}



# ---- retries, cache, log

def retry_delay(resp):
    """seconds the server asks us to wait, or None"""
    if resp.headers.get("retry-after", "").isdigit():
        return float(resp.headers["retry-after"])
    m = re.search(r'"retryDelay":\s*"([\d.]+)s"', resp.text)
    return float(m.group(1)) if m else None


def send(req, sleep=None):
    """one real call with rate limit and retries. returns the backend reply plus wait_s and model_s"""
    backend = BACKENDS[req["provider"]]
    lim = limiter_for(req["provider"], req["model"])
    # gemma needs a token for every digit and one for about 4 other characters. a failed try keeps this guess
    # in the window, so a guess that is much too high makes a busy api even slower
    text = req["prompt"] + (req["system"] or "")
    digits = sum(c.isdigit() for c in text)
    guess = (len(text) - digits) // 4 + digits * 3 // 2 + 20
    waited = 0.0
    for attempt in range(cfg["max_retries"] + 1):
        event = None
        if lim:
            event, w = lim.take(guess)
            waited += w
        t0 = time.perf_counter()
        try:
            out = backend(req)
        except (httpx.HTTPStatusError, httpx.TransportError) as e:
            if isinstance(e, httpx.ReadTimeout) and req["provider"] == "ollama":
                # same seed, same answer: a second try would hang the same way
                raise LLMError(f"{req['model']} gave no answer in time") from e
            resp = getattr(e, "response", None)
            code = resp.status_code if resp is not None else None
            why = f"{code}: {resp.text[:300]}" if resp is not None else repr(e)
            if resp is not None and code not in RETRY_CODES:
                raise LLMError(f"{req['model']} failed, {why}") from e
            if code == 429 and "PerDay" in resp.text:
                raise LLMError(f"daily quota used up, {why}") from e    # waiting a minute will not help
            if attempt == cfg["max_retries"]:
                raise LLMError(f"{req['model']} failed {attempt + 1} times, last {why}") from e
            log.warning("%s try %d failed, %s", req["model"], attempt + 1, why[:200])
            pause = min(60, cfg["backoff_s"] * 2 ** attempt) + random.random()
            if resp is not None:
                pause = max(pause, retry_delay(resp) or 0)
            (sleep or time.sleep)(pause)
            waited += pause
            continue
        if event:
            lim.correct(event, out["tokens_in"])
        out["model_s"] = time.perf_counter() - t0
        out["wait_s"] = waited
        out["tries"] = attempt + 1
        return out


def safe(name):
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)


def request_key(req):
    return hashlib.sha256(json.dumps(req, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def cache_path(req):
    return CACHE_DIR / safe(req["model"]) / f"{request_key(req)}.json"


def write_log(row):
    # one line per call, no prompt text. RUN_NAME groups the calls of one evaluation run
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "run": os.environ.get("RUN_NAME", ""), **row}
    with _log_lock:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with open(CACHE_DIR / "calls.jsonl", "a") as f:
            f.write(json.dumps(row) + "\n")


def run_request(req, role, data, use_cache):
    given = {"system": req["system"], "prompt": req["prompt"]}
    with tracing.step(role, "generation", given) as seen:
        out = answer(req, role, data, use_cache)
        numbers = ("tokens_in", "tokens_out", "cost_usd", "cached", "wait_s", "model_s")
        seen.update({k: out[k] for k in numbers}, model=req["model"], output=out["text"])
        return out


def answer(req, role, data, use_cache):
    path = cache_path(req)
    cached = use_cache and path.exists()
    if cached:
        out = json.loads(path.read_text())["reply"]
        out.update(wait_s=0.0, model_s=0.0)
    else:
        out = send(req)
        if out["finish"].lower() in ("length", "max_tokens"):
            raise CutError(f"answer was cut at {req['max_tokens']} tokens, raise max_tokens")
        if use_cache:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
            entry = {"request": req, "data": data, "reply": out}
            tmp.write_text(json.dumps(entry, ensure_ascii=False, indent=1))
            tmp.replace(path)   # rename is atomic, a killed run never leaves half a file
    price = cfg["free_models"][req["model"]]
    cost = (out["tokens_in"] * price["price_in"] + out["tokens_out"] * price["price_out"]) / 1e6
    write_log({"role": role, "provider": req["provider"], "model": req["model"], "data": data,
               "cached": cached,
               "tokens_in": out["tokens_in"], "tokens_out": out["tokens_out"], "cost_usd": cost,
               "tries": 0 if cached else out["tries"],
               "wait_s": round(out["wait_s"], 2), "model_s": round(out["model_s"], 2)})
    return {**out, "cached": cached, "cost_usd": cost}


def parse_json(text, schema):
    # without a schema on the server the model likes to wrap the json in ``` fences
    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text)
    return schema.model_validate_json(text)


def call(role, prompt, data, system=None, schema=None, max_tokens=None, temperature=0.0, use_cache=True,
         shorter=None):
    """data: synthetic | public | private, says what is inside the prompt
    schema: a pydantic class. then out["parsed"] is an object of that class
    shorter: what to say to the model when its answer was cut. without it a cut answer is an error"""
    r = cfg["roles"][role]
    provider, model = r["provider"], r["model"]
    check_free(model)
    check_data(provider, data)

    p = cfg.get(provider, {})
    req = {"provider": provider, "model": model, "system": system, "prompt": prompt,
           "schema": schema.model_json_schema() if schema else None,
           "max_tokens": max_tokens or cfg["max_tokens"], "temperature": temperature, "seed": cfg["seed"]}
    for k in ("num_ctx", "think", "thinking", "structured"):   # settings that can change the answer
        if k in p:
            req[k] = p[k]

    try:
        out = run_request(req, role, data, use_cache)
    except CutError:
        if not shorter:
            raise
        req["prompt"] = prompt = f"{prompt}\n\nYour last answer was too long. {shorter}"
        out = run_request(req, role, data, use_cache)
    if schema is None:
        return out
    try:
        out["parsed"] = parse_json(out["text"], schema)
    except ValidationError as e:
        # one second try that shows the model its mistake
        fix = (f"{prompt}\n\nYour last answer was:\n{out['text']}\n\nIt was not valid: {e}\n"
               "Reply with only the corrected JSON")
        out = run_request({**req, "prompt": fix}, role, data, use_cache)
        try:
            out["parsed"] = parse_json(out["text"], schema)
        except ValidationError as e2:
            raise LLMError(f"{model} gave invalid json twice: {e2}") from e2
    return out



def usage(path=None):
    """totals per run and model from the call log"""
    path = Path(path or CACHE_DIR / "calls.jsonl")
    tot = {}
    if not path.exists():
        return tot
    for line in path.read_text().splitlines():
        c = json.loads(line)
        zero = {"calls": 0, "cached": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0}
        t = tot.setdefault((c["run"], c["model"]), zero)
        t["calls"] += 1
        t["cost_usd"] += c["cost_usd"]
        if c["cached"]:
            t["cached"] += 1
        else:
            t["tokens_in"] += c["tokens_in"]
            t["tokens_out"] += c["tokens_out"]
    return tot


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("prompt", nargs="?")
    ap.add_argument("--role", default="extract", choices=list(cfg["roles"]))
    ap.add_argument("--data", default="public")
    ap.add_argument("--usage", action="store_true", help="print totals from the call log")
    a = ap.parse_args()
    if a.prompt:
        o = call(a.role, a.prompt, data=a.data)
        print(o["text"])
        print({k: o[k] for k in ("tokens_in", "tokens_out", "cached", "wait_s", "model_s")})
    if a.usage:
        for (run, model), t in usage().items():
            print(run or "-", model, t)
