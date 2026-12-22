"""Embed the rbi chunks and put the vectors into the chunks table (pgvector)

python -m src.ingest.embed              # fill the cache from chunks.jsonl, then write vectors to the db
python -m src.ingest.embed --no-db      # only fill the cache

Vectors are cached on disk keyed by sha256(model@revision + text), so the model only runs
for text it has not seen. A re-run after make seed-db takes seconds
"""
import argparse
import hashlib
import json
import time

import numpy as np
import psycopg

from src.config import ROOT, database_url, settings

CHUNKS = ROOT / "data" / "processed" / "chunks.jsonl"
CACHE_DIR = ROOT / "data" / "cache" / "embeddings"

cfg = settings["retrieval"]
_model = None


def passage_text(c):
    # what gets embedded and indexed for bm25. the lead holds the parent paragraph
    # (for 29(3) it is the "29. The following instructions ..." line), which gives context
    head = " ".join(x for x in [c["short"], c.get("para_no") or "", c.get("title") or ""] if x)
    parts = [head, c.get("section") or "", c.get("lead") or "", c["text"]]
    return "\n".join(p for p in parts if p.strip())


def model_tag():
    return f"{cfg['embed_model']}@{cfg['embed_revision']}"


def text_key(text):
    return hashlib.sha256((model_tag() + "\n" + text).encode()).hexdigest()


def get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer  # slow import, only when needed
        _model = SentenceTransformer(cfg["embed_model"], revision=cfg["embed_revision"], device="cpu")
        _model.max_seq_length = cfg["max_tokens"]
    return _model


def cache_path():
    name = cfg["embed_model"].replace("/", "__") + "-" + cfg["embed_revision"][:8]
    return CACHE_DIR / f"{name}.npz"


def load_cache():
    p = cache_path()
    if not p.exists():
        return {}
    data = np.load(p)
    return dict(zip(data["keys"].tolist(), data["vecs"], strict=True))


def save_cache(cache):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    keys = sorted(cache)
    vecs = np.stack([cache[k] for k in keys]).astype(np.float32)
    tmp = cache_path().with_suffix(".tmp.npz")
    np.savez(tmp, keys=np.array(keys), vecs=vecs)
    tmp.replace(cache_path())   # write then rename, so a crash never leaves half a cache


def embed_texts(texts, cache):
    """vectors for texts, in order. only the cache misses go through the model"""
    keys = [text_key(t) for t in texts]
    todo = sorted({k: t for k, t in zip(keys, texts, strict=True) if k not in cache}.items())
    if todo:
        model = get_model()
        t0 = time.time()
        vecs = model.encode([t for _, t in todo], batch_size=cfg["embed_batch"], normalize_embeddings=True,
                            show_progress_bar=len(todo) > 50)
        for (k, _), v in zip(todo, vecs, strict=True):
            cache[k] = v.astype(np.float32)
        print(f"embedded {len(todo)} new texts in {time.time() - t0:.1f}s")
    return [cache[k] for k in keys], len(todo)


def embed_query(query):
    # bge wants an instruction in front of short queries, not in front of passages
    v = get_model().encode([cfg["query_prefix"] + query], normalize_embeddings=True)[0]
    return v.astype(np.float32)


def count_long(texts):
    tok = get_model().tokenizer
    n = [len(tok(t)["input_ids"]) for t in texts]
    return sum(x > cfg["max_tokens"] for x in n)


def to_pg(v):
    return "[" + ",".join(f"{x:.7f}" for x in v) + "]"


def write_db(chunks, vecs):
    dim = cfg["embed_dim"]
    with psycopg.connect(database_url()) as conn, conn.cursor() as cur:
        col = cur.execute("""SELECT format_type(atttypid, atttypmod) FROM pg_attribute
                             WHERE attrelid = 'chunks'::regclass AND attname = 'embedding'""").fetchone()
        if col and col[0] != f"vector({dim})":   # model with another size was used before
            cur.execute("ALTER TABLE chunks DROP COLUMN embedding")
        cur.execute(f"ALTER TABLE chunks ADD COLUMN IF NOT EXISTS embedding vector({dim})")
        n_rows = cur.execute("SELECT count(*) FROM chunks").fetchone()[0]
        if n_rows == 0:
            print("chunks table is empty, run make seed-db first. vectors stay in the cache")
            return

        rows = [(to_pg(v), c["para_id"], c["version_tag"]) for c, v in zip(chunks, vecs, strict=True)]
        cur.executemany("""UPDATE chunks SET embedding = %s::vector
                           WHERE para_id = %s AND version_tag = %s""", rows)
        cur.execute("DROP INDEX IF EXISTS chunks_embedding_hnsw")
        cur.execute(f"""CREATE INDEX chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops)
                        WITH (m = {cfg['hnsw_m']}, ef_construction = {cfg['hnsw_ef_construction']})""")
        conn.commit()
        missing = cur.execute("SELECT count(*) FROM chunks WHERE embedding IS NULL").fetchone()[0]
        print(f"vectors in db: {n_rows - missing} of {n_rows} chunks, hnsw index rebuilt")
        if missing:
            print(f"WARNING {missing} db chunks have no vector (chunks.jsonl and the db are out of sync?)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-db", action="store_true")
    args = ap.parse_args()

    chunks = [json.loads(line) for line in open(CHUNKS)]
    texts = [passage_text(c) for c in chunks]
    cache = load_cache()
    vecs, n_new = embed_texts(texts, cache)
    if n_new:
        save_cache(cache)
        n_long = count_long(texts)
        print(f"texts over {cfg['max_tokens']} tokens (cut by the model): {n_long} of {len(texts)}")
    #old versions often repeat the same paragraph word for word, so unique texts < chunks
    print(f"{len(chunks)} chunks, {len(set(texts))} unique texts, {n_new} embedded now")
    print(f"model {model_tag()}")
    if not args.no_db:
        write_db(chunks, vecs)


if __name__ == "__main__":
    main()
