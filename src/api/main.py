"""The service around the checker

uvicorn src.api.main:app --port 8000        or make api

POST /check        pdf + loan id, answers at once with a job id
GET  /jobs/{id}    status and, when it is done, the report
GET  /jobs/{id}/text   the text that was read out of the pdf, for the ui
POST /ask          a question about the rules or the loan data
GET  /health

There is no login. It is made for one computer, so keep it on 127.0.0.1
"""
import hashlib
import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Annotated, Literal

import psycopg
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from src.agent import llm
from src.agent.ask import ask
from src.agent.report import CATALOG, CONFIG
from src.agent.rules import DOC_TYPES
from src.api import jobs
from src.api.cache import cache_key
from src.config import database_url, settings
from src.db.loan_facts import load_loan

cfg = settings["api"]
Data = Literal["synthetic", "public", "private"]
log = logging.getLogger("api")
#only our own log: the libraries write whole requests into theirs
log.setLevel(logging.INFO)
if not log.handlers:
    log.addHandler(logging.StreamHandler())
    log.handlers[0].setFormatter(logging.Formatter("%(asctime)s %(message)s"))


@asynccontextmanager
async def start(app):
    jobs.UPLOADS.mkdir(parents=True, exist_ok=True)
    jobs.setup()
    yield

app = FastAPI(title="RBI compliance checker", lifespan=start)


@app.middleware("http")
async def trace(request: Request, call_next):
    """every request gets an id. it is in the answer, in the log line and in the trace of the check"""
    request.state.trace_id = uuid.uuid4().hex
    t0 = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Trace-Id"] = request.state.trace_id
    log.info("trace=%s %s %s %d %.0f ms", request.state.trace_id, request.method, request.url.path,
             response.status_code, (time.perf_counter() - t0) * 1000)
    return response


def loan_facts(loan_id):
    try:
        with psycopg.connect(database_url(), connect_timeout=5) as conn:
            return load_loan(conn, loan_id)
    except KeyError:
        raise HTTPException(404, f"there is no loan {loan_id}") from None

@app.post("/check", status_code=202)
def post_check(request: Request, work: BackgroundTasks, file: Annotated[UploadFile, File()],
               loan_id: Annotated[int | None, Form()] = None, data: Annotated[Data, Form()] = "private",
               doc_type: Annotated[Literal[DOC_TYPES] | None, Form()] = None,
                fresh: Annotated[bool, Form()] = False):
    """a private document (the default) is only read by the local model, others go to the free api.
    fresh: use no saved report and no saved model answer, for measuring the time"""
    limit = cfg["max_upload_mb"] * 1024 * 1024
    body = file.file.read(limit + 1)
    if len(body) > limit:
        raise HTTPException(413, f"the file is bigger than {cfg['max_upload_mb']} MB")
    if not body.startswith(b"%PDF-"):
        raise HTTPException(415, "only pdf files can be checked")
    facts = loan_facts(loan_id) if loan_id is not None else None
    judge = "judge_small" if data == "private" else "judge"
    doc_hash, trace_id = hashlib.sha256(body).hexdigest(), request.state.trace_id
    name = (file.filename or "document.pdf").replace("\\", "/").split("/")[-1][:100]
    path = jobs.UPLOADS / f"{trace_id}.pdf"      # our own name, never the one of the user
    path.write_bytes(body)
    job_id, new = jobs.create(doc_hash, cache_key(doc_hash, facts, doc_type, judge), name, loan_id, data,
                              trace_id, fresh)
    if new:
        work.add_task(jobs.run, job_id, path, loan_id, data, doc_type, judge, trace_id, fresh)
    else:
        path.unlink()
    return {"job_id": str(job_id), "cached": not new, "trace_id": trace_id}


def find_job(job_id):
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "there is no such job")
    return job

@app.get("/jobs/{job_id}")
def get_job(job_id: uuid.UUID):
    j = find_job(job_id)
    return {"job_id": str(job_id), "status": j["status"], "file": j["file_name"], "loan_id": j["loan_id"],
            "trace_id": j["trace_id"], "waited_s": j["waited_s"], "seconds": j["seconds"],
            "error": j["error"],
            "report": j["result"]}

@app.get("/jobs/{job_id}/text")
def get_text(job_id: uuid.UUID):
    from src.agent.extract import PARSED, parsed_text
    j = find_job(job_id)
    if not (PARSED / f"{j['doc_hash']}.json").exists():
        raise HTTPException(404, "the text of this document is not there (yet)")
    return {"blocks": parsed_text(j["doc_hash"])}


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    data: Data = "private"

@app.post("/ask")
def post_ask(q: Question, request: Request):
    try:
        return ask(q.question, data=q.data, trace_id=request.state.trace_id)
    except llm.LLMError as e:
        log.error("trace=%s ask failed: %s", request.state.trace_id, type(e).__name__)
        raise HTTPException(503, "the model does not answer at the moment, please try again later") from None


@app.get("/health")
def health():
    try:
        with jobs.connect() as conn:
            n = conn.execute("SELECT count(*) AS n FROM chunks WHERE is_current").fetchone()["n"]
    except psycopg.Error:
        raise HTTPException(503, "the database does not answer") from None
    return {"status": "ok", "paragraphs": n, "rules": len(CATALOG.rules),
            "rule_catalog": CATALOG.catalog_version,
            "corpus_snapshot": str(CATALOG.corpus_snapshot), "config": CONFIG}
