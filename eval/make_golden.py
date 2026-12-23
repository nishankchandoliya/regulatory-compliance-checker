"""Builds the golden question set for retrieval and Q&A

python -m eval.make_golden prepare   # 100 questions with their paragraphs into data/golden/review.csv
   ... compare every row with the rbi text, the decision column takes accept, edit or reject ...
python -m eval.make_golden build     # accepted rows -> eval/golden_set.jsonl, frozen with a hash

two groups, scored apart:
  from_text  80: start from a paragraph. 48 plain + 20 with an older version + 12 the corpus can not answer
  everyday   20: eval/everyday_questions.yaml, the question came first and the paragraph was looked up after
"""
import argparse
import csv
import hashlib
import json
import random
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from pydantic import BaseModel

from src.agent import llm
from src.agent.rules import load_paragraphs, load_rules
from src.config import ROOT, settings
from src.retrieval.bm25 import tokenize

REVIEW = ROOT / "data" / "golden" / "review.csv"
EVERYDAY = ROOT / "eval" / "everyday_questions.yaml"
GOLDEN = ROOT / "eval" / "golden_set.jsonl"
HASH = ROOT / "eval" / "golden_set.sha256"
SEED = settings["golden"]["seed"]
N_PLAIN = settings["golden"]["n_plain"]

NO_ANSWER = "Cannot be answered from these directions"
FIELDS = ["id", "group", "kind", "decision", "question", "paras", "answer", "label", "old_paras",
          "old_answer", "also_check", "word_overlap", "source_text", "notes"]

# paragraphs that exist in an older text too. old id -> current id
# the first 6 and CF-10-1 were changed by rbi (seen in a text diff), the others only moved to a new direction
VERSION_PAIRS = [
    ("RBC_2025-11-28:RBC-105", "RBC-105"), ("CF_2025-11-28:CF-3-3", "CF-3-3"),
    ("CF_2025-11-28:CF-25-1", "CF-25-1"), ("CF_2025-11-28:CF-70", "CF-70"),
    ("CF_2025-11-28:CF-72-3", "CF-72-3"), ("DL_2025-05-08:DL-10-i", "CF-11-1"),

    ("DL_2025-05-08:DL-10-ii", "CF-11-2"), ("DL_2025-05-08:DL-9-i", "CF-10-1"),
    ("DL_2025-05-08:DL-9-iv", "CF-10-4"), ("DL_2025-05-08:DL-13-iii", "CF-14-3"),
    ("DL_2025-05-08:DL-13-iv", "CF-14-4"), ("DL_2025-05-08:DL-7-ii", "CF-8-2"),
    ("DL_2025-05-08:DL-23-i", "CF-24-1"), ("DL_2025-05-08:DL-26-i", "CF-27-1"),
    ("DL_2025-05-08:DL-11-iv", "CF-12-4"), ("KFS_2024-04-15:KFS-4", "RBC-29-1"),
    ("KFS_2024-04-15:KFS-5", "RBC-29-2"), ("KFS_2024-04-15:KFS-7", "RBC-29-4"),
    ("KFS_2024-04-15:KFS-8", "RBC-29-5"), ("KFS_2024-04-15:KFS-9", "RBC-29-6"),
]

# topics that sound close to our corpus but are not in it (other lenders, or a number rbi never sets here)
NO_ANSWER_TOPICS = [
    "the maximum processing fee, as a percent of the loan, that an NBFC may charge on a personal loan",
    "the minimum credit score RBI requires before an NBFC can give a personal loan",
    "how many days after the due date a credit card issuer can report a late payment",
    "the amount of a bank deposit that is insured if the bank fails",
    "how long the moratorium on a bank education loan has to be after the course ends",
    "the fine RBI puts on a lender that does not give a cooling-off period",
    "the compensation per day when a UPI payment fails and the money comes back late",
    "how many days the RBI Ombudsman has to decide a complaint",
    "the maximum loan to value ratio for a home loan from a commercial bank",
    "the maximum share of monthly income that EMIs can take for a normal (not microfinance) personal loan",
    "the penalty a bank can charge for not keeping the minimum balance in a savings account",
    "for how many years a credit bureau keeps a settled loan in a person's credit report",
]

WHO = ["a borrower with no legal knowledge", "a loan officer at an NBFC",
       "a compliance officer checking a lender"]

SYSTEM = ("You write test questions for a search system over Indian RBI rules for NBFCs. "
          "Write simple English, the way a person would really ask")

RULES = """- one question, at most 30 words, that can be understood without seeing the text
- use your own words. do not copy phrases of 4 or more words from the text
- do not mention paragraph numbers, the name of the direction or "according to the text"
- name the kind of loan or situation if the rule is only for that (gold loan, microfinance, digital loan)
- the answer is one or two short sentences and uses only the text"""


COMPARE = """Below are an old and the current version of one RBI rule. First compare them: same_meaning is
false only if what a lender must do, or who it applies to, is different. New paragraph numbers, new names of
directions, or 'RE' changed to 'NBFC' do not count as a change
Then write a question that {who} would ask and that the current version answers. If the meaning changed, ask
about the part that changed

{rules}
- answer = from the current version, old_answer = from the old version
- do not say 'old' or 'current' in the question

Old version:
{old}

Current version:
{new}"""


class TextQuestion(BaseModel):
    question: str
    answer: str


class VersionQuestion(BaseModel):
    same_meaning: bool
    what_changed: str
    question: str
    answer: str
    old_answer: str


class TopicQuestion(BaseModel):
    question: str



def base_id(para_id):
    # RBC-29-3-p2 is the second piece of RBC-29-3, for scoring they are the same paragraph
    return re.sub(r"-p\d+$", "", para_id)


def full_texts(paras):
    """(base id, version) -> whole text, pieces joined, parent sentence in front. deleted ones left out"""
    out = defaultdict(list)
    for (pid, ver), c in paras.items():
        if not c["deleted"]:
            out[(base_id(pid), ver)].append(c)
    return {k: "\n".join([v[0]["lead"] or ""] + [c["text"] for c in v]).strip() for k, v in out.items()}


def current_ids(paras):
    return {base_id(pid) for (pid, _), c in paras.items() if c["is_current"] and not c["deleted"]}


def pick_plain(paras, n, rnd):
    """rule paragraphs first, then one paragraph per section in turn, so every chapter gets some"""
    ids = current_ids(paras)
    used = {new for _, new in VERSION_PAIRS}
    picked = []
    for r in load_rules():
        p = base_id(r.source.para_id)
        if p not in used:
            used.add(p)
            picked.append(p)

    groups = defaultdict(list)
    for (pid, _), c in paras.items():
        ch = (c["chapter"] or "").lower()
        if not c["is_current"] or c["deleted"] or pid in used or pid != base_id(pid):
            continue
        if c["n_words"] < 18 or "annex" in pid:
            continue
        if any(o.startswith(pid + "-") for o in ids):   # only an opening line, the rule is in its sub-clauses
            continue
        if not c["section"] or any(w in ch for w in ("preliminary", "repeal", "other regulations")):
            continue
        # project finance and credit enhancement are not retail loans, one group each is enough
        far = next((w for w in ("project finance", "partial credit") if w in ch), None)
        groups[far or (c["short"], c["section"])].append(pid)
    names = sorted(groups, key=str)
    rnd.shuffle(names)
    for g in names:
        rnd.shuffle(groups[g])
    while len(picked) < n and any(groups.values()):
        for g in names:
            if groups[g] and len(picked) < n:
                picked.append(groups[g].pop())
    return picked[:n]


def overlap(question, text):
    """share of the question's words that are also in the paragraph. high = easy for keyword search"""
    q, t = set(tokenize(question)), set(tokenize(text))
    return round(len(q & t) / len(q), 2) if q else 0.0


def also_check(question, gold):
    # other paragraphs that may answer the question too. from both searches, so neither one is favoured
    from src.retrieval.hybrid import bm25_search, vector_search
    seen = []
    for hits in (vector_search(question, 5), bm25_search(question, 5)):
        for h in hits[:3]:
            p = base_id(h["para_id"])
            if p not in gold and p not in [s[0] for s in seen]:
                seen.append((p, h["text"].replace("\n", " ")[:110]))
    return "\n".join(f"{p}: {t}" for p, t in seen)



def job_prompt(kind, what, old, who, texts, cur):
    """prompt, answer shape and the source text of one question"""
    if kind == "unanswerable":
        return (f"Write one question that {who} would ask about: {what}\n\n"
                "At most 30 words, simple English. Do not answer it"), TopicQuestion, ""
    text = texts[(what, cur[what])]
    if kind == "plain":
        return (f"Write a question that {who} would ask and that this RBI text answers\n\n{RULES}"
                f"\n\nText:\n{text}"), TextQuestion, text
    ver, pid = old.split(":")
    old_text = texts[(pid, ver)]
    return COMPARE.format(who=who, rules=RULES, old=old_text, new=text), VersionQuestion, (text, old_text)


def everyday_rows(texts, cur):
    rows = []
    for q in yaml.safe_load(EVERYDAY.read_text()):
        ids = [] if q["paras"] == "none" else q["paras"]
        text = "\n\n".join(texts[(p, cur[p])] for p in ids)
        rows.append({"id": q["id"], "group": "everyday", "kind": "plain" if ids else "unanswerable",
                     "question": q["question"], "paras": ", ".join(ids) or "none",
                     "answer": q.get("answer", NO_ANSWER), "source_text": text})
    return rows


def prepare(role, limit, out):
    paras = load_paragraphs()
    texts = full_texts(paras)
    cur = {base_id(p): v for (p, v), c in paras.items() if c["is_current"] and not c["deleted"]}
    rnd = random.Random(SEED)
    jobs = [("plain", p, None) for p in pick_plain(paras, N_PLAIN, rnd)]
    jobs += [("version", new, old) for old, new in VERSION_PAIRS]
    jobs += [("unanswerable", t, None) for t in NO_ANSWER_TOPICS]
    if limit:     # a few of each kind, for a quick test
        kinds = ("plain", "version", "unanswerable")
        jobs = [j for k in kinds for j in [x for x in jobs if x[0] == k][:limit]]

    def one(i):
        kind, what, old = jobs[i]
        prompt, shape, text = job_prompt(kind, what, old, WHO[(i + 1) % len(WHO)], texts, cur)
        try:
            d = llm.call(role, prompt, data="public", system=SYSTEM, schema=shape)["parsed"]
        except llm.GuardError:
            raise
        except llm.LLMError as e:      # a busy server on one question should not stop the others
            print(f"T{i + 1:02d} failed: {str(e)[:120]!r}", flush=True)
            return None
        row = {"id": f"T{i + 1:02d}", "group": "from_text", "kind": kind, "question": d.question}
        if kind == "unanswerable":
            row.update(answer=NO_ANSWER, paras="none")
        else:
            row.update(answer=d.answer, paras=what, source_text=text)
        if kind == "version":
            row.update(label="citation_moved" if d.same_meaning else "answer_changed", old_paras=old,
                       old_answer=d.old_answer, notes=d.what_changed,
                       source_text=f"CURRENT\n{text[0]}\n\nOLD {old}\n{text[1]}")
        print(f"{row['id']} {kind:<12} {row['paras']:<14} {row['question']}", flush=True)
        return row

    # a few at a time: one answer takes 20 to 50 s, the rate limiter still keeps us under the free limits
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(one, range(len(jobs))))
    if None in rows:
        sys.exit(f"{rows.count(None)} of {len(rows)} questions are missing, nothing written. "
                 "run the same command again, finished ones come from the cache")
    rows += everyday_rows(texts, cur)[:limit or None]
    for row in rows:
        gold = split_ids(row["paras"])
        row["also_check"] = also_check(row["question"], gold)
        if gold:
            row["word_overlap"] = overlap(row["question"], "\n".join(texts[(p, cur[p])] for p in gold))

    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8-sig") as f:   # -sig: excel reads the rupee sign right
        w = csv.DictWriter(f, FIELDS, restval="")
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} questions -> {out}")



# ---- build

def split_ids(s):
    s = s.strip().strip("[]")
    return [] if s.lower() in ("", "none") else [x.strip() for x in re.split(r"[,;\s]+", s) if x.strip()]


def to_golden(row, known):
    """one checked golden item. raises with the question id if something is off"""
    qid = row["id"]
    unanswerable = row["paras"].strip().strip("[]").lower() == "none"
    ids = [base_id(p) for p in split_ids(row["paras"])]
    if not row["question"].strip() or not row["answer"].strip() and not unanswerable:
        raise ValueError(f"{qid}: question or answer is empty")
    if not ids and not unanswerable:
        raise ValueError(f"{qid}: no paragraph ids. write 'none' if the corpus can not answer it")
    bad = [p for p in ids if p not in known]
    if bad:
        raise ValueError(f"{qid}: {bad} not found in the current directions")
    has_old = row.get("old_paras") or row.get("label")
    kind = "unanswerable" if unanswerable else "version" if has_old else "plain"
    out = {"id": qid, "group": row["group"], "kind": kind, "question": row["question"].strip(), "paras": ids,
           "answer": row["answer"].strip() or NO_ANSWER}
    if kind == "version":
        if row["label"] not in ("citation_moved", "answer_changed"):
            raise ValueError(f"{qid}: label must be citation_moved or answer_changed")
        out.update(label=row["label"], old_paras=split_ids(row["old_paras"]),
                   old_answer=row.get("old_answer", "").strip())
    return out


def build(review):
    known = current_ids(load_paragraphs())
    items, errors, rejected = [], [], 0
    with open(review, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        try:
            d = r["decision"].strip().lower()
            if d not in ("accept", "edit", "reject"):
                raise ValueError(f"{r['id']}: decision is {d!r}, write accept, edit or reject")
            if d == "reject":
                rejected += 1
                continue
            items.append(to_golden(r, known))
        except ValueError as e:
            errors.append(str(e))
    ids = [x["id"] for x in items]
    errors += [f"{i}: id used twice" for i in {i for i in ids if ids.count(i) > 1}]
    return items, errors, rejected


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_golden(path=GOLDEN):
    if path == GOLDEN and file_hash(path) != HASH.read_text().strip():
        raise RuntimeError("golden_set.jsonl does not match its recorded hash, it was changed after freezing")
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["prepare", "build"])
    ap.add_argument("--role", default="draft", help="llm role from settings")
    ap.add_argument("--limit", type=int, default=0, help="only a few of each kind, for a test")
    ap.add_argument("--review", type=Path, default=REVIEW)
    ap.add_argument("--force", action="store_true", help="overwrite an existing output file")
    a = ap.parse_args()

    target = a.review if a.step == "prepare" else GOLDEN
    if target.exists() and not a.force:
        sys.exit(f"{target} exists already. --force overwrites it, and the review or frozen set is lost")
    if a.step == "prepare":
        prepare(a.role, a.limit, a.review)
        return
    items, errors, rejected = build(a.review)
    if errors:
        sys.exit("not written, fix these first:\n" + "\n".join(errors))
    GOLDEN.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in items))
    HASH.write_text(file_hash(GOLDEN) + "\n")
    for g in ("from_text", "everyday"):
        kinds = [x["kind"] for x in items if x["group"] == g]
        print(g, len(kinds), {k: kinds.count(k) for k in ("plain", "version", "unanswerable")})
    labels = [x["label"] for x in items if x["kind"] == "version"]
    print("version labels", {k: labels.count(k) for k in ("citation_moved", "answer_changed")})
    print("rejected", rejected)
    print("frozen, sha256", HASH.read_text().strip())


if __name__ == "__main__":
    main()
