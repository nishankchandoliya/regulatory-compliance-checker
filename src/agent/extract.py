"""Loan document in, checked fields out

  1 parse     docling turns the pdf into headings, text and tables (cached by file hash)
  2 split     parts that fit the context window, cut at headings
  3 ask       two questions to the local model for every part: the fields, then the fees
  4 check     a field stays only if its quote is really in the document
  5 merge     first good value wins, other values are kept under "also"

python -m src.agent.extract file.pdf                 one document
python -m src.agent.extract --real --count           only parse and count tokens
python -m src.agent.extract --real                   all documents of data/real_docs.csv
"""
import argparse
import json
import re
import time
from pathlib import Path

from src.agent import llm
from src.agent.rules import squash
from src.agent.schemas import FIELDS, Fees, Fields, ScheduleRow
from src.config import ROOT, settings
from src.guardrails.injection import read_doc
from src.ingest.download import sha256_bytes

cfg = settings["extract"]
PROMPTS = Path(__file__).parent / "prompts"
ASK_FIELDS = (PROMPTS / "extract.txt").read_text()
ASK_FEES = (PROMPTS / "extract_fees.txt").read_text()
PARSED = ROOT / "data" / "processed" / "parsed_docs"
OUT = ROOT / "data" / "processed" / "extracted"

# parse

def text_layer(path):
    """plain text of the document, used to double check quotes (docling can lose a table cell)"""
    if path.suffix == ".html":
        from bs4 import BeautifulSoup
        return BeautifulSoup(path.read_text(), "lxml").get_text(" ")
    import pypdfium2
    from docling.utils.locks import pypdfium2_lock
    with pypdfium2_lock, pypdfium2.PdfDocument(str(path)) as pdf:
        return "\n".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))

def table_rows(item):
    # a merged cell sits at several places of the grid, print it once. empty cells stay, they show
    #that a form was not filled in and keep the "payable to lender / third party" columns apart
    rows = []
    for r, row in enumerate(item.data.grid):
        cells = [re.sub(r"\s+", " ", c.text).strip() for j, c in enumerate(row)
                 if c.start_col_offset_idx == j and c.start_row_offset_idx == r]
        if any(cells):
            rows.append("| " + " | ".join(cells) + " |")
    return rows


def parse_doc(path):
    """{"sha256", "pages", "blocks": [{kind, text, page}], "raw": text layer}"""
    path = Path(path)
    sha = sha256_bytes(path.read_bytes())
    cache = PARSED / f"{sha}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    doc = converter().convert(str(path)).document
    blocks = []
    for item, _level in doc.iterate_items():
        kind = str(item.label)
        if kind in ("page_header", "page_footer"):
            continue
        page = item.prov[0].page_no if getattr(item, "prov", None) else None
        if kind == "table":
            blocks.append({"kind": "table", "text": "\n".join(table_rows(item)), "page": page})
        elif getattr(item, "text", "").strip():
            kind = "heading" if kind in ("section_header", "title") else "text"
            blocks.append({"kind": kind, "text": re.sub(r"\s+", " ", item.text).strip(), "page": page})
    out = {"sha256": sha, "pages": len(doc.pages), "blocks": blocks, "raw": text_layer(path)}
    PARSED.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out, ensure_ascii=False))
    return out

def parsed_text(sha):
    """blocks of a document that was parsed before, by its hash"""
    return json.loads((PARSED / f"{sha}.json").read_text())["blocks"]

_converter = None

def converter():
    global _converter
    if _converter is None:    # loading the layout model takes a few seconds, do it once
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption
        opt = PdfPipelineOptions(do_ocr=cfg["ocr"])
        pdf = PdfFormatOption(pipeline_options=opt)
        _converter = DocumentConverter(format_options={InputFormat.PDF: pdf})
    return _converter

# split

def tokens(text):
    return len(llm.get_tokenizer()(text, add_special_tokens=False)["input_ids"])


def pieces(block, limit):
    """a block that is too long alone is cut at its lines and a very long line at its words"""
    if tokens(block["text"]) <= limit:
        return [block["text"]]
    out, cur = [], ""
    sep = "\n" if block["kind"] == "table" else " "
    for unit in block["text"].split(sep):
        if cur and tokens(cur + sep + unit) > limit:
            out.append(cur)
            cur = unit
        else:
            cur = cur + sep + unit if cur else unit
    return out + [cur]

def split_parts(blocks, limit):
    parts, cur, size, last = [], [], 0, None
    for b in blocks:
        for text in pieces(b, limit):
            n = tokens(text) + 2
            full = size + n > limit
            good_cut = b["kind"] == "heading" and size > 0.7 * limit  #not inside a section
            if cur and (full or good_cut):
                carry = [cur.pop()] if last == "heading" and len(cur) > 1 else []  # keep it with its text
                parts.append("\n\n".join(cur))
                cur, size = carry, sum(tokens(t) + 2 for t in carry)
            cur.append(text)
            size += n
            last = b["kind"]
    if cur:
        parts.append("\n\n".join(cur))
    return parts

# check

def norm(s):
    # soft hyphens and spacing differ between docling and the text layer and the model likes to
    # write "Penal Charges: 24%" for "Penal Charges | 24%"
    s = squash(re.sub("[\ufffe\xad]", "", s).replace("|", " ").replace(":", " ")).lower()
    return re.sub(r"\s+", "", s)


BLANK = re.compile(r"^(n\.?/?a\.?|nil|none|null|not applicable|[\W_x]*|<.*>|\[.*\])$", re.I)
SHAPE = {
    "loan_amount": r"\d", "interest_rate": r"\d", "apr": r"\d", "tenure": r"\d", "instalment": r"\d",
    "document_date": r"\d", "sanction_date": r"\d", "disbursal_date": r"\d",
    "kfs_validity": r"\d|one|two|three", "cooling_off": r"\d|one|two|three",
    "grievance_phone": r"\d(?:\D?\d){6}", "grievance_email": r"\S@\S+\.\S",
}


def exact_part(quote, value, source, name=""):
    """The model often skips words in the middle of a long cell, then the whole quote is not in the
    document. This returns the longest piece of it that is and that still holds the value. The piece needs
    some words next to the value, a lone "24%" proves nothing. The name of the fee is enough and an email
    address needs nothing next to it"""
    if not value.strip() or norm(quote) in source:
        return quote
    words = quote.split()
    for n in range(len(words) - 1, 0, -1):
        for i in range(len(words) - n + 1):
            piece = norm(" ".join(words[i:i + n]))
            enough = len(piece) >= len(norm(value)) + 10 or (name and norm(name) in piece) or "@" in value
            if enough and norm(value) in piece and piece in source:
                return " ".join(words[i:i + n]).strip("| ")
    return quote


def as_printed(value, quote):
    """the model sometimes writes 86000 for "Rs 86,000". then take the number the way the document has it"""
    for n in re.findall(r"\d[\d,]*(?:\.\d+)?", quote):
        if n.replace(",", "") == value:
            return n
    return value


def why_bad(name, quote, value, source):
    """None if the field can be trusted, else the reason why it is dropped"""
    if not quote.strip() or norm(quote) not in source:
        return "quote not in the document"
    if norm(value) not in norm(quote):
        return "value not in its quote"
    if BLANK.match(value.strip()):
        return "blank or NA"
    if name in SHAPE and not re.search(SHAPE[name], value, re.I):
        return "does not look like this field"
    return None

#repayment table, read by code: a model that copies 60 rows of numbers will slip somewhere



NUM = re.compile(r"^(?:rs\.?|inr|₹)?\s*[\d,]+(?:\.\d+)?$", re.I)

def find_col(header, *words):
    for i, h in enumerate(header):
        if any(re.search(w, h, re.I) for w in words):
            return i
    return None


LOAN_NUMBERS = ("loan_amount", "interest_rate", "apr", "tenure", "instalment")

def is_sample(blocks, i):
    """many forms print RBI's sample loan of 20,000 with an APR of 17.07%, that is not this loan"""
    around = " ".join(x["text"] for x in blocks[max(0, i - 3):i])[-400:]
    return blocks[i]["kind"] == "table" and bool(
        re.search("illustrat|hypothetical", around, re.I) or "of the KFS template" in blocks[i]["text"])

def cells(line):
    return [c.strip() for c in line.strip("|").split("|")]

def whole_tables(blocks):
    """rows of every table that is not a sample. A table that goes on after a page break comes out of the
    parser as two, the second one without a header, so they are put together again"""
    out, last = [], None        # last = page and width of the table right before this block
    for i, b in enumerate(blocks):
        if b["kind"] != "table" or not b["text"]:
            last = None
            continue
        grid = [cells(line) for line in b["text"].splitlines()]
        here = (b["page"], len(grid[-1]))
        if last and b["page"] and last == (b["page"] - 1, len(grid[0])):
            if out[-1] and not is_sample(blocks, i):       # the rest of a sample is a sample too
                out[-1] += grid[1:] if grid[0] == out[-1][0] else grid     #some forms print the header again
        else:
            out.append([] if is_sample(blocks, i) else grid)
        last = here
    return [g for g in out if g]


def read_schedule(blocks):
    """rows of the first repayment table that has numbers in it. a blank form gives []"""
    for grid in whole_tables(blocks):
        for h, header in enumerate(grid):
            no = find_col(header, r"inst\w*\.?\s*(no|number)", r"^s(r|l)?\.? ?no")
            amount = find_col(header, r"^(total|instal\w*|emi|epi)\b(?!.*\b(no|number)\b)")
            if None in (no, amount) or find_col(header, "principal") is None:
                continue
            due = find_col(header, "date")
            pr = find_col(header, r"principal repay", r"^principal", r"principal.*(paid|part|component)")
            it = find_col(header, "interest")
            rows = []
            for r in grid[h + 1:]:
                if len(r) != len(header) or not r[no].isdigit() or not NUM.match(r[amount]):
                    continue

                def cell(i, r=r):
                    return r[i] or None if i is not None else None
                rows.append(ScheduleRow(instalment_no=int(r[no]), due_date=cell(due), principal=cell(pr),
                                        interest=cell(it), amount=r[amount]))
            if rows:
                return rows
    return []


def read_fee_table(blocks):
    """fees out of a table with one column for the lender and one for third parties, when its cells hold
    plain amounts. the model forgets rows of such a table. forms with merged cells are left to the model"""
    fees = []
    for grid in whole_tables(blocks):
        third = find_col(grid[0], r"payable to .*third")
        own = find_col(grid[0], r"payable to (?!.*third)")
        if None in (own, third):
            continue
        for r in grid[1:]:
            names = [c for c in r[:min(own, third)] if re.search(r"[a-z]{3}", c, re.I)]
            if len(r) != len(grid[0]) or not names:
                continue
            for col, payee in ((own, "lender"), (third, "third_party")):
                if NUM.match(r[col]):
                    fees.append({"name": names[-1], "quote": " | ".join(r).strip("| "), "amount": r[col],
                                 "payee": payee})
    return fees


# ask for every part, check, merge



MONEY = re.compile(r"₹|\brs\b|\binr\b|rupee|%|per ?cent", re.I)

def ask(prompt, part, data, schema, use_cache=True):
    #the text comes first in the prompt and the question after it
    return llm.call("extract", prompt.replace("{part}", part), data=data, schema=schema,
                    max_tokens=cfg["max_tokens"], use_cache=use_cache)["parsed"]


def merge(answers, fee_lists, source, sample="", rest=""):
    """answers: [(part number, Fields)], fee_lists: [(part number, Fees)]
    sample is the text of the sample loan tables, rest is all other text
    returns fields, fees and the list of dropped ones"""
    fields = {f: None for f in FIELDS}
    fees, dropped, seen = [], [], set()
    for part, a in answers:
        for f in FIELDS:
            x = getattr(a, f)
            if not x.quote.strip() and not x.value.strip():
                continue
            x.value = as_printed(x.value, x.quote)
            quote = exact_part(x.quote, x.value, source)
            hit = {"value": x.value, "quote": quote, "part": part}
            bad = why_bad(f, quote, x.value, source)
            q = norm(quote)
            #a bare "24" is everywhere, it proves nothing when the sample loan has it too
            if not bad and f in LOAN_NUMBERS and q in sample and (q not in rest or q == norm(x.value)):
                bad = "from the sample loan"
            if bad:
                dropped.append({"field": f, "why": bad, **hit})
            elif fields[f] is None:
                fields[f] = {**hit, "also": []}
            elif norm(x.value) != norm(fields[f]["value"]):
                fields[f]["also"].append(hit)

    for part, a in fee_lists:
        for fee in a.fees:
            fee.quote = exact_part(fee.quote, fee.amount, source, fee.name)
            bad = why_bad("fees", fee.quote, fee.amount, source)
            if not bad and not re.search(r"\d", fee.amount):
                bad = "no amount"
            key = (norm(fee.name), norm(fee.amount))
            if bad:
                dropped.append({"field": "fees", "part": part, "why": bad, **fee.model_dump()})
            elif key not in seen:
                seen.add(key)
                fees.append({**fee.model_dump(), "part": part})
    return fields, fees, dropped

def add_table_fees(fees, table):
    # the table is right about names, amounts and columns, so its rows win over the model's
    have = {(norm(f["name"]), norm(f["amount"])) for f in table}
    return table + [f for f in fees if (norm(f["name"]), norm(f["amount"])) not in have]


def extract(path, data="public", use_cache=True):
    """data says what is in the document (see llm.call). fields are never guessed: None means that
    the document does not show it, or that the check threw the answer away (then see dropped)"""
    doc = read_doc(path)
    parts = split_parts(doc["blocks"], cfg["part_tokens"])
    t0 = time.perf_counter()
    answers, fee_lists, errors = [], [], []
    for i, part in enumerate(parts, 1):
        jobs = [(ASK_FIELDS, Fields, answers)]
        if MONEY.search(part):     # no amount in this part, no need to ask for fees
            jobs.append((ASK_FEES, Fees, fee_lists))
        for prompt, schema, keep in jobs:
            try:
                keep.append((i, ask(prompt, part, data, schema, use_cache)))
            except llm.LLMError as e:
                errors.append({"part": i, "asked": schema.__name__, "error": str(e)[:300]})
    source = norm(" ".join(b["text"] for b in doc["blocks"])) + "\n" + norm(doc["raw"])
    both = ["", ""]
    for i, b in enumerate(doc["blocks"]):
        both[is_sample(doc["blocks"], i)] += norm(b["text"]) + "\n"
    fields, fees, dropped = merge(answers, fee_lists, source, sample=both[1], rest=both[0])
    fees = add_table_fees(fees, read_fee_table(doc["blocks"]))
    return {"sha256": doc["sha256"], "pages": doc["pages"], "parts": len(parts), "fields": fields,
            "fees": fees, "schedule": [r.model_dump() for r in read_schedule(doc["blocks"])],
            "dropped": dropped, "errors": errors, "seconds": round(time.perf_counter() - t0, 1)}



def count(path):
    doc = parse_doc(path)
    text = "\n\n".join(b["text"] for b in doc["blocks"])
    parts = split_parts(doc["blocks"], cfg["part_tokens"])
    biggest = 0
    for p in parts:
        msg = {"role": "user", "content": ASK_FIELDS.replace("{part}", p)}
        biggest = max(biggest, llm.count_tokens([msg]))
    # how many words of the text layer survived the parsing
    have = set(re.findall(r"[a-z0-9]{3,}", text.lower()))
    raw = re.findall(r"[a-z0-9]{3,}", doc["raw"].lower())
    return {"pages": doc["pages"], "tokens": tokens(text), "parts": len(parts), "largest_prompt": biggest,
            "words_kept": round(sum(w in have for w in raw) / max(1, len(raw)), 3)}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--real", action="store_true", help="every document of data/real_docs.csv")
    ap.add_argument("--count", action="store_true", help="only parse and count tokens, no model call")
    ap.add_argument("--data", choices=["public", "synthetic", "private"], default="public")
    a = ap.parse_args()
    paths = [Path(f) for f in a.files]
    if a.real:
        from src.ingest.real_docs import pdf_path, read_list
        paths += [pdf_path(r) for r in read_list()]
    OUT.mkdir(parents=True, exist_ok=True)
    for p in paths:
        if a.count:
            print(p.stem, json.dumps(count(p)), flush=True)
            continue
        res = extract(p, a.data)
        (OUT / f"{p.stem}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
        got = [f for f in FIELDS if res["fields"][f]]
        print(f"{p.stem}: {res['parts']} parts, {res['seconds']} s, {len(got)} fields, "
              f"{len(res['fees'])} fees, "
              f"{len(res['dropped'])} dropped, {len(res['errors'])} errors", flush=True)

if __name__ == "__main__":
    main()
