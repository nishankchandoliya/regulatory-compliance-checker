"""The graph with a fake judge and a fake extractor, so no model and no database is needed"""
import json
import threading
import time
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest

from src.agent import graph, llm, nodes, report
from src.agent import rules as R

DOC = Path(__file__).parent / "fixtures" / "kfs_clean.html"
QUOTE = "| 6(i) | Cooling-off / look-up period"

def loan(digital=True):
    rows = [dict(instalment_no=i, due_date=date(2026, 9 + i, 15), amount=D("3304.42")) for i in range(1, 4)]
    return dict(principal=D(9000), annual_rate=D(34), tenure_months=3, processing_fee=D(100), charges=[],
                schedule=rows, sanction_date=date(2026, 9, 15), disbursal_date=date(2026, 9, 15),
                lender=dict(name="Kesarwala Credit Limited", grievance_officer="Isha Kadakia",
                            grievance_phone="1800-538-7543", grievance_email="grievance@kesarwala.example"),
                product=dict(is_digital=digital, cooling_off_days=5 if digital else None, lsp_name=None))


class Judge:
    def __init__(self):
        self.seen, self.running, self.most, self.lock = [], 0, 0, threading.Lock()
        self.answer = lambda rule_id, n: {}      # what to change in the normal answer

    def call(self, role, prompt, data, system=None, schema=None, **kw):
        rid = prompt[5:8]
        with self.lock:
            self.running += 1
            self.most = max(self.most, self.running)
            n = sum(1 for s in self.seen if s[0] == rid)
            self.seen.append((rid, system, prompt))
        time.sleep(0.05)
        with self.lock:
            self.running -= 1
        para = prompt.split("RBI paragraph ")[1].split(":")[0]
        a = {"quote": QUOTE, "reason": "fine", "decision": "compliant", "para_id": para}
        a.update(self.answer(rid, n))
        if "raise" in a:
            raise a["raise"]
        return {"parsed": schema(**a), "tokens_in": 10, "tokens_out": 5, "wait_s": 0.0, "model_s": 0.05}

@pytest.fixture
def judge(monkeypatch):
    j = Judge()
    fields = dict.fromkeys(nodes.ex.FIELDS)
    fields["cooling_off"] = {"value": "5 days", "quote": "5 days", "part": 1, "also": []}
    ext = {"fields": fields, "fees": [], "schedule": [], "errors": [], "dropped": []}
    fake = {"text": "the paragraph", "direction": "d", "source_url": "u", "is_current": True}
    paras = {(r.source.para_id, r.source.version_tag): fake for r in R.load_rules()}
    monkeypatch.setattr(nodes.llm, "call", j.call)
    monkeypatch.setattr(nodes.ex, "extract", lambda path, data, use_cache: ext)
    monkeypatch.setattr(nodes, "load_loan", lambda conn, i: loan())
    monkeypatch.setattr(nodes.psycopg, "connect", lambda *a, **k: open("/dev/null"))   # any context manager
    monkeypatch.setattr(nodes, "_paragraphs", paras)
    monkeypatch.setattr(report, "load_paragraphs", lambda: paras)
    return j

def by_id(rep):
    return {r["rule_id"]: r for r in rep["results"]}


def test_every_rule_gets_one_branch(judge):
    rep, steps = graph.check(DOC, 1, data="synthetic")
    json.dumps(rep)     #plain types only
    assert len(judge.seen) == 20 and rep["complete"]
    assert rep["summary"]["compliant"] == 20
    r = by_id(rep)["R11"]
    assert r["citation"]["para_id"] == "CF-11-1" and r["citation"]["version"] == "CF_2026-07-15"
    assert rep["versions"]["rule_catalog"] == R.load_catalog().catalog_version
    assert rep["versions"]["corpus_snapshot"] == "2026-12-12"
    once = [s["name"] for s in steps if ":" not in s["name"]]
    assert sorted(once) == ["aggregate", "check", "extract", "load_loan_facts", "parse", "select_rules"]

def test_rules_overlap_but_never_more_than_the_limit(judge, monkeypatch):
    graph.check(DOC, 1, data="synthetic")
    assert 1 < judge.most <= 8
    monkeypatch.setitem(graph.settings["agent"], "concurrency", 2)
    judge.most = 0
    graph.check(DOC, 1, data="synthetic")
    assert judge.most == 2

def test_first_part_of_the_prompt_is_shared(judge):
    graph.check(DOC, 1, data="synthetic")
    assert len({s[1] for s in judge.seen}) == 1


def test_branch_loan_skips_the_digital_rules(judge, monkeypatch):
    monkeypatch.setattr(nodes, "load_loan", lambda conn, i: loan(digital=False))
    rep, _ = graph.check(DOC, 1, data="synthetic")
    skipped = [k for k, r in by_id(rep).items() if r["decision"] == "not_applicable"]
    # rule R20 is for older loans, R22 to R25 are for the other two documents
    assert skipped == ["R11", "R12", "R13", "R15", "R20", "R22", "R23", "R24", "R25"]
    assert len(judge.seen) == 16


def test_made_up_quote_gets_one_more_try(judge):
    judge.answer = lambda rid, n: {"quote": "this is not in the document"} if rid == "R02" and n == 0 else {}
    rep, _ = graph.check(DOC, 1, data="synthetic")
    assert by_id(rep)["R02"]["decision"] == "compliant" and rep["complete"]
    second = [s[2] for s in judge.seen if s[0] == "R02"][1]
    assert "the quote is not in the document" in second

@pytest.mark.parametrize("wrong", [{"quote": "not in the document"}, {"para_id": "RBC-99"}, {"quote": ""}])
def test_no_decision_without_evidence(judge, wrong):
    judge.answer = lambda rid, n: wrong if rid == "R02" else {}
    rep, _ = graph.check(DOC, 1, data="synthetic")
    r = by_id(rep)["R02"]
    assert r["decision"] is None and "refused twice" in r["error"]
    assert not rep["complete"] and rep["summary"]["errors"] == 1 and rep["summary"]["compliant"] == 19


def test_compared_values_are_the_quote_when_the_model_gives_none(judge):
    judge.answer = lambda rid, n: {"quote": ""} if rid == "R12" else {}
    rep, _ = graph.check(DOC, 1, data="synthetic")
    r = by_id(rep)["R12"]
    assert (r["decision"], r["quote"]) == ("compliant", "5 days")
    assert sum(s[0] == "R12" for s in judge.seen) == 1       # no second try needed


def test_answer_cut_twice_is_no_decision(judge):
    cut = {"raise": llm.CutError("answer was cut at 500 tokens, raise max_tokens")}
    judge.answer = lambda rid, n: cut if rid == "R02" else {}
    rep, _ = graph.check(DOC, 1, data="synthetic")
    r = by_id(rep)["R02"]
    assert r["decision"] is None and "answer was cut" in r["error"] and not rep["complete"]


def test_quote_of_several_lines(judge):
    lines = QUOTE + "\n| 4 | Loan term"
    judge.answer = lambda rid, n: {"quote": lines} if rid == "R02" else {}
    rep, _ = graph.check(DOC, 1, data="synthetic")
    assert by_id(rep)["R02"]["decision"] == "compliant"
    judge.answer = lambda rid, n: {"quote": lines + "\nmade up"} if rid == "R02" else {}
    rep, _ = graph.check(DOC, 1, data="synthetic")
    assert by_id(rep)["R02"]["decision"] is None

def test_quote_written_in_quotes(judge):
    empty = {"quote": '""', "decision": "violation"}
    judge.answer = lambda rid, n: empty if rid == "R11" else {"quote": f'"{QUOTE}"'}
    rep, _ = graph.check(DOC, 1, data="synthetic")
    r = by_id(rep)
    assert r["R11"]["decision"] == "violation" and r["R11"]["quote"] == ""
    assert r["R02"]["decision"] == "compliant" and len(judge.seen) == 20     # nothing is asked twice


@pytest.mark.parametrize("quote, want", [
    ("Fee | (empty) | Rs 100", "Fee |  | Rs 100"), ("a | b\n(41 more rows like this one)", "a | b"),
    ('"Rs. 500."', "Rs. 500."), ("... charged from the day ...", "charged from the day"), ('""', ""),
    ("x\n(more lines with these words are left out here)", "x"), ("(iii) Nil", "(iii) Nil")])
def test_our_own_notes_are_no_quote(quote, want):
    assert nodes.clean_quote(quote) == want


def test_missing_text_needs_no_quote(judge):
    judge.answer = lambda rid, n: {"quote": "", "decision": "violation"} if rid == "R11" else {}
    rep, _ = graph.check(DOC, 1, data="synthetic")
    assert by_id(rep)["R11"]["decision"] == "violation"



def test_failed_call_is_not_a_decision(judge):
    judge.answer = lambda rid, n: {"raise": llm.LLMError("503")} if rid == "R07" else {}
    rep, _ = graph.check(DOC, 1, data="synthetic")
    assert by_id(rep)["R07"]["decision"] is None and not rep["complete"]
    assert rep["summary"]["compliant"] == 19          # the other branches are not lost



def test_no_loan_record(judge):
    rep, _ = graph.check(DOC, None, data="synthetic")
    r = by_id(rep)
    assert rep["document"]["digital"]                  # it has a cooling-off period
    assert r["R03"]["decision"] == "not_enough_information"
    assert "R03" not in [s[0] for s in judge.seen]     #nothing to ask the model

def test_missing_value_is_decided_without_a_model(judge, monkeypatch):
    ext = {"fields": dict.fromkeys(nodes.ex.FIELDS), "fees": [], "schedule": [], "errors": [], "dropped": []}
    monkeypatch.setattr(nodes.ex, "extract", lambda path, data, use_cache: ext)
    judge.answer = lambda rid, n: {"quote": "", "decision": "violation"}
    rep, _ = graph.check(DOC.with_name("kfs_no_cooling.html"), 1, data="synthetic")
    r, asked = by_id(rep), [s[0] for s in judge.seen]
    assert r["R12"]["decision"] == "not_enough_information" and "R12" not in asked
    assert r["R11"]["decision"] == "violation" and "R11" in asked       # one mistake, one violation


def test_private_document_never_reaches_the_free_api(judge):
    with pytest.raises(llm.GuardError):
        graph.check(DOC, 1)
    assert judge.seen == []

def test_kind_of_document():
    def b(*texts):
        return [{"kind": "text", "text": t} for t in texts]
    assert nodes.guess_type(b("Key Facts Statement", "part of the loan agreement")) == "kfs"
    assert nodes.guess_type(b("PERSONAL LOAN AGREEMENT", "Key Fact Statement: annex")) == "loan_agreement"
    assert nodes.guess_type(b("Dear customer")) is None
    # the title is missing in the blocks
    letter = b("Parijat Finance Limited", "read this together with the loan agreement")
    assert nodes.guess_type(letter, "Parijat Finance Limited SANCTION\nLETTER read this ... loan agreement") \
        == "sanction_letter"

def test_lines_about():
    doc = {"blocks": [{"kind": "text", "text": "Issued in April"},
                      {"kind": "table", "text": "| APR |  | 17% |  |\n| Rate | 15% |"},
                      {"kind": "text", "text": "x " * 600 + "the APR is fixed" + " y" * 600}]}
    rule = next(r for r in R.load_rules() if r.id == "R03")
    got = nodes.lines_about(rule, doc, {"fields": {"apr": None}})
    assert got[0] == "APR | (empty) | 17%" and len(got) == 2
    assert "the APR is fixed" in got[1] and len(got[1]) < 720


def test_short_quote_is_not_shown_next_to_its_row():
    row = "| 3 | Grievance officer | A. Rao, phone 1800-1, email a@b.in |"
    doc = {"blocks": [{"kind": "table", "text": "| 1 | Grievance redressal |\n" + row}]}
    rule = next(r for r in R.load_rules() if r.id == "R13")
    fields = dict.fromkeys(nodes.ex.FIELDS)
    fields.update(grievance_phone={"quote": "| phone 1800-1"}, grievance_email={"quote": "email a@b.in"})
    got = nodes.lines_about(rule, doc, {"fields": fields})
    assert nodes.tidy(row) in got and not {"| phone 1800-1", "phone 1800-1", "email a@b.in"} & set(got)

def test_wrong_instalment_is_the_quote():
    table = "| No. | Date | Principal | Interest | Instalment |\n| 1 | 05-01-2026 | 900 | 100 | 1,000 |\n" \
            "| 2 | 05-02-2026 | 909 | 91 | 1,050 |"
    doc = {"blocks": [{"kind": "table", "page": 1, "text": table}]}
    rows = [dict(instalment_no=1, amount="1,000"), dict(instalment_no=2, amount="1,050")]
    stored = [dict(instalment_no=n, amount=D(1000)) for n in (1, 2)]
    state = {"doc": doc, "ext": {"schedule": rows}, "facts": {"schedule": stored}}
    rules = {r.id: r for r in R.load_rules()}
    assert nodes.wrong_rows(rules["R05"], state) == ["2 | 05-02-2026 | 909 | 91 | 1,050"]
    assert nodes.wrong_rows(rules["R04"], state) == []
    assert nodes.wrong_rows(rules["R05"], {**state, "facts": None}) == []


def test_schedule_is_shown_with_its_first_row():
    table = ["| Instalment No. | Principal | Interest | Instalment |", "| 1 | 900.10 | 99.90 | 1,000 |",
             "| 2 | 909.10 | 90.90 | 1,000 |"]
    texts = ["| 2 | Loan amount | Rs 5,000 |", "\n".join(table)]
    blocks = [{"kind": "table", "page": i, "text": t} for i, t in enumerate(texts)]
    rows = nodes.ex.read_schedule(blocks)
    ext = {"fields": dict.fromkeys(nodes.ex.FIELDS), "schedule": [r.model_dump() for r in rows]}
    rules = {r.id: r for r in R.load_rules()}
    got = nodes.lines_about(rules["R05"], {"blocks": blocks}, ext)
    assert got[-2:] == ["1 | 900.10 | 99.90 | 1,000", "(1 more rows like this one)"]
    assert len(nodes.number_rows({"blocks": blocks})) == 2      #row 2 of the form has a word in it
    assert "more rows" not in " ".join(nodes.lines_about(rules["R21"], {"blocks": blocks}, ext))


def test_telling_words_win_when_there_are_too_many_lines():
    lines = [f"Event of default number {i}: " + "x" * 200 for i in range(40)]
    lines[30] = "The lender takes additional interest of 2% on the amount in default"
    lines[35] = "default " + "y " * 500 + "penal charges of Rs 500 " + "z " * 500
    rule = next(r for r in R.load_rules() if r.id == "R10")
    got = nodes.lines_about(rule, {"blocks": [{"kind": "text", "text": "\n".join(lines)}]}, {"fields": {}})
    assert lines[30] in got and "left out" in got[-1]
    assert any("penal charges of Rs 500" in x and len(x) < 720 for x in got)      #cut around "penal"
    assert sum(len(x) for x in got[:-1]) <= nodes.cfg["max_line_chars"]
    short = [x for x in got[:-1] if x in lines]
    assert short == [x for x in lines if x in short]       # still in the order of the document
