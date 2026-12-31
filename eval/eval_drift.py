"""Does the system cite the text that is in force today, also where RBI has changed or moved it?

python -m eval.eval_drift            the version questions of the golden set through /ask, then all saved
checks
python -m eval.eval_drift --checks   only the second part, no model is needed

Part 1 has two groups, reported apart: citation moved (same meaning, new place) and answer changed
Part 2 looks at every finding of the saved runs: is its paragraph in force?
"""
import argparse
import json

from eval.eval_checker import RUNS, SYSTEMS, bare_id, load_run
from eval.eval_retrieval import put_in_results
from eval.make_golden import base_id, load_golden
from eval.stats import wilson
from src.agent.rules import load_paragraphs, load_rules
from src.config import ROOT
from src.guardrails.citations import in_force

OUT = ROOT / "reports" / "drift.json"
START, END = "<!-- drift start -->", "<!-- drift end -->"
GROUPS = {"citation_moved": "citation moved", "answer_changed": "answer changed"}


def judge(item, reply):
    """right = cites a gold paragraph of today and nothing old"""
    old = [c["para_id"] for c in reply["citations"] if not c["current"]]
    hit = {base_id(c["para_id"]) for c in reply["citations"]} & set(item["paras"])
    return {"id": item["id"], "label": item["label"], "kind": reply["kind"], "old": old,
            "cited": [c["para_id"] for c in reply["citations"]], "gold": item["paras"],
            "right": bool(hit) and not old}

def ask_all(items):
    from src.agent.ask import ask
    paras = load_paragraphs()
    out = []
    for x in items:
        r = ask(x["question"], data="public")
        for c in r["citations"]:
            c["current"] = in_force(paras.get((c["para_id"], c["version"]))) is None
        out.append({**judge(x, r), "answer": r["answer"], "model": r["model"]})
        print(x["id"], "right" if out[-1]["right"] else "WRONG", out[-1]["cited"], flush=True)
    return out


def saved_findings():
    """[run, findings, cite an old text, cite something that is no paragraph (the id of the rule)]"""
    paras = load_paragraphs()
    now = {pid for (pid, _), c in paras.items() if in_force(c) is None}
    old = {pid for pid, _ in paras} - now
    out = []
    for p in sorted(p for name in SYSTEMS for p in RUNS.glob(f"{name}_*.jsonl")):
        name, _, split = p.stem.rpartition("_")
        if split not in ("dev", "test"):       # the real documents have their own script
            continue
        saved = load_run(name, split).values()       #only the newest version of the system
        ids = [bare_id(r["para_id"]) for x in saved for r in x["results"] if r["decision"]]
        out.append([p.stem, len(ids), sum(i in old for i in ids), sum(i not in now | old for i in ids)])
    return out

def check_catalog():
    paras = load_paragraphs()
    bad = {r.id: in_force(paras.get((r.source.para_id, r.source.version_tag))) for r in load_rules()}
    return len(bad), {k: v for k, v in bad.items() if v}


def table(rows, runs, catalog):
    lines = [START, "## Old and new texts", ""]
    if rows:
        lines += [f"{len(rows)} questions whose paragraph also exists in an older text, answered by /ask "
                  f"({rows[0]['model']}). Right = cites the paragraph that is in force and no old one", "",
                  "| Questions | n | right | 95% interval | cites an old text | no answer |",
                  "|---" * 6 + "|"]
        for key, name in [*GROUPS.items(), (None, "all")]:
            part = [r for r in rows if key in (None, r["label"])]
            k = sum(r["right"] for r in part)
            lo, hi = wilson(k, len(part))
            span = f"{lo:.2f} to {hi:.2f}" if part else "none"
            lines.append(f"| {name} | {len(part)} | {k} | {span} | {sum(bool(r['old']) for r in part)} "
                         f"| {sum(r['kind'] == 'no_answer' for r in part)} |")
        lines.append("")
    n, bad = catalog
    lines.append(f"{n - len(bad)} of {n} rules point to a paragraph that is in force")
    if runs:
        lines += ["", "| Saved run | findings | cite an old text | cite something that is no paragraph |",
                  "|---" * 4 + "|"]
        lines += [f"| {' | '.join(map(str, r))} |" for r in runs]
    return "\n".join([*lines, END])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--checks", action="store_true", help="no questions, no model")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    rows = [] if a.checks else ask_all([x for x in load_golden() if x["kind"] == "version"])
    runs, catalog = saved_findings(), check_catalog()
    text = table(rows, runs, catalog)
    if not a.no_write:
        OUT.write_text(json.dumps({"questions": rows, "runs": runs, "catalog_problems": catalog[1]}, indent=1,
                                  ensure_ascii=False))
        put_in_results(text, start=START, end=END)
    print(text)


if __name__ == "__main__":
    main()
