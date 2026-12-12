# turns one saved RBI file into a flat list of blocks, in reading order
# block = {"kind": heading | text | table | item | footnote, "text": ..., "refs": [footnote numbers]}
#
# html: RBI pages are flat (<p>, <p class="head">, <table class="tablebg">, <ol>) so we walk them with
# beautifulsoup. docling's html reader split sentences at every link ("Annex I" became its own block)
# and lost the table cells, so it is not used for html
# pdf (annexes saved by hand): docling, which keeps headings and tables
import re

from bs4 import BeautifulSoup, NavigableString

SPACES = re.compile(r"\s+")


def clean(s):
    return SPACES.sub(" ", s.replace("\xa0", " ")).strip()


def node_text(node, refs):
    # text of a node with footnote markers (<sup>3</sup>) taken out and saved in refs
    parts = []
    for el in node.descendants:
        if isinstance(el, NavigableString):
            if el.find_parent("sup") is not None:
                continue  # the marker can sit inside an <a> inside the <sup>
            parts.append(str(el))
        elif el.name == "sup":
            s = el.get_text(strip=True)
            if s.isdigit():
                refs.append(int(s))
                parts.append(" ")  # "31.<sup>3</sup>[*****]" must not become "31.[*****]"
            else:
                parts.append(s)  #not a footnote, e.g. "st" in 1st
        elif el.name == "br":
            parts.append(" ")
    return clean("".join(parts))


def table_text(table):
    rows = []
    for tr in table.find_all("tr"):
        if tr.find_parent("table") is not table:
            continue  # rows of a nested table are read through their cell
        cells = [clean(td.get_text(" ")) for td in tr.find_all(["td", "th"], recursive=False)]
        cells = [c for c in cells if c]
        if cells:
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def ol_labels(ol, n):
    kind = (ol.get("type") or "1").strip()
    start = int(ol.get("start", 1))
    out = []
    for k in range(start, start + n):
        if kind == "a":
            out.append(f"({chr(ord('a') + k - 1)})")
        elif kind == "i":
            out.append(f"({to_roman(k)})")
        else:
            out.append(f"({k})")
    return out


def to_roman(n):
    vals = [(10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")]
    s = ""
    for v, r in vals:
        while n >= v:
            s += r
            n -= v
    return s


def parse_html(path):
    soup = BeautifulSoup(open(path, encoding="utf-8").read(), "lxml")
    box = soup.select_one("div.rbi-text")
    body = box.select_one("table.td td") or box  # directions sit in one more layout table
    blocks = []
    for el in body.children:
        if isinstance(el, NavigableString) or el.name in ("hr", "br", "script"):
            continue
        refs = []
        cls = el.get("class") or []
        if el.name == "table":
            text = table_text(el)
            if text.startswith(("Table of Contents", "Index")):
                continue  # the contents table would look like real paragraphs
            blocks.append({"kind": "table", "text": text, "refs": []})
        elif el.name in ("ol", "ul"):
            lis = el.find_all("li", recursive=False)
            for label, li in zip(ol_labels(el, len(lis)), lis, strict=True):
                r = []
                blocks.append({"kind": "item", "text": f"{label} {node_text(li, r)}", "refs": r})
        else:
            text = node_text(el, refs)
            if not text:
                continue
            kind = "footnote" if "footnote" in cls else "heading" if "head" in cls else "text"
            blocks.append({"kind": kind, "text": text, "refs": refs})
    return blocks


def footnotes(blocks):
    # "3 Deleted with effect from April 1, 2026" -> {3: "Deleted with effect from April 1, 2026"}
    # the number is usually a <sup>, so it is already in refs. plain "3 text" also works
    out = {}
    for b in blocks:
        if b["kind"] != "footnote":
            continue
        m = re.match(r"^(\d+)\s+(.*)", b["text"])
        if b["refs"]:
            out[b["refs"][0]] = b["text"]
        elif m:
            out[int(m.group(1))] = m.group(2)
    return out


def dedupe_cells(row):
    # docling repeats a merged cell once per column it spans: "| a | a | a | b |" -> "| a | b |"
    cells = [c.strip() for c in row.strip("|").split("|")]
    keep = [c for i, c in enumerate(cells) if c and (i == 0 or c != cells[i - 1])]
    return "| " + " | ".join(keep) + " |"


def parse_pdf(path):
    # only for the annex pdfs. imported here because docling takes a few seconds to load
    from docling.document_converter import DocumentConverter

    doc = DocumentConverter().convert(str(path)).document
    blocks = []
    for item, _level in doc.iterate_items():
        label = str(item.label)
        if label == "table":
            md = item.export_to_markdown(doc)
            rows = [re.sub(r" {2,}", " ", r).strip() for r in md.splitlines()]
            rows = [dedupe_cells(r) for r in rows if r and not re.fullmatch(r"[|\-: ]+", r)]  # drop |---|
            blocks.append({"kind": "table", "text": "\n".join(rows), "refs": []})
        elif label in ("section_header", "title"):
            blocks.append({"kind": "heading", "text": clean(item.text), "refs": []})
        elif label in ("page_header", "page_footer"):
            continue
        elif getattr(item, "text", "").strip():
            blocks.append({"kind": "text", "text": clean(item.text), "refs": []})
    return blocks
