"""How well do two rounds of labels on the real documents agree?

python -m eval.agreement      compares data/golden/labels_1.csv and labels_2.csv

labels_2.csv comes from python -m eval.make_label_sheet --second. Rows that were filled in by the script
(rules that need a loan record) are left out, they agree by themselves. The number only says something when
the second sheet is filled without looking at the first one
"""
import argparse
import json
from collections import Counter
from datetime import date

from eval.check_labels import read_labels
from eval.eval_retrieval import put_in_results
from eval.make_label_sheet import DECISIONS, GOLDEN
from eval.stats import wilson
from src.config import ROOT

OUT = ROOT / "reports" / "agreement.json"
START, END = "<!-- agreement start -->", "<!-- agreement end -->"
LIMIT = 0.90


def kappa(pairs):
    """cohen's kappa: agreement above what two rounds reach by guessing with the same habits.
    None when both used one single label, then there is nothing to measure"""
    n = len(pairs)
    a, b = (Counter(p[i] for p in pairs) for i in (0, 1))
    seen = sum(x == y for x, y in pairs) / n
    luck = sum(a[k] * b[k] for k in a) / n ** 2
    return None if luck == 1 else (seen - luck) / (1 - luck)

def join(first, second):
    """[(doc, rule, label 1, label 2)] for the rows that were decided by reading"""
    one = {(r["doc_id"], r["rule_id"]): r for r in first}
    out = []
    for r in second:
        key = (r["doc_id"], r["rule_id"])
        if r["note"].strip() == "no loan record":
            continue
        if key not in one:
            raise SystemExit(f"{key[0]} {key[1]} is not in the first sheet")
        labels = [x["decision"].strip() for x in (one[key], r)]
        if any(x not in DECISIONS for x in labels):
            raise SystemExit(f"{key[0]} {key[1]} has no valid label in one of the sheets")
        out.append((*key, *labels))
    return out


def results(rows):
    pairs = [(a, b) for *_, a, b in rows]
    same = sum(a == b for a, b in pairs)
    return dict(documents=len({r[0] for r in rows}), items=len(rows), same=same, share=same / len(rows),
                ci=wilson(same, len(rows)), kappa=kappa(pairs),
                different=[dict(zip(("doc_id", "rule_id", "first", "second"), r, strict=True))
                           for r in rows if r[2] != r[3]])

def text_of(r, days):
    k = "not defined" if r["kappa"] is None else f"{r['kappa']:.2f}"
    lo, hi = r["ci"]
    lines = [START, "## Agreement of the reference labels", "",
             f"Two separate labellings of the same {r['documents']} real documents, {days} days apart. The "
             "second one started from an empty sheet, without the first labels. Both follow "
             "`eval/labelling_guide.md`, so this shows how repeatable the labels are. It does not show how "
             "many are right",
             "", f"- Same label: {r['same']} of {r['items']}, {r['share']:.2f} ({lo:.2f} to {hi:.2f})",
             f"- Cohen's kappa: {k}"]
    if r["share"] < LIMIT:
        lines.append(f"- This is below {LIMIT:.0%}: the guide for these labels has to be made clearer first")
    if r["different"]:
        lines += ["", "| Rule | first round | second round | times |", "|---" * 4 + "|"]
        n = Counter((d["rule_id"], d["first"], d["second"]) for d in r["different"])
        lines += [f"| {a} | {b} | {c} | {k} |" for (a, b, c), k in sorted(n.items())]
    return "\n".join([*lines, END])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--first-done", type=date.fromisoformat, required=True, help="day the first round ended")
    ap.add_argument("--second-started", type=date.fromisoformat, required=True)
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    days = (a.second_started - a.first_done).days
    rows = join(read_labels(GOLDEN / "labels_1.csv"), read_labels(GOLDEN / "labels_2.csv"))
    r = results(rows)
    text = text_of(r, days)
    if not a.no_write:
        OUT.write_text(json.dumps({"days_between": days, **r}, indent=1))
        put_in_results(text, start=START, end=END)
    print(text)


if __name__ == "__main__":
    main()
