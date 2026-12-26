"""Empty sheet for labelling the real documents by hand, one row per document and rule that applies

python -m eval.make_label_sheet            data/golden/labels_1.csv, all 30 documents
python -m eval.make_label_sheet --second   data/golden/labels_2.csv, 10 of them again (at least 7 days later)

Rules that compare with a loan record are filled in already: these documents have no loan, so there is
nothing to compare. All other rows are for a person, nothing in here suggests an answer
"""
import argparse
import csv
import random
from datetime import date

from src.agent.rules import load_rules, rules_for
from src.config import ROOT
from src.ingest.real_docs import read_list

GOLDEN = ROOT / "data" / "golden"      # not in git, the evidence is text from the lenders' documents
COLUMNS = ["doc_id", "rule_id", "lender", "doc_type", "rule", "decision", "evidence", "page", "note"]
DECISIONS = ("violation", "compliant", "not_applicable", "not_enough_information")
SECOND = 10
SEED = 42

def rows_for(doc, rules):
    # blank forms have no sanction date. they are on the website today, so today's rules count
    day = date.fromisoformat(doc["download_date"])
    picked = rules_for(rules, doc["doc_type"], doc["digital"] == "yes", day)
    out = []
    for r in picked:
        row = dict.fromkeys(COLUMNS, "")
        row.update(doc_id=doc["doc_id"], rule_id=r.id, lender=doc["lender"], doc_type=doc["doc_type"],
                   rule=r.description)
        if r.check_type == "cross_check" and not doc["loan_id"]:
            row.update(decision="not_enough_information", note="no loan record")
        out.append(row)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--second", action="store_true")
    a = ap.parse_args()
    docs = read_list()
    if a.second:
        docs = sorted(random.Random(SEED).sample(docs, SECOND), key=lambda d: d["doc_id"])
    path = GOLDEN / ("labels_2.csv" if a.second else "labels_1.csv")
    if path.exists():
        raise SystemExit(f"{path.name} is there already, move it away first. It may hold your work")
    rules = load_rules()
    rows = [r for d in docs for r in rows_for(d, rules)]
    GOLDEN.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:       #with a BOM excel shows ₹ correctly
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(rows)
    todo = sum(r["decision"] == "" for r in rows)
    print(f"{path.relative_to(ROOT)}: {len(docs)} documents, {len(rows)} rows, {todo} to fill by hand")


if __name__ == "__main__":
    main()
