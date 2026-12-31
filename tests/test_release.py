"""What goes out: the archive with saved answers, the demo page and the first start of the database"""
import pytest

from eval import export_cache as ex
from eval import reproduce
from src.db import fill_if_empty
from src.ui import demo_page

SECRET = "the borrower agrees to pay the lender of this very special form eleven rupees every single sunday"


def entry(prompt, data="synthetic", system=None, text="ok"):
    return {"data": data, "request": {"prompt": prompt, "system": system}, "reply": {"text": text}}

def test_text_of_a_real_form_is_found():
    real = ex.runs_of(SECRET)
    question = ex.PUBLIC[1] + " and so on"
    assert ex.why_not(entry("nothing special in here"), real, set()) is None
    assert ex.why_not(entry("what is a KFS?", "public", question), real, set()) is None
    # the label says synthetic, the text says something else
    assert ex.why_not(entry(f"Part 2: {SECRET.upper()}!"), real, set()) == "text of a real document"
    assert ex.why_not(entry("short", text=SECRET), real, set()) == "text of a real document"
    assert ex.why_not(entry("short", "private"), real, set()) == "private"
    #a short piece of a real form has no 12 words in a row
    assert ex.why_not(entry("eleven rupees", "public"), real, set())
    # the same words in our own documents are fine
    assert ex.why_not(entry(SECRET), real, ex.runs_of(SECRET)) is None


def test_no_export_without_the_real_texts(tmp_path):
    with pytest.raises(SystemExit, match="never parsed"):
        ex.real_text(tmp_path)

def test_archive_is_always_the_same(monkeypatch, tmp_path):
    monkeypatch.setattr(ex, "DATA", tmp_path / "data")
    a, b = (tmp_path / "data" / n for n in ("x/a.json", "b.json"))
    a.parent.mkdir(parents=True)
    a.write_text("1")
    b.write_text("2")
    one = ex.pack([a, b], tmp_path / "one.tar.gz")
    b.touch()
    assert one == ex.pack([b, a], tmp_path / "two.tar.gz")
    ex.unpack(tmp_path / "one.tar.gz", one, tmp_path / "new")
    assert (tmp_path / "new" / "x" / "a.json").read_text() == "1"
    with pytest.raises(SystemExit, match="not the file"):
        ex.unpack(tmp_path / "one.tar.gz", "0" * 64, tmp_path / "new")



def result(**more):
    c = {"para_id": "CF-9-1", "direction": "Credit <Facilities>", "url": "https://rbi.org.in/x",
         "version": "v1"}
    return {"rule_id": "R01", "name": "apr_shown", "decision": "violation", "quote": "APR <b>12%</b>",
            "reason": "differs", "error": None, "compared": [], "citation": c, **more}

def saved(*results):
    n = dict(violation=1, compliant=0, not_enough_information=0, errors=0)
    return {"doc_id": "syn_001", "blocks": [{"text": "APR <b>12%</b> <script>x()</script>", "page": 1,
                                             "kind": "text"}],
            "report": {"document": {"doc_type": "kfs"}, "results": list(results), "summary": n,
                       "versions": {"judge_model": "m", "corpus_snapshot": "2026-07-15"},
                       "created_at": "2026-12-28T10:00", "disclaimer": "no legal advice"}}

def test_demo_page_shows_text_as_text():
    bad = result(citation={**result()["citation"], "url": "javascript:x()"})
    html = demo_page.build([saved(result(), bad, result(decision="not_applicable", name="hidden_rule"))])
    assert "<script" not in html and "&lt;script&gt;" in html and "javascript:" not in html
    assert "hidden rule" not in html and 'href="https://rbi.org.in/x"' in html
    assert "<mark" in html and "no legal advice" in html


def test_demo_page_shows_no_test_document():
    from eval.eval_checker import load_docs
    with pytest.raises(SystemExit, match="test document"):
        demo_page.save([load_docs("test")[0]["doc_id"]])



class Conn:
    """answers in the order of the questions in steps()"""
    def __init__(self, tables, open_=0, column=1):
        self.tables, self.open_, self.column = tables, open_, column

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def execute(self, sql, args=None):
        if "to_regclass(" in sql:
            self.got = args[0] if args[0] in self.tables else None
        elif "pg_attribute" in sql:
            self.got = self.column
        else:
            self.got = self.open_ if "IS NULL" in sql else self.tables[sql.split("FROM ")[1].split()[0]]
        return self

    def fetchone(self):
        return [self.got]

@pytest.mark.parametrize("conn, want", [
    (Conn({}), ["src.db.seed_loans", "src.ingest.embed"]),
    (Conn({"loans": 5, "chunks": 0}), ["src.db.seed_loans", "src.ingest.embed"]),
    (Conn({"loans": 5, "chunks": 9}, column=0), ["src.ingest.embed"]),      # loans are not made again
    (Conn({"loans": 5, "chunks": 9}, open_=3), ["src.ingest.embed"]),
    (Conn({"loans": 5, "chunks": 9}), [])])
def test_first_start(monkeypatch, tmp_path, conn, want):
    monkeypatch.setattr(fill_if_empty.psycopg, "connect", lambda url: conn)
    monkeypatch.setattr(fill_if_empty, "CHUNKS", tmp_path)
    assert fill_if_empty.steps() == want
    monkeypatch.setattr(fill_if_empty, "CHUNKS", tmp_path / "no")
    if want[:1] == ["src.db.seed_loans"]:
        with pytest.raises(SystemExit, match="cache.tar.gz"):
            fill_if_empty.steps()
    else:
        assert fill_if_empty.steps() == want


def test_real_documents_are_not_rebuilt(monkeypatch, tmp_path):
    for name in ("full_dev", "full_small_dev", "full_real"):
        (tmp_path / f"checker_{name}.json").write_text("{}")
    monkeypatch.setattr(reproduce.ec, "REPORTS", tmp_path)
    assert [x[:2] for x in reproduce.saved_reports()] == [("full", "dev"), ("full_small", "dev")]

def test_only_cut_answers_may_be_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(reproduce.llm, "CACHE_DIR", tmp_path)
    missing, keys = [], []
    monkeypatch.setattr(reproduce.llm, "request_key", lambda req: keys.append(req["prompt"]) or req["prompt"])
    with reproduce.only_saved({"was cut"}, missing):
        for prompt in ("was cut", "nobody knows"):
            with pytest.raises(reproduce.llm.CutError):
                reproduce.llm.call("judge", prompt, data="synthetic")
    assert missing == ["nobody knows"] and "was cut" in keys
