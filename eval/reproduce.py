"""Rebuilds the scores of the rule checks from saved model answers and compares them with reports/

python -m eval.export_cache --unpack cache.tar.gz     first, see make reproduce
python -m eval.reproduce
python -m eval.reproduce --find-cut     after a new test run: writes the list of answers that were cut

Every document goes through the whole system again, only the answers of the models are the saved ones. A
missing answer is an error, no model is ever called. An answer that was cut at the token limit was never
saved, eval/cut_answers.json has the keys of those

B1 and B2 ran before three rules got a clearer text, so their prompts are other ones today. Their scores are
counted again from the saved decisions
"""
import argparse
import json
import tempfile
from contextlib import contextmanager
from pathlib import Path

from eval import eval_checker as ec
from src.agent import llm
from src.agent.nodes import SHORTER
from src.config import ROOT

SAME = ("docs", "pairs", "tp", "fp", "fn")
CUT = ROOT / "eval" / "cut_answers.json"
RUNS = ec.RUNS


@contextmanager
def only_saved(cut, missing):
    """no call leaves the computer. what is not saved is either a cut answer or goes into missing"""
    def send(req, sleep=None):
        key = llm.request_key(req)
        if key not in cut:
            missing.append(key)
        raise llm.CutError(f"answer was cut at {req['max_tokens']} tokens, raise max_tokens")
    normal, llm.send = llm.send, send
    try:
        yield
    finally:
        llm.send = normal


def saved_reports():
    for p in sorted(ec.REPORTS.glob("checker_*_*.json")):
        name, _, split = p.stem.removeprefix("checker_").rpartition("_")
        if split == "real":       # the documents of the lenders are not in the archive
            continue
        yield name, split, json.loads(p.read_text())

def score(name, split, runs):
    ec.RUNS = runs
    kind_of = {d["doc_id"]: d["doc_type"] for d in ec.load_docs(split)}
    return ec.score(ec.join(ec.load_run(name, split), ec.load_labels(set(kind_of))))

def score_again(name, split, cut):
    system, _, small = name.partition("_")
    missing = []
    with tempfile.TemporaryDirectory() as d, only_saved(cut, missing):
        ec.RUNS = Path(d)          # the own runs of this computer are not touched
        ec.run(system, name, split, "judge_small" if small else "judge")
        if missing:
            raise SystemExit(f"{name} on {split}: {len(missing)} answers are not in the archive")
        return score(name, split, Path(d))


def find_cut():
    """a missing answer of the test run counts as cut when the short second try is saved or when the run
    itself has written down that the answer was cut. everything else stops here"""
    ec.RUNS, found = RUNS, []
    said = {(d, r["rule_id"]) for d, row in ec.load_run("full", "test").items() for r in row["results"]
            if "answer was cut" in (r["error"] or "")}

    for doc in ec.load_docs("test"):
        asked = []

        def send(req, sleep=None, asked=asked):
            asked.append(dict(req))     # call() writes the short prompt into the same dict
            raise llm.CutError("answer was cut")
        normal, llm.send = llm.send, send
        try:
            ec.check_full(doc, "judge")
        finally:
            llm.send = normal
        for req in asked:
            short = {**req, "prompt": f"{req['prompt']}\n\nYour last answer was too long. {SHORTER}"}
            rule = req["prompt"].split("Rule ", 1)[-1][:3]
            if not llm.cache_path(short).exists() and (doc["doc_id"], rule) not in said:
                raise SystemExit(f"{doc['doc_id']} {rule}: no saved answer and no sign that it was cut")
            found.append(llm.request_key(req))
    CUT.write_text(json.dumps(sorted(set(found)), indent=1) + "\n")
    print(f"{len(set(found))} answers were cut")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--find-cut", action="store_true")
    if ap.parse_args().find_cut:
        return find_cut()
    cut, bad = set(json.loads(CUT.read_text())), []
    for name, split, old in saved_reports():
        docs = ec.load_docs(split)
        if old["docs"] < len(docs):
            print(f"{name} {split}: only {old['docs']} of {len(docs)} documents were scored, left out")
            continue
        old_prompts = name in ("b1", "b2")
        new = score(name, split, RUNS) if old_prompts else score_again(name, split, cut)
        same = all(new[k] == old[k] for k in SAME)
        print(f"{name} {split}: F1 {new['f1']:.3f}, saved {old['f1']:.3f}, {'same' if same else 'DIFFERENT'}"
              + (" (from the saved decisions)" if old_prompts else ""))
        bad += [] if same else [f"{name} {split}"]
    if bad:
        raise SystemExit(f"not the same: {', '.join(bad)}")


if __name__ == "__main__":
    main()
