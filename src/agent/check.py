"""Checks one document and prints the report

python -m src.agent.check --doc tests/fixtures/kfs_clean.html --loan-id 236 --data synthetic
"""
import argparse
import json
from pathlib import Path

from src.agent import tracing
from src.agent.graph import check
from src.agent.rules import DOC_TYPES
from src.config import ROOT

OUT = ROOT / "data" / "processed" / "checks"



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--doc", required=True)
    ap.add_argument("--loan-id", type=int, help="leave out when the document has no loan in the database")
    ap.add_argument("--type", choices=DOC_TYPES, help="only needed when the title does not say it")
    ap.add_argument("--data", choices=["synthetic", "public", "private"], default="private",
                    help="private documents never go to the free api, use --judge judge_small for them")
    ap.add_argument("--judge", choices=["judge", "judge_small"], default="judge")
    ap.add_argument("--no-cache", action="store_true", help="ask the models again even if we know the answer")
    ap.add_argument("--json", action="store_true", help="print the whole report, not the short table")
    ap.add_argument("--trace", action="store_true", help="also print time, tokens and cost of every step")
    a = ap.parse_args()

    report, steps = check(a.doc, a.loan_id, data=a.data, doc_type=a.type, judge=a.judge,
                          use_cache=not a.no_cache)
    OUT.mkdir(parents=True, exist_ok=True)
    name = Path(a.doc).stem + ("_small" if a.judge == "judge_small" else "")
    (OUT / f"{name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    tracing.flush()      # after the report is saved, this one needs the internet
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return
    for r in report["results"]:
        print(f"{r['rule_id']} {r['name']:<30} {r['decision'] or 'ERROR':<23} {r['citation']['para_id']:<13} "
              f"{r['error'] or r['reason']}")
    print(report["summary"], "complete" if report["complete"] else "NOT COMPLETE")
    if a.trace:
        print(f"\n{'step':<20}{'seconds':>9}{'calls':>7}{'cached':>8}{'tokens in':>11}{'out':>6}"
              f"{'waiting':>9}{'$':>8}")
        for s in tracing.table(steps):
            print(f"{s['step']:<20}{s['seconds']:>9.2f}{s['calls']:>7}{s['cached']:>8}{s['tokens_in']:>11}"
                  f"{s['tokens_out']:>6}{s['wait_s']:>9.1f}{s['cost_usd']:>8.4f}")
    print("trace:", report["trace_id"])
    print("report:", (OUT / f"{name}.json").relative_to(ROOT))

if __name__ == "__main__":
    main()
