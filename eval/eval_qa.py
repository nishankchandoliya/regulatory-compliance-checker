"""Quality of /ask on 50 golden questions

python -m eval.eval_qa --make     asks the questions and writes data/golden/qa_sheet.csv
   ... fill score and citation_ok, see eval/qa_rubric.md ...
python -m eval.eval_qa            checks the sheet and writes the table
"""
import argparse
import csv
import json
import random
from collections import Counter

from eval.eval_retrieval import put_in_results
from eval.make_golden import base_id, load_golden
from eval.stats import wilson
from src.config import ROOT

SHEET = ROOT / "data" / "golden" / "qa_sheet.csv"
OUT = ROOT / "reports" / "qa.json"
START, END = "<!-- qa start -->", "<!-- qa end -->"
N = 50
FILL = {"score": ("correct", "partly", "wrong"), "citation_ok": ("yes", "no", "none")}
COLUMNS = ["id", "kind", "question", "gold_answer", "gold_paras", "answer", "answer_kind", "cited",
           "cited_text", "model", "score", "citation_ok", "note"]

def pick(items, n=N):
    """same share of every kind of question as in the whole golden set"""
    rng, out = random.Random(42), []
    kinds = Counter(x["kind"] for x in items)
    want = {k: round(n * c / len(items)) for k, c in kinds.items()}
    want[max(want, key=want.get)] += n - sum(want.values())     # rounding
    for k in sorted(want):
        out += rng.sample([x for x in items if x["kind"] == k], want[k])
    return sorted(out, key=lambda x: x["id"])

def make(ask=None):
    if SHEET.exists():
        raise SystemExit(f"{SHEET.name} is there already, move it away first. It may hold your scores")
    if ask is None:
        from src.agent.ask import ask
    rows = []
    for x in pick(load_golden()):
        r = ask(x["question"], data="public")
        rows.append(dict(id=x["id"], kind=x["kind"], question=x["question"], gold_answer=x["answer"],
                         gold_paras=" ".join(x["paras"]), answer=r["answer"], answer_kind=r["kind"],
                         cited=" ".join(c["para_id"] for c in r["citations"]),
                         cited_text="\n\n".join(f"[{c['para_id']}] {c['text']}" for c in r["citations"]),
                         model=r["model"], score="", citation_ok="", note=""))
        print(x["id"], r["kind"], flush=True)
    SHEET.parent.mkdir(parents=True, exist_ok=True)
    with open(SHEET, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} answers in {SHEET.relative_to(ROOT)}")


def problems(rows):
    out = []
    for r in rows:
        for k, allowed in FILL.items():
            if r[k].strip().lower() not in allowed:
                out.append(f"{r['id']}: {k} is \"{r[k]}\", it has to be one of {', '.join(allowed)}")
        said_no = r["answer_kind"] == "no_answer"
        if r["kind"] == "unanswerable" and (r["score"].strip().lower() == "correct") != said_no:
            out.append(f"{r['id']}: the rules do not answer this, so only \"no answer\" is correct")
    return out

def results(rows):
    """part -> numbers. gold_cited needs no reading: is one of the cited paragraphs a gold one?"""
    out = {}
    for name in ("all", *sorted({r["kind"] for r in rows})):
        part = [r for r in rows if name in ("all", r["kind"])]
        n = Counter(r["score"].strip().lower() for r in part)
        has = [r for r in part if r["gold_paras"]]
        #what a wrong citation is worth can only be asked where the rules have an answer
        good = sum(r["citation_ok"].strip().lower() == "yes" for r in has)
        ids = [[{base_id(p) for p in r[k].split()} for k in ("cited", "gold_paras")] for r in has]
        gold = sum(bool(a & b) for a, b in ids)
        out[name] = dict(n=len(part), **{k: n[k] for k in FILL["score"]}, ci=wilson(n["correct"], len(part)),
                         answerable=len(has), citation_ok=good, gold_cited=gold)
    return out


def table(res, model):
    lines = [START, "## Questions and answers", "",
             f"{res['all']['n']} golden questions answered by /ask ({model}), scored with "
             "`eval/qa_rubric.md`. The last two columns are only about questions the rules answer", "",
             "| Questions | n | correct | partly | wrong | share correct | citation supports the answer "
             "| cites a gold paragraph |", "|---" * 8 + "|"]
    for name, r in res.items():
        lo, hi = r["ci"]
        both = [f"{r[k]} of {r['answerable']}" if r["answerable"] else "none"
                for k in ("citation_ok", "gold_cited")]
        lines.append(f"| {name} | {r['n']} | {r['correct']} | {r['partly']} | {r['wrong']} "
                     f"| {r['correct'] / r['n']:.2f} ({lo:.2f} to {hi:.2f}) | {both[0]} | {both[1]} |")
    return "\n".join([*lines, END])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--make", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    if a.make:
        make()
        return
    if not SHEET.exists():
        raise SystemExit("no sheet yet, start with --make")
    rows = list(csv.DictReader(open(SHEET, encoding="utf-8-sig")))
    if bad := problems(rows):
        raise SystemExit("\n".join(bad[:20]) + f"\n{len(bad)} problems, nothing was written")
    res = results(rows)
    text = table(res, rows[0]["model"])
    if not a.no_write:
        keep = ("id", "kind", "answer_kind", "cited", "score", "citation_ok")
        short = [{k: r[k] for k in keep} for r in rows]
        OUT.write_text(json.dumps({"results": res, "rows": short}, indent=1))
        put_in_results(text, start=START, end=END)
    print(text)


if __name__ == "__main__":
    main()
