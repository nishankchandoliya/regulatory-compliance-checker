# cuts the parsed RBI blocks into chunks and writes data/processed/chunks.jsonl
# paragraph chunker (default): one chunk per numbered paragraph, or per sub-clause when the
# paragraph has (1), (2) ... parts. (i) / (a) items, tables, "Explanation", "Provided that" and
# "Note" stay with the clause above them. ids look like RBC-29-3 and do not change between versions,
# so the same para_id in two versions can be compared (needed for the drift upgrade)
# fixed chunker: plain windows of about 512 tokens, only for the chunking ablation
import argparse
import csv
import json
import re

from src.config import ROOT, settings
from src.ingest.parse_rbi import footnotes, parse_html, parse_pdf

MANIFEST = ROOT / "data" / "manifest.csv"
OUT = ROOT / "data" / "processed" / "chunks.jsonl"

PARA = re.compile(r"^(\d{1,3})\.(?:\s+|$)")                 # 29. The following ... (or a bare "3.")
SUB = re.compile(r"^\((\d{1,2})\)\s+")                    # (3) The KFS shall ...
ROMAN_DOT = re.compile(r"^([ivxl]{1,6})\.\s+")            # ii. RE shall ...  (DL 2025 style)
ITEM = re.compile(r"^\(([ivxl]{1,6}|[a-z])\)\s+")         # (i) or (a)
DELETED = re.compile(r"^\d{1,3}\.\s*\[\s*\*+\s*\]$")      # 31. [*****]
ANNEX = re.compile(r"^Annex\s+([IVX]+|\d+)\b")
CHAPTER = re.compile(r"^Chapter\s+[IVXL]+\b")  # CF has "Chapter I - Preliminary" as plain text


def words(s):
    return len(s.split())


def roman_value(s):
    vals = {"i": 1, "v": 5, "x": 10, "l": 50}
    total = 0
    for a, b in zip(s, s[1:] + " ", strict=True):
        v = vals[a]
        total += -v if vals.get(b, 0) > v else v
    return total


def lead_of(parent, st):
    # short context for a sub-clause: its paragraph's opening line, or the section heading when
    # the paragraph is only a bare number ("3." then "(1) These Directions ...")
    text = " ".join(parent["parts"]) if parent else ""
    if PARA.sub("", text).strip():
        return text[:300]
    if parent and parent["title"]:
        return f"{parent['para_no']}. {parent['title']}"  # DL style: number and title sit in a heading
    return st["section"]


def paragraph_chunks(blocks, meta):
    notes = footnotes(blocks)
    chunks = []
    st = {"chapter": "", "section": "", "annex": "", "para": 0, "sub": 0, "roman": 0, "head_para": False}
    cur = None

    def new(para_no, label, title=""):
        nonlocal cur
        ids = [meta["short"]] + ([f"AN{st['annex']}"] if st["annex"] else []) + label
        cur = {"para_id": "-".join(ids), "para_no": para_no, "title": title,
               "chapter": st["chapter"], "section": st["section"], "parts": [], "refs": [], "lead": ""}
        chunks.append(cur)
        return cur

    for b in blocks:
        t = b["text"]
        if b["kind"] == "footnote":
            continue

        if b["kind"] == "text" and CHAPTER.match(t):
            st.update(chapter=t, section="")
            continue

        if b["kind"] == "heading":
            m_an = ANNEX.match(t)
            m_p = PARA.match(t)
            if CHAPTER.match(t):
                st.update(chapter=t, section="")
            elif m_an:
                st.update(annex=m_an.group(1), chapter=t, section="", para=0, sub=0, roman=0)
                new("", [], title=t)["parts"].append(t)
            elif m_p and int(m_p.group(1)) > st["para"]:
                # DL 2025 puts the paragraph number in a heading: "5. Due diligence ..."
                n = int(m_p.group(1))
                st.update(para=n, sub=0, roman=0, head_para=True)
                new(str(n), [str(n)], title=t[m_p.end():])
            else:
                st["section"] = t
            continue

        m_para, m_sub, m_rom = PARA.match(t), SUB.match(t), ROMAN_DOT.match(t)
        if b["kind"] == "text" and m_para and int(m_para.group(1)) > st["para"]:
            n = int(m_para.group(1))
            st.update(para=n, sub=0, roman=0, head_para=False)
            new(str(n), [str(n)])
        elif b["kind"] == "text" and m_sub and st["para"] and int(m_sub.group(1)) > st["sub"]:
            k = int(m_sub.group(1))
            st["sub"] = k
            parent = next((c for c in reversed(chunks) if c["para_no"] == str(st["para"])), None)
            new(f"{st['para']}({k})", [str(st["para"]), str(k)])
            cur["lead"] = lead_of(parent, st)  # the "29. The following ..." line
        elif (b["kind"] == "text" and m_rom and st["head_para"] and st["para"]
              and roman_value(m_rom.group(1)) == st["roman"] + 1):
            r = m_rom.group(1)
            st["roman"] += 1
            parent = next((c for c in reversed(chunks) if c["para_no"] == str(st["para"])), None)
            new(f"{st['para']}({r})", [str(st["para"]), r], title=parent["title"] if parent else "")
            cur["lead"] = lead_of(parent, st)
        elif cur is None:
            new("", ["intro"])  # address block and preamble before paragraph 1

        cur["parts"].append(t)
        cur["refs"] += b["refs"]

    has_subs = {c["para_no"].split("(")[0] for c in chunks if "(" in c["para_no"]}
    out = []
    for c in chunks:
        body = PARA.sub("", " ".join(c["parts"])).strip()
        title_only = len(c["parts"]) <= 1 and words(body) <= 8 and not body.endswith((".", ":"))
        if c["para_no"] in has_subs and title_only:
            continue  # "15. Comprehensive privacy policy" is only a title, the (1), (2) chunks carry it
        if not c["parts"] or not body:
            if not c["title"]:
                continue  # bare "3." with nothing else, its text is in the (1), (2) chunks
            c["parts"] = [c["title"]]  # heading-only paragraph, e.g. DL "3. Applicability" before its items
        for piece in split_long(c):
            text = "\n".join(piece["parts"])
            out.append({
                **meta, "para_id": piece["para_id"], "para_no": c["para_no"], "title": c["title"],
                "chapter": c["chapter"], "section": c["section"], "lead": c["lead"], "text": text,
                "notes": [notes[r] for r in dict.fromkeys(c["refs"]) if r in notes],
                "deleted": bool(DELETED.match(text)), "n_words": words(text), "chunker": "paragraph",
            })
    return out


def split_long(c):
    # a very long clause (big definition lists) is cut at its (i) / (a) items so one chunk is not
    # a whole page. the first piece keeps the plain id, the next ones get -p2, -p3 ...
    # (item labels made bad ids: nested lists repeat "(i)")
    max_w = settings["ingest"]["max_words"]
    if words(" ".join(c["parts"])) <= max_w:
        return [c]
    pieces = [{"para_id": c["para_id"], "parts": []}]
    for p in c["parts"]:
        m = ITEM.match(p)
        size = words(" ".join(pieces[-1]["parts"]))
        if m and size > 0 and size + words(p) > max_w:
            pieces.append({"para_id": f"{c['para_id']}-p{len(pieces) + 1}", "parts": []})
        pieces[-1]["parts"].append(p)
    return pieces


def fixed_chunks(para_chunks, meta):
    # windows of N tokens over the whole text, ignoring paragraph borders
    cfg = settings["ingest"]
    size = int(cfg["fixed_tokens"] * cfg["words_per_token"])
    step = size - int(cfg["fixed_overlap"] * cfg["words_per_token"])
    toks = []  # (word, para_id) pairs so each window knows which paragraphs it covers
    for c in para_chunks:
        toks += [(w, c["para_id"]) for w in c["text"].split()]
    out = []
    for n, start in enumerate(range(0, max(len(toks) - (size - step), 1), step)):
        win = toks[start:start + size]
        covers = list(dict.fromkeys(p for _, p in win))
        out.append({**meta, "para_id": f"{meta['short']}-fix-{n}", "para_no": "", "title": "",
                    "chapter": "", "section": "", "lead": "", "text": " ".join(w for w, _ in win),
                    "notes": [], "deleted": False, "n_words": len(win), "chunker": "fixed", "covers": covers})
    return out


def chunk_row(row):
    meta = {"short": row["short"], "direction": row["direction"], "version_tag": row["version_tag"],
            "status": row["status"], "is_current": row["status"] == "current",
            "updated_as_on": row["updated_as_on"], "effective_date": row["effective_date"],
            "source_url": row["page_url"] if row["part"] == "main" else row["source_url"],
            "part": row["part"]}
    path = ROOT / row["file"]
    if row["part"] == "main":
        return paragraph_chunks(parse_html(path), meta)
    # annex pdf: chunk ids live under the annex name, e.g. RBC-annex1-2
    meta = {**meta, "short": f"{row['short']}-{row['part']}"}
    return pdf_chunks(cached_pdf_blocks(path, row["sha256"]), meta)


def cached_pdf_blocks(path, sha):
    # docling takes about a minute per pdf on this mac, so keep its output by file hash
    cache = ROOT / "data" / "processed" / "parsed" / f"{sha}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    blocks = parse_pdf(path)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(blocks, ensure_ascii=False))
    return blocks


def pdf_chunks(blocks, meta):
    # annexes are forms and tables, not numbered paragraphs: one chunk per heading part
    # (e.g. "Part 1 (Interest rate and fees / charges)"), long tables cut by rows
    parts = []
    for b in blocks:
        if b["kind"] == "heading" or not parts:
            parts.append({"title": b["text"] if b["kind"] == "heading" else "", "lines": []})
        if b["kind"] != "heading":
            parts[-1]["lines"] += b["text"].split("\n")
    title = parts[0]["title"] if parts else ""
    max_w = settings["ingest"]["max_words"]
    out = []
    for n, p in enumerate(parts, 1):
        if not p["lines"]:
            continue  # heading with nothing under it
        pieces = [[]]
        for line in p["lines"]:
            if pieces[-1] and words(" ".join(pieces[-1] + [line])) > max_w:
                pieces.append([])
            pieces[-1].append(line)
        for k, lines in enumerate(pieces, 1):
            text = "\n".join(([p["title"]] if p["title"] else []) + lines)
            pid = f"{meta['short']}-{n}" + (f"-p{k}" if k > 1 else "")
            out.append({**meta, "para_id": pid, "para_no": "", "title": p["title"], "chapter": title,
                        "section": p["title"], "lead": title if n > 1 else "", "text": text, "notes": [],
                        "deleted": "[Deleted]" in text or "[*****]" in text, "n_words": words(text),
                        "chunker": "paragraph"})
    return out


def main(chunker=None):
    chunker = chunker or settings["ingest"]["chunker"]
    rows = list(csv.DictReader(open(MANIFEST)))
    # if one file changed upstream there are two rows for it, use the newest
    latest = {}
    for r in rows:
        latest[(r["version_tag"], r["part"])] = r
    all_chunks = []
    for r in latest.values():
        para = chunk_row(r)
        if chunker == "fixed":
            meta = {k: para[0][k] for k in ("short", "direction", "version_tag", "status", "is_current",
                                            "updated_as_on", "effective_date", "source_url", "part")}
            para = fixed_chunks(para, meta)
        ids = [c["para_id"] for c in para]
        dup = {i for i in ids if ids.count(i) > 1}
        if dup:
            raise SystemExit(f"duplicate para_id in {r['version_tag']} {r['part']}: {sorted(dup)[:10]}")
        for c in para:
            c["chunk_id"] = f"{c['version_tag']}:{c['para_id']}"
        all_chunks += para
        print(f"{r['version_tag']:16} {r['part']:8} {len(para):4} chunks")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out = OUT if chunker == "paragraph" else OUT.with_name("chunks_fixed.jsonl")
    with open(out, "w") as f:
        for c in all_chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"wrote {len(all_chunks)} chunks to {out.relative_to(ROOT)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunker", choices=["paragraph", "fixed"])
    main(ap.parse_args().chunker)
