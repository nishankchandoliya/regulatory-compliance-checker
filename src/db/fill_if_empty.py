"""First start in docker: RBI texts and loans go into the database. An existing one stays as it is"""
import subprocess
import sys

import psycopg

from src.config import ROOT, database_url

CHUNKS = ROOT / "data" / "processed" / "chunks.jsonl"
# some pdfs of RBI have to be saved by hand, so a new copy of the project can not build this file alone
MISSING = ("data/processed/chunks.jsonl with the RBI texts is missing. Get cache.tar.gz from the release "
           "page and run: python -m eval.export_cache --unpack cache.tar.gz")


def rows(conn, table, where="true"):
    if conn.execute("SELECT to_regclass(%s)", (table,)).fetchone()[0] is None:
        return 0
    return conn.execute(f"SELECT count(*) FROM {table} WHERE {where}").fetchone()[0]


def steps():
    """what still has to run. the loan step drops the tables, so it is only for a database without loans"""
    with psycopg.connect(database_url()) as conn:
        if not rows(conn, "loans") or not rows(conn, "chunks"):
            if not CHUNKS.exists():
                raise SystemExit(MISSING)
            return ["src.db.seed_loans", "src.ingest.embed"]
        # the vector column is made by the last step
        done = conn.execute("SELECT count(*) FROM pg_attribute WHERE attrelid = 'chunks'::regclass "
                            "AND attname = 'embedding' AND NOT attisdropped").fetchone()[0]
        if not done or rows(conn, "chunks", "embedding IS NULL"):
            return ["src.ingest.embed"]
    return []


def main():
    todo = steps()
    for name in todo:
        print(name, flush=True)
        subprocess.run([sys.executable, "-m", name], check=True)     #an error stops the start
    if not todo:
        print("database is ready")


if __name__ == "__main__":
    main()
