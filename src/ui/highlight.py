"""The text of a document as html, with the words behind the findings marked"""
from html import escape

from src.guardrails.injection import place

COLOUR = {"violation": "#f8b4b4", "compliant": "#b7e4c7", "not_enough_information": "#ffe08a"}


def spans_in(text, quotes):
    """quotes: [(rule id, decision, quote)]. returns [(start, end, decision, rule ids)] without overlaps.
    a violation wins over the others when two quotes share some words"""
    found = {}
    for rid, decision, quote in quotes:
        for line in quote.split("\n"):
            at = place(text, line) if line.strip() else None
            if at:
                found.setdefault((at, decision), []).append(rid)
    order = list(COLOUR)
    out = []
    for (at, decision), ids in sorted(found.items(), key=lambda x: (order.index(x[0][1]), x[0][0])):
        same = next((s for s in out if s[0] < at[1] and at[0] < s[1]), None)
        if same:
            same[3].extend(i for i in ids if i not in same[3])
        else:
            out.append([*at, decision, list(ids)])
    return sorted(out)

def mark(text, quotes):
    out, end = [], 0
    for a, b, decision, ids in spans_in(text, quotes):
        # everything from the document is escaped, it can hold html of its own
        out += [escape(text[end:a]), f'<mark style="background:{COLOUR[decision]};color:#111" '
                f'title="{escape(", ".join(ids))}">', escape(text[a:b]),
                f"</mark><sup>{escape(', '.join(ids))}</sup>"]
        end = b
    return "".join(out) + escape(text[end:])


def page(blocks, results):
    quotes = [(r["rule_id"], r["decision"],
               r["quote"]) for r in results if r["quote"] and r["decision"] in COLOUR]
    out, page_no = [], None
    for b in blocks:
        if b["page"] and b["page"] != page_no:
            page_no = b["page"]
            out.append(f'<p style="opacity:.6;margin:1em 0 .3em">Page {page_no}</p>')
        text = mark(b["text"], quotes).replace("\n", "<br>")
        weight = "bold" if b["kind"] == "heading" else "normal"
        out.append(f'<p style="font-weight:{weight};margin:.3em 0">{text}</p>')
    return "".join(out)
