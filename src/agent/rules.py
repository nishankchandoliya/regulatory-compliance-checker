"""Rule catalog: loads configs/rules.yaml and checks its shape with pydantic

The agent gets the rules from here. Each rule names its source paragraph, so a
check can fetch that exact paragraph instead of searching for it
"""
import json
import re
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from src.agent.schemas import FIELDS
from src.config import ROOT

RULES_PATH = ROOT / "configs" / "rules.yaml"
CHUNKS_PATH = ROOT / "data" / "processed" / "chunks.jsonl"

DOC_TYPES = ("kfs", "sanction_letter", "loan_agreement")  # same list as documents.doc_type in schema.sql
TOOLS = ("loan_facts", "apr", "dates", "fees", "schedule")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")   #a typo in a yaml key is an error, not a silent default


class Source(Strict):
    direction: Literal["RBC", "CF"]
    para_id: str
    version_tag: str

    @model_validator(mode="after")
    def same_direction(self):
        # RBC-29-3 must come from an RBC_... version, not CF_...
        d = self.direction
        if not self.para_id.startswith(d + "-") or not self.version_tag.startswith(d + "_"):
            raise ValueError(f"{self.para_id} / {self.version_tag} do not belong to {self.direction}")
        return self


class AppliesTo(Strict):
    doc_types: list[Literal[DOC_TYPES]]
    digital_only: bool
    sanctioned_from: date | None
    sanctioned_to: date | None = None


class Tolerance(Strict):
    kind: Literal["apr_pp", "inr", "days", "exact", "per_field"]
    value: float
    fields: dict[Literal[tuple(FIELDS)], float] = {}     # only for per_field
    add_rounding_band: bool = False
    reason: str


class Rule(Strict):
    id: str
    name: str
    source: Source
    anchor: str
    applies_to: AppliesTo
    check_type: Literal["text", "number", "cross_check"]
    description: str
    tools: list[Literal[TOOLS]]
    doc_fields: list[Literal[tuple(FIELDS)]]
    look_for: list[str]
    tolerance: Tolerance | None
    severity: Literal["high", "medium", "low"]
    verified: date | None = None   # date both of us read the paragraph and agreed with the rule

    @field_validator("id")
    @classmethod
    def id_shape(cls, v):
        if not re.fullmatch(r"R\d{2}", v):
            raise ValueError(f"rule id {v} should look like R01")
        return v

    @model_validator(mode="after")
    def tolerance_fits(self):
        if self.check_type == "text" and self.tolerance is not None:
            raise ValueError(f"{self.id}: a text rule has nothing to measure, drop the tolerance")
        if self.check_type == "cross_check" and "loan_facts" not in self.tools:
            raise ValueError(f"{self.id}: cross_check needs the loan_facts tool")
        return self



class Catalog(Strict):
    catalog_version: int
    corpus_snapshot: date
    rules: list[Rule]

    @model_validator(mode="after")
    def unique(self):
        for key in ("id", "name"):
            vals = [getattr(r, key) for r in self.rules]
            dup = {v for v in vals if vals.count(v) > 1}
            if dup:
                raise ValueError(f"duplicate rule {key}: {sorted(dup)}")
        return self


def load_catalog(path=RULES_PATH):
    with open(path) as f:
        return Catalog.model_validate(yaml.safe_load(f))

def load_rules(path=RULES_PATH):
    return load_catalog(path).rules



def applies(rule, doc_type, is_digital, sanction_date):
    """True if the rule should be checked on this document. False = not applicable"""
    a = rule.applies_to
    if doc_type not in a.doc_types:
        return False
    if a.digital_only and not is_digital:
        return False
    if a.sanctioned_from and sanction_date < a.sanctioned_from:
        return False
    if a.sanctioned_to and sanction_date > a.sanctioned_to:
        return False
    return True


def rules_for(rules, doc_type, is_digital, sanction_date):
    return [r for r in rules if applies(r, doc_type, is_digital, sanction_date)]


QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})


def squash(text):
    # pdf and html text has line breaks and double spaces in odd places, compare on single spaces.
    # quotes too: RBC 28 Nov 2025 writes 'penal interest' with straight quotes, later versions curly
    return re.sub(r"\s+", " ", text.translate(QUOTES)).strip()


def load_paragraphs(path=CHUNKS_PATH):
    """(para_id, version_tag) -> chunk dict"""
    out = {}
    with open(Path(path)) as f:
        for line in f:
            c = json.loads(line)
            out[(c["para_id"], c["version_tag"])] = c
    return out


def source_text(rule, paragraphs):
    c = paragraphs.get((rule.source.para_id, rule.source.version_tag))
    if c is None:
        raise KeyError(f"{rule.id}: {rule.source.para_id} not found in {rule.source.version_tag}")
    return c["text"]


REPORT_PATH = ROOT / "reports" / "rule_sources.md"


def write_report(rules, paragraphs, path=REPORT_PATH, max_chars=1500):
    """one section per rule: the quote, the paragraph and in which versions the quote is found"""
    lines = ["# Rule sources", "",
             "Every rule in `configs/rules.yaml` next to the paragraph it comes from. "
             "The anchor quote is checked by `tests/test_rules.py`. "
             "The meaning (does the paragraph really say what the rule checks) was read by hand", "",
             "| Rule | Name | Type | Source | Verified |", "|---|---|---|---|---|"]
    for r in rules:
        ok = r.verified or "not yet"
        lines.append(f"| {r.id} | {r.name} | {r.check_type} | {r.source.para_id} | {ok} |")

    for r in rules:
        c = paragraphs[(r.source.para_id, r.source.version_tag)]
        found = sorted(v for (pid, v), x in paragraphs.items()
                       if pid == r.source.para_id and squash(r.anchor) in squash(x["text"]))
        text = c["text"] if len(c["text"]) <= max_chars else c["text"][:max_chars] + " ... (cut here)"
        a = r.applies_to
        where = ", ".join(a.doc_types) + (", digital loans only" if a.digital_only else "")
        if a.sanctioned_from:
            where += f", sanctioned on or after {a.sanctioned_from}"
        if a.sanctioned_to:
            where += f", sanctioned on or before {a.sanctioned_to}"
        lines += ["", f"## {r.id} {r.name}", "",
                  f"- Source: {r.source.para_id} ({c['para_no'] or c['part']}), {r.source.version_tag}, "
                  f"[RBI page]({c['source_url']})",
                  f"- Applies to: {where}",
                  f"- Check: {r.check_type}, severity {r.severity}",
                  f"- Rule: {r.description}"]
        if r.tolerance:
            t = r.tolerance
            band = ", plus rounding band" if t.add_rounding_band else ""
            value = ", ".join(f"{k} {v:g}" for k, v in t.fields.items()) or t.value
            lines.append(f"- Tolerance: {value} ({t.kind}{band}). {t.reason}")
        lines += [f"- Anchor: \"{r.anchor}\"",
                  f"- Anchor found in versions: {', '.join(found)}",
                  f"- Verified: {r.verified or 'not yet'}", "", "Paragraph text:", ""]
        lines += ["> " + ln if ln.strip() else ">" for ln in text.split("\n")]
    Path(path).write_text("\n".join(lines) + "\n")



if __name__ == "__main__":
    # quick look: python -m src.agent.rules        rebuild the report: python -m src.agent.rules --report
    import sys

    rules = load_rules()
    for r in rules:
        print(f"{r.id}  {r.check_type:<11} {r.severity:<6} {r.source.para_id:<14} {r.name}")
    print(len(rules), "rules")
    if "--report" in sys.argv:
        write_report(rules, load_paragraphs())
        print("wrote", REPORT_PATH.relative_to(ROOT))
