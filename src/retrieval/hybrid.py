"""Search over the rbi chunks. One entry point: retrieve(query, mode)

modes:
  vector         pgvector cosine search, top 5
  bm25           keyword search, top 5
  hybrid         top 50 of each, merged with reciprocal rank fusion, top 5
  hybrid_rerank  hybrid top 20, then the cross-encoder picks the best 5

Only current, not deleted paragraphs are searched (the filter is applied before ranking)

python -m src.retrieval.hybrid "cooling-off period for digital loans"
python -m src.retrieval.hybrid "penal charges" --mode bm25
"""
import argparse
import logging
import time

import psycopg

from src.config import database_url, settings
from src.ingest.embed import embed_query, passage_text, to_pg
from src.retrieval.bm25 import BM25Index
from src.retrieval.rerank import rerank

MODES = ["vector", "bm25", "hybrid", "hybrid_rerank"]
cfg = settings["retrieval"]
log = logging.getLogger("retrieval")

COLS = "para_id, version_tag, short, direction, para_no, title, section, lead, text, is_current"
WHERE_CURRENT = "is_current AND NOT deleted"
_bm25 = {}



def chunk_id(c):
    return f"{c['version_tag']}:{c['para_id']}"


def as_hit(row):
    c = dict(zip([x.strip() for x in COLS.split(",")], row, strict=True))
    c["chunk_id"] = chunk_id(c)
    c["passage"] = passage_text(c)
    return c


def vector_search(query, k, current_only=True):
    qv = to_pg(embed_query(query))
    where = WHERE_CURRENT if current_only else "NOT deleted"
    with psycopg.connect(database_url()) as conn, conn.cursor() as cur:
        # with a filter, plain hnsw looks at ef_search rows and THEN drops old versions, which can
        # leave fewer than k. iterative scan keeps walking the graph until k rows pass the filter
        cur.execute(f"SET LOCAL hnsw.ef_search = {int(cfg['hnsw_ef_search'])}")
        cur.execute("SET LOCAL hnsw.iterative_scan = strict_order")
        rows = cur.execute(f"""SELECT {COLS}, 1 - (embedding <=> %s::vector) FROM chunks
                               WHERE {where} AND embedding IS NOT NULL
                               ORDER BY embedding <=> %s::vector LIMIT %s""", (qv, qv, k)).fetchall()
    out = []
    for r in rows:
        h = as_hit(r[:-1])
        h["vector_score"] = float(r[-1])
        out.append(h)
    return out


def bm25_index(current_only=True):
    if current_only not in _bm25:
        where = WHERE_CURRENT if current_only else "NOT deleted"
        with psycopg.connect(database_url()) as conn:
            sql = f"SELECT {COLS} FROM chunks WHERE {where} ORDER BY version_tag, para_id"
            rows = conn.execute(sql).fetchall()
        hits = [as_hit(r) for r in rows]
        _bm25[current_only] = BM25Index(hits, [h["passage"] for h in hits])
    return _bm25[current_only]


def bm25_search(query, k, current_only=True):
    out = []
    for c, s in bm25_index(current_only).search(query, k):
        h = dict(c)   # copy, the index keeps its own chunks
        h["bm25_score"] = s
        out.append(h)
    return out


def rrf(lists, k):
    """reciprocal rank fusion: score = sum over lists of 1 / (k + rank), rank starts at 1.
    only ranks are used, so the very different score scales of bm25 and cosine do not matter"""
    scores, first = {}, {}
    for hits in lists:
        for rank, h in enumerate(hits, start=1):
            cid = h["chunk_id"]
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
            first.setdefault(cid, {}).update(h)   # keep every score we have for this chunk
    order = sorted(scores, key=lambda cid: (-scores[cid], cid))  #chunk id breaks ties, order stays stable
    out = []
    for cid in order:
        h = first[cid]
        h["rrf_score"] = scores[cid]
        out.append(h)
    return out


def rule_query(rule):
    #query rewriting: a short question misses words the paragraph uses, the rule description has them
    return f"{rule.name.replace('_', ' ')}. {rule.description}"



def retrieve(query, mode="hybrid_rerank", k=None, rule=None, current_only=True):
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    k = k or cfg["rerank_out"]
    if rule is not None and cfg["rewrite_with_rule"]:
        query = rule_query(rule)

    ms = {}
    t0 = time.perf_counter()
    if mode == "vector":
        hits = vector_search(query, k, current_only)
        ms["vector"] = (time.perf_counter() - t0) * 1000
    elif mode == "bm25":
        hits = bm25_search(query, k, current_only)
        ms["bm25"] = (time.perf_counter() - t0) * 1000
    else:
        n = cfg["top_k_each"]
        vec = vector_search(query, n, current_only)
        t1 = time.perf_counter()
        kw = bm25_search(query, n, current_only)
        t2 = time.perf_counter()
        hits = rrf([vec, kw], cfg["rrf_k"])
        ms["vector"], ms["bm25"] = (t1 - t0) * 1000, (t2 - t1) * 1000
        if mode == "hybrid":
            hits = hits[:k]
        else:
            t3 = time.perf_counter()
            hits = rerank(query, hits[:cfg["rerank_in"]], k)
            ms["rerank"] = (time.perf_counter() - t3) * 1000

    ms["total"] = (time.perf_counter() - t0) * 1000
    # no text of the question here, it can hold personal data
    log.info("mode=%s ms=%s", mode, {a: round(b, 1) for a, b in ms.items()})
    return {"query": query, "mode": mode, "hits": hits, "ms": ms}



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("--mode", choices=MODES + ["all"], default="all")
    ap.add_argument("-k", type=int, default=None)
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)

    for mode in (MODES if args.mode == "all" else [args.mode]):
        retrieve(args.query, mode, args.k)   # first call loads models and builds bm25, not a fair time
        res = retrieve(args.query, mode, args.k)
        times = " ".join(f"{a}={b:.0f}ms" for a, b in res["ms"].items())
        print(f"\n== {mode}  ({times})")
        for i, h in enumerate(res["hits"], 1):
            first_line = h["text"].replace("\n", " ")[:90]
            print(f"{i}. {h['chunk_id']:28s} {first_line}")


if __name__ == "__main__":
    main()
