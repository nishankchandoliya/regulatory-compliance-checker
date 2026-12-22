import numpy as np
import psycopg
import pytest

from src.agent.rules import load_rules
from src.config import database_url
from src.ingest.embed import embed_query, load_cache, passage_text, text_key
from src.retrieval.bm25 import tokenize
from src.retrieval.hybrid import MODES, retrieve, rrf, vector_search


def h(cid):
    return {"chunk_id": cid}


def test_rrf_hand_example():
    # k = 60. A is 1st and 3rd: 1/61 + 1/63. B is 2nd and 1st: 1/62 + 1/61, so B wins
    out = rrf([[h("A"), h("B"), h("C")], [h("B"), h("D"), h("A")]], k=60)
    ids = [x["chunk_id"] for x in out]
    assert ids == ["B", "A", "D", "C"]
    assert out[0]["rrf_score"] == pytest.approx(1 / 62 + 1 / 61)
    assert out[1]["rrf_score"] == pytest.approx(1 / 61 + 1 / 63)
    assert out[2]["rrf_score"] == pytest.approx(1 / 62)   # D only in one list, rank 2


def test_rrf_k_decides_top_vs_agreement():
    lists = [[h("A"), h("B"), h("C")], [h("D"), h("E"), h("C")]]
    #A is 1st in one list, C is 3rd in both. k=0: A = 1, C = 2/3, so the single top wins
    assert rrf(lists, k=0)[0]["chunk_id"] == "A"
    # k=60: A = 1/61, C = 2/63, so agreement between the two lists wins
    assert rrf(lists, k=60)[0]["chunk_id"] == "C"


def test_tokenize_keeps_paragraph_numbers_and_hyphens():
    t = tokenize("As per para 29(3)(i), the cooling-off period and Loans")
    assert "29(3)(i)" in t and "29(3)" in t and "29" in t
    assert "coolingoff" in t and "cooling" in t and "off" in t
    assert "loan" in t          # plural stripped
    assert "the" not in t
    assert "not" in tokenize("shall not be charged")   # negation is kept on purpose


@pytest.fixture(scope="module")
def db():
    c = psycopg.connect(database_url(), connect_timeout=5)
    has_col = c.execute("""SELECT count(*) FROM information_schema.columns
                           WHERE table_name = 'chunks' AND column_name = 'embedding'""").fetchone()[0]
    n = c.execute("SELECT count(*) FROM chunks WHERE embedding IS NOT NULL").fetchone()[0] if has_col else 0
    if n == 0:
        c.close()
        pytest.skip("no vectors in the chunks table, run make seed-db and make embed first")
    yield c
    c.close()


@pytest.mark.parametrize("mode", MODES)
def test_only_current_versions(db, mode):
    current = {r[0] for r in db.execute(
        "SELECT version_tag || ':' || para_id FROM chunks WHERE is_current AND NOT deleted").fetchall()}
    # DL and KFS are only old text, so these queries would love to return them without the filter
    for q in ["digital lending guidelines September 2022", "key facts statement circular April 2024",
              "cooling-off period for digital loans"]:
        hits = retrieve(q, mode, k=10)["hits"]
        assert hits
        for x in hits:
            assert x["chunk_id"] in current and x["is_current"]


def test_filter_off_can_return_old_versions(db):
    # check the test above is not passing by luck: without the filter old text does come back
    hits = vector_search("cooling-off period for digital loans", 20, current_only=False)
    assert any(not x["is_current"] for x in hits)


def test_vector_search_matches_exact_search(db):
    # hnsw is approximate and the planner may pick another plan, so compare with brute force
    q = "penal charges must not be capitalised"
    rows = db.execute("""SELECT para_id, version_tag, short, para_no, title, section, lead, text FROM chunks
                         WHERE is_current AND NOT deleted""").fetchall()
    cols = ["para_id", "version_tag", "short", "para_no", "title", "section", "lead", "text"]
    chunks = [dict(zip(cols, r, strict=True)) for r in rows]
    cache = load_cache()
    mat = np.stack([cache[text_key(passage_text(c))] for c in chunks])
    sims = mat @ embed_query(q)
    exact = [f"{chunks[i]['version_tag']}:{chunks[i]['para_id']}" for i in np.argsort(-sims)[:10]]
    got = [x["chunk_id"] for x in vector_search(q, 10)]
    assert got == exact


@pytest.mark.parametrize("mode", ["hybrid", "hybrid_rerank"])
def test_cooling_off_query_finds_cf_11_1(db, mode):
    res = retrieve("cooling-off period for digital loans", mode)
    ids = [x["para_id"] for x in res["hits"]]
    assert len(ids) == 5
    assert "CF-11-1" in ids
    assert res["ms"]["total"] > 0


def test_rule_rewrite_uses_description(db):
    rule = next(r for r in load_rules() if r.id == "R12")
    res = retrieve("anything", "hybrid", rule=rule)
    assert rule.description.split()[0] in res["query"]
    assert "CF-11-1" in [x["para_id"] for x in res["hits"]]
