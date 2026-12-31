"""The steps of the graph in graph.py. Every step gets the state and returns only what it adds"""
import functools
import json
import re
import threading
from datetime import date
from typing import Literal

import psycopg
from pydantic import Field

from src.agent import extract as ex
from src.agent import llm, tracing
from src.agent.compare import LATER, facts_for, read_date, value_of, wrong_instalments
from src.agent.report import CATALOG, build_report
from src.agent.rules import DOC_TYPES, load_paragraphs, rules_for
from src.agent.schemas import Quote, Strict
from src.config import ROOT, database_url, settings
from src.db.loan_facts import load_loan
from src.guardrails.injection import read_doc

cfg = settings["agent"]
JUDGE = (ROOT / "src" / "agent" / "prompts" / "judge.txt").read_text()
SHORTER = "Quote one line only and keep the reason short"    # for an answer that was cut

NOTHING = "- not needed, this rule is only about the text of the document"

class Verdict(Strict):
    # the model writes in this order: first the evidence, then the reason and only then the decision
    quote: Quote
    reason: str = Field(max_length=600)
    decision: Literal["violation", "compliant", "not_enough_information"]
    para_id: str = Field(max_length=40)

def timed(name):
    """every node is one step of the trace, a rule check also has the id of its rule in the name"""
    def wrap(fn):
        @functools.wraps(fn)
        def inner(state):
            label = f"{name}:{state['rule'].id}" if "rule" in state else name
            with tracing.step(label) as seen:
                out = fn(state)
                if "findings" in out:
                    f = out["findings"][0]
                    seen["output"] = {k: f[k] for k in ("decision", "reason", "quote", "error")}
                return out
        return inner
    return wrap

# from here: one time per document


TITLES = {"kfs": r"key facts? statement", "sanction_letter": r"sanction letter",
          "loan_agreement": r"loan agreement|agreement for loan"}

def guess_type(blocks, raw=""):
    """the title that comes first near the start of the document. the parser can take a title for a page
    header and drop it, the plain text (raw) still has it"""
    top = re.sub(r"\s+", " ", raw[:1500] or " ".join(b["text"] for b in blocks)[:1500]).lower()
    found = [(m.start(), t) for t, pat in TITLES.items() if (m := re.search(pat, top))]
    return min(found)[1] if found else None

@timed("parse")
def parse(state):
    doc = read_doc(state["path"])       # without hidden words and instructions, see injection.py
    kind = state.get("doc_type") or guess_type(doc["blocks"], doc["raw"])
    if kind not in DOC_TYPES:
        raise ValueError(f"can not tell what kind of document this is, pass one of {', '.join(DOC_TYPES)}")
    return {"doc": doc, "doc_type": kind}


@timed("extract")
def extract(state):
    return {"ext": ex.extract(state["path"], data=state["data"], use_cache=state["use_cache"])}


@timed("load_loan_facts")
def load_loan_facts(state):
    #all sql of a check happens here, once. the rules get the result
    if state.get("loan_id") is None:
        return {"facts": None}
    with psycopg.connect(database_url(), connect_timeout=5) as conn:
        return {"facts": load_loan(conn, state["loan_id"])}


@timed("select_rules")
def select_rules(state):
    facts, ext = state["facts"], state["ext"]
    if facts:
        digital, day = facts["product"]["is_digital"], facts["sanction_date"]
    else:
        # no loan record: go by the document itself, a loan app or a cooling-off period means digital
        digital = state.get("digital")
        if digital is None:
            digital = bool(ext["fields"]["lsp_name"] or ext["fields"]["cooling_off"])
        dates = [read_date(value_of(ext, f)) for f in ("sanction_date", "document_date")]
        day = dates[0] or dates[1] or date.today()
    picked = rules_for(CATALOG.rules, state["doc_type"], digital, day)
    return {"rules": picked, "loan_is_digital": digital, "sanction_date": day}

# from here: one time per rule, these run next to each other

def tidy(line):
    """table row without the outer bars. an empty cell gets a word, on "|  |" gemma sometimes writes bars
    until the answer is cut"""
    if not line.startswith("|"):
        return line
    return " | ".join(c.strip() or "(empty)" for c in line.strip("| \n").split("|"))

def number_rows(doc):
    """table rows with a number in every cell but one, like the instalments of a repayment schedule"""
    out = []
    for b in doc["blocks"]:
        for line in b["text"].split("\n"):
            cells = line.strip("| \n").split("|")
            if len(cells) > 3 and sum(any(c.isdigit() for c in x) for x in cells) >= len(cells) - 1:
                out.append(line)
    return out


def lines_about(rule, doc, ext):
    """the part of the document this rule needs: quotes of its fields, then every line with one of its
    words. When there are too many, lines with the first words of look_for win: "default" is all over a loan
    agreement, "penal" is not"""
    # a short word has to stand alone, else "apr" is found in "april"
    words = [re.compile(rf"\b{re.escape(w)}" + (r"\b" if len(w) <= 3 else ""), re.I) for w in rule.look_for]
    found = []       # (rank, line), the lower the rank the more we want it
    for f in rule.doc_fields:
        if ext["fields"].get(f):
            found.append((-1, ext["fields"][f]["quote"]))
    for i, b in enumerate(doc["blocks"]):
        if ex.is_sample(doc["blocks"], i):
            continue
        for line in b["text"].split("\n"):
            hit = next(((n, m) for n, w in enumerate(words) if (m := w.search(line))), None)
            if not hit:
                continue
            rank, m = hit
            if len(line) > 700:      # a long paragraph is cut around the word
                line = "... " + line[max(0, m.start() - 300):m.start() + 400] + " ..."
            found.append((rank, line))

    lines = []
    for rank, line in found:
        short = ex.norm(line)       #a quote can have a bar more or less than the row
        if any(short in ex.norm(x) for _, x in lines):     # the quote of a field is mostly in a line
            continue
        # the other way round only the long one stays, else the model joins the short ones to one quote
        parts = [x for x in lines if ex.norm(x[1]) in short]
        lines = [x for x in lines if x not in parts]
        lines.append((min([rank, *(r for r, _ in parts)]), line))
    keep, size = set(), 0
    for i in sorted(range(len(lines)), key=lambda i: lines[i][0]):
        if size + len(lines[i][1]) <= cfg["max_line_chars"]:
            keep.add(i)
            size += len(lines[i][1])
    out = [tidy(line) for i, (_, line) in enumerate(lines) if i in keep]    # in document order
    if len(keep) < len(lines):
        out.append("(more lines with these words are left out here)")

    rows = ext.get("schedule") if "schedule" in rule.tools else None
    if rows:
        #a header alone looks like an empty table. the code compares every row, so one of them is enough here
        out += [tidy(x) for x in number_rows(doc) if rows[0]["amount"] in x][:1]
        if len(rows) > 1:
            out.append(f"({len(rows) - 1} more rows like this one)")
    return out

def judge_prompt(rule, para, state):
    lines = lines_about(rule, state["doc"], state["ext"])
    numbers = facts_for(rule, state["ext"], state["facts"])
    # the part before this (the system text) is the same for every rule, so a server can reuse it
    text = f"""Rule {rule.id} ({rule.name}): {rule.description}



RBI paragraph {rule.source.para_id}:
{para['text']}

Document type: {state['doc_type']}


Lines of the document:
<<<
{chr(10).join(lines) or '(the document says nothing with these words: ' + ', '.join(rule.look_for) + ')'}
>>>

Compared by our code:
{chr(10).join('- ' + n for n in numbers) or NOTHING}"""
    return text, numbers

#our own words between the lines of the document, a model copies them into its quote
NOTES = re.compile(r"\((empty|\d+ more rows like this one|more lines with these words are left out here)\)")

def clean_quote(q):
    # some answers put the quote in quotes, even ""
    return NOTES.sub("", q).strip('" \n').removeprefix("... ").removesuffix(" ...")

def compared_lines(rule, ext):
    """the words of the document that our code compared, all of them were found in the document before"""
    if "fees" in rule.tools:
        quotes = [f["quote"] for f in ext["fees"] if not LATER.search(f["name"])]
    else:
        quotes = [ext["fields"][f]["quote"] for f in rule.doc_fields if ext["fields"].get(f)]
    return "\n".join(dict.fromkeys(quotes))

def wrong_rows(rule, state):
    """rows of the repayment table with a wrong amount, as they stand in the document. the model likes to
    quote the usual instalment, which is right"""
    if "schedule" not in rule.tools or not rule.tolerance or state["facts"] is None:
        return []
    bad = [r for r, _ in wrong_instalments(rule, state["ext"]["schedule"], state["facts"])]
    out = []
    for line in number_rows(state["doc"]):
        cells = ex.cells(line)
        if any(str(r["instalment_no"]) in cells and any(r["amount"] in c for c in cells) for r in bad):
            out.append(clean_quote(tidy(line)))
    return out

def problem_with(v, rule, source):
    if v.para_id != rule.source.para_id:
        return f"para_id must be {rule.source.para_id}"
    # a quote may be several lines, then each of them has to be in the document
    if any(ex.norm(q) not in source for q in v.quote.split("\n") if q.strip()):
        return "the quote is not in the document. Copy it letter by letter from one line"
    if v.decision == "compliant" and not v.quote.strip():
        return "a compliant decision needs a quote from the document. Copy the one line that shows it best"
    return None

_paragraphs = {}
_lock = threading.Lock()

def paragraph(rule):
    #fetched by its id, no search: the catalog already knows the right paragraph
    with _lock:
        if not _paragraphs:
            _paragraphs.update(load_paragraphs())
    return _paragraphs[(rule.source.para_id, rule.source.version_tag)]

@timed("check_rule")
def check_rule(state):
    rule = state["rule"]
    para = paragraph(rule)
    out = {"rule_id": rule.id, "decision": None, "quote": "", "reason": "", "compared": [], "error": None,
           "model": None, "tokens_in": 0, "tokens_out": 0, "wait_s": 0.0, "model_s": 0.0}
    if rule.check_type == "cross_check" and state["facts"] is None:
        out.update(decision="not_enough_information", reason="there is no loan record to compare with")
        return {"findings": [out]}
    doc = state["doc"]
    if rule.check_type == "cross_check" and rule.tolerance and not lines_about(rule, doc, state["ext"]):
        #nothing to compare. that the value is missing is reported by the rule that asks for it (R12 -> R11)
        out.update(decision="not_enough_information", reason="the document does not show this value")
        return {"findings": [out]}

    prompt, out["compared"] = judge_prompt(rule, para, state)
    source = ex.norm(" ".join(b["text"] for b in doc["blocks"])) + "\n" + ex.norm(doc["raw"])
    ask, bad = prompt, None
    try:
        for _ in range(2):
            r = llm.call(state["judge"], ask, data=state["data"], system=JUDGE, schema=Verdict,
                         max_tokens=cfg["judge_max_tokens"], use_cache=state["use_cache"], shorter=SHORTER)
            out["model"] = llm.cfg["roles"][state["judge"]]["model"]
            for k in ("tokens_in", "tokens_out", "wait_s", "model_s"):
                out[k] += r[k]
            v = r["parsed"]
            v.quote = clean_quote(v.quote)
            if v.decision == "compliant" and not v.quote and rule.check_type == "cross_check":
                # when all values fit the model often finds nothing to quote. then the values are the proof
                v.quote = compared_lines(rule, state["ext"])
            bad = problem_with(v, rule, source)
            if not bad:
                break
            ask = (f"{prompt}\n\nYour last answer was:\n{json.dumps(v.model_dump())}\n\n"
                   f"Problem: {bad}\nAnswer again")
    except llm.GuardError:
        raise       # a wrong setting, not a bad answer: stop the whole check
    except llm.LLMError as e:
        out["error"] = str(e)[:300]      # no decision at all, never counted as one
        return {"findings": [out]}
    if bad:
        #an answer without real evidence is not a finding
        out["error"] = f"answer refused twice, {bad}"
        return {"findings": [out]}
    if v.decision == "violation" and (rows := wrong_rows(rule, state)) \
            and ex.norm(rows[0]) in source:
        v.quote = rows[0]
    out.update(decision=v.decision, quote=v.quote, reason=v.reason)
    return {"findings": [out]}

@timed("aggregate")
def aggregate(state):
    return {"report": build_report(state)}
