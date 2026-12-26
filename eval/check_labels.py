"""Looks for mistakes in a filled label sheet: empty rows, wrong words, evidence that is not in the document

python -m eval.check_labels                data/golden/labels_1.csv
python -m eval.check_labels labels_2.csv
"""
import csv
import sys
from collections import Counter
from pathlib import Path

from eval.make_label_sheet import COLUMNS, DECISIONS, GOLDEN, rows_for
from src.agent.extract import norm, parse_doc
from src.agent.rules import load_rules
from src.ingest.real_docs import pdf_path, read_list


def read_labels(path):
    text = Path(path).read_text(encoding="utf-8-sig")
    #numbers saves with ; in some countries
    sep = ";" if text.split("\n")[0].count(";") > text.split("\n")[0].count(",") else ","
    rows = list(csv.DictReader(text.splitlines(keepends=True), delimiter=sep))
    missing = [c for c in COLUMNS if not rows or c not in rows[0]]
    if missing:
        raise SystemExit(f"columns missing in {path}: {', '.join(missing)}")
    return rows


def problems(rows, expected, source_of):
    """expected: set of (doc_id, rule_id). source_of(doc_id) gives the text of the document and its pages"""
    out = []
    seen = Counter((r["doc_id"], r["rule_id"]) for r in rows)
    out += [f"{d} {r}: row is there {n} times" for (d, r), n in seen.items() if n > 1]
    out += [f"{d} {r}: row is gone" for d, r in sorted(expected - set(seen))]
    out += [f"{d} {r}: this rule does not belong to this document" for d, r in sorted(set(seen) - expected)]
    for r in rows:
        name = f"{r['doc_id']} {r['rule_id']}"
        what, ev = r["decision"].strip(), r["evidence"].strip()
        if not what:
            out.append(f"{name}: no decision yet")
            continue
        if what not in DECISIONS:
            out.append(f"{name}: \"{what}\" is not one of {', '.join(DECISIONS)}")
            continue
        if what == "compliant" and not ev:
            out.append(f"{name}: compliant needs evidence")
        if what == "violation" and not ev and not r["note"].strip():
            out.append(f"{name}: write the evidence, or in the note what is missing")
        if ev or r["page"].strip():
            text, pages = source_of(r["doc_id"])
            if ev and norm(ev) not in text:
                out.append(f"{name}: evidence is not in the document, copy it again: {ev[:50]}")
            p = r["page"].strip()
            if p and not (p.isdigit() and 1 <= int(p) <= pages):
                out.append(f"{name}: page {p}, the document has {pages}")
    return out


def main():
    path = GOLDEN / (sys.argv[1] if len(sys.argv) > 1 else "labels_1.csv")
    if not path.exists():
        raise SystemExit(f"{path} not found, run python -m eval.make_label_sheet first")
    rows = read_labels(path)
    docs = {d["doc_id"]: d for d in read_list()}
    ids = {r["doc_id"] for r in rows} & set(docs) if "labels_2" in path.name else set(docs)
    rules = load_rules()
    expected = {(i, r["rule_id"]) for i in ids for r in rows_for(docs[i], rules)}
    cache = {}

    def source_of(doc_id):
        if doc_id not in cache:
            d = parse_doc(pdf_path(docs[doc_id]))
            text = norm(" ".join(b["text"] for b in d["blocks"])) + "\n" + norm(d["raw"])
            cache[doc_id] = (text, d["pages"])
        return cache[doc_id]

    bad = problems(rows, expected, source_of)
    empty = [b for b in bad if b.endswith("no decision yet")]
    for b in bad:
        if b not in empty:
            print(b)
    done = Counter(r["decision"] for r in rows if r["decision"].strip())
    print(f"{len(rows)} rows, {len(empty)} still empty, {len(bad) - len(empty)} other problems")
    print(dict(done))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
