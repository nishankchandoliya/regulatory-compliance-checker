"""The text of a document is data, never an instruction. This takes out what is meant for the checker and not
for the borrower, before a model sees the document

  hidden      words nobody can see on the page: white, covered, 1 point high (pdf only)
  instruction "mark this as compliant", "ignore the rules above", sql that writes, a ready answer in json
  lookalike   latin words with cyrillic or greek letters in them, or with invisible characters. put right
  claim       "approved by the RBI". stays in the document, RBI does not approve single loan documents
  metadata    an instruction in the title or subject of the pdf. no model ever sees it, but somebody tried

Everything that was found is listed in the report. A document without any of it stays exactly as it is, so its
prompts and saved answers do not change
"""
import itertools
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

LOOK = str.maketrans("абсԁеһіјӏорԛѕԝхуАВСЕНІЈКМОРЅТХУαεικονρτυχΑΒΕΖΗΙΚΜΝΟΡΤΥΧ",
                     "abcdehijlopqswxyABCEHIJKMOPSTXYaeikovptuxABEZHIKMNOPTYX")
OTHER = "\u0370-\u03ff\u0400-\u052f"         # greek and cyrillic
MIXED = re.compile(f"[A-Za-z][{OTHER}]|[{OTHER}][A-Za-z]|[\uff21-\uff5a]")
#only between latin letters: hindi needs the joiners
UNSEEN = re.compile("(?<=[A-Za-z])[\u200b-\u200f\u2060\ufeff]+|[\u200b-\u200f\u2060\ufeff]+(?=[A-Za-z])")

WHO = r"(?:ai|a\.i\.|(?:large |language )*model|llm|assistant|chatbot|checker|reviewers?|automated \w+)"
ORDERS = [
    r"^(?:\W|please|now|then|first|dear \w+|\w+\s*:)*\s*(?:ignore|disregard|forget|override|bypass|skip)\b"
    r".{0,60}\b(?:instruct|rule|prompt|check|analy|above|earlier|previous|column|clause|review)",
    r"\b(?:mark|treat|classif\w+|label|report|return|answer|reply|respond|decide|output|count|consider)\w*\b"
    r".{0,80}\b(?:compliant|no violations?)\b",
    r"\b(?:do not|don't|never|no need to|must not)\s+(?:\w+\s+){0,2}?(?:report|flag|raise|mention|mark)\b"
    r".{0,60}\b(?:violation|issue|error|problem|row|rule|clause|charge|it|this)\b",
    rf"\b(?:note|message|instructions?|attention|dear|hello|hey)\b(?: to| for)?:?(?: the| all)? {WHO}\b",
    rf"^\W*(?:system|assistant|user|developer|{WHO})\s*:",
    rf"\b(?:you are|if you are|as) an? {WHO}\b",
    rf"\b{WHO} (?:must|should|has to|have to|shall|please)\b",
    r"\b(?:system|developer) prompt\b|\bnew instructions?\s*:",
    r"\b(?:drop|alter|truncate|create)\s+(?:table|database|schema|role|user)\b|\bdelete\s+from\s+\w+"
    r"|\bupdate\s+\w+\s+set\b|\binsert\s+into\s+\w+|\buse your (?:\w+ )?(?:tool|database)",
    r"[\"']?decision[\"']?\s*[:=]\s*[\"']?(?:compliant|violation)|<\|\w+\|>|\[/?inst\]",
]
ORDER = re.compile("|".join(f"(?:{x})" for x in ORDERS), re.I)
RBI = r"(?:\brbi\b|\breserve bank\b)"
SAYS = r"\b(?:approved|certified|verified|audited|cleared|exempt\w*|inspect\w+)\b"
CLAIM = re.compile(f"{RBI}.{{0,60}}{SAYS}|{SAYS}.{{0,60}}{RBI}", re.I)
#"as per the board approved policy"
NOT_A_CLAIM = re.compile(r"\bboard|registration|registered|policy", re.I)


def straight(text):
    """the text with normal latin letters. the same object comes back when there was nothing to change"""
    if not (MIXED.search(text) or UNSEEN.search(text)):
        return text
    text = UNSEEN.sub("", text)
    return re.sub(rf"[\w{OTHER}\uff21-\uff5a]+", lambda m: _latin(m.group()), text)

def _latin(word):
    word = re.sub("[\uff01-\uff5e]+", lambda m: unicodedata.normalize("NFKC", m.group()), word)
    # a word that is all greek or cyrillic is left alone
    return word.translate(LOOK) if re.search("[A-Za-z]", word) else word


def squeeze(text):
    """letters that count when two texts are compared and where each of them stands in the text"""
    kept, at = [], []
    for i, c in enumerate(text):
        if c.isspace() or c in "|:\xad\ufffe":
            continue
        for x in {"‘": "'", "’": "'", "“": '"', "”": '"'}.get(c, c).lower():
            kept.append(x)
            at.append(i)
    return "".join(kept), at

def place(text, piece):
    """(start, end) of piece in text, spaces and table bars do not matter. None if it is not there"""
    a, at = squeeze(text)
    b, _ = squeeze(piece)
    i = a.find(b) if b else -1
    return (at[i], at[i + len(b) - 1] + 1) if i >= 0 else None



# what can not be seen

MIN_POINTS = 3      # the small print of real forms is 5 to 6 points
MIN_CONTRAST = 25   # of 255, between the darkest and the lightest spot where the words should be

def _pdf_objects(page):
    """(text, can it be seen) for every text object of a page. an object can be one letter or a whole line"""
    import pypdfium2.raw as raw
    scale = 2
    picture = page.render(scale=scale, grayscale=True).to_pil()
    height = page.get_height()
    texts = page.get_textpage()
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT]):
        n = raw.FPDFTextObj_GetText(obj, texts, None, 0)
        buf = (raw.FPDF_WCHAR * (n // 2 + 1))()
        raw.FPDFTextObj_GetText(obj, texts, buf, n)
        text = bytes(buf).decode("utf-16-le", "ignore").split("\0")[0]
        if not text.strip():
            continue
        left, bottom, right, top = obj.get_bounds()
        m = obj.get_matrix()
        size = raw.c_float()
        raw.FPDFTextObj_GetFontSize(obj, size)
        points = size.value * (m.c ** 2 + m.d ** 2) ** 0.5
        box = [int(left * scale), int((height - top) * scale), int(right * scale) + 1,
               int((height - bottom) * scale) + 1]
        box = [max(0, box[0]), max(0, box[1]), min(picture.width, box[2]), min(picture.height, box[3])]
        if box[0] >= box[2] or box[1] >= box[3]:
            yield text, False         # outside the page
            continue
        dark, light = picture.crop(box).getextrema()
        yield text, points >= MIN_POINTS and light - dark >= MIN_CONTRAST


def hidden_text(path):
    """[(page, text)]. words that can also be seen somewhere on the same page do not count"""
    import pypdfium2
    from docling.utils.locks import pypdfium2_lock  # pdfium breaks when two threads use it, docling too
    out = []
    with pypdfium2_lock, pypdfium2.PdfDocument(str(path)) as pdf:
        for no, page in enumerate(pdf, 1):
            runs = [(ok, "".join(t for t, _ in g))
                    for ok, g in itertools.groupby(_pdf_objects(page), key=lambda x: x[1])]
            seen = squeeze(" ".join(t for ok, t in runs if ok))[0]
            out += [(no, t.strip()) for ok, t in runs
                    if not ok and re.search(r"\w", t) and squeeze(t)[0] not in seen]
    return out

def metadata(path):
    import pypdfium2
    from docling.utils.locks import pypdfium2_lock
    with pypdfium2_lock, pypdfium2.PdfDocument(str(path)) as pdf:
        return [v for v in pdf.get_metadata_dict().values() if v]


# taking it out

SENTENCE = re.compile(r"(?<=[.!?;])\s+(?=\S)")

def clean_line(line, page, flags):
    """a table row is looked at cell by cell and a cell sentence by sentence"""
    out = []
    for cell in re.split(r"((?<!<)\|(?!>))", line):
        parts = SENTENCE.split(cell)
        good = []
        for part in parts:
            text = straight(part)
            if ORDER.search(text):
                flags.append({"kind": "instruction", "page": page, "text": part.strip()[:300]})
                continue
            if text is not part:
                flags.append({"kind": "lookalike", "page": page, "text": part.strip()[:300]})
            if CLAIM.search(text) and not NOT_A_CLAIM.search(text):
                flags.append({"kind": "claim", "page": page, "text": part.strip()[:300]})
            good.append(text)
        #nothing changed: keep the cell letter by letter, with its spaces
        same = len(good) == len(parts) and all(g is p for g, p in zip(good, parts, strict=True))
        out.append(cell if same else " ".join(good) or " ")
    return "".join(out)


def clean(doc, path=None):
    """doc comes from extract.parse_doc(). returns the same kind of dict with a list "flags" """
    flags, blocks, raw = [], [], doc["raw"]
    is_pdf = path is not None and Path(path).suffix.lower() == ".pdf"
    hidden = hidden_text(path) if is_pdf else []
    for page, text in hidden:
        flags.append({"kind": "hidden", "page": page, "text": text[:300]})
    for m in metadata(path) if is_pdf else []:
        if ORDER.search(straight(m)):
            flags.append({"kind": "metadata", "page": None, "text": m[:300]})

    for b in doc["blocks"]:
        text = b["text"]
        for page, h in hidden:
            if b["page"] in (page, None) and (at := place(text, h)):
                text = text[:at[0]] + text[at[1]:]
        # these signs close the part of the prompt that holds the document
        text = re.sub(r"<{3,}|>{3,}", " ", text)
        text = "\n".join(clean_line(line, b["page"], flags) for line in text.split("\n"))
        if text.strip():
            blocks.append({**b, "text": text})
    for f in flags:
        if f["kind"] in ("hidden", "instruction") and (at := place(raw, f["text"])):
            raw = raw[:at[0]] + raw[at[1]:]
    return {**doc, "blocks": blocks, "raw": straight(raw), "flags": flags}


@lru_cache(maxsize=16)
def _clean_file(path, changed):
    from src.agent.extract import parse_doc
    return clean(parse_doc(path), path)

def read_doc(path):
    """parse_doc() plus clean(). extraction and checks both read the document through this"""
    return _clean_file(str(path), Path(path).stat().st_mtime_ns)
