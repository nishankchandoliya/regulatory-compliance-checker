"""Runs a system on the synthetic documents and scores it against the labels

python -m eval.eval_checker --system full --set dev30           run (saved documents are skipped) and score
python -m eval.eval_checker --system full --set dev --estimate  only say how many calls and hours it needs
python -m eval.eval_checker                                     score all saved runs, writes results.md

Systems: full (the agent) and the baselines b0, b1, b2 (eval/baselines.py). --judge judge_small takes the
local model instead of the one from the settings, such a run is saved under its own name
"""
import argparse
import csv
import hashlib
import json
import os
import random
import re
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from statistics import mean
from threading import Lock

from eval.eval_retrieval import put_in_results
from eval.stats import f1_ci, f1_diff, mcnemar, prf, wilson
from src.agent import llm
from src.agent.rules import load_paragraphs, load_rules
from src.config import ROOT, settings

LABELS = ROOT / "eval" / "synth_labels.jsonl"
LIST = ROOT / "eval" / "synth_docs.csv"
FROZEN = ROOT / "reports" / "frozen.md"
RUNS = ROOT / "data" / "processed" / "runs"
REPORTS = ROOT / "reports"
START, END = "<!-- checker start -->", "<!-- checker end -->"
SYSTEMS = {"full": "full system", "b0": "B0: rules by code only", "b1": "B1: one big prompt",
           "b2": "B2: RAG without tools"}
KINDS = ("kfs", "sanction_letter", "loan_agreement")
DECISIONS = ("violation", "compliant", "not_enough_information")
ABOUT = {
    "test": "Other templates and other lenders than in dev. Nothing was changed because of these results",
    "dev": "There is one template for each kind of document. Prompts, search words and the patterns of B0 "
           "were written while looking at them, so these scores are too good. Dev is for finding mistakes, "
           "the test documents show how well a system works"}
# the 30 documents for quick tries: the first ones of the dev list, same mix of kinds as the whole set
QUICK = {"kfs": 19, "sanction_letter": 5, "loan_agreement": 6}

# data

def check_frozen():
    """the documents and labels must be the ones that were frozen, or a score means nothing"""
    text = FROZEN.read_text()
    for p in (LABELS, LIST):
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        if sha not in text:
            raise SystemExit(f"{p.name} is not the frozen version ({sha[:12]}), see reports/frozen.md")

def load_docs(which):
    docs = list(csv.DictReader(open(LIST)))
    if which != "dev30":
        return [d for d in docs if d["split"] == which]
    left, out = Counter(QUICK), []
    for d in docs:
        if d["split"] == "dev" and left[d["doc_type"]] > 0:
            left[d["doc_type"]] -= 1
            out.append(d)
    return out

def load_labels(ids):
    out = defaultdict(dict)
    for line in open(LABELS):
        x = json.loads(line)
        if x["doc_id"] in ids:
            out[x["doc_id"]][x["rule_id"]] = x
    return out


# running

def run_path(name, split):
    return RUNS / f"{name}_{split}.jsonl"

def setup_of(system, judge):
    """[model, hash of all code, prompts and rules that shape an answer]. a score never mixes two of them"""
    model = "" if system == "b0" else llm.cfg["roles"][judge]["model"]
    files = [p for d in ("agent", "tools", "guardrails") for p in (ROOT / "src" / d).rglob("*.*")]
    files += [ROOT / "configs" / "rules.yaml"]
    if system != "full":
        files += [ROOT / "eval" / "baselines.py", *(ROOT / "eval" / "prompts").glob(f"{system}.txt")]
    h = hashlib.sha256(json.dumps([settings["agent"], settings["extract"]]).encode())
    for p in sorted(files):
        if p.suffix in (".py", ".txt", ".yaml"):     # not .pyc or the .DS_Store files of the mac
            h.update(p.read_bytes())
    return [model, h.hexdigest()[:12]]

def load_run(name, split, setup=None):
    """{doc_id: saved row} of one setup, the newest when none is given. rows of an older version of a
    document do not count"""
    p = run_path(name, split)
    rows = [json.loads(line) for line in open(p)] if p.exists() else []
    now = {d["doc_id"]: d["sha256"] for d in load_docs(split)}
    setup = setup or (rows[-1].get("setup") if rows else None)
    return {r["doc_id"]: r for r in rows
            if r["sha256"] == now.get(r["doc_id"]) and r.get("setup") == setup}


def no_answer(error):
    """the model could not be reached. an answer that was refused or not valid is a real result"""
    return bool(error) and "refused twice" not in error and "invalid json twice" not in error \
        and "answer was cut" not in error

def check_full(doc, judge):
    from src.agent.graph import check
    rep, _ = check(ROOT / doc["file"], int(doc["loan_id"]), data="synthetic", doc_type=doc["doc_type"],
                   judge=judge)
    out = [{"rule_id": r["rule_id"], "decision": r["decision"], "quote": r["quote"], "reason": r["reason"],
            "para_id": r["citation"]["para_id"], "compared": r["compared"], "error": r["error"]}
           for r in rep["results"] if r["decision"] != "not_applicable"]
    return out, [e["error"] for e in rep["extract_errors"]]

def runner(system):
    if system == "full":
        return check_full
    from eval import baselines
    if system == "b2":
        baselines.found()      # it can load two big models, so once and before the threads start
    return getattr(baselines, f"check_{system}")

def run(system, name, which, judge):
    """one line per document in the run file. a document without all answers is not saved, so the same
    command goes on where the last one stopped. after a change in the code or the prompts every document runs
    again, the cache still has the answers to prompts that stayed the same"""
    split, setup = which.replace("30", ""), setup_of(system, judge)
    have, go = load_run(name, split, setup), runner(system)
    if split == "test":
        check_frozen()
        if system == "full" and load_run(name, split) and not have:
            raise SystemExit("the full system has seen the test set already, with other code or prompts")
    RUNS.mkdir(parents=True, exist_ok=True)
    docs = load_docs(which)
    random.Random(42).shuffle(docs)     # a run can take a day, the part that is done first is a fair sample
    left = [d for d in docs if d["doc_id"] not in have]
    lock, gone = Lock(), []          # gone = documents in a row that got no answer

    def one(d):
        if len(gone) >= 3:
            return
        t0 = time.time()
        res, errors = go(d, judge)
        secs = time.time() - t0
        missing = [e for e in [*errors, *(r["error"] for r in res)] if no_answer(e)]
        with lock:
            if missing:
                print(f"{d['doc_id']} not saved, {len(missing)} open: {missing[0][:200]}", flush=True)
                gone.append(d["doc_id"])
                return
            gone.clear()
            with open(run_path(name, split), "a") as f:
                saved = dict(doc_id=d["doc_id"], sha256=d["sha256"], at=time.strftime("%FT%T"), setup=setup,
                             seconds=round(secs, 1), results=res, extract_errors=errors)
                f.write(json.dumps(saved, ensure_ascii=False) + "\n")
            print(f"{d['doc_id']} done in {secs:.0f} s", flush=True)

    # most of the time is waiting for the busy api, so a few documents go at the same time and one slow
    # answer does not hold up the rest. all threads share the rate limit. ollama does one call after the other
    at_once = 1 if system == "b0" or llm.cfg["roles"][judge]["provider"] == "ollama" else 4
    with ThreadPoolExecutor(at_once) as pool:
        list(pool.map(one, left))
    if len(gone) >= 3:
        print("the model does not answer at the moment, stopping here", flush=True)
    now = load_run(name, split, setup)
    return sum(d["doc_id"] not in now for d in load_docs(which))


def estimate(system, which, judge):
    """calls, tokens and hours before a run, from the log of earlier calls to the same model"""
    docs = load_docs(which)
    if system == "b0":
        print(f"b0 on {which}: {len(docs)} documents, no model call")
        return
    labels = load_labels({d["doc_id"] for d in docs})
    calls = len(docs) if system == "b1" else sum(len(x) for x in labels.values())
    provider, model = (llm.cfg["roles"][judge][k] for k in ("provider", "model"))
    llm.check_free(model)
    log = [json.loads(line) for line in open(llm.CACHE_DIR / "calls.jsonl")]
    mine = [c for c in log if (c["role"], c["model"]) == (judge, model) and not c["cached"]]
    same = [c["tokens_in"] for c in mine if c["run"].startswith(f"checker_{system}")]
    size = mean(same or [{"b1": 5000, "b2": 2300}.get(system, 1000)])
    if provider == "ollama":
        # the calls of one document wait for each other in ollama, that waiting is in the logged time
        tries = 1
        hours = calls * mean([c["model_s"] for c in mine] or [40]) / settings["agent"]["concurrency"] / 3600
    else:
        g = llm.cfg[provider]
        #a busy api refuses many calls and each of them counts
        tries = mean([c.get("tries", 1) for c in mine[-200:]] or [1])
        hours = calls * tries * max(size / g["tpm"], 1 / g["rpm"]) / g["headroom"] / 60
    print(f"{system} on {which}: {len(docs)} documents, at most {calls} calls of {size:.0f} tokens, "
          f"about {hours:.1f} hours at {tries:.1f} tries per answer, cost $0 (model is on the free list)")


# scoring

def words(s):
    return re.findall(r"\w+", s.lower())

def token_f1(a, b):
    a, b = Counter(words(a)), Counter(words(b))
    same = sum((a & b).values())
    return 2 * same / (a.total() + b.total()) if same else 0.0


NOTHING = {"decision": None, "quote": "", "reason": "", "para_id": "", "error": "no result"}

def join(saved, labels):
    """one row for each label of the documents in the run. no decision counts as not flagged"""
    out = []
    for doc_id in sorted(saved):
        got = {r["rule_id"]: r for r in saved[doc_id]["results"]}
        for rule_id, lab in labels[doc_id].items():
            g = got.get(rule_id, NOTHING)
            out.append(dict(doc_id=doc_id, rule_id=rule_id, want=lab["decision"], got=g["decision"],
                            note=lab["note"], evidence=lab["evidence"],
                            **{k: g[k] for k in ("quote", "reason", "para_id", "error")}))
    return out

def flags(r):
    return r["want"] == "violation", r["got"] == "violation"

def counts(rows, ids):
    """[tp, fp, fn] for every document in ids"""
    c = {i: [0, 0, 0] for i in ids}
    for r in rows:
        want, got = flags(r)
        if want or got:
            c[r["doc_id"]][0 if want and got else 1 if got else 2] += 1
    return [c[i] for i in ids]

def score(rows):
    ids = sorted({r["doc_id"] for r in rows})
    c = counts(rows, ids)
    tp, fp, fn = map(sum, zip(*c, strict=True)) if c else (0, 0, 0)
    p, r, f = prf(tp, fp, fn)
    return dict(docs=len(ids), pairs=len(rows), tp=tp, fp=fp, fn=fn, precision=p, recall=r, f1=f,
                f1_ci=f1_ci(c))


def bare_id(x):
    # "[CF-9-3] (3)" -> "CF-9-3". b2 sometimes copies the brackets of the prompt, the paragraph is right then
    return re.sub(r"^\[([\w-]+)\].*", r"\1", x.strip())

def measure(rows, rules, paras, kind_of):
    right_para = {r.id: r.source.para_id for r in rules}
    current = {pid for (pid, _), c in paras.items() if c["is_current"]}
    ids = {r["doc_id"] for r in rows}
    out = score(rows)
    wrong = {r["doc_id"] for r in rows if r["want"] != r["got"]}
    out["documents_all_right"] = [len(ids - wrong), len(ids)]

    said = [r for r in rows if r["got"] == "violation"]
    good = [r for r in said if (p := bare_id(r["para_id"])) in current and p == right_para[r["rule_id"]]]
    out["citation"] = [len(good), len(said)]
    #only violations that can be seen in the document have a span to compare with
    seen = [r for r in said if r["want"] == "violation" and r["evidence"]]
    best = [max(token_f1(r["quote"], e) for e in r["evidence"]) for r in seen]
    out["evidence"] = [sum(b >= 0.5 for b in best), len(seen)]
    out["no_decision"] = sum(r["got"] is None for r in rows)
    out["nei_rate"] = [sum(r["got"] == "not_enough_information" for r in rows), len(rows)]
    out["confusion"] = {w: {g: sum(r["want"] == w and (r["got"] or "no decision") == g for r in rows)
                            for g in (*DECISIONS, "no decision")} for w in DECISIONS}

    out["by_kind"] = {k: score([r for r in rows if kind_of[r["doc_id"]] == k]) for k in KINDS}
    type_of = {x.id: x.check_type for x in rules}
    out["by_type"] = {t: score([r for r in rows if type_of.get(r["rule_id"]) == t])
                      for t in ("text", "number", "cross_check")}
    out["by_rule"] = {}
    for x in rules:
        s = score([r for r in rows if r["rule_id"] == x.id])
        s["recall_ci"] = wilson(s["tp"], s["tp"] + s["fn"])
        out["by_rule"][x.id] = {"name": x.name, **s}
    keep = ("doc_id", "rule_id", "note", "got", "quote", "evidence", "reason", "error")
    out["false_positives"] = [{k: r[k] for k in keep} for r in rows if flags(r) == (False, True)]
    out["false_negatives"] = [{k: r[k] for k in keep} for r in rows if flags(r) == (True, False)]
    return out


def compare(a, b):
    """two systems on the documents both have"""
    ids = sorted({r["doc_id"] for r in a} & {r["doc_id"] for r in b})
    a, b = ([r for r in x if r["doc_id"] in set(ids)] for x in (a, b))
    d, lo, hi = f1_diff(counts(a, ids), counts(b, ids))
    ok_a, ok_b = ([want == got for want, got in map(flags, x)] for x in (a, b))
    only_a, only_b, p = mcnemar(ok_a, ok_b)
    return dict(docs=len(ids), pairs=len(a), f1_diff=d, ci=[lo, hi], only_first=only_a, only_second=only_b,
                p=p)

# report

def ci(lo_hi):
    return "" if lo_hi[0] is None else f" ({lo_hi[0]:.2f} to {lo_hi[1]:.2f})"

def share(k_n):
    k, n = k_n
    return f"{k / n:.2f} ({k}/{n})" if n else "none"


def numbers(m):
    return (f"{m['docs']} | {m['pairs']} | {m['tp'] + m['fn']} | {m['precision']:.2f} | {m['recall']:.2f} "
            f"| {m['f1']:.2f}{ci(m['f1_ci'])}")

def title(name):
    system, _, small = name.partition("_")
    return SYSTEMS[system] + (", local 4B model" if small else "")

def results_text(done, pairs):
    """done: {(split, name): measure()}, pairs: [(split, first, second, compare())]"""
    lines = [START, "## Rule checks", "",
             "Synthetic documents (`eval/synth_docs.csv`). One item is a document and a rule that applies to "
             "it. Precision, recall and F1 are for the class violation, over all items together. "
             "\"Not enough information\" and no decision count as not flagged. Intervals are 95%, "
             "from 1,000 samples of whole documents"]
    for split in ("test", "dev"):
        mine = {n: m for (s, n), m in done.items() if s == split}
        if not mine:
            continue
        lines += ["", f"### {'Test' if split == 'test' else 'Dev'} documents", "", ABOUT[split], "",
                  "| System | model | documents | items | violations | precision | recall | F1 | citation "
                  "| evidence | documents all right | not enough info | no decision |", "|---" * 13 + "|"]
        for n, m in mine.items():
            keys = ("citation", "evidence", "documents_all_right", "nei_rate")
            shares = " | ".join(share(m[k]) for k in keys)
            lines.append(f"| {title(n)} | {m['model'] or 'none'} | {numbers(m)} | {shares} "
                         f"| {m['no_decision']} |")
        for n, m in mine.items():
            if m["f1"] == 1:
                lo, hi = wilson(m["tp"], m["tp"])
                lines += ["", f"- {title(n)}: no violation is wrong here, so new samples can only give 1.00 "
                              f"again. The Wilson interval of the recall is {lo:.2f} to {hi:.2f}"]
        for s, a, b, c in pairs:
            if s == split:
                lines += ["", f"- {title(a)} minus {title(b)}, F1: {c['f1_diff']:+.2f} ({c['ci'][0]:+.2f} to "
                              f"{c['ci'][1]:+.2f}), {c['docs']} documents. Right only with the first: "
                              f"{c['only_first']}, only with the second: {c['only_second']}, "
                              f"McNemar p = {c['p']:.2g}"]
        for n, m in mine.items():
            lines += ["", f"#### {title(n)}, {split}", "",
                      f"Model: {m['model'] or 'none'}, run on {m['when']}", "",
                      "| Part | documents | items | violations | precision | recall | F1 |",
                      "|---" * 7 + "|"]
            for part in ("by_kind", "by_type", "by_use"):
                for k, x in m.get(part, {}).items():
                    lines.append(f"| {k} | {numbers(x)} |")
            lines += ["", "| Rule | items | violations | found | false alarms | recall |", "|---" * 6 + "|"]
            for rid, x in m["by_rule"].items():
                lines.append(f"| {rid} {x['name']} | {x['pairs']} | {x['tp'] + x['fn']} | {x['tp']} "
                             f"| {x['fp']} | {x['recall']:.2f}{ci(x['recall_ci'])} |")
            lines += ["", "| Label \\ answer | " + " | ".join((*DECISIONS, "no decision")) + " |",
                      "|---" * 5 + "|"]
            for w, row in m["confusion"].items():
                lines.append(f"| {w} | " + " | ".join(str(v) for v in row.values()) + " |")
    lines += ["", "The full system and B0 take the cited paragraph from the rule catalog, so it is always "
                  "the right one. B1 and B2 pick it themselves"]
    if ("test", "full") in done:
        lines += ["", "B1 and B2 ran before two small fixes that came from the mistakes on dev: R10 has one "
                      "sentence more (no size of the charge means not enough information) and a line of the "
                      "document is not shown again as a part of a longer line. The full system on test "
                      "has both"]
    lines.append(END)
    return "\n".join(lines)


def score_all(write=True):
    rules, paras = load_rules(), load_paragraphs()
    quick = {d["doc_id"] for d in load_docs("dev30")}
    done, rows = {}, {}
    for split in ("test", "dev"):
        kind_of = {d["doc_id"]: d["doc_type"] for d in load_docs(split)}
        labels = load_labels(set(kind_of))
        for name in [s + x for s in SYSTEMS for x in ("", "_small")]:
            saved = load_run(name, split)
            if set(saved) not in (set(kind_of), quick):  # not run or not finished yet
                continue
            rows[split, name] = x = join(saved, labels)
            done[split, name] = m = measure(x, rules, paras, kind_of)
            m["model"], m["version"] = next(iter(saved.values())).get("setup") or ["", ""]
            days = sorted(r["at"][:10] for r in saved.values())
            m["when"] = days[0] if days[0] == days[-1] else f"{days[0]} to {days[-1]}"
            if split == "dev" and name != "b0":
                # errors were read and fixed in the first 30 only, so the other 60 are the fairer number
                old, new = ([r for r in x if (r["doc_id"] in quick) == side] for side in (True, False))
                m["by_use"] = {"the 30 used for fixes": score(old)}
                if new:
                    m["by_use"]["the other 60"] = score(new)
    pairs = []
    for split, name in rows:
        system, _, small = name.partition("_")
        first = "full" + (f"_{small}" if small else "")
        #b0 has no model, it is compared with whatever full run there is
        firsts = [n for n in ("full", "full_small") if (split, n) in rows] if system == "b0" else [first]
        for f in firsts:
            if system != "full" and (split, f) in rows:
                pairs.append((split, f, name, compare(rows[split, f], rows[split, name])))
    text = results_text(done, pairs)
    if write:
        for (split, name), m in done.items():
            (REPORTS / f"checker_{name}_{split}.json").write_text(json.dumps(m, indent=1, ensure_ascii=False))
        put_in_results(text, start=START, end=END)
    return text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--system", choices=list(SYSTEMS))
    ap.add_argument("--set", dest="which", choices=["dev30", "dev", "test"], default="dev30")
    ap.add_argument("--judge", choices=["judge", "judge_small"], default="judge")
    ap.add_argument("--estimate", action="store_true", help="only print the estimate")
    ap.add_argument("--final", action="store_true",
                    help="needed for the full system on the test set: it runs there once, no tuning after it")
    ap.add_argument("--no-write", action="store_true", help="print the scores only")
    a = ap.parse_args()
    if not a.system:
        print(score_all(write=not a.no_write))
        return
    if a.system == "full" and a.which == "test" and not (a.final or a.estimate):
        raise SystemExit("the full system runs on the test set only once, add --final when it is time")
    estimate(a.system, a.which, a.judge)
    if a.estimate:
        return
    name = a.system + ("_small" if a.judge == "judge_small" and a.system != "b0" else "")
    os.environ["RUN_NAME"] = f"checker_{name}_{a.which}"
    left = run(a.system, name, a.which, a.judge)
    if left:
        raise SystemExit(f"{left} documents still open, run the same command again (answers are cached)")
    print(score_all(write=not a.no_write))


if __name__ == "__main__":
    main()
