"""How often are the extracted fields right? Compared with an answer key for 10 of the real documents

The key (data/golden/extract_key.json) has names and phone numbers from the lender documents, so it stays
out of git, only the counts go into the report. A field that is not in the key must stay empty

python -m eval.eval_extract
"""
import json
import re

from src.agent.extract import OUT, norm
from src.agent.schemas import FIELDS
from src.config import ROOT, settings

KEY = ROOT / "data" / "golden" / "extract_key.json"
REPORT = ROOT / "reports" / "extract_check.json"


def plain(s):
    # "+91 11 40005000" and "1140005000" are the same number, "24 %" and "24%" the same rate
    return re.sub(r"[-+(),]", "", norm(s))


def same(want, got):
    want, got = plain(want), plain(got)
    if re.fullmatch(r"\d{8,}", want):
        return want in got        #phone numbers, a country code may stand in front
    return re.search(rf"(?<!\d)(?<!\d\.){re.escape(want)}(?!\d)", got) is not None   # 4% is not 24%


def judge(got, allowed):
    """right, empty_ok, missed, wrong (another value is right) or invented (nothing is right)"""
    allowed = allowed or [None]
    values = [a for a in allowed if a]
    if got is None:
        return "empty_ok" if None in allowed else "missed"
    if any(same(a, got) for a in values):
        return "right"
    return "wrong" if values else "invented"

def fee_found(fees, name, amount):
    amount = "|".join(rf"(?<!\d)(?<!\d\.){a}(?!\d)" for a in amount.split("|"))
    return any(re.search(name, f["name"] + " " + f["quote"], re.I)
               and re.search(amount, f["amount"].replace(",", "").replace(" %", "%")) for f in fees)

def main():
    key = json.loads(KEY.read_text())
    per_field = {f: {} for f in FIELDS}
    total, mistakes = {}, []
    fees_want = fees_got = 0
    for doc, k in key.items():
        res = json.loads((OUT / f"{doc}.json").read_text())
        for f in FIELDS:
            got = res["fields"][f] and res["fields"][f]["value"]
            j = judge(got, k["fields"].get(f))
            per_field[f][j] = per_field[f].get(j, 0) + 1
            total[j] = total.get(j, 0) + 1
            if j not in ("right", "empty_ok"):
                mistakes.append((doc, f, j, got))
        for name, amount in k["fees"]:
            fees_want += 1
            ok = fee_found(res["fees"], name, amount)
            fees_got += ok
            if not ok:
                mistakes.append((doc, "fee", "missed", f"{name} {amount}"))

    n = sum(total.values())
    good = total.get("right", 0) + total.get("empty_ok", 0)
    shown = total.get("right", 0) + total.get("missed", 0) + total.get("wrong", 0)
    out = {"model": settings["llm"]["roles"]["extract"]["model"], "documents": len(key), "cells": n,
           "cells_correct": good, "values_printed": shown, "values_right": total.get("right", 0),
           "counts": total, "fees_printed": fees_want, "fees_found": fees_got, "per_field": per_field}
    REPORT.write_text(json.dumps(out, indent=1) + "\n")
    for m in mistakes:
        print(*m, sep=" | ")
    print(f"\n{good} of {n} cells correct, {total.get('right', 0)} of {shown} printed values read, "
          f"{total.get('invented', 0)} invented, {fees_got} of {fees_want} fees found")



if __name__ == "__main__":
    main()
