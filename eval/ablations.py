"""What does each part of the system bring? The same documents with one part taken away

python -m eval.ablations tools --run         no calculations for the judge, 30 dev documents
python -m eval.ablations small --run         local 4B judge on 100 test documents (one or two nights)
python -m eval.ablations chunks --run        search in plain 512-token windows, loads both search models
python -m eval.ablations                     tables from all saved runs

"small" starts only after the full system had its one run on the test set
"""
import argparse
import json
import os
import random
from functools import lru_cache

import numpy as np

from eval import eval_checker as ec
from eval.eval_retrieval import METRICS, put_in_results
from eval.eval_retrieval import score as search_score
from eval.make_golden import base_id, load_golden
from eval.stats import bootstrap_ci, paired_diff
from src.agent import nodes
from src.agent.rules import CHUNKS_PATH, load_rules
from src.config import ROOT, settings

OUT = ROOT / "reports" / "ablations.json"
FOUND = ec.RUNS / "chunking.json"
START, END = "<!-- ablations start -->", "<!-- ablations end -->"
N_SMALL = 100


# without tools

_normal_prompt = nodes.judge_prompt

def raw_prompt(rule, para, state):
    """the judge gets the loan record as it is and every row of the repayment table. it has to do the maths"""
    from eval.baselines import record
    text, _ = _normal_prompt(rule, para, state)
    text = text.split("Compared by our code:")[0]
    if "schedule" in rule.tools and (rows := nodes.number_rows(state["doc"])):
        text += "All rows of the repayment table:\n" + "\n".join(map(nodes.tidy, rows)) + "\n\n"
    if not rule.tools or state["facts"] is None:
        return text + f"Compared by our code:\n{nodes.NOTHING}", []
    schedule = bool({"apr", "schedule"} & set(rule.tools))
    allowed = rule.tolerance and rule.tolerance.value
    more = f"\nAllowed difference: {allowed:g} ({rule.tolerance.kind})" if allowed else ""
    text += f"Loan record (nothing was compared, do it yourself):\n{record(state['facts'], schedule)}{more}"
    return text, []

def run_tools():
    nodes.judge_prompt = raw_prompt
    try:
        return ec.run("full", "full_notools", "dev30", "judge")
    finally:
        nodes.judge_prompt = _normal_prompt



# small judge

@lru_cache(maxsize=1)
def small_set():
    """100 test documents, picked by the seed only. nobody looked at a result for this"""
    return sorted(random.Random(42).sample([d["doc_id"] for d in ec.load_docs("test")], N_SMALL))

def run_small():
    if len(ec.load_run("full", "test")) < len(ec.load_docs("test")):
        raise SystemExit("the full system has to finish its run on the test set first")
    normal, ids = ec.load_docs, set(small_set())
    ec.load_docs = lambda which: [d for d in normal(which) if which != "test" or d["doc_id"] in ids]
    try:
        return ec.run("full", "full_small", "test", "judge_small")
    finally:
        ec.load_docs = normal

def pair(first, second, split, ids):
    """scores of two saved runs on the same documents, None when one is not finished"""
    a, b = ec.load_run(first, split), ec.load_run(second, split)
    if not (ids <= set(a) and ids <= set(b)):
        return None
    versions = {(r[i].get("setup") or ["", ""])[1] for r in (a, b) for i in ids}
    if len(versions) > 1:
        raise SystemExit(f"{first} and {second} ran with different code or prompts, run {second} again")
    labels = ec.load_labels(ids)
    x, y = (ec.join({i: r[i] for i in ids}, labels) for r in (a, b))
    kinds = {r.id: r.check_type for r in load_rules()}
    out = {"docs": len(ids), "pairs": len(x), "difference": ec.compare(x, y)}
    for key, rows, saved in (("with", x, a), ("without", y, b)):
        compared = [r for r in rows if kinds[r["rule_id"]] == "cross_check"]
        out[key] = {"all": ec.score(rows), "rules that compare": ec.score(compared),
                    "not_enough": sum(r["got"] == ec.DECISIONS[2] for r in rows),
                    "no_decision": sum(r["got"] is None for r in rows),
                    "seconds": float(np.median([saved[i]["seconds"] for i in ids])),
                    "setup": next(iter(saved.values())).get("setup")}
    return out



# chunking. the windows are not in the database, 300 of them are searched in memory

def order_of(query, index, vecs, k):
    from src.ingest.embed import embed_query
    from src.retrieval.hybrid import rrf
    from src.retrieval.rerank import rerank
    r = settings["retrieval"]
    near = np.argsort(-(vecs @ embed_query(query)), kind="stable")[:r["top_k_each"]]
    words = [dict(c) for c, _ in index.search(query, r["top_k_each"])]
    hits = rrf([[dict(index.chunks[i]) for i in near], words], r["rrf_k"])
    return rerank(query, hits[:r["rerank_in"]], k)

def ranked(hits):
    """paragraphs in the order they are found. a window counts for all paragraphs it holds a piece of,
    that is generous to the windows"""
    out = []
    for h in hits:
        out.append({base_id(p) for p in h.get("covers") or [h["para_id"]]})
    return out


def score_windows(places, gold):
    """like the search scores, but one hit can hold several paragraphs"""
    order, seen = [], set()
    for i, paras in enumerate(places):
        new = (paras & set(gold)) - seen
        seen |= new
        #one gold paragraph for this place. more of them in one window share the place
        order.append(sorted(new) or [f"other {i}"])
    s = search_score([x[0] for x in order], gold)
    for k in (1, 5, 10):
        s[f"recall@{k}"] = len({p for x in order[:k] for p in x} & set(gold)) / len(set(gold))
    return s

def run_chunks():
    from src.ingest.embed import embed_texts, load_cache, passage_text, save_cache
    from src.retrieval.bm25 import BM25Index
    asks = [(x["id"], x["question"], [base_id(p) for p in x["paras"]]) for x in load_golden() if x["paras"]]
    asks += [(r.id, f"{r.name.replace('_', ' ')}. {r.description}", [base_id(r.source.para_id)])
             for r in load_rules()]
    out = {}
    for name in ("chunks", "chunks_fixed"):
        chunks = [json.loads(x) for x in open(CHUNKS_PATH.with_name(f"{name}.jsonl"))]
        chunks = [c for c in chunks if c["is_current"] and not c["deleted"]]
        texts = [passage_text(c) for c in chunks]
        for c, t in zip(chunks, texts, strict=True):
            c["passage"] = t
        cache = load_cache()
        vecs, new = embed_texts(texts, cache)
        if new:
            save_cache(cache)
        index, vecs = BM25Index(chunks, texts), np.stack(vecs)
        rows = []
        for i, q, gold in asks:
            hits = order_of(q, index, vecs, 10)
            rows.append({"id": i, "scores": score_windows(ranked(hits), gold),
                         "words": sum(len(h["text"].split()) for h in hits[:5])})
        out[name] = {"n_chunks": len(chunks), "rows": rows}
        print(name, "done", flush=True)
    FOUND.write_text(json.dumps(out))



# report

def pair_table(title, names, about, p):
    d = p["difference"]
    lines = ["", f"### {title}", "", about, "",
             "| Version | documents | items | F1 violation | F1, rules that compare | not enough info "
             "| no decision | median s |", "|---" * 8 + "|"]
    for key, name in zip(("with", "without"), names, strict=True):
        m = p[key]
        both = " | ".join(f"{m[k]['f1']:.2f}{ec.ci(m[k]['f1_ci'])}" for k in ("all", "rules that compare"))
        lines.append(f"| {name} | {p['docs']} | {p['pairs']} | {both} | {m['not_enough']} "
                     f"| {m['no_decision']} | {m['seconds']:.0f} |")
    return [*lines, "", f"F1 difference {d['f1_diff']:+.2f} ({d['ci'][0]:+.2f} to {d['ci'][1]:+.2f}, whole "
            f"documents resampled). Right only with the first: {d['only_first']}, only with the second: "
            f"{d['only_second']}, McNemar p = {d['p']:.2g}. McNemar takes the items as independent, but many "
            "stand in one document, so the interval of the difference counts more"]


def chunk_table(found):
    lines = ["", "### Paragraphs or plain windows", "",
             "Hybrid search with reranker. A window of 512 tokens counts as a hit for every paragraph it "
             "holds a piece of. It brings more text into the prompt, see the last column", "",
             "| Chunks | questions | " + " | ".join(METRICS) + " | words in the top 5 |",
             "|---" * (len(METRICS) + 3) + "|"]
    for part, want in (("golden questions", False), ("rule descriptions", True)):
        kept = {}
        for name, title in (("chunks", "one per paragraph"), ("chunks_fixed", "512-token windows")):
            rows = kept[name] = [r for r in found[name]["rows"] if r["id"].startswith("R") == want]
            cells = []
            for m in METRICS:
                v = [r["scores"][m] for r in rows]
                lo, hi = bootstrap_ci(v)
                cells.append(f"{np.mean(v):.2f} ({lo:.2f} to {hi:.2f})")
            words = np.mean([r["words"] for r in rows])
            lines.append(f"| {title} | {len(rows)} {part} | {' | '.join(cells)} | {words:.0f} |")
        a, b = ([r["scores"]["recall@5"] for r in kept[n]] for n in ("chunks", "chunks_fixed"))
        d, lo, hi = paired_diff(a, b)
        lines.append(f"| difference | {part} |  | {d:+.2f} ({lo:+.2f} to {hi:+.2f}) |  |  |  |  |")
    return lines

def report(write=True):
    quick = {d["doc_id"] for d in ec.load_docs("dev30")}
    done = {"tools": pair("full", "full_notools", "dev", quick),
            "small": pair("full", "full_small", "test", set(small_set())),
            "chunks": json.loads(FOUND.read_text()) if FOUND.exists() else None}
    lines = [START, "## Ablations"]
    if p := done["tools"]:
        lines += pair_table("With and without calculations", ("with", "without"),
                            "30 dev documents. Without: the judge gets the loan record as it is and has to "
                            "compare and calculate alone. Prompts were written on these documents", p)
    if p := done["small"]:
        lines += pair_table("Large and small judge", [p[k]["setup"][0] for k in ("with", "without")],
                            f"{N_SMALL} test documents picked by a fixed seed, same prompts and same "
                            "extracted fields", p)
    if done["chunks"]:
        lines += chunk_table(done["chunks"])
    text = "\n".join([*lines, END])
    if write and any(done.values()):
        OUT.write_text(json.dumps(done, indent=1))
        put_in_results(text, start=START, end=END)
    return text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("part", nargs="?", choices=["tools", "small", "chunks"])
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    if a.run and not a.part:
        ap.error("--run needs a part: tools, small or chunks")
    if a.run:
        os.environ["RUN_NAME"] = f"ablation_{a.part}"
        if left := {"tools": run_tools, "small": run_small, "chunks": run_chunks}[a.part]():
            raise SystemExit(f"{left} documents still open, run the same command again")
    print(report(write=not a.no_write))


if __name__ == "__main__":
    main()
