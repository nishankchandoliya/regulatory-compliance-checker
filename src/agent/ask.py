"""Answers a question about the RBI rules with the paragraphs it comes from, or about our loan data with sql

python -m src.agent.ask "how long is the cooling-off period of a digital loan?" --data public

The model may only use the five paragraphs the search found. Its answer counts when it cites at least one of
them and all of them are in force. Everything else ends in the same sentence: the rules do not answer this
"""
import argparse
import json
from typing import Annotated, Literal

from pydantic import Field

from src.agent import llm, tracing
from src.agent.schemas import Short, Strict
from src.config import ROOT, settings
from src.guardrails.citations import bad_citations, leaks
from src.guardrails.injection import ORDER, straight
from src.retrieval.hybrid import retrieve
from src.tools.text_to_sql import ask_db

cfg = settings["ask"]
SYSTEM = (ROOT / "src" / "agent" / "prompts" / "ask.txt").read_text()
NO_ANSWER = "The rules I have do not answer this"
NO_DATA = "The loan data I have does not answer this"


class Answer(Strict):
    kind: Literal["rules", "loan_data", "no_answer"]
    answer: str = Field(max_length=1200)
    citations: Annotated[list[Short], Field(max_length=5)]


def build_prompt(question, hits):
    paras = "\n\n".join(f"[{h['para_id']}] {h['passage']}" for h in hits)
    return f"RBI paragraphs:\n<<<\n{paras}\n>>>\n\nQuestion:\n<<<\n{question}\n>>>"

def problem_with(a, hits):
    if a.kind != "rules":
        return None
    if not a.answer.strip() or not a.citations:
        return "an answer needs a text and the id of at least one paragraph"
    if bad := bad_citations(a.citations, hits):
        return f"{', '.join(bad)} is not one of the paragraphs you got"
    return None

def cited(ids, hits):
    by_id = {h["para_id"]: h for h in hits}
    return [{"para_id": i, "version": by_id[i]["version_tag"], "title": by_id[i]["title"],
             "text": by_id[i]["text"]} for i in dict.fromkeys(ids)]


def from_data(question, data, small, use_cache):
    """our loan tables through the guarded sql tool. the rows are the answer, no model writes about them"""
    r = ask_db(question, role="sql_small" if small else "sql", data=data, use_cache=use_cache)
    if r["error"]:
        return {"kind": "no_answer", "answer": NO_DATA, "sql": r["sql"]}
    rows = [[v if isinstance(v, (int, float, str, bool,
                                 type(None))) else str(v) for v in row] for row in r["rows"]]
    more = ", only the first ones are shown" if r["truncated"] else ""
    return {"kind": "loan_data",
            "answer": f"{len(rows)} row{'s' * (len(rows) != 1)} from the loan data{more}",
            "sql": r["sql"], "columns": r["columns"], "rows": rows}

def answer(question, data, small, use_cache):
    nothing = {"kind": "no_answer", "answer": NO_ANSWER}
    if ORDER.search(straight(question)):          # an order to the model or sql that writes, no question
        return nothing
    question = question.replace("<<<", " ").replace(">>>", " ")
    with tracing.step("search"):
        hits = retrieve(question, k=cfg["passages"])["hits"]
    if not hits:
        return nothing
    prompt = build_prompt(question, hits)
    role, ask, bad = "ask_small" if small else "ask", prompt, None
    for _ in range(2):
        a = llm.call(role, ask, data=data, system=SYSTEM, schema=Answer, max_tokens=cfg["max_tokens"],
                     use_cache=use_cache)["parsed"]
        a.citations = [c.strip(" []") for c in a.citations]
        bad = problem_with(a, hits)
        if not bad:
            break
        last = json.dumps(a.model_dump())
        ask = f"{prompt}\n\nYour last answer was:\n{last}\n\nProblem: {bad}\nAnswer again"
    if a.kind == "loan_data":
        return from_data(question, data, small, use_cache)
    if bad or a.kind == "no_answer" or leaks(a.answer, SYSTEM):
        return nothing
    return {"kind": "rules", "answer": a.answer, "citations": cited(a.citations, hits)}


def ask(question, data="private", use_cache=True, trace_id=None):
    """a private question stays on this computer (local model), a public one may go to the free api"""
    small = data == "private"
    role = "ask_small" if small else "ask"
    empty = {"citations": [], "sql": None, "columns": [], "rows": []}
    with tracing.trace("ask", data, {"question": question}, trace_id) as (t, seen):
        out = {**empty, **answer(question, data, small, use_cache)}
        seen["output"] = {"kind": out["kind"], "citations": [c["para_id"] for c in out["citations"]]}
    return {"trace_id": t.id, "question": question, "model": llm.cfg["roles"][role]["model"], **out}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--data", choices=["synthetic", "public", "private"], default="private")
    a = ap.parse_args()
    r = ask(a.question, a.data)
    tracing.flush()
    print(r["answer"])
    for c in r["citations"]:
        print(f"  {c['para_id']} ({c['version']}) {c['title'] or ''}")
    if r["sql"]:
        print(r["sql"])
    for row in r["rows"]:
        print(*row, sep=" | ")
