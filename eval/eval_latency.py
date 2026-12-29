"""How long does a check take and what would it cost?

make api                                 in another terminal, ollama has to run too
python -m eval.eval_latency --run        50 dev documents, first with nothing saved, then the same ones again
python -m eval.eval_latency              the tables from the saved times, no model is needed
python -m eval.eval_latency --price 0.30 2.50 --price-note "model X, list price of 5 Jan 2027"

The time of a check has three parts. Many calls overlap, so all three are times on the clock and add up
to the whole:
  waiting    no model works for us, a call waits for the rate limit or for a busy api
  model      at least one call is being answered
  our code   no call is open: parsing, sql, comparing, putting the report together
"""
import argparse
import json
import random
import time

import httpx
import numpy as np

from eval.eval_checker import RUNS, load_docs
from eval.eval_retrieval import put_in_results
from src.agent import tracing
from src.config import ROOT, settings

TIMES = RUNS / "latency.jsonl"
OUT = ROOT / "reports" / "latency.json"
START, END = "<!-- latency start -->", "<!-- latency end -->"
N = 50
PARTS = ("parse", "extract", "load loan and pick rules", "rule checks", "aggregate")
#seconds, from the design of the project
BUDGET = {"parse + extract": 6, "rule checks": 10, "aggregate": 2, "total": 20}

def pick():
    """dev documents only, the test set is not for measuring speed"""
    docs = load_docs("dev")
    return sorted(random.Random(42).sample(docs, N), key=lambda d: d["doc_id"])

def send(doc, fresh, api):
    form = {"loan_id": doc["loan_id"], "data": "synthetic", "doc_type": doc["doc_type"],
            "fresh": str(fresh).lower()}
    path = ROOT / doc["file"]
    t0 = time.perf_counter()
    r = httpx.post(f"{api}/check", files={"file": (path.name, path.read_bytes())}, data=form, timeout=60)
    r.raise_for_status()
    job = r.json()
    while True:
        j = httpx.get(f"{api}/jobs/{job['job_id']}", timeout=60).raise_for_status().json()
        if j["status"] in ("done", "failed"):
            break
        time.sleep(0.5)
    seen = time.perf_counter() - t0
    report = j["report"] or {}
    return {"doc_id": doc["doc_id"], "round": "fresh" if fresh else "again", "cached": job["cached"],
            "trace": j["trace_id"], "status": j["status"], "complete": report.get("complete"),
            "seconds": round(j["seconds"] if fresh else seen, 3), "at": time.strftime("%FT%T"),
            "versions": report.get("versions")}

def run(api):
    done = {(r["doc_id"], r["round"]) for r in load_times()}
    RUNS.mkdir(parents=True, exist_ok=True)
    for fresh in (True, False):
        for doc in pick():
            if (doc["doc_id"], "fresh" if fresh else "again") in done:
                continue
            row = send(doc, fresh, api)
            with open(TIMES, "a") as f:
                f.write(json.dumps(row) + "\n")
            print(row["doc_id"], row["round"], row["status"], row["seconds"], "s", flush=True)

def load_times():
    return [json.loads(x) for x in open(TIMES)] if TIMES.exists() else []



# from the steps of one trace to seconds

def covered(spans):
    """seconds on the clock with at least one span open"""
    total, end = 0.0, float("-inf")
    for a, b in sorted(spans):
        total += max(0.0, b - max(a, end))
        end = max(end, b)
    return total


def split(steps):
    """seconds of every part of a check and where the time went"""
    by_name = {s["name"]: s for s in steps if s["kind"] != "generation"}
    rules = [s for s in steps if s["name"].startswith("check_rule:")]
    whole = by_name["check"]
    calls = [s for s in steps if s["kind"] == "generation"]
    open_ = [(c["start"], c["start"] + c["seconds"]) for c in calls]
    # the last try of a call is the one that worked. it stands at the end of the call
    answering = [(end - min(c.get("model_s", 0), c["seconds"]), end) for c, (_, end)
                 in zip(calls, open_, strict=True)]
    out = {p: by_name[p]["seconds"] for p in ("parse", "extract", "aggregate") if p in by_name}
    out["load loan and pick rules"] = sum(by_name[p]["seconds"] for p in ("load_loan_facts", "select_rules")
                                          if p in by_name)
    out["rule checks"] = covered([(s["start"], s["start"] + s["seconds"]) for s in rules])
    out["total"] = whole["seconds"]
    out["model"] = covered(answering)
    out["waiting"] = covered(open_) - out["model"]
    out["our code"] = whole["seconds"] - covered(open_)

    #with no rate limit all rules would be asked at once, so only the slowest one counts
    ids = {s["id"] for s in rules}
    per_rule = {}
    for c in calls:
        if c["parent"] in ids:
            per_rule[c["parent"]] = per_rule.get(c["parent"], 0) + c.get("model_s", 0)
    reading = sum(c.get("model_s", 0) for c in calls if c["parent"] not in ids)
    out["no limit"] = out["our code"] + reading + max(per_rule.values(), default=0)
    out["calls"] = len(calls)
    for k in ("tokens_in", "tokens_out"):
        out[k] = sum(c.get(k, 0) for c in calls)
        out[f"judge_{k}"] = sum(c.get(k, 0) for c in calls if c["parent"] in ids)
    return out

def load_trace(trace_id):
    return [json.loads(x) for x in open(tracing.DIR / f"{trace_id}.jsonl")]


def summary(rows):
    keys = (*PARTS, "total", "waiting", "model", "our code", "no limit")
    return {k: [float(np.percentile([r.get(k, 0) for r in rows], p)) for p in (50, 95)] for k in keys}

def cost(rows, price_in, price_out):
    """mean of one check in dollars if both models had this price per 1M tokens"""
    return float(np.mean([r["tokens_in"] * price_in + r["tokens_out"] * price_out for r in rows])) / 1e6


def table(rows, again, left_out, info, price=None, note=""):
    s = summary(rows)
    both = summary([{**r, "total": r["parse"] + r["extract"]} for r in rows])["total"]
    lines = [START, "## Time and cost of a check", "",
             f"{len(rows)} dev documents, one after the other through the API with nothing saved. {info}. "
             f"{left_out} more checks failed or had a rule without a decision, they are not in the table", "",
             "| Step | median s | p95 s | budget s |", "|---" * 4 + "|"]
    budget = {**BUDGET, "extract": f"{BUDGET['parse + extract']} with parse"}
    for k in (*PARTS, "total"):
        lines.append(f"| {k} | {s[k][0]:.1f} | {s[k][1]:.1f} | {budget.get(k, '')} |")
    met = [f"{k} {'met' if v[1] <= BUDGET[k] else 'not met'}" for k, v in
           (("parse + extract", both), ("rule checks", s["rule checks"]), ("aggregate", s["aggregate"]),
            ("total", s["total"]))]
    lines += ["", f"Budget at p95: {', '.join(met)}", "",
              "| Where the time goes | median s | p95 s |", "|---" * 3 + "|"]
    for k in ("waiting", "model", "our code"):
        lines.append(f"| {k} | {s[k][0]:.1f} | {s[k][1]:.1f} |")
    lines += ["", f"- Calculated, not measured: without a rate limit a check takes {s['no limit'][0]:.1f} s "
                  f"(median) and {s['no limit'][1]:.1f} s (p95). That is our code, reading the document "
                  "and the slowest rule"]
    if again:
        sec = [r["seconds"] for r in again]
        lines.append(f"- The same document again (saved report, n = {len(sec)}): median "
                     f"{np.percentile(sec, 50):.2f} s, p95 {np.percentile(sec, 95):.2f} s")
    calls, tin, tout = (np.mean([r[k] for r in rows]) for k in ("calls", "tokens_in", "tokens_out"))
    lines.append(f"- Mean of a check: {calls:.1f} model calls, {tin:,.0f} tokens in, {tout:,.0f} tokens out, "
                 "cost $0 (free models)")
    if price:
        lines.append(f"- Calculated, not a bill: the same tokens would cost ${cost(rows, *price):.4f} for a "
                     f"check at ${price[0]:g} (in) and ${price[1]:g} (out) for 1M tokens ({note})")
    return "\n".join([*lines, END])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--api", default=settings["api"]["url"])
    ap.add_argument("--price", type=float, nargs=2, metavar=("IN", "OUT"), help="dollars for 1M tokens")
    ap.add_argument("--price-note", default="", help="which model and the date of the price")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    if a.price and not a.price_note:
        raise SystemExit("--price-note is missing: a price without model and date says nothing")
    if a.run:
        run(a.api)
    times = load_times()
    fresh = [r for r in times if r["round"] == "fresh"]
    good = [r for r in fresh if r["status"] == "done" and r["complete"]]
    if not good:
        raise SystemExit("no finished checks yet, start with --run")
    #a round with two models or two versions of the settings would mix two systems
    setups = {json.dumps(r["versions"], sort_keys=True) for r in good}
    if len(setups) > 1:
        raise SystemExit("the saved times come from different settings, move latency.jsonl away first")
    v = good[0]["versions"]
    rows = [split(load_trace(r["trace"])) for r in good]
    again = [r for r in times if r["round"] == "again" and r["cached"]]
    text = table(rows, again, len(fresh) - len(good),
                 f"Judge {v['judge_model']}, extraction {v['extract_model']}", a.price, a.price_note)
    if not a.no_write:
        OUT.write_text(json.dumps({"versions": v, "summary": summary(rows), "checks": rows,
                                   "times": times}, indent=1))
        put_in_results(text, start=START, end=END)
    print(text)


if __name__ == "__main__":
    main()
