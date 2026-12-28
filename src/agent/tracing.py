"""Follows one check from start to end: every step with its time, every model call with tokens and cost

All of it goes into data/cache/traces/<trace id>.jsonl. With Langfuse keys in .env the same trace is sent
there too, but only for synthetic and public documents and only for the share set in configs/settings.yaml

    with tracing.trace("check", data="synthetic") as t:
        with tracing.step("parse"):
            ...
"""
import contextvars
import json
import logging
import os
import threading
import time
import uuid
from contextlib import contextmanager

from src.config import ROOT, settings
from src.guardrails.pii import mask, mask_all

cfg = settings["tracing"]
DIR = ROOT / "data" / "cache" / "traces"
log = logging.getLogger("tracing")

_now = contextvars.ContextVar("trace", default=None)    # the trace and the step we are in, one per thread
_client = None
_lock = threading.Lock()

class Trace:
    def __init__(self, data, trace_id=None):
        self.id = trace_id or uuid.uuid4().hex      # 32 hex digits, the form langfuse wants
        self.data = data
        self.steps = []
        self.remote = send_it(self.id, data)


def send_it(trace_id, data):
    #private text never leaves the mac
    if not cfg["langfuse"] or data not in cfg["send_data"] or not os.environ.get("LANGFUSE_SECRET_KEY"):
        return False
    rate = cfg["run_sample_rate"] if os.environ.get("RUN_NAME") else cfg["sample_rate"]
    return rate > 0 and int(trace_id[:8], 16) / 0xFFFFFFFF <= rate      #the id is random, so this is fair

def client():
    global _client
    with _lock:
        if _client is None:
            from langfuse import Langfuse
            _client = Langfuse(timeout=10)     # keys and address come from .env
    return _client


def remote_start(t, name, kind, given, first):
    """opens the same step in langfuse. a problem over there must never stop a check"""
    if not t.remote:
        return None
    try:
        where = {"trace_id": t.id} if first else None     # later steps find their parent by themselves
        cm = client().start_as_current_observation(name=name, as_type=kind, input=mask_all(given),
                                                            trace_context=where)
        return cm, cm.__enter__()
    except Exception as e:
        log.warning("langfuse does not work, this trace is only local: %s", e)
        t.remote = False
        return None

def remote_end(opened, kind, out, error):
    if opened is None:
        return
    cm, obs = opened
    more = {k: v for k, v in out.items() if k not in ("output", "model")}
    extra = {}
    if kind == "generation" and "model" in out:
        extra = {"model": out["model"]}
        if not out.get("cached"):       # an answer from our cache used no tokens this time
            extra["cost_details"] = {"total": out["cost_usd"]}
            extra["usage_details"] = {"input": out["tokens_in"], "output": out["tokens_out"]}
    if error:
        extra.update(level="ERROR", status_message=error)
    try:
        obs.update(output=mask_all(out.get("output")), metadata=more, **extra)
        cm.__exit__(None, None, None)
    except Exception as e:
        log.warning("langfuse did not take a step: %s", e)


@contextmanager
def step(name, kind="span", given=None):
    """yields a dict. what you put into it is saved with the step: output, model, tokens_in, ..."""
    now = _now.get()
    if now is None:          # nobody is tracing, for example a single call from a script
        yield {}
        return
    t, parent = now
    out, me, error = {}, uuid.uuid4().hex[:16], None
    token = _now.set((t, me))
    opened = remote_start(t, name, kind, given, first=parent is None)
    t0 = time.time()
    try:
        yield out
    except BaseException as e:
        error = mask(f"{type(e).__name__}: {e}"[:300])
        raise
    finally:
        seconds = round(time.time() - t0, 3)
        remote_end(opened, kind, out, error)
        _now.reset(token)
        numbers = {k: v for k, v in out.items() if k != "output"}     # no text of the document in the file
        with _lock:
            t.steps.append({"trace": t.id, "id": me, "parent": parent, "name": name, "kind": kind,
                            "start": t0, "seconds": seconds, "error": error, **numbers})


@contextmanager
def trace(name, data, given=None, trace_id=None):
    t = Trace(data, trace_id)
    token = _now.set((t, None))
    try:
        with step(name, given=given) as out:
            yield t, out
    finally:
        _now.reset(token)
        DIR.mkdir(parents=True, exist_ok=True)
        (DIR / f"{t.id}.jsonl").write_text("".join(json.dumps(s) + "\n" for s in t.steps))

def flush():
    #sending happens in the background, a short script has to wait for it before it ends
    if _client is not None:
        _client.flush()


def table(steps):
    """time, tokens and cost per step, model calls are added to the step they belong to"""
    rows = []
    for s in sorted(steps, key=lambda s: s["start"]):
        if s["kind"] == "generation":
            continue
        calls = [c for c in steps if c["parent"] == s["id"] and c["kind"] == "generation"]
        rows.append({"step": s["name"], "seconds": s["seconds"], "calls": len(calls),
                     "cached": sum(c.get("cached", False) for c in calls),
                     **{k: sum(c.get(k, 0) for c in calls)
                        for k in ("tokens_in", "tokens_out", "wait_s", "model_s", "cost_usd")}})
    return rows
