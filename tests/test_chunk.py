import json

import pytest

from src.config import ROOT, settings
from src.ingest import chunk
from src.ingest.download import status_of, text_block
from src.ingest.parse_rbi import parse_html

META = {"short": "RBC", "version_tag": "RBC_2026-07-01", "direction": "x", "status": "current"}


def T(text, kind="text", refs=None):
    return {"kind": kind, "text": text, "refs": refs or []}


def ids(blocks, meta=META):
    return [c["para_id"] for c in chunk.paragraph_chunks(blocks, meta)]


def by_id(blocks):
    return {c["para_id"]: c for c in chunk.paragraph_chunks(blocks, META)}


def test_para_and_subclauses():
    blocks = [T("Chapter III – Responsible Lending Conduct", "heading"),
              T("B. Key Facts Statement", "heading"),
              T("29. The following instructions shall apply:"), T("(1) An NBFC shall provide a KFS."),
              T("(2) The KFS shall have a validity period."), T("Explanation: Validity period refers to ..."),
              T("(3) The KFS shall include a computation sheet of APR."),
              T("(i) Illustration for computation of APR"),
              T("Sl. No. | Parameter | Details\n1 | Sanctioned Loan amount | 20,000", "table"),
              T("30. An NBFC shall adhere to the following:")]
    c = by_id(blocks)
    assert list(c) == ["RBC-29", "RBC-29-1", "RBC-29-2", "RBC-29-3", "RBC-30"]
    assert "Explanation" in c["RBC-29-2"]["text"]        # explanation stays with its clause
    assert "20,000" in c["RBC-29-3"]["text"]             # (i) item and table stay with (3)
    assert c["RBC-29-3"]["lead"].startswith("29. The following")
    assert c["RBC-29-3"]["para_no"] == "29(3)"
    assert c["RBC-29-1"]["chapter"].startswith("Chapter III")
    assert c["RBC-29-1"]["section"] == "B. Key Facts Statement"


def test_bare_number_and_title_only():
    blocks = [T("B. Applicability", "heading"), T("3."), T("(1) These Directions shall apply to NBFCs."),
              T("(2) They shall be partly applicable."), T("15. Comprehensive privacy policy"),
              T("(1) An NBFC shall have a privacy policy.")]
    c = by_id(blocks)
    assert list(c) == ["RBC-3-1", "RBC-3-2", "RBC-15-1"]   # "3." and the bare title are dropped
    assert c["RBC-3-1"]["lead"] == "B. Applicability"
    assert c["RBC-15-1"]["lead"] == "15. Comprehensive privacy policy"


def test_references_do_not_start_new_paragraphs():
    # numbers that go back are cross references or list rows, not new paragraphs
    blocks = [T("12. Grievance redressal"), T("(1) An NBFC shall name an officer."),
              T("(2) It shall reply in 30 days."),
              T("(1) refers to the officer named above."), T("5. as given in paragraph 5 above")]
    c = by_id(blocks)
    assert list(c) == ["RBC-12-1", "RBC-12-2"]
    assert "refers to the officer" in c["RBC-12-2"]["text"]
    assert "paragraph 5 above" in c["RBC-12-2"]["text"]


def test_dl_style_heading_numbers_and_roman():
    meta = {**META, "short": "DL"}
    blocks = [T("Chapter II: General Requirements", "heading"), T("5. Due diligence requirements", "heading"),
              T("i. Digital lending shall be under a contract."),
              T("ii. RE shall do enhanced due diligence."),
              T("6. Multiple lenders", "heading"), T("In cases where a LSP has many REs, each RE shall:"),
              T("i. LSP shall show all offers.")]
    c = {x["para_id"]: x for x in chunk.paragraph_chunks(blocks, meta)}
    assert list(c) == ["DL-5-i", "DL-5-ii", "DL-6", "DL-6-i"]
    assert c["DL-5-ii"]["lead"] == "5. Due diligence requirements"
    assert c["DL-6"]["title"] == "Multiple lenders"


def test_deleted_paragraph_and_notes():
    blocks = [T("30. General provisions"), T("31. [*****]", refs=[3]),
              T("Deleted with effect from April 1, 2026", "footnote", [3])]
    c = by_id(blocks)
    assert c["RBC-31"]["deleted"] is True
    assert c["RBC-31"]["notes"] == ["Deleted with effect from April 1, 2026"]
    assert c["RBC-30"]["deleted"] is False


def test_annex_numbers_get_their_own_space():
    blocks = [T("1. These Directions shall be called ..."), T("2. They come into force now."),
              T("Annex III: List of circulars repealed", "heading"),
              T("1. Circular one"), T("2. Circular two")]
    got = ids(blocks)
    assert got == ["RBC-1", "RBC-2", "RBC-ANIII", "RBC-ANIII-1", "RBC-ANIII-2"]
    assert len(got) == len(set(got))


def test_intro_before_first_paragraph():
    blocks = [T("RBI/2024-25/18"), T("Please refer to our instructions on KFS."), T("2. As announced ...")]
    assert ids(blocks) == ["RBC-intro", "RBC-2"]


def test_long_clause_is_split_at_items(monkeypatch):
    monkeypatch.setitem(settings["ingest"], "max_words", 20)
    items = [T(f"({r}) " + "word " * 9) for r in ["i", "ii", "iii", "iv"]]
    blocks = [T("4."), T("(1) For the purpose of these Directions:")] + items
    got = ids(blocks)
    assert got[0] == "RBC-4-1" and all(g.startswith("RBC-4-1-p") for g in got[1:])
    assert len(got) == len(set(got)) and len(got) > 1
    text = " ".join(c["text"] for c in chunk.paragraph_chunks(blocks, META))
    assert all(f"({r})" in text for r in ["i", "ii", "iii", "iv"])   # nothing lost in the split


def test_fixed_chunker_windows(monkeypatch):
    monkeypatch.setitem(settings["ingest"], "fixed_tokens", 20)
    monkeypatch.setitem(settings["ingest"], "fixed_overlap", 4)
    monkeypatch.setitem(settings["ingest"], "words_per_token", 1.0)
    paras = [{"para_id": f"RBC-{i}", "text": " ".join(f"w{i}_{k}" for k in range(15))} for i in range(4)]
    out = chunk.fixed_chunks(paras, META)
    assert all(c["n_words"] <= 20 for c in out)
    words = [w for c in out for w in c["text"].split()]
    assert {f"w{i}_{k}" for i in range(4) for k in range(15)} <= set(words)  # every word is covered
    assert out[0]["covers"] == ["RBC-0", "RBC-1"]


def test_parse_html_footnote_marker_and_layout(tmp_path):
    page = ('<html><body><table><tr class="tablecontent2"><td><table class="td"><tr><td>'
            '<p class="head">C. Definitions</p><p>31.<sup><a href="#f3">3</a></sup>[*****]</p>'
            '<p>(v) <sup>1</sup>[NBFC holding CoR as Type I NBFC].</p>'
            '<table class="tablebg"><tr><td>Table of Contents</td></tr><tr><td>1. Preamble</td></tr></table>'
            '<ol type="a"><li>first</li><li>second</li></ol>'
            '<p class="footnote"><sup>3</sup> Deleted with effect from April 1, 2026</p>'
            '</td></tr></table></td></tr></table></body></html>')
    p = tmp_path / "x_main.html"
    p.write_bytes(text_block(page))
    b = parse_html(p)
    # the contents table is skipped
    assert [x["kind"] for x in b] == ["heading", "text", "text", "item", "item", "footnote"]
    assert b[1]["text"] == "31. [*****]" and b[1]["refs"] == [3]
    assert b[2]["text"].startswith("(v) [NBFC")
    assert b[3]["text"] == "(a) first" and b[4]["text"] == "(b) second"


def test_text_block_needs_one_cell():
    with pytest.raises(ValueError):
        text_block("<html><body><p>bot check</p></body></html>")


def test_status_of():
    docs = [{"short": "CF", "version_tag": "CF_2025-11-28"}, {"short": "CF", "version_tag": "CF_2026-07-15"},
            {"short": "DL", "version_tag": "DL_2025-05-08"}]
    assert [status_of(d, docs) for d in docs] == ["superseded", "current", "withdrawn"]


# checks on the real corpus, only when `make ingest` has been run
CHUNKS = ROOT / "data" / "processed" / "chunks.jsonl"


@pytest.mark.skipif(not CHUNKS.exists(), reason="run make ingest first")
def test_real_corpus():
    rows = [json.loads(line) for line in open(CHUNKS)]
    cids = [r["chunk_id"] for r in rows]
    assert len(cids) == len(set(cids))
    cur = {r["para_id"]: r for r in rows if r["version_tag"] == "RBC_2026-07-01"}
    assert "Annual Percentage Rate" in cur["RBC-29-3"]["text"] and "20,000" in cur["RBC-29-3"]["text"]
    assert {"RBC-29-1", "RBC-29-2", "RBC-30"} <= set(cur)
    # every paragraph number from 1 to the last one is present in each version of the two directions
    for tag in {r["version_tag"] for r in rows if r["short"] in ("CF", "RBC")}:
        nums = {int(r["para_no"].split("(")[0]) for r in rows if r["version_tag"] == tag and r["para_no"]}
        assert nums == set(range(1, max(nums) + 1)), tag
    assert sum(r["is_current"] for r in rows) > 0


def test_dedupe_cells():
    from src.ingest.parse_rbi import dedupe_cells
    assert dedupe_cells("| 1 | Loan No. | Loan No. | Loan No. | Type |") == "| 1 | Loan No. | Type |"


def test_pdf_chunks_by_heading(monkeypatch):
    monkeypatch.setitem(settings["ingest"], "max_words", 12)
    meta = {**META, "short": "RBC-annex1"}
    blocks = [T("Annex I - Format of KFS", "heading"), T("Part 1 (Interest rate and fees)", "heading"),
              T("| 1 | Loan amount |\n| 2 | Loan term |\n| 3 | Interest rate |", "table"),
              T("Part 2 (Other information)", "heading"), T("[Deleted] 3")]
    out = chunk.pdf_chunks(blocks, meta)
    pids = [c["para_id"] for c in out]
    assert pids == ["RBC-annex1-2", "RBC-annex1-2-p2", "RBC-annex1-3"]  # empty annex title part skipped
    assert out[0]["text"].startswith("Part 1") and out[1]["text"].startswith("Part 1")
    assert out[2]["deleted"] is True
