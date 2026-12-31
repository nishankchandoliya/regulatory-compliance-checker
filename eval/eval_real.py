"""Full system on the 30 real documents (blank forms from the websites of lenders)

python -m eval.eval_real --run     run (saved documents are skipped) and score
python -m eval.eval_real           score only, writes reports/checker_full_real.json and results.md

The first complete run is the main result and it is written down before anyone reads its mistakes. A run with
other code or prompts later gets its own line, "after error analysis". These forms belong to no loan, so
rules that compare with the loan record are counted apart
"""
import argparse
import json
import os
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from eval.check_labels import read_labels
from eval.eval_checker import DECISIONS, REPORTS, RUNS, ci, join, no_answer, score, setup_of, share
from eval.eval_retrieval import put_in_results
from eval.make_label_sheet import GOLDEN
from src.agent.rules import load_rules
from src.ingest.real_docs import pdf_path, read_list

LABELS = GOLDEN / "labels_1.csv"
SAVED = RUNS / "full_real.jsonl"       # has text of the documents in it, not in git
START, END = "<!-- real start -->", "<!-- real end -->"
ANSWERS = (*DECISIONS, "not_applicable", "no decision")


def load_labels():
    out = defaultdict(dict)
    for r in read_labels(LABELS):
        out[r["doc_id"]][r["rule_id"]] = dict(decision=r["decision"], note=r["note"],
                                              evidence=[r["evidence"]] if r["evidence"] else [])
    return out

def load_runs():
    """[(setup, {doc_id: row})], the oldest setup first"""
    now, out = {d["doc_id"]: d["sha256"] for d in read_list()}, {}
    for line in open(SAVED) if SAVED.exists() else []:
        r = json.loads(line)
        if now.get(r["doc_id"]) == r["sha256"]:
            out.setdefault(tuple(r["setup"]), {})[r["doc_id"]] = r
    return list(out.items())



def run():
    from src.agent.graph import check
    setup = setup_of("full", "judge")
    have = dict(load_runs()).get(tuple(setup), {})
    left = [d for d in read_list() if d["doc_id"] not in have]
    lock, gone = Lock(), []

    def one(d):
        if len(gone) >= 3:       # three in a row without an answer: the api is too busy
            return
        t0 = time.time()
        rep, _ = check(pdf_path(d), data="public", doc_type=d["doc_type"], digital=d["digital"] == "yes")
        keep = ("rule_id", "decision", "quote", "reason", "error", "compared")
        res = [{**{k: r[k] for k in keep}, "para_id": r["citation"]["para_id"]} for r in rep["results"]]
        errors = [e["error"] for e in rep["extract_errors"]]
        missing = [e for e in [*errors, *(r["error"] for r in res)] if no_answer(e)]
        with lock:
            if missing:
                print(f"{d['doc_id']} not saved, {len(missing)} open: {missing[0][:200]}", flush=True)
                gone.append(d["doc_id"])
                return
            gone.clear()
            row = dict(doc_id=d["doc_id"], sha256=d["sha256"], at=time.strftime("%FT%T"), setup=setup,
                       seconds=round(time.time() - t0, 1), results=res, extract_errors=errors)
            with open(SAVED, "a") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"{d['doc_id']} done in {row['seconds']:.0f} s", flush=True)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, left))
    now = dict(load_runs()).get(tuple(setup), {})
    return len(read_list()) - len(now)


def measure(saved, labels, type_of):
    """only counts, no text of a document: this goes into reports/"""
    rows = join(saved, labels)
    alone = [r for r in rows if type_of[r["rule_id"]] != "cross_check"]
    record = [r for r in rows if type_of[r["rule_id"]] == "cross_check"]
    kind = {d["doc_id"]: d["doc_type"] for d in read_list()}
    out = {"all": score(alone), "same_answer": [sum(r["want"] == r["got"] for r in alone), len(alone)]}
    out["sure_labels"] = score([r for r in alone if "unsure" not in r["note"]])
    out["by_kind"] = {k: score([r for r in alone if kind[r["doc_id"]] == k])
                      for k in ("kfs", "sanction_letter", "loan_agreement")}
    out["by_type"] = {t: score([r for r in alone if type_of[r["rule_id"]] == t]) for t in ("text", "number")}
    out["by_rule"] = {i: score([r for r in alone if r["rule_id"] == i])
                      for i in sorted({r["rule_id"] for r in alone})}
    out["confusion"] = {w: dict(Counter(r["got"] or "no decision" for r in alone if r["want"] == w))
                        for w in (*DECISIONS, "not_applicable")}
    # without a loan record "not enough information" is the only right answer
    out["loan_record_rules"] = [sum(r["want"] == r["got"] for r in record), len(record)]
    return out


def line(name, m):
    return (f"| {name} | {m['docs']} | {m['pairs']} | {m['tp'] + m['fn']} | {m['precision']:.2f} "
            f"| {m['recall']:.2f} | {m['f1']:.2f}{ci(m['f1_ci'])} |")

def results_text(done):
    lines = [START, "## Real documents", "",
             "30 public blank forms and templates (`data/real_docs.csv`). One item is a document and a rule. "
             "The scores are for the class violation, against reference labels with no independent check. "
             "A violation means that the form does not show something, not that a lender breaks the law. "
             "The field extractor was built and checked on these documents, so only the rule checks see them "
             "for the first time. "
             "Intervals are 95%, from 1,000 samples of whole documents"]
    for m in done:
        lines += ["", f"### {m['name']}", "",
                  f"Model: {m['model']}, version {m['version']}, run on {m['when']}", "",
                  "| Part | documents | items | violations | precision | recall | F1 |", "|---" * 7 + "|",
                  line("rules that need only the document", m["all"]),
                  line("the same without labels marked as unsure", m["sure_labels"])]
        lines += [line(k, x) for part in ("by_kind", "by_type") for k, x in m[part].items() if x["pairs"]]
        lines += ["", f"- Same answer as the label: {share(m['same_answer'])}",
                  f"- Rules that need a loan record, rightly answered with \"not enough information\": "
                  f"{share(m['loan_record_rules'])}", "",
                  "| Rule | items | violations | found | false alarms |", "|---" * 5 + "|"]
        lines += [f"| {i} | {x['pairs']} | {x['tp'] + x['fn']} | {x['tp']} | {x['fp']} |"
                  for i, x in m["by_rule"].items()]
        lines += ["", "| Label \\ answer | " + " | ".join(ANSWERS) + " |", "|---" * 6 + "|"]
        lines += [f"| {w} | " + " | ".join(str(row.get(a, 0)) for a in ANSWERS) + " |"
                  for w, row in m["confusion"].items()]
    return "\n".join([*lines, END])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--no-write", action="store_true", help="print the scores only")
    a = ap.parse_args()
    if a.run:
        os.environ["RUN_NAME"] = "checker_full_real"
        left = run()
        if left:
            raise SystemExit(f"{left} documents still open, run the same command again (answers are cached)")

    labels, type_of = load_labels(), {r.id: r.check_type for r in load_rules()}
    done = []
    for (model, version), saved in load_runs():
        if set(saved) != set(labels):       # not finished
            continue
        days = sorted(r["at"][:10] for r in saved.values())
        name = "After error analysis" if done else "First run"
        done.append(dict(name=name, model=model, version=version, when=days[-1],
                         **measure(saved, labels, type_of)))
    if not done:
        raise SystemExit("no complete run yet")
    text = results_text(done)
    if not a.no_write:
        (REPORTS / "checker_full_real.json").write_text(json.dumps(done, indent=1))
        put_in_results(text, start=START, end=END)
    print(text)


if __name__ == "__main__":
    main()
