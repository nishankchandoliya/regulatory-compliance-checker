"""Puts the findings into one JSON report. Every report says which rules, texts, settings and models
made it, so two reports can be compared later"""
import hashlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from src.agent import llm
from src.agent.rules import RULES_PATH, load_catalog, load_paragraphs
from src.config import ROOT, SETTINGS_PATH
from src.guardrails import citations

PROMPTS = ROOT / "src" / "agent" / "prompts"
DECISIONS = ("violation", "compliant", "not_enough_information", "not_applicable")

def config_hash():
    # settings, rules and prompts: everything outside the code that can change an answer
    files = [SETTINGS_PATH, RULES_PATH, *sorted(PROMPTS.glob("*.txt"))]
    h = hashlib.sha256()
    for f in files:
        h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()[:12]

# both are taken once at the start. a run of several hours keeps the rules it began with, even if somebody
# edits the file meanwhile
CONFIG = config_hash()
CATALOG = load_catalog()

def build_report(state):
    paras = load_paragraphs()
    found = {f["rule_id"]: f for f in state["findings"]}
    source = citations.doc_source(state["doc"])
    results = []
    for r in CATALOG.rules:
        para = paras[(r.source.para_id, r.source.version_tag)]
        row = {"rule_id": r.id, "name": r.name, "severity": r.severity,
               "decision": "not_applicable", "reason": "", "quote": "", "compared": [], "error": None,
               "citation": {"para_id": r.source.para_id, "version": r.source.version_tag,
                            "direction": para["direction"], "url": para["source_url"],
                            "text": para["text"]}}
        f = found.get(r.id)
        if f:
            row.update({k: f[k] for k in ("decision", "reason", "quote", "compared", "error")})
        if bad := citations.problem(row, para, source):
            row.update(decision=None, error=f"dropped by the citation check: {bad}")
        results.append(row)

    ext = state["ext"]
    count = Counter(x["decision"] for x in results if x["decision"])
    roles = llm.cfg["roles"]
    return {
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "document": {"file": Path(state["path"]).name, "sha256": state["doc"]["sha256"],
                     "doc_type": state["doc_type"], "loan_id": state.get("loan_id"),
                     "digital": state["loan_is_digital"], "sanction_date": str(state["sanction_date"])},
        "versions": {"corpus_snapshot": str(CATALOG.corpus_snapshot), "rule_catalog": CATALOG.catalog_version,
                     "config": CONFIG, "extract_model": roles["extract"]["model"],
                     "judge_model": roles[state["judge"]]["model"]},
        # false when a model call failed: then the report says nothing about that rule
        "complete": not ext["errors"] and all(x["error"] is None for x in results),
        "summary": {**{d: count[d] for d in DECISIONS}, "errors": sum(bool(x["error"]) for x in results)},
        "results": results,
        "fields": {k: v and v["value"] for k, v in ext["fields"].items()},
        "extract_errors": ext["errors"],
        # text that was meant for the checker and not for the borrower. a reason to look at the document
        # closely
        "flags": state["doc"].get("flags", []),
        "disclaimer": "Automatic check, not legal advice. A person has to look at every result",
    }
