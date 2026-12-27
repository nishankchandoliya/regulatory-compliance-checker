"""300 synthetic loan documents with a label for every rule, split into dev and test

python -m synth.make_dataset            documents in data/synth/, labels and list in eval/, rows in the db
python -m synth.make_dataset --html     without the pdf files (no browser needed)

Dev and test never share a template or a lender. Same seed, same database: same documents
"""
import argparse
import csv
import hashlib
import json
import random
from collections import Counter
from datetime import date

import psycopg

from src.agent.rules import applies, load_rules
from src.config import ROOT, database_url, settings
from src.db.loan_facts import load_loan
from synth.inject_violations import GROUP, base_doc, can_hide, inject, labels, problems
from synth.render import marked, to_html

cfg = settings["synth_docs"]
OUT = ROOT / "data" / "synth"
LABELS = ROOT / "eval" / "synth_labels.jsonl"
LIST = ROOT / "eval" / "synth_docs.csv"
KINDS = ("kfs", "sanction_letter", "loan_agreement")
COLUMNS = ["doc_id", "split", "doc_type", "template", "loan_id", "lender_id", "file", "sha256", "html_sha256"]

# plan: which document breaks which rules



def fits(rule, have, kind):
    """can this rule be broken in a document that breaks the rules in have already?"""
    if len(have) >= cfg["max_violations"] or kind not in rule.applies_to.doc_types:
        return False
    if GROUP[rule.id] in {GROUP[h.id] for h in have}:
        return False
    #one loan has to fit all of them, so the dates of the rules must overlap
    start = max([r.applies_to.sanctioned_from or date.min for r in [*have, rule]])
    end = min([r.applies_to.sanctioned_to or date.max for r in [*have, rule]])
    return start <= end

def plan(rules, split, rng):
    """[(kind, [rules to break])]. every rule gets its number of mistakes, spread as evenly as possible"""
    want = cfg["positives"][split]
    docs = []
    for kind in KINDS:
        n = cfg["documents"][split][kind]
        docs += [(kind, []) for _ in range(round(n * cfg["violating_share"]))]
    jobs = [r for r in rules for _ in range(want)]
    rng.shuffle(jobs)
    # rules with few places to go are given out first
    jobs.sort(key=lambda r: (len(r.applies_to.doc_types), not r.applies_to.digital_only))
    for r in jobs:
        free = [d for d in docs if fits(r, d[1], d[0])]
        if not free:
            raise SystemExit(f"{split}: no document left for {r.id}, change synth_docs in settings.yaml")
        low = min(len(d[1]) for d in free)
        rng.choice([d for d in free if len(d[1]) == low])[1].append(r)
    for kind in KINDS:
        docs += [(kind, []) for _ in range(cfg["documents"][split][kind] - sum(d[0] == kind for d in docs))]
    rng.shuffle(docs)
    return docs


def loan_fits(facts, kind, broken):
    digital, day = facts["product"]["is_digital"], facts["sanction_date"]
    if not all(applies(r, kind, digital, day) for r in broken):
        return False
    return can_hide(facts) or not any(r.id == "R08" for r in broken)

# build

def split_lenders(conn, rng):
    ids = [r[0] for r in conn.execute("SELECT lender_id FROM lenders ORDER BY lender_id")]
    rng.shuffle(ids)
    n = cfg["dev_lenders"]
    return {"dev": sorted(ids[:n]), "test": sorted(ids[n:])}

LOANS = """SELECT loan_id, p.lender_id, sanction_date FROM loans JOIN products p USING (product_id)
WHERE p.lender_id = ANY(%s) ORDER BY loan_id"""


def make_docs(conn, rules, seed):
    """yields (row for the list, html, labels) for all documents, dev first"""
    rng = random.Random(seed)
    names = dict(conn.execute("SELECT lender_id, name FROM lenders").fetchall())
    number = 0
    for split, lender_ids in split_lenders(conn, rng).items():
        loans = conn.execute(LOANS, (lender_ids,)).fetchall()
        # most rules start on 1 Oct 2024. older loans stay in, but only a few
        loans = [x[:2] for x in loans if x[2] >= date(2024, 10, 1) or rng.random() < cfg["keep_old_loans"]]
        rng.shuffle(loans)
        others = [names[i] for i in lender_ids]
        turn = Counter()
        for kind, broken in plan(rules, split, rng):
            broken = sorted(broken, key=lambda r: r.id)
            for i, (loan_id, _) in enumerate(loans):
                facts = load_loan(conn, loan_id)
                if loan_fits(facts, kind, broken):
                    lender_id = loans.pop(i)[1]         # one document per loan
                    break
            else:
                raise SystemExit(f"{split}: no loan fits {[r.id for r in broken]}")
            choices = cfg["templates"][split][kind]
            template = choices[turn[kind] % len(choices)]
            turn[kind] += 1

            f, d = base_doc(facts, template, rng, floating=rng.random() < cfg["floating_share"])
            done = {}
            for r in broken:
                f, mistake, places = inject(r.id, f, d, rng, facts, others)
                done[r.id] = (mistake, places)
            bad = problems(template, d, facts, f)
            if bad:
                raise SystemExit(f"loan {loan_id}: {bad}")
            html = to_html(template, f, d)
            marks = marked(html)
            for rid, (mistake, places) in done.items():
                gone = [p for p in places if p not in marks]
                if gone:
                    raise SystemExit(f"loan {loan_id} {rid} {mistake}: {gone} is not in the document")
            number += 1
            row = dict(doc_id=f"syn_{number:03d}", split=split, doc_type=kind, template=template,
                       loan_id=loan_id, lender_id=lender_id,
                       html_sha256=hashlib.sha256(html.encode()).hexdigest())
            yield row, html, labels(rules, facts, kind, d, done, marks)

def count_table(rows, labs):
    split = {r["doc_id"]: r["split"] for r in rows}
    n = Counter((split[x["doc_id"]], x["rule_id"], x["decision"]) for x in labs)
    heads = [f"{s} {d}" for s in ("dev", "test") for d in ("viol", "ok", "nei")]
    print(f"{'rule':<6}" + "".join(f"{h:>20}" for h in heads))
    for r in sorted({x["rule_id"] for x in labs}):
        print(f"{r:<6}" + "".join(f"{n[s, r, d]:>20}" for s in ("dev", "test")
                                  for d in ("violation", "compliant", "not_enough_information")))
    for s in ("dev", "test"):
        ids = {r["doc_id"] for r in rows if r["split"] == s}
        bad = {x["doc_id"] for x in labs if x["decision"] == "violation"} & ids
        print(f"{s}: {len(ids)} documents, {len(ids) - len(bad)} without a violation, "
              f"{sum(x['decision'] == 'violation' and x['doc_id'] in ids for x in labs)} violations, "
              f"{sum(x['doc_id'] in ids for x in labs)} labels")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", action="store_true", help="html files only")
    a = ap.parse_args()
    folder = OUT / "html"
    folder.mkdir(parents=True, exist_ok=True)
    rows, labs = [], []
    with psycopg.connect(database_url()) as conn:
        for row, html, lab in make_docs(conn, load_rules(), cfg["seed"]):
            (folder / f"{row['doc_id']}.html").write_text(html)
            rows.append(row)
            labs += [{"doc_id": row["doc_id"], **x} for x in lab]
        for r in rows:
            r["file"], r["sha256"] = f"data/synth/html/{r['doc_id']}.html", r["html_sha256"]
        if not a.html:
            from synth.pdf import make_pdfs
            make_pdfs(rows, OUT)
        with conn.cursor() as cur:
            cur.execute("DELETE FROM documents WHERE doc_id LIKE 'syn_%'")
            cur.executemany("INSERT INTO documents (doc_id, loan_id, doc_type, file_path) "
                            "VALUES (%(doc_id)s, %(loan_id)s, %(doc_type)s, %(file)s)", rows)
    LABELS.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in labs))
    with open(LIST, "w", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    count_table(rows, labs)
    frozen = (ROOT / "reports" / "frozen.md").read_text()
    for p in (LABELS, LIST):     # the list has the hash of every pdf, so this covers the documents too
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        print(f"{p.name}: {'same as the frozen one' if sha in frozen else 'NOT the frozen one'}")


if __name__ == "__main__":
    main()
