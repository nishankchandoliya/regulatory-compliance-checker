"""The api with a real jobs table (in a schema of its own) and a fake check, so no model is needed"""
import threading

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from src.agent import extract, llm
from src.api import cache, jobs, main
from src.config import database_url

PDF = b"%PDF-1.4 a small loan document"

def db_ready():
    try:
        with psycopg.connect(database_url(), connect_timeout=2) as c:
            return c.execute("SELECT count(*) FROM loans").fetchone()[0] > 0
    except psycopg.Error:
        return False

pytestmark = pytest.mark.skipif(not db_ready(), reason="needs the database (make db-up, make seed-db)")


@pytest.fixture
def api(monkeypatch, tmp_path):
    def connect():
        return psycopg.connect(database_url(), row_factory=dict_row, options="-c search_path=api_test,public")
    with psycopg.connect(database_url()) as conn:
        conn.execute("DROP SCHEMA IF EXISTS api_test CASCADE")
        conn.execute("CREATE SCHEMA api_test")
    monkeypatch.setattr(jobs, "connect", connect)
    monkeypatch.setattr(jobs, "UPLOADS", tmp_path / "uploads")
    calls = []

    def check(path, loan_id, **kw):
        calls.append({"body": path.read_bytes(), "loan_id": loan_id, **kw})
        return {"trace_id": kw["trace_id"], "complete": True, "results": []}, []
    monkeypatch.setattr(jobs, "check", check)
    with TestClient(main.app) as c:
        c.calls = calls
        yield c
    with psycopg.connect(database_url()) as conn:
        conn.execute("DROP SCHEMA api_test CASCADE")

def send(api, body=PDF, name="a.pdf", **form):
    return api.post("/check", files={"file": (name, body)}, data={"loan_id": 236, "data": "synthetic",
                                                                  **form})



def test_from_upload_to_report(api):
    r = send(api)
    assert r.status_code == 202 and not r.json()["cached"]
    j = api.get(f"/jobs/{r.json()['job_id']}").json()
    assert j["status"] == "done" and j["report"]["complete"] and j["file"] == "a.pdf"
    assert j["seconds"] >= 0 and j["waited_s"] >= 0
    # one id for the request, the job and the trace of the check
    assert r.headers["X-Trace-Id"] == r.json()["trace_id"] == j["trace_id"] == j["report"]["trace_id"]
    assert api.calls[0]["body"] == PDF and api.calls[0]["judge"] == "judge"
    assert list(jobs.UPLOADS.iterdir()) == []         #the upload is gone after the check


def test_second_upload_gets_the_saved_report(api):
    a, b = send(api).json(), send(api, name="other_name.pdf").json()
    assert b["cached"] and a["job_id"] == b["job_id"] and len(api.calls) == 1
    assert list(jobs.UPLOADS.iterdir()) == []

@pytest.mark.parametrize("other", [{"loan_id": 259}, {"body": PDF + b"."}, {"doc_type": "kfs"},
                                   {"data": "private"}])
def test_other_input_is_checked_again(api, other):
    send(api)
    assert not send(api, **other).json()["cached"] and len(api.calls) == 2

def test_key_changes_with_loan_rules_and_code(monkeypatch):
    facts = main.loan_facts(236)
    key = cache.cache_key("abc", facts, None, "judge")
    assert key == cache.cache_key("abc", main.loan_facts(236), None, "judge")
    assert key != cache.cache_key("abc", {**facts, "principal": facts["principal"] + 1}, None, "judge")
    for name in ("CONFIG", "CODE"):
        with monkeypatch.context() as m:
            m.setattr(cache, name, "changed")
            assert key != cache.cache_key("abc", facts, None, "judge")


def test_fresh_check_uses_nothing_saved(api):
    """for measuring the time: no saved report, no saved answers and no saved text"""
    usual = extract.PARSED
    send(api)
    r = send(api, fresh="true").json()
    assert not r["cached"] and len(api.calls) == 2
    assert [c["use_cache"] for c in api.calls] == [True, False] and usual == extract.PARSED


def test_incomplete_report_is_not_used_again(api, monkeypatch):
    monkeypatch.setattr(jobs, "check", lambda *a, **k: ({"complete": False}, []))
    send(api)
    assert not send(api).json()["cached"]

def test_private_is_the_default_and_stays_local(api):
    api.post("/check", files={"file": ("a.pdf", PDF)})
    c = api.calls[0]
    assert (c["data"], c["judge"], c["loan_id"]) == ("private", "judge_small", None)
    assert llm.cfg["roles"]["judge_small"]["provider"] == "ollama"


def test_bad_input(api, monkeypatch):
    assert send(api, body=b"hello").status_code == 415
    assert send(api, loan_id=999999).status_code == 404
    assert send(api, loan_id="abc").status_code == 422 and send(api, data="secret").status_code == 422
    assert api.post("/check", data={"loan_id": 236}).status_code == 422
    monkeypatch.setitem(main.cfg, "max_upload_mb", 0)
    assert send(api).status_code == 413
    assert api.calls == [] and list(jobs.UPLOADS.iterdir()) == []
    assert api.get("/jobs/abc").status_code == 422
    assert api.get("/jobs/00000000-0000-0000-0000-000000000000").status_code == 404

def test_name_of_the_file_is_never_a_path(api):
    r = send(api, name="../../etc/x.pdf")
    assert api.get(f"/jobs/{r.json()['job_id']}").json()["file"] == "x.pdf"


def test_failed_check(api, monkeypatch, caplog):
    def fail(error):
        def check(*a, **k):
            raise error
        monkeypatch.setattr(jobs, "check", check)
        return api.get(f"/jobs/{send(api).json()['job_id']}").json()
    j = fail(RuntimeError("borrower Ravi Sharma"))
    assert j["status"] == "failed" and "RuntimeError" in j["error"] and "Ravi" not in j["error"] + caplog.text
    # a failed job is no cached report, the next try is a new job
    assert "what kind of document" in fail(ValueError("can not tell what kind of document this is"))["error"]


def test_same_document_runs_once(api, monkeypatch):
    go, started = threading.Event(), threading.Event()

    def slow(*a, **k):
        api.calls.append(1)
        started.set()
        go.wait(10)
        return {"complete": True}, []
    monkeypatch.setattr(jobs, "check", slow)
    first = []
    t = threading.Thread(target=lambda: first.append(send(api).json()))
    t.start()
    assert started.wait(10)
    second = send(api).json()                    # the first one is still running
    assert api.get(f"/jobs/{second['job_id']}").json()["status"] == "running"
    go.set()
    t.join(10)
    assert first[0]["job_id"] == second["job_id"] and len(api.calls) == 1

def test_restart_closes_open_jobs(api):
    job, _ = jobs.create("h", "key", "a.pdf", None, "private", "t" * 32)
    jobs.setup()
    j = api.get(f"/jobs/{job}").json()
    assert j["status"] == "failed" and "restarted" in j["error"]
    assert jobs.create("h", "key", "a.pdf", None, "private", "t" * 32)[1]        # it can be sent again


def test_text_of_the_document(api, monkeypatch, tmp_path):
    monkeypatch.setattr(extract, "PARSED", tmp_path)
    r = send(api).json()
    assert api.get(f"/jobs/{r['job_id']}/text").status_code == 404
    sha = jobs.get(r["job_id"])["doc_hash"]
    (tmp_path / f"{sha}.json").write_text('{"blocks": [{"kind": "text", "text": "Loan", "page": 1}]}')
    assert api.get(f"/jobs/{r['job_id']}/text").json()["blocks"][0]["text"] == "Loan"


def test_ask_and_health(api, monkeypatch):
    monkeypatch.setattr(main, "ask", lambda q, data, trace_id: {"answer": q, "data": data,
                                                                "trace_id": trace_id})
    r = api.post("/ask", json={"question": "What is a KFS?"})
    assert r.json()["data"] == "private" and r.json()["trace_id"] == r.headers["X-Trace-Id"]
    assert api.post("/ask", json={"question": "x" * 501}).status_code == 422

    def busy(*a, **k):
        raise llm.LLMError("503 with the whole request")
    monkeypatch.setattr(main, "ask", busy)
    r = api.post("/ask", json={"question": "What is a KFS?"})
    assert r.status_code == 503 and "whole request" not in r.text
    h = api.get("/health").json()
    assert h["status"] == "ok" and h["rules"] == 25 and h["paragraphs"] > 0
