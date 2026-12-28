"""When may a saved report be used again? When everything that made it is the same

The key holds the file, the rules, the RBI texts, settings and prompts, our own code, the loan record as it
is in the database now and which model may see the document. Change one of them and the document is checked
again
"""
import hashlib
import json

from src.agent import llm
from src.agent.report import CATALOG, CONFIG
from src.config import ROOT


def code_hash():
    #a fix in the code changes answers too, not only a new prompt
    h = hashlib.sha256()
    for f in sorted((ROOT / "src").rglob("*.py")):
        if "ui" not in f.relative_to(ROOT).parts:
            h.update(f.name.encode() + f.read_bytes())
    return h.hexdigest()[:12]

CODE = code_hash()

def cache_key(doc_hash, facts, doc_type, judge):
    parts = {"doc": doc_hash, "catalog": CATALOG.catalog_version, "corpus": str(CATALOG.corpus_snapshot),
             "config": CONFIG, "code": CODE, "loan": facts, "doc_type": doc_type,
             "judge": llm.cfg["roles"][judge]["model"]}
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def find(conn, key):
    """the newest complete report for this key. one with a failed model call is never used again"""
    return conn.execute("""SELECT job_id FROM jobs WHERE cache_key = %s AND status = 'done'
                           AND (result->>'complete')::boolean ORDER BY finished_at DESC LIMIT 1""",
                           (key,)).fetchone()
