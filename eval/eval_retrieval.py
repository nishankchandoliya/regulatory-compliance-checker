"""Compares the four search modes on the frozen golden set

python -m eval.eval_retrieval        # writes reports/retrieval_eval.json and the table in reports/results.md

A question counts as answered at k when its gold paragraphs are in the first k results. Questions
the corpus can not answer have no gold paragraph, so they are left out here (they belong to the Q&A test)
"""
import argparse
import json
import math
import time
from pathlib import Path

from eval.make_golden import GOLDEN, base_id, file_hash, load_golden
from eval.stats import bootstrap_ci, paired_diff
from src.config import ROOT, settings
from src.retrieval.hybrid import MODES, retrieve

OUT = ROOT / "reports" / "retrieval_eval.json"
RESULTS = ROOT / "reports" / "results.md"
METRICS = ["recall@1", "recall@5", "recall@10", "mrr", "ndcg@10"]
START, END = "<!-- retrieval start -->", "<!-- retrieval end -->"



def ranked_paras(hits):
    # two pieces of one long paragraph count once, at the place of the better piece
    out = []
    for h in hits:
        p = base_id(h["para_id"])
        if p not in out:
            out.append(p)
    return out


def score(ranked, gold):
    """ranked: paragraph ids, best first. gold: ids that answer the question"""
    gold = set(gold)
    s = {f"recall@{k}": len(gold & set(ranked[:k])) / len(gold) for k in (1, 5, 10)}
    ranks = [i for i, p in enumerate(ranked[:10], 1) if p in gold]
    s["mrr"] = 1 / ranks[0] if ranks else 0.0
    dcg = sum(1 / math.log2(r + 1) for r in ranks)
    best = sum(1 / math.log2(i + 1) for i in range(1, min(len(gold), 10) + 1))
    s["ndcg@10"] = dcg / best
    return s


def groups_of(items):
    g = {"all": items}
    for name in ("from_text", "everyday"):
        g[name] = [x for x in items if x["group"] == name]
    g["version"] = [x for x in items if x["kind"] == "version"]
    return {k: v for k, v in g.items() if v}


def choose_mode(rows):
    """rule fixed before the first run: hybrid_rerank only stays the default if it beats hybrid on
    recall@5 or mrr with a 95% interval above 0 and is not clearly worse on the other. otherwise the
    mode with the best recall@5, a tie goes to the faster one"""
    cmp = {}
    for m in ("recall@5", "mrr"):
        cmp[m] = paired_diff([r["scores"][m] for r in rows["hybrid_rerank"]],
                             [r["scores"][m] for r in rows["hybrid"]])
    better = any(lo > 0 for _, lo, _ in cmp.values())
    worse = any(hi < 0 for _, _, hi in cmp.values())
    if better and not worse:
        return "hybrid_rerank", cmp
    order = ["bm25", "vector", "hybrid", "hybrid_rerank"]     # fastest first
    mean = {m: sum(r["scores"]["recall@5"] for r in rows[m]) / len(rows[m]) for m in order}
    return max(order, key=lambda m: (round(mean[m], 6), -order.index(m))), cmp


def run(items):
    rows = {}
    for mode in MODES:
        retrieve("warm up", mode, k=10)    # model loading is not part of the timing
        rows[mode] = []
        for x in items:
            res = retrieve(x["question"], mode, k=12)    # 12, so merging two pieces still leaves 10
            ranked = ranked_paras(res["hits"])[:10]
            rows[mode].append({"id": x["id"], "gold": x["paras"], "ranked": ranked,
                               "scores": score(ranked, x["paras"]), "ms": round(res["ms"]["total"], 1)})
        print(mode, "done", flush=True)
    return rows


def summarise(items, rows):
    out = {}
    for name, part in groups_of(items).items():
        ids = {x["id"] for x in part}
        out[name] = {"n": len(part), "modes": {}}
        for mode in MODES:
            sel = [r for r in rows[mode] if r["id"] in ids]
            res = {}
            for m in METRICS:
                v = [r["scores"][m] for r in sel]
                res[m] = {"mean": sum(v) / len(v), "ci": bootstrap_ci(v)}
            ms = sorted(r["ms"] for r in sel)
            res["ms_median"] = ms[len(ms) // 2]
            out[name]["modes"][mode] = res
    return out


NAMES = {"all": "All answerable questions", "from_text": "Started from a paragraph",
         "everyday": "Everyday wording, paragraph looked up after",
         "version": "Paragraphs that also exist in an older text"}


def table(summary, best, cmp, info):
    lines = [START, "## Retrieval", "",
             f"Golden set {info['golden_sha'][:12]}, {info['date']}, current versions only, no rule rewrite. "
             "Each cell is the mean with its 95% bootstrap interval over questions. "
             f"{info['n_skipped']} questions the corpus can not answer are left out", ""]
    for g, s in summary.items():
        lines += [f"### {NAMES[g]} (n = {s['n']})", "",
                  "| Mode | " + " | ".join(METRICS) + " | median ms |", "|---" * (len(METRICS) + 2) + "|"]
        for mode, r in s["modes"].items():
            cells = [f"{r[m]['mean']:.2f} ({r[m]['ci'][0]:.2f} to {r[m]['ci'][1]:.2f})" for m in METRICS]
            lines.append(f"| {mode} | " + " | ".join(cells) + f" | {r['ms_median']:.0f} |")
        lines.append("")
    for m, (d, lo, hi) in cmp.items():
        lines.append(f"- hybrid_rerank minus hybrid, {m}: {d:+.3f} ({lo:+.3f} to {hi:+.3f}), paired")
    lines += [f"- Default mode from these numbers: `{best}`", END]
    return "\n".join(lines)


def put_in_results(text, path=RESULTS, start=START, end=END):
    # only our own block is replaced, other results in the file stay
    empty = "# Results\n\nEvery number here comes from a saved run in `reports/`\n"
    old = path.read_text() if path.exists() else empty
    if start in old:
        head, rest = old.split(start)
        new = head + text + rest.split(end)[1]
    else:
        new = old.rstrip() + "\n\n" + text + "\n"
    path.write_text(new)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", type=Path, default=GOLDEN)
    ap.add_argument("--no-write", action="store_true", help="print only, for a test")
    a = ap.parse_args()

    items = load_golden(a.golden)
    ask = [x for x in items if x["paras"]]
    rows = run(ask)
    summary = summarise(ask, rows)
    best, cmp = choose_mode(rows)
    r = settings["retrieval"]
    info = {"date": time.strftime("%Y-%m-%d"), "golden_sha": file_hash(a.golden),
            "n_skipped": len(items) - len(ask),
            "settings": {k: r[k] for k in ("embed_model", "embed_revision", "rerank_model", "rerank_revision",
                                           "top_k_each", "rrf_k", "rerank_in")}}
    text = table(summary, best, cmp, info)
    print(text)
    if not a.no_write:
        full = {**info, "default_mode": best, "rerank_minus_hybrid": cmp, "summary": summary,
                "questions": rows}
        OUT.write_text(json.dumps(full, indent=1))
        put_in_results(text)
        print("wrote", OUT.name, "and", RESULTS.name)


if __name__ == "__main__":
    main()
