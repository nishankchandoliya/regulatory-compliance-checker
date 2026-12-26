"""Tracing without a network: langfuse is replaced by a small fake"""
import contextvars
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from src.agent import tracing as T


class Obs:
    def __init__(self, box, kw):
        self.box, self.kw = box, kw

    def __enter__(self):
        self.box.append(self.kw)
        return self

    def __exit__(self, *a):
        self.kw["closed"] = True

    def update(self, **kw):
        self.kw.update(kw)


class FakeLangfuse:
    def __init__(self):
        self.seen = []

    def start_as_current_observation(self, **kw):
        return Obs(self.seen, kw)

@pytest.fixture
def lf(monkeypatch, tmp_path):
    fake = FakeLangfuse()
    monkeypatch.setattr(T, "DIR", tmp_path)
    monkeypatch.setattr(T, "client", lambda: fake)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "x")
    monkeypatch.delenv("RUN_NAME", raising=False)
    monkeypatch.setattr(T, "cfg", {"langfuse": True, "send_data": ["synthetic", "public"],
                                   "sample_rate": 1.0})
    return fake


def run(data="synthetic"):
    with T.trace("check", data) as (t, out):
        with T.step("parse"):
            pass

        def rule(i):
            with T.step(f"check_rule:R{i}"):
                with T.step("judge", "generation", given="secret text") as g:
                    g.update(model="m", tokens_in=10, tokens_out=i, cost_usd=0.0, wait_s=0.5, model_s=1.0,
                             output="secret answer")
        with ThreadPoolExecutor(3) as ex:
            jobs = [ex.submit(contextvars.copy_context().run, rule, i) for i in range(1, 4)]
            [j.result() for j in jobs]
        out["output"] = "done"
    return t

def test_steps_hang_under_the_right_parent(lf, tmp_path):
    t = run()
    by = {s["id"]: s for s in t.steps}
    root = next(s for s in t.steps if s["parent"] is None)
    assert root["name"] == "check"
    for s in t.steps:
        if s["name"] == "judge":
            assert by[s["parent"]]["name"].startswith("check_rule")
        elif s is not root:
            assert s["parent"] == root["id"]
    lines = (tmp_path / f"{t.id}.jsonl").read_text()
    assert len(lines.splitlines()) == 8 and "secret" not in lines     # numbers only in the file
    assert {json.loads(x)["trace"] for x in lines.splitlines()} == {t.id}


def test_table_adds_the_calls_of_a_step(lf):
    rows = {r["step"]: r for r in T.table(run().steps)}
    assert "judge" not in rows
    assert rows["check_rule:R3"]["tokens_out"] == 3 and rows["check_rule:R3"]["calls"] == 1
    assert rows["parse"]["tokens_in"] == 0

def test_langfuse_gets_tokens_and_cost(lf):
    t = run()
    assert len(lf.seen) == 8 and all(s["closed"] for s in lf.seen)
    assert lf.seen[0]["trace_context"] == {"trace_id": t.id}
    assert all(s["trace_context"] is None for s in lf.seen[1:])
    g = next(s for s in lf.seen if s["as_type"] == "generation")
    assert g["usage_details"]["input"] == 10 and g["cost_details"] == {"total": 0.0} and g["model"] == "m"


def test_cached_answer_is_no_usage(lf):
    with T.trace("check", "synthetic"):
        with T.step("judge", "generation") as g:
            g.update(model="m", tokens_in=10, tokens_out=5, cost_usd=0.0, cached=True, output="x")
    assert lf.seen[1]["model"] == "m" and "usage_details" not in lf.seen[1]

def test_private_text_is_never_sent(lf, tmp_path):
    t = run("private")
    assert lf.seen == [] and not t.remote
    assert (tmp_path / f"{t.id}.jsonl").exists()

def test_no_key_and_rate_zero_mean_local_only(lf, monkeypatch):
    monkeypatch.setitem(T.cfg, "sample_rate", 0.0)
    assert not run().remote
    monkeypatch.setitem(T.cfg, "sample_rate", 1.0)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY")
    assert not run().remote and lf.seen == []

@pytest.mark.parametrize("run_name, share", [("", 500), ("dev_1", 200)])
def test_sample_rate_is_a_share(lf, monkeypatch, run_name, share):
    # ids are spread evenly over the range, so a rate of 0.2 has to take 200 of 1000
    ids = [f"{int(i * 0xFFFFFFFF / 999):08x}" + "0" * 24 for i in range(1000)]
    monkeypatch.setenv("RUN_NAME", run_name)
    monkeypatch.setattr(T, "cfg", {**T.cfg, "sample_rate": 0.5, "run_sample_rate": 0.2})
    assert abs(sum(T.send_it(i, "synthetic") for i in ids) - share) <= 1


def test_a_broken_langfuse_does_not_stop_the_check(lf, monkeypatch):
    def broken():
        raise ConnectionError("no network")
    monkeypatch.setattr(T, "client", broken)
    t = run()
    assert len(t.steps) == 8 and not t.remote

def test_an_error_is_written_down_and_goes_on(lf):
    with pytest.raises(ValueError):
        with T.trace("check", "synthetic") as (t, _):
            with T.step("parse"):
                raise ValueError("bad file")
    assert [s["error"] for s in t.steps] == ["ValueError: bad file"] * 2
    assert lf.seen[1]["level"] == "ERROR"

def test_without_a_trace_nothing_happens(lf, tmp_path):
    with T.step("judge", "generation") as out:
        out["tokens_in"] = 1
    assert lf.seen == [] and list(tmp_path.iterdir()) == []

def test_langsmith_stays_off():
    from langsmith.utils import tracing_is_enabled
    assert not tracing_is_enabled()       # src.config switches it off for every script
