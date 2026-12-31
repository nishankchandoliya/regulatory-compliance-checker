"""Three simpler systems to compare the agent with

  b0  regular expressions and the loan record, no model at all
  b1  one big prompt: the whole document, all rules, their RBI paragraphs, the raw loan record
  b2  one prompt for each rule with paragraphs from the search and the raw loan record, but nothing is
      calculated or compared for the model

All get the same document text and the same list of rules as the agent, so only the way of checking differs.
b1 and b2 also get the loan record: without it they could not do half of the rules and the comparison would
only show that. python -m eval.eval_checker --system b0 --set test
"""
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from typing import Literal

import psycopg
from pydantic import Field

from src.agent import extract as ex
from src.agent import llm
from src.agent.compare import facts_for, number, phone, value_of
from src.agent.nodes import SHORTER, Verdict, clean_quote, lines_about, number_rows, tidy
from src.agent.rules import CHUNKS_PATH, load_paragraphs, load_rules, rules_for
from src.agent.schemas import Quote, Strict
from src.config import ROOT, database_url, settings
from src.db.loan_facts import load_loan
from src.tools.dates import min_kfs_validity

PROMPTS = ROOT / "eval" / "prompts"
RULES = load_rules()

def start(doc):
    parsed = ex.parse_doc(ROOT / doc["file"])
    with psycopg.connect(database_url()) as conn:
        facts = load_loan(conn, int(doc["loan_id"]))
    rules = rules_for(RULES, doc["doc_type"], facts["product"]["is_digital"], facts["sanction_date"])
    return parsed, facts, rules

def row(rule_id, decision, quote="", reason="", para_id="", error=None):
    return dict(rule_id=rule_id, decision=decision, quote=quote, reason=reason, para_id=para_id, error=error)


#b0

V, C, N = "violation", "compliant", "not_enough_information"
MONEY = r"(?:rs\.?|₹|inr)\s*[\d,]+(?:\.\d+)?"

def first(lines, pattern, without=None):
    """first line that fits, or "" """
    for x in lines:
        if re.search(pattern, x, re.I) and not (without and re.search(without, x, re.I)):
            return x
    return ""


def shown(line, value, gap):
    """is this value printed in the line?"""
    nums = [number(n) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", line)]
    return any(abs(n - value) <= gap for n in nums)

def code_answers(doc, facts):
    """(decision, line) for every rule. written from RBI's wording and the usual words of real forms"""
    blocks = doc["blocks"]
    lines = [x for b in blocks for x in b["text"].split("\n")]
    text = " ".join(lines) + " " + doc["raw"]
    low = re.sub(r"\s+", " ", text.lower())
    table = ex.read_schedule(blocks)
    fees = ex.read_fee_table(blocks)
    rules = {r.id: r for r in RULES}
    out = {}

    valid = first(lines, r"\bvalid")
    days = re.search(r"(\d+)\s+working days?", valid, re.I)
    need = min_kfs_validity(facts["tenure_months"] * 30)
    out["R01"] = (C if days and int(days[1]) >= need else V, valid)

    apr_line = first(lines, r"\bAPR\b.*\d\s*%|annual percentage rate.*\d\s*%")
    apr = re.search(r"([\d.]+)\s*%", apr_line)
    out["R02"] = (C if apr and "net disbursed" in low else V, apr_line)
    ext = {"fields": {"apr": {"value": apr[1], "quote": apr_line}} if apr else {}, "fees": fees,
           "schedule": [r.model_dump() for r in table]}
    if value_of(ext, "apr"):
        bad = facts_for(rules["R03"], ext, facts)[-1].endswith("too big")
        out["R03"] = (V if bad else C, apr_line)
    else:
        out["R03"] = (N, "")

    head = first(lines, r"instal\w* no|due date.*(principal|interest)")
    whole = len(table) == facts["tenure_months"] and all(r.due_date for r in table)
    out["R04"] = (C if whole else V, head)
    if table:
        said = facts_for(rules["R05"], ext, facts)
        bad = next((int(m[1]) for s in said if (m := re.match(r"instalment (\d+): document", s))), None)
        missing = "missing in the table" in " ".join(said)
        out["R05"] = (V if bad or missing else C, first(lines, rf"^\|\s*{bad}\s*\|.*\|.*\|") if bad else head)
    else:
        out["R05"] = (N, "")


    own = dict(charge_name="Processing fee", amount=facts["processing_fee"], payee="nbfc")
    charges = [c for c in [own, *facts["charges"]] if c["amount"] > 0]
    of = {c["charge_name"]: first(lines, re.escape(c["charge_name"]) + ".*" + MONEY) for c in charges}
    wrong = [n for c in charges if (n := c["charge_name"]) and of[n] and not shown(of[n], c["amount"], 1)]
    names = {ex.norm(c["charge_name"]) for c in charges}
    extra = [f["quote"] for f in fees if ex.norm(f["name"]) not in names]
    bad_fees = [of[n] for n in wrong] + extra
    out["R06"] = (V, bad_fees[0]) if bad_fees else (C, of.get("Processing fee", ""))
    third = {ex.norm(c["charge_name"]) for c in charges if c["payee"] == "third_party"}
    mixed = [f["quote"] for f in fees if f["payee"] == "lender" and ex.norm(f["name"]) in third]
    out["R07"] = (V if mixed or not re.search("third.party", low) else C, mixed[0] if mixed else "")
    out["R08"] = (V if any(n.lower() not in low for n in of) else C, "")


    late = r"penal|late payment|delayed payment|overdue"
    amount = rf"\d\s*%|{MONEY}"
    penal = first(lines, rf"({late}).*({amount})|({amount}).*({late})") or first(lines, late)
    out["R09"] = (C if re.search(amount, penal, re.I) else V, penal)
    extra_interest = first(lines, r"penal interest|additional interest|over and above the")
    out["R10"] = (V, extra_interest) if extra_interest else (C if out["R09"][0] == C else N, penal)

    cool = first(lines, r"cooling.?off|look.?up period")
    days = re.search(r"(\d+)\s*days?", cool, re.I)
    out["R11"] = (C if days and int(days[1]) >= 1 else V, cool)
    same_days = days and int(days[1]) == facts["product"]["cooling_off_days"]
    out["R12"] = (N, "") if not days else (C if same_days else V, cool)

    who = first(lines, r"grievance|nodal|complaint")
    mail, tel = re.search(r"\S+@\S+", text), re.search(r"\b1800[\s-]?\d{3}[\s-]?\d{4}\b|\b[6-9]\d{9}\b", text)
    out["R13"] = (C if mail and tel else V, who)
    right = tel and phone(tel[0]) == phone(facts["lender"]["grievance_phone"]) \
        and facts["lender"]["grievance_email"] in low
    out["R14"] = (N, "") if not (mail and tel) else (C if right else V, who)
    out["R15"] = (C if facts["lender"]["name"].lower() in low else V, "")
    no = first(lines, r"(proposal|account|application|reference)\b.*(no\b|no\.|number).*\d{4}")
    out["R16"] = (C if no else V, no)
    ack = first(lines, r"understood")
    out["R17"] = (C if ack else V, ack)


    close = first(lines, r"foreclos|pre-?pay|pre-?clos|part payment", without=r"cooling|look.?up")
    out["R18"] = (C if close else V, close)
    floating = first(lines, r"\bfloating\b")
    charged = floating and re.search(rf"({amount})", close, re.I)
    out["R19"] = out["R20"] = (V if charged else C, close if charged else floating or first(lines, "fixed"))

    size = first(lines, rf"(loan amount|sanctioned|loan of|lends).*{MONEY}")
    rate = first(lines, r"interest.*\d\s*%.*(p\.a|per annum|year|annual)", without="penal|additional|late")
    term = first(lines, r"(tenure|term|repaid over|runs for).*\d+ months")
    same = {"size": shown(size, facts["principal"], 1), "rate": shown(rate, facts["annual_rate"], 0.01),
            "term": shown(term, facts["tenure_months"], 0)}
    line = {"size": size, "rate": rate, "term": term}
    bad = [k for k in same if line[k] and not same[k]]
    out["R21"] = (V, line[bad[0]]) if bad else (C if size and rate and term else N, size)
    out["R22"] = (C if size and rate else V, rate)
    bad = [k for k in ("size", "rate") if line[k] and not same[k]]
    out["R23"] = (V, line[bad[0]]) if bad else (C if size and rate else N, size)


    box = first(lines, r"(annex|summary box|schedule|part of this agreement).*(key facts?|kfs)|"
                       r"(key facts?|kfs).*(annex|summary box|part of this agreement)")
    out["R24"] = (C if box else V, box)
    ahead = first(lines, r"prospective")
    out["R25"] = (C if ahead and "retrospective" not in low else V, ahead or first(lines, "retrospective"))
    return out

def check_b0(doc, judge=None):
    parsed, facts, rules = start(doc)
    said = code_answers(parsed, facts)
    return [row(r.id, said[r.id][0], said[r.id][1], para_id=r.source.para_id) for r in rules], []



#b1 and b2

class One(Strict):
    rule_id: str = Field(max_length=4)
    quote: Quote
    reason: str = Field(max_length=300)
    decision: Literal["violation", "compliant", "not_enough_information"]
    para_id: str = Field(max_length=40)

class Many(Strict):
    results: list[One]      # gemini refuses a schema with a max length here


def record(facts, schedule=True):
    """the loan record as plain text, nothing is added up or compared"""
    p, le = facts["product"], facts["lender"]
    out = [f"lender: {le['name']}", f"grievance officer: {le['grievance_officer']}, {le['grievance_phone']}, "
           f"{le['grievance_email']}", f"product: {p['name']}, digital: {'yes' if p['is_digital'] else 'no'}",
           f"cooling-off days: {p['cooling_off_days']}", f"lending service provider: {p['lsp_name']}",
           f"principal: {facts['principal']}", f"yearly interest rate: {facts['annual_rate']}",
           f"tenure in months: {facts['tenure_months']}", f"sanctioned on: {facts['sanction_date']}",
           f"processing fee: {facts['processing_fee']} (paid to nbfc)"]
    out += [f"charge: {c['charge_name']} {c['amount']} (paid to {c['payee']})" for c in facts["charges"]]
    if schedule:
        out.append("instalments (number, due date, amount): " + "; ".join(
            f"{r['instalment_no']}, {r['due_date']}, {r['amount']}" for r in facts["schedule"]))
    return "\n".join(out)

UNIT = {"apr_pp": "percentage points", "inr": "rupee"}

def asks(rule):
    # the allowed difference belongs to the rule, so both prompts have it. it is not a calculation
    t = rule.tolerance
    more = f" (allowed difference: {t.value:g} {UNIT[t.kind]})" if t and t.value else ""
    return f"{rule.id}: {rule.description}{more}"


def b1_prompt(doc, parsed, facts, rules):
    paras = load_paragraphs()
    need = sorted({(r.source.para_id, r.source.version_tag) for r in rules})
    parts = ["RBI paragraphs:", *(f"[{k[0]}] {paras[k]['text']}" for k in need), "", "Rules:"]
    parts += [asks(r) for r in rules]
    text = "\n\n".join("\n".join(map(tidy, b["text"].split("\n"))) for b in parsed["blocks"])
    parts += ["", f"Document type: {doc['doc_type']}", "Document:", "<<<", text, ">>>", "",
              "Loan record:", record(facts)]
    return "\n".join(parts)

def check_b1(doc, judge="judge"):
    parsed, facts, rules = start(doc)
    prompt = b1_prompt(doc, parsed, facts, rules)
    try:
        r = llm.call(judge, prompt, data="synthetic", system=(PROMPTS / "b1.txt").read_text(), schema=Many,
                     max_tokens=settings["agent"]["b1_max_tokens"], shorter=SHORTER)
        got = {x.rule_id: x for x in r["parsed"].results}
    except llm.GuardError as e:
        # too long for one call. that is a limit of this system, so it counts as no decision
        return [row(r.id, None, error=f"invalid json twice or too long: {e}") for r in rules], []
    except llm.LLMError as e:
        return [row(r.id, None, error=str(e)[:300]) for r in rules], []
    out = []
    for r in rules:
        x = got.get(r.id)
        out.append(row(r.id, x.decision, clean_quote(x.quote), x.reason, x.para_id) if x
                   else row(r.id, None, error="invalid json twice: this rule was left out"))
    return out, []


@lru_cache(maxsize=None)
def found():
    """the 5 best paragraphs for every rule. the search is the same for each document, so it runs once and is
    saved. its two models need 1.5 GB of memory, too much for a run of many hours"""
    both = CHUNKS_PATH.read_bytes() + (ROOT / "configs" / "rules.yaml").read_bytes()
    path = ROOT / "data" / "processed" / "runs" / f"b2_found_{hashlib.sha256(both).hexdigest()[:8]}.json"
    if not path.exists():
        from src.retrieval.hybrid import retrieve
        hits = {r.id: retrieve("", rule=r)["hits"] for r in RULES}
        path.parent.mkdir(parents=True, exist_ok=True)     #not there on a fresh clone
        path.write_text(json.dumps({i: [(h["para_id"], h["text"]) for h in x] for i, x in hits.items()}))
    return json.loads(path.read_text())

def b2_prompt(rule, doc, parsed, facts, ext):
    lines = lines_about(rule, parsed, {"fields": ext["fields"]})
    if "schedule" in rule.tools:
        lines += [tidy(x) for x in number_rows(parsed)]     # no code compares them here, so all are needed
    paras = "\n\n".join(f"[{i}] {t}" for i, t in found()[rule.id])
    facts_text = record(facts, schedule=bool({"apr", "schedule"} & set(rule.tools)))
    nothing = "(the document says nothing with these words: " + ", ".join(rule.look_for) + ")"
    return "\n\n".join([f"Rule {asks(rule)}", f"RBI paragraphs:\n{paras}",
                        f"Document type: {doc['doc_type']}",
                        "Lines of the document:\n<<<\n" + ("\n".join(lines) or nothing) + "\n>>>",
                        f"Loan record:\n{facts_text}"])

def check_b2(doc, judge="judge"):
    parsed, facts, rules = start(doc)
    system = (PROMPTS / "b2.txt").read_text()
    ext = ex.extract(ROOT / doc["file"], data="synthetic")     #only to pick the same lines as the agent

    def one(rule):
        try:
            prompt = b2_prompt(rule, doc, parsed, facts, ext)
            v = llm.call(judge, prompt, data="synthetic", system=system, schema=Verdict,
                         max_tokens=settings["agent"]["judge_max_tokens"], shorter=SHORTER)["parsed"]
            return row(rule.id, v.decision, clean_quote(v.quote), v.reason, v.para_id)
        except llm.LLMError as e:
            return row(rule.id, None, error=str(e)[:300])

    with ThreadPoolExecutor(settings["agent"]["concurrency"]) as pool:
        return list(pool.map(one, rules)), []
