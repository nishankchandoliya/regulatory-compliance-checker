import copy
from datetime import date

import pytest
import yaml
from pydantic import ValidationError

from src.agent import rules as R

RAW = yaml.safe_load(open(R.RULES_PATH))


def test_catalog_loads():
    rules = R.load_rules()
    assert len(rules) == 25
    assert [r.id for r in rules] == [f"R{i:02d}" for i in range(1, 26)]


def test_every_rule_is_verified():
    #a new rule has to be read against its paragraph before it can be used
    assert [r.id for r in R.load_rules() if r.verified is None] == []


def test_every_tolerance_has_a_reason():
    for r in R.load_rules():
        if r.tolerance:
            assert len(r.tolerance.reason) > 20, r.id



def bad(change):
    raw = copy.deepcopy(RAW)
    change(raw["rules"][0])
    with pytest.raises(ValidationError):
        R.Catalog.model_validate(raw)


def test_bad_rules_are_caught():
    bad(lambda r: r.update(check_type="maybe"))
    bad(lambda r: r.update(severity="urgent"))
    bad(lambda r: r.update(typo_key=1))                           # unknown key
    bad(lambda r: r["source"].update(para_id="CF-11-1"))          #RBC rule pointing at CF text
    bad(lambda r: r["applies_to"].update(doc_types=["email"]))
    bad(lambda r: r.update(tools=["web_search"]))
    bad(lambda r: r.update(id="rule1"))
    bad(lambda r: r.update(check_type="text", tolerance={"kind": "inr", "value": 1, "reason": "x"}))


def test_duplicate_id():
    raw = copy.deepcopy(RAW)
    raw["rules"][1]["id"] = raw["rules"][0]["id"]
    with pytest.raises(ValidationError):
        R.Catalog.model_validate(raw)


def test_applies():
    rules = {r.name: r for r in R.load_rules()}
    apr, cooling = rules["apr_matches_computed"], rules["cooling_off_stated"]
    after = date(2025, 3, 1)
    assert R.applies(apr, "kfs", False, after)
    assert not R.applies(apr, "kfs", False, date(2024, 9, 30))   # KFS rules start 1 Oct 2024
    assert R.applies(apr, "kfs", False, date(2024, 10, 1))
    assert not R.applies(apr, "loan_agreement", False, after)
    assert not R.applies(cooling, "kfs", False, after)               # branch loan
    assert R.applies(cooling, "kfs", True, after)
    assert len(R.rules_for(R.load_rules(), "kfs", True, after)) == 19
    assert len(R.rules_for(R.load_rules(), "kfs", False, after)) == 15


def test_prepayment_rules_split_by_sanction_date():
    # paragraph 33 is for loans up to 31 Dec 2025, paragraph 34 for all later ones
    def ids(day):
        return {r.id for r in R.rules_for(R.load_rules(), "loan_agreement", False, day)}
    old, new = ids(date(2025, 12, 31)), ids(date(2026, 1, 1))
    assert "R20" in old and not {"R18", "R19"} & old
    assert {"R18", "R19"} <= new and "R20" not in new




# the checks below need the real corpus (make ingest)
needs_corpus = pytest.mark.skipif(not R.CHUNKS_PATH.exists(), reason="run make ingest first")


@needs_corpus
def test_sources_are_current_paragraphs():
    paras = R.load_paragraphs()
    for r in R.load_rules():
        c = paras.get((r.source.para_id, r.source.version_tag))
        assert c is not None, f"{r.id}: {r.source.para_id} missing in {r.source.version_tag}"
        assert c["is_current"], f"{r.id}: {r.source.version_tag} is not the current version"
        assert not c.get("deleted"), r.id


@needs_corpus
def test_anchor_is_in_paragraph():
    paras = R.load_paragraphs()
    for r in R.load_rules():
        text = R.squash(R.source_text(r, paras))
        assert R.squash(r.anchor) in text, f"{r.id}: anchor not found in {r.source.para_id}"


@needs_corpus
def test_anchor_check_can_fail():
    # same check with a slightly wrong quote must fail, so the test above means something
    paras = R.load_paragraphs()
    r = R.load_rules()[0]
    wrong = r.anchor.replace("three", "five")
    assert R.squash(wrong) not in R.squash(R.source_text(r, paras))
