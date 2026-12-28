"""Draws reported violations with the RBI paragraph they cite: does it really support the finding?

python -m eval.draw_findings --system full --set test

The scores only see if the paragraph id is the right one. This file is for the second half of the question.
Same seed = same sample. Write yes or no into the column supports, a short reason into note
"""
import argparse
import csv
import random

from eval.eval_checker import SYSTEMS, load_docs, load_run
from src.agent.rules import load_paragraphs, load_rules
from src.config import ROOT

OUT = ROOT / "data" / "golden"
COLUMNS = ["no", "doc_id", "file", "rule_id", "rule", "reason", "quote", "para_id", "paragraph", "supports",
           "note"]

def draw(saved, files, n=50, seed=42):
    """n random violations out of a run, in the order of the documents"""
    rules = {r.id: r for r in load_rules()}
    paras = {pid: c["text"] for (pid, _), c in load_paragraphs().items() if c["is_current"]}
    said = [(d, r) for d in sorted(saved) for r in saved[d]["results"] if r["decision"] == "violation"]
    picked = sorted(random.Random(seed).sample(range(len(said)), min(n, len(said))))
    out = []
    for no, i in enumerate(picked, 1):
        d, r = said[i]
        out.append(dict(no=no, doc_id=d, file=files[d], rule_id=r["rule_id"],
                        rule=rules[r["rule_id"]].description, reason=r["reason"], quote=r["quote"],
                        para_id=r["para_id"], paragraph=paras.get(r["para_id"], "no such paragraph"),
                        supports="", note=""))      # empty columns for the answer
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--system", choices=list(SYSTEMS), default="full")
    ap.add_argument("--set", dest="which", choices=["dev", "test"], default="test")
    ap.add_argument("-n", type=int, default=50)
    a = ap.parse_args()
    path = OUT / f"citation_check_{a.system}_{a.which}.csv"
    if path.exists():
        raise SystemExit(f"{path.relative_to(ROOT)} is there already, move it away first")  # may be filled in
    files = {d["doc_id"]: d["file"] for d in load_docs(a.which)}
    rows = draw(load_run(a.system, a.which), files, a.n)
    if not rows:
        raise SystemExit("this run has no violations or does not exist yet")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} findings in {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
