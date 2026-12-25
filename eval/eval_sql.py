"""How often does text-to-SQL give the right rows?

python -m eval.eval_sql                 # both models, writes reports/sql_eval.json and reports/results.md
python -m eval.eval_sql --review x.md   # the 50 reference queries with their results, to read through

Execution accuracy: run the reference query and the model's query, compare the rows. The SQL text can
look different. Row order counts only if the question asks for one, column order never does, a missing or
an extra column is wrong
"""
import argparse
import json
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from itertools import permutations
from pathlib import Path
from statistics import median

from eval.eval_retrieval import put_in_results
from eval.make_golden import file_hash
from eval.stats import bootstrap_ci, paired_diff
from src.agent.llm import CACHE_DIR, LLMError
from src.config import ROOT, settings
from src.tools.sql_tool import run_sql
from src.tools.text_to_sql import ask_db

SQL_SET = ROOT / "eval" / "sql_set.jsonl"
OUT = ROOT / "reports" / "sql_eval.json"
START, END = "<!-- sql start -->", "<!-- sql end -->"
ROLES = ["sql", "sql_small"]
KINDS = ["simple", "join", "group", "date", "nested"]
RUN = "sql_eval"

def same_value(a, b):
    num = (int, float, Decimal)
    if isinstance(a, num) and isinstance(b, num) and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(float(a) - float(b)) <= 0.005     # 17.2083 is fine where the reference has 17.21
    return type(a) is type(b) and a == b

def same_rows(got, want, ordered):
    """got and want are lists of tuples"""
    if len(got) != len(want):
        return False
    if not want:
        return True
    width = len(want[0])
    if len(got[0]) != width:
        return False
    for cols in permutations(range(width)):
        left = [tuple(row[c] for c in cols) for row in got]
        if ordered:
            if all(all(map(same_value, a, b)) for a, b in zip(left, want, strict=True)):
                return True
            continue
        for w in want:       # find a partner for every row, each one is used once
            i = next((i for i, g in enumerate(left) if all(map(same_value, g, w))), None)
            if i is None:
                break
            left.pop(i)
        else:
            return True
    return False

def load_set(path=SQL_SET):
    return [json.loads(line) for line in open(path)]

def run(items, role):
    def one(x):
        want = run_sql(x["sql"])["rows"]
        try:
            r = ask_db(x["question"], role)
        except LLMError as e:
            if "invalid json" not in str(e) and "was cut" not in str(e):
                print(role, x["id"], "no answer from the server", str(e)[:120], flush=True)
                return None      # the server's fault, not a wrong answer. see main()
            r = dict(sql="", rows=[], error=f"model: {e}", tries=0)
        ok = r["error"] is None and same_rows(r["rows"], want, x["ordered"])
        print(role, x["id"], "ok" if ok else "WRONG", (r["error"] or "")[:200], flush=True)
        return dict(id=x["id"], kind=x["kind"], ok=ok, sql=r["sql"], error=r["error"], tries=r["tries"],
                    got=str(r["rows"][:5])[:300], want=str(want[:5])[:300])

    # the free api is slow to answer, so 4 at a time (the rate limiter still holds). the mac does one
    local = settings["llm"]["roles"][role]["provider"] == "ollama"
    with ThreadPoolExecutor(1 if local else 4) as pool:
        return list(pool.map(one, items))



def summarise(rows):
    s = dict(n=len(rows), right=sum(r["ok"] for r in rows))
    s["accuracy"] = s["right"] / s["n"]
    s["ci"] = bootstrap_ci([r["ok"] for r in rows])
    s["no_result"] = sum(r["error"] is not None for r in rows)
    s["second_try"] = sum(r["tries"] > 1 for r in rows)
    s["kinds"] = {k: [sum(r["ok"] for r in rows if r["kind"] == k), sum(r["kind"] == k for r in rows)]
                  for k in KINDS}
    return s



def seconds(role):
    # saved answers cost no time, so the time comes from the log of the real calls
    calls = [json.loads(line) for line in open(CACHE_DIR / "calls.jsonl")]
    t = [c["model_s"] for c in calls if c["run"] == RUN and c["role"] == role and not c["cached"]]
    return round(median(t), 1) if t else None


def choose(diff):
    """rule fixed before the first run: the local model writes the sql, unless the big one is better
    with a 95% interval above 0. local means no waiting for a free api and nothing leaves the mac"""
    return "sql" if diff[1] > 0 else "sql_small"



def results_text(summary, diff, info):
    lines = [START, "## Text-to-SQL", "",
             f"{info['n']} questions on the synthetic loan database ({info['date']}, question file "
             f"{info['set_sha'][:12]}). Execution accuracy with its 95% bootstrap interval over questions. "
             "A query that is refused or fails gets one second try with the error message", "",
             "| Model | right | accuracy | " + " | ".join(KINDS) + " | second try | no result | median s |",
             "|---" * (len(KINDS) + 6) + "|"]
    for role, s in summary.items():
        kinds = " | ".join(f"{a}/{b}" for a, b in s["kinds"].values())
        acc = f"{s['accuracy']:.2f} ({s['ci'][0]:.2f} to {s['ci'][1]:.2f})"
        lines.append(f"| {info['models'][role]} | {s['right']}/{s['n']} | {acc} | {kinds} "
                     f"| {s['second_try']} | {s['no_result']} | {s['seconds']} |")
    if diff:
        d, lo, hi = diff
        lines += ["", f"- {info['models']['sql']} minus {info['models']['sql_small']}: "
                      f"{d:+.2f} ({lo:+.2f} to {hi:+.2f}), paired",
                  f"- Model for the tool from these numbers: `{info['models'][choose(diff)]}`"]
    return "\n".join(lines + [END])


def write_review(items, path):
    out = ["# Reference queries", ""]
    for x in items:
        r = run_sql(x["sql"])
        rows = [" | ".join(str(v) for v in row) for row in r["rows"]]
        order = ", order counts" if x["ordered"] else ""
        out += [f"## {x['id']} ({x['kind']}{order})", "", x["question"], "",
                "```sql", x["sql"], "```", "", "Result: " + " | ".join(r["columns"]), "",
                "```", *rows, "```", ""]
    Path(path).write_text("\n".join(out))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--roles", nargs="+", default=ROLES, choices=ROLES)
    ap.add_argument("--review", help="only write the reference queries and their results to this file")
    ap.add_argument("--no-write", action="store_true", help="print only")
    a = ap.parse_args()
    items = load_set()
    if a.review:
        return write_review(items, a.review)

    os.environ["RUN_NAME"] = RUN
    rows = {role: run(items, role) for role in a.roles}
    missing = sum(r is None for rs in rows.values() for r in rs)
    if missing:
        raise SystemExit(f"no answer from the server for {missing} questions, run it again (rest is cached)")
    summary = {role: {**summarise(r), "seconds": seconds(role)} for role, r in rows.items()}
    diff = None
    if len(rows) == 2:
        diff = paired_diff(*[[r["ok"] for r in rows[role]] for role in ROLES])
    info = dict(date=time.strftime("%Y-%m-%d"), n=len(items), set_sha=file_hash(SQL_SET),
                models={role: settings["llm"]["roles"][role]["model"] for role in a.roles},
                kinds=Counter(x["kind"] for x in items))
    text = results_text(summary, diff, info)
    print(text)
    if not a.no_write:
        full = {**info, "summary": summary, "difference": diff, "questions": rows}
        OUT.write_text(json.dumps(full, indent=1))
        put_in_results(text, start=START, end=END)


if __name__ == "__main__":
    main()
