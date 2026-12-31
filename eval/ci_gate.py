"""A small evaluation for every push: 20 dev documents with saved model answers

python -m eval.ci_gate            replays them, stops with an error when F1 fell by more than 3 points
python -m eval.ci_gate --build    copies what these 20 documents need into eval/ci_cache/ (after a dev run)

No model is ever called here. When a prompt changed there is no saved answer for it and the gate fails:
then run the dev set again and build the folder again
"""
import argparse
import json
import random
import shutil
from contextlib import contextmanager

from eval import eval_checker as ec
from src.agent import extract as ex
from src.agent import llm
from src.config import ROOT

DIR = ROOT / "eval" / "ci_cache"
DOCS = {"kfs": 13, "sanction_letter": 3, "loan_agreement": 4}     # same mix as the whole set
ALLOWED = 0.03
MAX_MB = 8


class NotSaved(Exception):
    """not an LLMError: that would only be a rule without a decision and nobody would notice"""

@contextmanager
def no_model():
    """every call that is not saved stops the program"""
    def send(req, sleep=None):
        raise NotSaved(f"no saved answer for this prompt to {req['model']}, was a prompt or rule changed?")
    normal, llm.send = llm.send, send
    try:
        yield
    finally:
        llm.send = normal

def pick():
    rng, docs = random.Random(42), ec.load_docs("dev")
    out = [d for k, n in DOCS.items() for d in rng.sample([d for d in docs if d["doc_type"] == k], n)]
    return sorted(out, key=lambda d: d["doc_id"])

def check_all(docs):
    saved = {}
    for d in docs:
        res, errors = ec.check_full(d, "judge")
        if errors:
            raise SystemExit(f"{d['doc_id']}: {errors[0]}")
        saved[d["doc_id"]] = {"results": res}
    return ec.score(ec.join(saved, ec.load_labels(set(saved))))


def build():
    used, normal = set(), llm.cache_path

    def note(req):
        used.add(normal(req))
        return normal(req)
    docs = pick()
    llm.cache_path = note
    try:
        with no_model():
            s = check_all(docs)
    finally:
        llm.cache_path = normal
    files = {p: DIR / "llm" / p.relative_to(llm.CACHE_DIR) for p in used if p.exists()}
    for d in docs:
        files[ex.PARSED / f"{d['sha256']}.json"] = DIR / "parsed" / f"{d['sha256']}.json"
        files[ROOT / d["file"]] = DIR / "pdf" / f"{d['doc_id']}.pdf"
    size = sum(p.stat().st_size for p in files) / 1e6
    if size > MAX_MB:
        raise SystemExit(f"{size:.1f} MB is too much for git (limit {MAX_MB})")
    shutil.rmtree(DIR, ignore_errors=True)      # only this script writes there
    for a, b in files.items():
        b.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(a, b)
    keep = ("docs", "pairs", "tp", "fp", "fn", "f1")
    (DIR / "expected.json").write_text(json.dumps({k: s[k] for k in keep}))
    print(f"{len(files)} files, {size:.1f} MB, F1 {s['f1']:.3f} on {s['docs']} documents")


def gate():
    want = json.loads((DIR / "expected.json").read_text())
    llm.CACHE_DIR, ex.PARSED = DIR / "llm", DIR / "parsed"
    llm.write_log = lambda row: None           # the folder is in git, no log file in there
    docs = [{**d, "file": str(DIR / "pdf" / f"{d['doc_id']}.pdf")} for d in pick()]
    with no_model():
        s = check_all(docs)
    print(f"F1 {s['f1']:.3f}, expected {want['f1']:.3f}, {s['docs']} documents, {s['pairs']} items")
    return passed(s, want)

def passed(s, want):
    if (s["docs"], s["pairs"]) != (want["docs"], want["pairs"]):
        print("other documents or rules than before, build the folder again")
        return False
    return s["f1"] >= want["f1"] - ALLOWED - 1e-9


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    if ap.parse_args().build:
        build()
    elif not gate():
        raise SystemExit("F1 on the 20 documents fell by more than 3 points, or the set is another one")
