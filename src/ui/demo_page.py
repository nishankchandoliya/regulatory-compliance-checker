"""The public demo: one html page with saved reports of synthetic documents. Nothing runs behind it, so it
needs no server, no key and no database

python -m src.ui.demo_page --save syn_001 syn_002     runs the checker on dev documents, saves reports/demo/
python -m src.ui.demo_page                            builds reports/demo/index.html from the saved reports
"""
import argparse
import csv
import json
from html import escape

from src.config import ROOT
from src.ui.highlight import COLOUR, page

DIR = ROOT / "reports" / "demo"
WORDS = {"violation": "Violation", "compliant": "Compliant",
         "not_enough_information": "Not enough information", None: "No decision"}
REPO = "https://github.com/nishankchandoliya/regulatory-compliance-checker"
KINDS = {"kfs": "Key Facts Statement", "sanction_letter": "Sanction letter",
         "loan_agreement": "Loan agreement"}
STYLE = """body{font:16px/1.5 system-ui,sans-serif;max-width:1200px;margin:0 auto;padding:16px;color:#1a1a1a;
background:#fff}section>div{display:grid;grid-template-columns:1fr 1fr;gap:24px}article{max-height:75vh;
overflow:auto;border:1px solid #ccc;padding:12px;font-size:14px;overflow-wrap:anywhere}
details{border-left:6px solid #ccc;
padding:4px 10px;margin:8px 0}summary{cursor:pointer}blockquote{margin:6px 0;padding-left:10px;
border-left:2px solid #999;white-space:pre-wrap;overflow-wrap:anywhere}
@media(max-width:800px){section>div{grid-template-columns:1fr}}"""


def finding(r):
    c = r["citation"]
    parts = [f"<p>{escape(r['error'] or r['reason'])}</p>"]
    if r["quote"]:
        parts.append(f"<p>From the document:</p><blockquote>{escape(r['quote'])}</blockquote>")
    if r["compared"]:
        lines = "\n".join(r["compared"])
        parts.append(f"<p>Compared with the loan record:</p><blockquote>{escape(lines)}</blockquote>")
    url = c["url"] if c["url"].startswith("https://") else ""
    link = escape(c["para_id"])
    if url:
        link = f'<a href="{escape(url)}" rel="noopener">{link}</a>'
    parts.append(f"<p>{escape(c['direction'])}, {link}, version {escape(c['version'])}</p>")
    is_open = " open" if r["decision"] == "violation" else ""
    colour, name = COLOUR.get(r["decision"], "#ccc"), escape(r["name"].replace("_", " "))
    return (f'<details style="border-color:{colour}"{is_open}><summary>{r["rule_id"]} {name}: '
            f'<b>{WORDS[r["decision"]]}</b></summary>{"".join(parts)}</details>')

def section(saved):
    rep = saved["report"]
    order = ["violation", None, "not_enough_information", "compliant"]
    shown = sorted((r for r in rep["results"] if r["decision"] != "not_applicable"),
                   key=lambda r: order.index(r["decision"]))
    n, v = rep["summary"], rep["versions"]
    title = f'{saved["doc_id"]}: {KINDS[rep["document"]["doc_type"]]}'
    return (f'<section id="{saved["doc_id"]}"><h2>{title}</h2>'
            f"<p>{n['violation']} violations, {n['compliant']} compliant, {n['not_enough_information']} "
            f"without enough information, {n['errors']} without a decision</p><div><div>"
            f"{''.join(map(finding, shown))}</div><article>"
            f"{page(saved['blocks'], rep['results'])}</article></div>"
            f"<p>Judge {escape(v['judge_model'])}, RBI texts of {escape(v['corpus_snapshot'])}, checked on "
            f"{escape(rep['created_at'][:10])}</p></section>")


def build(saved):
    nav = "".join(f'<li><a href="#{s["doc_id"]}">{s["doc_id"]}</a>: '
                  f'{KINDS[s["report"]["document"]["doc_type"]].lower()}, '
                  f'{s["report"]["summary"]["violation"]} violations</li>' for s in saved)
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>RBI compliance checker</title>'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><style>{STYLE}</style>'
            "</head><body><h1>RBI compliance checker</h1>"
            "<p>Saved reports for made up loan documents, no real person or "
            "lender is in here. The words behind a finding are marked in the text of the document. This page "
            f'does not check anything new, how to run the checker is in the <a href="{REPO}">README</a></p>'
            "<p>The checker was built with documents like these, so it looks better here than it is. On 210 "
            "new documents it found 363 of 375 violations and also raised 117 false alarms</p>"
            f"<ul>{nav}</ul>{''.join(map(section, saved))}<p>{escape(saved[0]['report']['disclaimer'])}</p>"
            "</body></html>")

def save(ids):
    from src.agent.graph import check
    from src.guardrails.injection import read_doc
    docs = {d["doc_id"]: d for d in csv.DictReader(open(ROOT / "eval" / "synth_docs.csv"))}
    for i in ids:
        d = docs[i]
        if d["split"] != "dev":
            raise SystemExit(f"{i} is a test document, take one from dev")
        rep, _ = check(ROOT / d["file"], int(d["loan_id"]), data="synthetic", doc_type=d["doc_type"])
        if not rep["complete"]:
            raise SystemExit(f"{i} has a rule without an answer, try again later")
        DIR.mkdir(parents=True, exist_ok=True)
        blocks = read_doc(ROOT / d["file"])["blocks"]
        (DIR / f"{i}.json").write_text(json.dumps({"doc_id": i, "report": rep, "blocks": blocks}, indent=1,
                                                  ensure_ascii=False))
        print(i, rep["summary"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--save", nargs="+", metavar="DOC")
    a = ap.parse_args()
    if a.save:
        save(a.save)
    saved = [json.loads(p.read_text()) for p in sorted(DIR.glob("*.json"))]
    if not saved:
        raise SystemExit("no saved reports yet, start with --save")
    (DIR / "index.html").write_text(build(saved))
    print(f"{len(saved)} documents in {(DIR / 'index.html').relative_to(ROOT)}")
