from datetime import date

import pytest

from eval import check_labels as C
from eval import make_label_sheet as M
from src.agent.extract import norm
from src.agent.rules import load_rules

DOC = {"doc_id": "real_01", "lender": "A Finance", "doc_type": "kfs", "digital": "yes", "loan_id": "",
       "download_date": "2026-12-23"}
TEXT = norm("Penal charges: 24% p.a. on the overdue amount")

def source_of(doc_id):
    return TEXT, 3


@pytest.fixture
def rows():
    #a correctly filled sheet
    out = M.rows_for(DOC, load_rules())
    for r in out:
        if not r["decision"]:
            r.update(decision="compliant", evidence="Penal charges: 24% p.a.", page="2")
    return out

def ids(rows):
    return {(r["doc_id"], r["rule_id"]) for r in rows}


def test_sheet_has_no_answers_only_the_rows_without_a_loan():
    rows = M.rows_for(DOC, load_rules())
    kinds = {r.id: r.check_type for r in load_rules()}
    assert rows
    for r in rows:
        want = "not_enough_information" if kinds[r["rule_id"]] == "cross_check" else ""
        assert r["decision"] == want and r["evidence"] == ""

def test_digital_rules_only_for_digital_documents():
    a = {r["rule_id"] for r in M.rows_for(DOC, load_rules())}
    b = {r["rule_id"] for r in M.rows_for({**DOC, "digital": "no"}, load_rules())}
    assert "R13" in a and "R13" not in b and b < a


def test_a_good_sheet_has_no_problems(rows):
    assert C.problems(rows, ids(rows), source_of) == []

@pytest.mark.parametrize("change, message", [
    ({"decision": ""}, "no decision yet"),
    ({"decision": "ok"}, "is not one of"),
    ({"evidence": ""}, "compliant needs evidence"),
    ({"decision": "violation", "evidence": ""}, "what is missing"),
    ({"evidence": "penal charges: 36% p.a."}, "evidence is not in the document"),
    ({"page": "4"}, "the document has 3"),
])
def test_mistakes_are_found(rows, change, message):
    row = next(r for r in rows if r["decision"] == "compliant")
    want = ids(rows)
    row.update(change)
    bad = C.problems(rows, want, source_of)
    assert len(bad) == 1 and message in bad[0] and row["rule_id"] in bad[0]


def test_lost_and_double_rows(rows):
    want = ids(rows)
    bad = C.problems(rows[1:] + [rows[-1]], want, source_of)
    assert any("row is gone" in b for b in bad) and any("2 times" in b for b in bad)

@pytest.mark.parametrize("sep", [",", ";"])
def test_reads_what_a_spreadsheet_saves(tmp_path, rows, sep):
    import csv
    p = tmp_path / "labels.csv"
    rows[0]["evidence"] = "two\nlines, one cell"
    with open(p, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, M.COLUMNS, delimiter=sep)
        w.writeheader()
        w.writerows(rows)
    assert C.read_labels(p) == rows

def test_law_of_the_download_day_is_used():
    old = {**DOC, "download_date": "2024-01-01"}
    assert len(M.rows_for(old, load_rules())) < len(M.rows_for(DOC, load_rules()))
    assert date.fromisoformat(DOC["download_date"]).year == 2026
