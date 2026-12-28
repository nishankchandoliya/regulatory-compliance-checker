import json

import httpx
import pytest
from pydantic import BaseModel

from src.agent import llm


class Answer(BaseModel):
    ok: bool
    days: int


def reply(text="hi", tokens_in=10, finish="stop"):
    return {"text": text, "tokens_in": tokens_in, "tokens_out": 3, "finish": finish}


@pytest.fixture
def fake(monkeypatch, tmp_path):
    """a third provider that exists only in the config and in BACKENDS. answers come from a list"""
    sent, answers = [], []

    def backend(req):
        sent.append(req)
        a = answers.pop(0) if answers else reply()
        if isinstance(a, Exception):
            raise a
        return a

    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    monkeypatch.setitem(llm.BACKENDS, "fake", backend)
    monkeypatch.setitem(llm.cfg["roles"], "judge", {"provider": "fake", "model": "fake-1"})
    monkeypatch.setitem(llm.cfg["free_models"], "fake-1", {"price_in": 0.0, "price_out": 0.0})
    monkeypatch.setitem(llm.cfg["allowed_data"], "fake", ["public"])
    monkeypatch.setattr(llm, "_limiters", {})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    return sent, answers


def http_error(code, body="", headers=None):
    req = httpx.Request("POST", "http://x")
    resp = httpx.Response(code, text=body, headers=headers, request=req)
    return httpx.HTTPStatusError("bad", request=req, response=resp)



def test_role_switch_needs_only_config(fake):
    sent, _ = fake
    out = llm.call("judge", "q", data="public")
    assert out["text"] == "hi" and sent[0]["model"] == "fake-1"


def test_second_call_comes_from_cache(fake):
    sent, _ = fake
    a = llm.call("judge", "q", data="public")
    b = llm.call("judge", "q", data="public")
    assert (a["cached"], b["cached"], len(sent)) == (False, True, 1)
    llm.call("judge", "q", data="public", temperature=0.7)     # any change in the request is a new key
    llm.call("judge", "q", data="public", use_cache=False)
    assert len(sent) == 3


def test_log_has_tokens_and_zero_cost(fake, tmp_path):
    llm.call("judge", "secret words", data="public")
    llm.call("judge", "secret words", data="public")
    text = (tmp_path / "calls.jsonl").read_text()
    assert "secret words" not in text
    t = llm.usage(tmp_path / "calls.jsonl")[("", "fake-1")]
    assert t == {"calls": 2, "cached": 1, "tokens_in": 10, "tokens_out": 3, "cost_usd": 0.0}


def test_paid_or_unknown_model_is_refused(fake, monkeypatch):
    sent, _ = fake
    monkeypatch.setitem(llm.cfg["free_models"], "fake-1", {"price_in": 0.1, "price_out": 0.0})
    with pytest.raises(llm.GuardError, match="price"):
        llm.call("judge", "q", data="public")
    monkeypatch.setitem(llm.cfg["roles"], "judge", {"provider": "fake", "model": "other"})
    with pytest.raises(llm.GuardError, match="free_models"):
        llm.call("judge", "q", data="public")
    assert sent == []


def test_private_data_never_goes_to_the_free_api(fake):
    sent, _ = fake
    with pytest.raises(llm.GuardError, match="private"):
        llm.call("judge", "q", data="private")
    with pytest.raises(llm.GuardError):
        llm.call("judge", "q", data="whatever")
    assert sent == []
    # and the real config says the same
    llm.check_data("ollama", "private")
    with pytest.raises(llm.GuardError):
        llm.check_data("gemini_free", "private")


def test_cached_answer_does_not_skip_the_data_guard(fake):
    llm.call("judge", "q", data="public")
    with pytest.raises(llm.GuardError):
        llm.call("judge", "q", data="private")



# --- rate limiter with a fake clock

class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def limiter(rpm=100, tpm=10_000, rpd=1000, path=None):
    c = Clock()
    return llm.Limiter(rpm, tpm, rpd, path, clock=c, sleep=c.sleep), c


def test_limiter_requests_per_minute():
    lim, c = limiter(rpm=3)
    start = c.t
    waits = [lim.take(1)[1] for _ in range(4)]
    assert waits[:3] == [0, 0, 0]
    assert 60 <= waits[3] < 61 and c.t - start < 61


def test_limiter_tokens_per_minute():
    lim, c = limiter(tpm=1000)
    lim.take(600)
    c.t += 20
    lim.take(300)
    _, w = lim.take(500)        # fits once the 600 is a minute old, 40 s from now
    assert 40 <= w < 41
    with pytest.raises(llm.GuardError):
        lim.take(1001)


def test_limiter_uses_real_count_after_the_call():
    lim, _ = limiter(tpm=1000)
    event, _ = lim.take(900)
    lim.correct(event, 100)
    assert lim.take(800)[1] == 0


def test_limiter_daily_count_survives_a_restart(tmp_path):
    p = tmp_path / "lim.json"
    lim, c = limiter(rpd=2, path=p)
    lim.take(1)
    lim2 = llm.Limiter(100, 10_000, 2, p, clock=c, sleep=c.sleep)
    lim2.take(1)
    with pytest.raises(llm.LLMError, match="daily"):
        lim2.take(1)
    c.t += 24 * 3600
    lim2.take(1)       # new day



# --- retries

def test_retry_on_429_then_ok(fake):
    sent, answers = fake
    answers += [http_error(429), http_error(503), reply("done")]
    assert llm.call("judge", "q", data="public")["text"] == "done"
    assert len(sent) == 3


def test_retry_waits_as_long_as_the_server_asks(fake):
    _, answers = fake
    slept = []
    answers += [http_error(429, '{"details": [{"retryDelay": "34s"}]}'), reply()]
    req = {"provider": "fake", "model": "fake-1", "prompt": "q", "system": None, "schema": None}
    llm.send(req, sleep=slept.append)
    assert slept[0] >= 34


def test_no_retry_on_bad_request_or_daily_quota(fake):
    sent, answers = fake
    answers += [http_error(400, "bad"), http_error(429, "GenerateRequestsPerDayPerProjectPerModel-FreeTier")]
    with pytest.raises(llm.LLMError, match="400"):
        llm.call("judge", "q", data="public")
    with pytest.raises(llm.LLMError, match="daily"):
        llm.call("judge", "q", data="public")
    assert len(sent) == 2


def test_gives_up_after_max_retries(fake):
    sent, answers = fake
    answers += [http_error(500)] * 10
    with pytest.raises(llm.LLMError):
        llm.call("judge", "q", data="public")
    assert len(sent) == llm.cfg["max_retries"] + 1



# --- json answers

def test_json_answer_with_fences(fake):
    _, answers = fake
    answers.append(reply('```json\n{"ok": true, "days": 3}\n```'))
    assert llm.call("judge", "q", data="public", schema=Answer)["parsed"].days == 3


def test_bad_json_gets_one_second_try(fake):
    sent, answers = fake
    answers += [reply('{"ok": true}'), reply('{"ok": true, "days": 1}')]
    assert llm.call("judge", "q", data="public", schema=Answer)["parsed"].days == 1
    assert "not valid" in sent[1]["prompt"]
    answers += [reply("no"), reply("no")]
    with pytest.raises(llm.LLMError, match="twice"):
        llm.call("judge", "q2", data="public", schema=Answer)


def test_cut_answer_is_asked_again_once(fake):
    sent, answers = fake
    answers += [reply("{", finish="length"), reply('{"ok": true, "days": 3}')]
    out = llm.call("judge", "q", data="public", schema=Answer, shorter="One line only")
    assert out["parsed"].days == 3 and len(sent) == 2
    assert sent[1]["prompt"].startswith("q\n") and sent[1]["prompt"].endswith("too long. One line only")
    answers += [reply("{", finish="length"), reply("{", finish="MAX_TOKENS")]
    with pytest.raises(llm.CutError):
        llm.call("judge", "other", data="public", schema=Answer, shorter="One line only")
    assert len(sent) == 4


def test_cut_answer_is_an_error_and_not_cached(fake):
    sent, answers = fake
    answers += [reply("half an ans", finish="MAX_TOKENS"), reply("full")]
    with pytest.raises(llm.LLMError, match="cut"):
        llm.call("judge", "q", data="public")
    assert llm.call("judge", "q", data="public")["text"] == "full"



# --- gemini request shape, no network

def test_gemini_body_and_key(monkeypatch):
    seen = {}

    def post(url, json, headers, timeout):
        seen.update(url=url, body=json, headers=headers)
        d = {"candidates": [{"content": {"parts": [{"text": "hmm", "thought": True}, {"text": "yes"}]},
                             "finishReason": "STOP"}],
             "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 2, "thoughtsTokenCount": 5}}
        return httpx.Response(200, json=d, request=httpx.Request("POST", url))

    monkeypatch.setattr(llm.httpx, "post", post)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    req = {"model": "gemma-4-31b-it", "prompt": "q", "system": "be short",
           "schema": Answer.model_json_schema(), "max_tokens": 50, "temperature": 0.0, "seed": 1}
    out = llm.call_gemini(req)
    assert out == {"text": "yes", "tokens_in": 7, "tokens_out": 7, "finish": "STOP"}
    assert seen["headers"]["x-goog-api-key"] == "test-key" and "test-key" not in seen["url"]
    assert "test-key" not in json.dumps(seen["body"])
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with pytest.raises(llm.LLMError, match="GEMINI_API_KEY"):
        llm.call_gemini(req)



# --- context guard against the real local model

def ollama_ready():
    try:
        tags = httpx.get(f"{llm.cfg['ollama']['base_url']}/api/tags", timeout=2).json()
    except (httpx.HTTPError, ValueError):
        return False
    return any(m["name"] == llm.cfg["roles"]["extract"]["model"] for m in tags.get("models", []))


needs_ollama = pytest.mark.skipif(not ollama_ready(), reason="ollama is not running")


@needs_ollama
def test_too_long_prompt_fails_before_and_after(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    monkeypatch.setitem(llm.cfg["ollama"], "num_ctx", 2048)   # ollama never goes below 2048
    long = "The lender shall give the borrower a key fact statement. " * 400
    with pytest.raises(llm.GuardError, match="num_ctx"):
        llm.call("extract", long, data="public", max_tokens=20)
    # first check off: ollama itself answers 400, or it cuts the prompt and the count check catches it
    monkeypatch.setitem(llm.cfg["ollama"], "check_before", False)
    with pytest.raises(llm.LLMError, match="400|prompt was cut"):
        llm.call("extract", long, data="public", max_tokens=20)


def test_count_check_catches_a_cut_prompt(monkeypatch):
    # the same check when the server cuts silently, which is what the mlx build and older ollama versions do
    def post(url, json, timeout):
        d = {"message": {"content": "x"}, "prompt_eval_count": 500, "eval_count": 1, "done_reason": "stop"}
        return httpx.Response(200, json=d, request=httpx.Request("POST", url))

    monkeypatch.setattr(llm.httpx, "post", post)
    monkeypatch.setattr(llm, "count_tokens", lambda m, think=False: 700)
    req = {"model": "m", "prompt": "q", "system": None, "schema": None, "max_tokens": 5, "num_ctx": 8192,
           "temperature": 0.0, "seed": 1}
    with pytest.raises(llm.GuardError, match="prompt was cut"):
        llm.call_ollama(req)


def test_local_timeout_is_not_repeated(fake, monkeypatch):
    sent, answers = fake
    monkeypatch.setitem(llm.BACKENDS, "ollama", llm.BACKENDS["fake"])
    answers.append(httpx.ReadTimeout("slow"))
    with pytest.raises(llm.LLMError, match="no answer in time"):
        llm.call("extract", "q", data="public")
    assert len(sent) == 1
