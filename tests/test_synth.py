"""The synthetic documents and their labels. Documents are made again in memory, nothing is written"""
import csv
import json
from collections import Counter, defaultdict

import psycopg
import pytest

from src.agent.compare import facts_for
from src.agent.extract import read_fee_table, read_schedule
from src.agent.rules import load_rules
from src.config import database_url, settings
from src.db.loan_facts import load_loan
from synth.inject_violations import GROUP
from synth.make_dataset import LABELS, LIST, make_docs
from synth.render import STYLE, grouped, marked

cfg = settings["synth_docs"]


@pytest.fixture(scope="module")
def conn():
    try:
        with psycopg.connect(database_url(), connect_timeout=2) as c:
            if c.execute("SELECT count(*) FROM loans").fetchone()[0] != 3000:
                pytest.skip("needs the seeded database (make seed-db)")
            yield c
    except psycopg.Error:
        pytest.skip("needs the database (make db-up)")

@pytest.fixture(scope="module")
def made(conn):
    return list(make_docs(conn, load_rules(), cfg["seed"]))


@pytest.fixture(scope="module")
def saved():
    return [json.loads(line) for line in LABELS.read_text().splitlines()], list(csv.DictReader(open(LIST)))


def test_same_seed_gives_the_saved_documents(made, saved):
    labs, docs = saved
    assert [d["html_sha256"] for d in docs] == [row["html_sha256"] for row, _, _ in made]
    assert labs == [{"doc_id": row["doc_id"], **x} for row, _, lab in made for x in lab]

def test_no_template_or_lender_on_both_sides(saved):
    sides = defaultdict(set)
    for d in saved[1]:
        sides["template", d["template"]].add(d["split"])
        sides["lender", d["lender_id"]].add(d["split"])
    assert all(len(s) == 1 for s in sides.values())
    assert len({d["loan_id"] for d in saved[1]}) == 300        # one document per loan


def test_enough_mistakes_for_every_rule(saved):
    labs, docs = saved
    split = {d["doc_id"]: d["split"] for d in docs}
    assert Counter(split.values()) == {"dev": 90, "test": 210}
    n = Counter((split[x["doc_id"]], x["rule_id"]) for x in labs if x["decision"] == "violation")
    for r in load_rules():
        assert n["test", r.id] >= 15 and n["dev", r.id] >= 6, r.id
    bad = defaultdict(list)
    for x in labs:
        if x["decision"] == "violation":
            bad[x["doc_id"]].append(x["rule_id"])
    assert len(docs) - len(bad) == 120       # 40% meet every rule
    for rules in bad.values():
        groups = [GROUP[r] for r in rules]
        assert len(rules) <= 4 and len(groups) == len(set(groups))


def test_evidence_is_in_the_document(made):
    for _, html, lab in made:
        texts = set(marked(html).values())
        for x in lab:
            assert set(x["evidence"]) <= texts
            assert x["evidence"] or x["decision"] != "compliant", (x["rule_id"], html[:300])


def blocks_of(html):
    #tables the way docling gives them to the agent, without the slow part
    from bs4 import BeautifulSoup
    out = []
    for t in BeautifulSoup(html, "lxml").find_all("table"):
        rows = ["| " + " | ".join(c.get_text(" ", strip=True) for c in r.find_all(["td", "th"])) + " |"
                for r in t.find_all("tr")]
        out.append({"kind": "table", "text": "\n".join(rows), "page": 1})
    return out


def test_labels_agree_with_the_comparison_code(made, conn):
    """compare.py knows nothing about the injector. For the rules that are pure numbers both must agree"""
    rules = {r.id: r for r in load_rules()}
    checked = Counter()
    for row, html, lab in made:
        if row["doc_type"] != "kfs":
            continue
        want = {x["rule_id"]: x["decision"] for x in lab}
        facts, blocks = load_loan(conn, row["loan_id"]), blocks_of(html)
        ext = {"schedule": [r.model_dump() for r in read_schedule(blocks)], "fields": {},
               "fees": read_fee_table(blocks)}
        if "R05" in want and want["R05"] != "not_enough_information":
            text = " ".join(facts_for(rules["R05"], ext, facts))
            assert ("(more than Rs 1 off): none" in text) == (want["R05"] == "compliant"), row
            checked["R05"] += 1
        if "R06" in want and ext["fees"]:
            text = facts_for(rules["R06"], ext, facts)
            extra = any("NOT in the loan record" in t for t in text)
            gaps = [float(t.split("difference ")[1]) for t in text if ", difference " in t]
            assert (extra or max(gaps) > 1) == (want["R06"] == "violation"), row
            hidden = any("NOT in the list" in t for t in facts_for(rules["R08"], ext, facts))
            assert hidden == (want["R08"] == "violation"), row
            checked["R06"] += 1
        if want.get("R03") in ("violation", "compliant"):
            shown = marked(html)["apr"].split("|")[-1].strip(" %")
            ext["fields"]["apr"] = {"value": shown, "quote": shown}
            gap = facts_for(rules["R03"], ext, facts)[-1].split()
            assert (float(gap[1]) > float(gap[-1])) == (want["R03"] == "violation"), row
            checked["R03"] += 1
    assert min(checked["R03"], checked["R05"], checked["R06"]) > 90, checked


def test_only_clean_rows_have_no_note(made):
    # the note is the name of the mistake, or why the rule can not be decided
    for _, _, lab in made:
        assert all(bool(x["note"]) == (x["decision"] != "compliant") for x in lab)


def test_file_names_and_texts_do_not_tell_the_answer(made):
    for row, html, _ in made:
        assert row["doc_id"].startswith("syn_") and "violation" not in html.lower()

def test_indian_grouping():
    assert [grouped(x) for x in (500, 1234, 120000, "1234567.5", "0.4")] == \
        ["500", "1,234", "1,20,000", "12,34,567.50", "0.40"]
    assert set(STYLE) == {t for side in cfg["templates"].values() for ts in side.values() for t in ts}
