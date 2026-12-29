"""One row per check in the table jobs. A check takes minutes, so POST /check only makes the row and starts
the work

queued -> running -> done or failed. seed_loans.py does not touch this table, the reports stay when the loans
are made again (the cache looks at the loan record itself)
"""
import logging
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.agent import extract
from src.agent.graph import check
from src.api import cache
from src.config import ROOT, database_url, settings

UPLOADS = ROOT / "data" / "processed" / "uploads"
log = logging.getLogger("api")

TABLE = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id      uuid PRIMARY KEY,
    trace_id    text NOT NULL,          -- the same id as in the log and in the trace of the check
    doc_hash    text NOT NULL,
    cache_key   text NOT NULL,
    file_name   text NOT NULL,
    loan_id     int,
    data        text NOT NULL,          -- synthetic, public or private
    status      text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
    result      jsonb,
    error       text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    started_at  timestamptz,
    finished_at timestamptz
);
-- the same document can wait or run only once
CREATE UNIQUE INDEX IF NOT EXISTS jobs_open ON jobs (cache_key) WHERE status IN ('queued', 'running');
CREATE INDEX IF NOT EXISTS jobs_cache ON jobs (cache_key, finished_at)
"""

#two documents at once would need the memory twice and wait for the same models
_one_at_a_time = threading.Lock()


def connect():
    return psycopg.connect(database_url(), connect_timeout=5, row_factory=dict_row)

def setup():
    with connect() as conn:
        for part in TABLE.split(";\n"):
            conn.execute(part)
        # the work of these died with the old process
        conn.execute("""UPDATE jobs SET status = 'failed', finished_at = now(),
                        error = 'the server was restarted, please send the document again'
                        WHERE status IN ('queued', 'running')""")
    if not settings["api"]["keep_uploads"]:
        for f in UPLOADS.glob("*.pdf"):
            f.unlink()

def create(doc_hash, key, file_name, loan_id, data, trace_id, fresh=False):
    """returns (job id, is it new). an open job or a finished report for the same thing is used again,
    with fresh only an open one"""
    with connect() as conn:
        old = None if fresh else cache.find(conn, key)
        if old:
            return old["job_id"], False
        new = conn.execute("""INSERT INTO jobs (job_id, trace_id, doc_hash, cache_key,
                                                file_name, loan_id, data)
                              VALUES (%s, %s, %s, %s, %s, %s, %s)
                              ON CONFLICT (cache_key) WHERE status IN ('queued', 'running') DO NOTHING
                              RETURNING job_id""",
                           (uuid.uuid4(), trace_id, doc_hash, key, file_name, loan_id, data)).fetchone()
        if new:
            return new["job_id"], True
        row = conn.execute("""SELECT job_id FROM jobs WHERE cache_key = %s
                              ORDER BY created_at DESC LIMIT 1""", (key,)).fetchone()
        return row["job_id"], False

def get(job_id):
    with connect() as conn:
        return conn.execute("""SELECT *, extract(epoch FROM started_at - created_at)::float AS waited_s,
                               extract(epoch FROM coalesce(finished_at, now()) - started_at)::float AS seconds
                               FROM jobs WHERE job_id = %s""", (job_id,)).fetchone()


def finish(job_id, status, result=None, error=None):
    with connect() as conn:
        conn.execute("UPDATE jobs SET status = %s, result = %s, error = %s, finished_at = now() WHERE "
                     "job_id = %s",
                     (status, Jsonb(result) if result else None, error, job_id))

@contextmanager
def nothing_saved(fresh):
    """for a fair time the document is also read again, into a folder that is thrown away"""
    if not fresh:
        yield
        return
    old = extract.PARSED
    with TemporaryDirectory() as d:
        extract.PARSED = Path(d)
        try:
            yield
        finally:
            extract.PARSED = old


def run(job_id, path, loan_id, data, doc_type, judge, trace_id, fresh=False):
    """the background work. it must never raise, nobody would see it"""
    try:
        with _one_at_a_time:
            with connect() as conn:
                conn.execute("UPDATE jobs SET status = 'running', started_at = now() WHERE job_id = %s",
                             (job_id,))
            with nothing_saved(fresh):
                report, _ = check(path, loan_id, data=data, doc_type=doc_type, judge=judge, trace_id=trace_id,
                                  use_cache=not fresh)
        finish(job_id, "done", report)
    except Exception as e:
        log.error("trace=%s job=%s failed: %s", trace_id, job_id, type(e).__name__)
        # a plain ValueError has our own words ("can not tell what kind of document this is"). any other text
        #can hold parts of the document, so only the type goes out
        why = str(e) if type(e) is ValueError else f"the check stopped with an error ({type(e).__name__})"
        finish(job_id, "failed", error=f"{why}, trace {trace_id}")
    finally:
        if not settings["api"]["keep_uploads"]:
            path.unlink(missing_ok=True)
