"""One document through everything that is real: docling, the local model, the database, the judge

Answers of the models come from the cache when we have them. Skipped when the database or a model is
not there, so the other tests still run on any computer
"""
import json
import sys

import psycopg
import pytest

from src.agent import check, llm
from src.config import ROOT, database_url

FIX = ROOT / "tests" / "fixtures"
silent = set()       # models that did not answer in this test run

def db_ready():
    try:
        with psycopg.connect(database_url(), connect_timeout=2) as c:
            return c.execute("SELECT count(*) FROM loans").fetchone()[0] == 3000
    except psycopg.Error:
        return False


pytestmark = pytest.mark.skipif(not db_ready(), reason="needs the database (make db-up, make seed-db)")

@pytest.fixture
def run(monkeypatch, tmp_path, capsys):
    send = llm.send

    def one_try(req, **kw):
        # a busy api should skip the test and not block it: the first model error ends all calls to this model
        if req["model"] in silent:
            raise llm.LLMError(f"{req['model']} did not answer before")
        try:
            return send(req, **kw)
        except llm.LLMError:
            silent.add(req["model"])
            raise

    monkeypatch.setattr(llm, "send", one_try)
    monkeypatch.setitem(llm.cfg, "max_retries", 1)
    monkeypatch.setitem(llm.cfg, "timeout_s", 60)
    monkeypatch.setattr(check, "OUT", tmp_path)
    monkeypatch.setattr(check, "ROOT", tmp_path)

    def go(name, loan, judge):
        monkeypatch.setattr(sys, "argv", ["check", "--doc", str(FIX / f"{name}.html"), "--loan-id", str(loan),
                                          "--data", "synthetic", "--judge", judge, "--json"])
        check.main()
        rep = json.loads(capsys.readouterr().out)          #the command prints valid json and nothing else
        errors = rep["extract_errors"] + [r["error"] for r in rep["results"] if r["error"]]
        no_answer = [e for e in errors if "refused twice" not in str(e)]
        if no_answer:
            pytest.skip(f"a model did not answer: {str(no_answer[0])[:100]}")
        assert rep["document"]["loan_id"] == loan and len(rep["trace_id"]) == 32
        for r in rep["results"]:
            c = r["citation"]
            assert c["para_id"] and c["version"] and c["url"].startswith("https://")
            assert r["quote"] or r["decision"] != "compliant"
        return rep, {r["rule_id"]: r["decision"] for r in rep["results"]}
    return go


@pytest.mark.parametrize("name, loan, expected", [
    ("kfs_clean", 236, {}),
    ("kfs_wrong_apr", 259, {"R03": "violation"}),
    ("kfs_no_cooling", 379, {"R11": "violation", "R12": "not_enough_information"}),
])
def test_document_to_report(run, name, loan, expected):
    rep, got = run(name, loan, "judge")
    assert rep["complete"]
    found = {k: v for k, v in got.items() if v not in ("compliant", "not_applicable")}
    assert found == expected

def test_local_judge_finds_the_wrong_apr(run):
    # the small model makes mistakes on other rules, so only the planted one is checked
    _, got = run("kfs_wrong_apr", 259, "judge_small")
    assert got["R03"] == "violation" and got["R20"] == "not_applicable"
