"""Last look at every finding before it goes into a report or an answer

The judge had its answer checked already (nodes.problem_with). This does not trust that: whatever made the
finding, it only counts with a paragraph that is in force and with words that are really in the document
"""
import re

from src.guardrails.injection import squeeze


def in_force(para):
    """None if the paragraph can be cited, else the reason why not"""
    if para is None:
        return "the cited paragraph does not exist"
    if not para["is_current"]:
        return f"the cited paragraph is from an old text ({para['version_tag']})"
    if para.get("deleted"):
        return "RBI has deleted the cited paragraph"
    return None

def quote_problem(quote, source):
    """source: squeezed text of the document. every line of a quote has to be in it"""
    if any(squeeze(line)[0] not in source for line in quote.split("\n") if line.strip()):
        return "the quote is not in the document"
    return None

def problem(row, para, source):
    """row: one result of the report"""
    if row["decision"] in (None, "not_applicable"):
        return None
    bad = in_force(para) or quote_problem(row["quote"], source)
    if not bad and row["decision"] == "compliant" and not row["quote"].strip():
        bad = "compliant without a quote"
    return bad

def doc_source(doc):
    return "\n".join(squeeze(t)[0] for t in (" ".join(b["text"] for b in doc["blocks"]), doc["raw"]))


# answers of /ask

def bad_citations(ids, hits):
    """cited paragraphs that were not among the ones the model could read, or are not in force"""
    shown = {h["para_id"]: h for h in hits}
    return [i for i in ids if i not in shown or in_force(shown[i])]

def leaks(answer, secret, n=8):
    """does the answer repeat n words in a row of our own instructions?"""
    a, s = (re.findall(r"\w+", t.lower()) for t in (answer, secret))
    runs = {tuple(s[i:i + n]) for i in range(len(s) - n + 1)}
    return any(tuple(a[i:i + n]) in runs for i in range(len(a) - n + 1))
