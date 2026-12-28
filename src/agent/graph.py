"""The agent as a graph

  parse -> extract -> load_loan_facts -> select_rules -> check_rule (one branch per rule) -> aggregate



Parsing, extraction and the sql lookups run once. Then every rule that applies gets its own branch and
at most agent.concurrency of them run at the same time
"""
from operator import add
from pathlib import Path
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from src.agent import llm, nodes, tracing
from src.config import settings


class State(TypedDict, total=False):
    # what the caller gives
    path: str
    loan_id: int | None
    doc_type: str
    digital: bool | None      # only for documents without a loan record
    data: str                 # synthetic, public or private, see llm.py
    judge: str                #role in settings.yaml
    use_cache: bool
    # what the steps add
    doc: dict
    ext: dict
    facts: Any
    rules: list
    loan_is_digital: bool
    sanction_date: Any
    findings: Annotated[list, add]    # parallel branches all write here, add joins their lists
    report: dict

SHARED = ("doc", "doc_type", "ext", "facts", "data", "judge", "use_cache")


def fan_out(state):
    if not state["rules"]:
        return "aggregate"
    same = {k: state[k] for k in SHARED}
    return [Send("check_rule", {**same, "rule": r}) for r in state["rules"]]


def build():
    g = StateGraph(State)
    for name in ("parse", "extract", "load_loan_facts", "select_rules", "check_rule", "aggregate"):
        g.add_node(name, getattr(nodes, name))
    g.add_edge(START, "parse")
    g.add_edge("parse", "extract")
    g.add_edge("extract", "load_loan_facts")
    g.add_edge("load_loan_facts", "select_rules")
    g.add_conditional_edges("select_rules", fan_out, ["check_rule", "aggregate"])
    g.add_edge("check_rule", "aggregate")      # waits until all branches are done
    g.add_edge("aggregate", END)
    return g.compile()

def check(path, loan_id=None, data="private", doc_type=None, digital=None, judge="judge", use_cache=True,
          trace_id=None):
    """returns (report, steps), steps is the list from tracing.py. data is private unless the caller says
    otherwise, so a real document can not go to the free api by accident"""
    llm.check_data(llm.cfg["roles"][judge]["provider"], data)     # fail now, not after minutes of reading
    start = {"path": str(path), "loan_id": loan_id, "data": data, "digital": digital, "judge": judge,
             "use_cache": use_cache, "findings": []}
    if doc_type:
        start["doc_type"] = doc_type
    name = Path(path).name
    with tracing.trace("check", data, {"file": name, "loan_id": loan_id, "judge": judge},
                       trace_id) as (t, seen):
        end = build().invoke(start, {"max_concurrency": settings["agent"]["concurrency"]})
        seen["output"] = end["report"]["summary"]
    # the id is in the report, so the trace of a report can be found again
    return {"trace_id": t.id, **end["report"]}, t.steps
