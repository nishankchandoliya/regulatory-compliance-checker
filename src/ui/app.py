"""Small web page for the api

streamlit run src/ui/app.py        or make ui (the api has to run, make api)
"""
import os
import sys
import time
from pathlib import Path

import httpx
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))     #streamlit only knows the folder of this file

from src.config import settings  # noqa: E402
from src.ui.highlight import page  # noqa: E402

API = os.environ.get("API_URL", settings["api"]["url"])
WORDS = {"violation": "Violation", "compliant": "Compliant",
         "not_enough_information": "Not enough information",
         "not_applicable": "Not applicable", None: "No decision"}
FLAGS = {"hidden": "Words that can not be seen on the page", "instruction": "Text that gives orders to the "
                                                                            "checker",
         "lookalike": "Letters of another alphabet that look like ours", "claim": "Says that RBI approved it",
         "metadata": "Orders to the checker in the properties of the pdf"}
KINDS = {"kfs": "Key Facts Statement", "sanction_letter": "Sanction letter",
         "loan_agreement": "Loan agreement"}
WHO = {"private": "Private: only the local model reads it (slow)",
       "synthetic": "Made up or public: may go to the free API"}


def call(method, path, **kw):
    """json of the answer, or None after showing what went wrong"""
    try:
        r = httpx.request(method, API + path, timeout=kw.pop("timeout", 30), **kw)
    except httpx.TransportError:
        st.error(f"The API at {API} does not answer. Start it with: make api")
        return None
    if r.is_success:
        return r.json()
    detail = r.json().get("detail") if "json" in r.headers.get("content-type", "") else r.text
    st.error(detail if isinstance(detail, str) else "The API did not accept this input")
    return None


def show_finding(r):
    with st.expander(f"{r['rule_id']} {r['name'].replace('_',
                                                         ' ')}: {WORDS[r['decision']]} ({r['severity']})",
                     expanded=r["decision"] == "violation"):
        # st.text shows it as it is, nothing in it becomes a link or a picture
        st.text(r["error"] or r["reason"])
        if r["quote"]:
            st.caption("From the document")
            st.text(r["quote"])
        if r["compared"]:
            st.caption("Compared with the loan record")
            st.text("\n".join(r["compared"]))
        c = r["citation"]
        st.caption(f"{c['direction']}, {c['para_id']}, version {c['version']}")
        if c.get("text"):
            st.text(c["text"])
        st.link_button("Open at RBI", c["url"])

def show_report(job):
    rep = job["report"]
    n = rep["summary"]
    cols = st.columns(4)
    for col, key in zip(cols, ("violation", "compliant", "not_enough_information", "errors"), strict=True):
        col.metric({"errors": "No decision"}.get(key) or WORDS[key], n[key])
    if not rep["complete"]:
        st.warning("Not complete: a model gave no usable answer for some rules. Send the document again to "
                   "retry")
    for f in rep.get("flags", []):
        st.warning(f"{FLAGS[f['kind']]}" + (f", page {f['page']}" if f["page"] else ""))
        st.text(f["text"])

    left, right = st.columns(2)
    with left:
        st.subheader("Findings")
        shown = [r for r in rep["results"] if r["decision"] != "not_applicable"]
        first = ["violation", None, "not_enough_information", "compliant"]
        for r in sorted(shown, key=lambda r: first.index(r["decision"])):
            show_finding(r)
        rest = [r["rule_id"] for r in rep["results"] if r["decision"] == "not_applicable"]
        if rest:
            st.caption(f"Not applicable: {', '.join(rest)}")
    with right:
        st.subheader("Document")
        text = call("GET", f"/jobs/{job['job_id']}/text")
        if text:
            with st.container(height=700):
                st.html(page(text["blocks"], rep["results"]))
    v = rep["versions"]
    st.caption(f"Judge {v['judge_model']}, rule catalog {v['rule_catalog']}, "
               f"RBI texts of {v['corpus_snapshot']}, trace {job['trace_id']}")
    st.caption(rep["disclaimer"])

def check_tab():
    with st.form("check"):
        file = st.file_uploader("Loan document (PDF)", type="pdf")
        loan = st.number_input("Loan ID (empty when the loan is not in the database)", min_value=1,
                               value=None, step=1)
        kind = st.selectbox("Type", [None, *KINDS],
                            format_func=lambda k: KINDS.get(k, "Read it from the title"))
        data = st.radio("What kind of document is it?", list(WHO), format_func=WHO.get)
        sent = st.form_submit_button("Check")
    if sent and not file:
        st.error("Choose a PDF first")
    elif sent:
        form = {"data": data}
        if loan:
            form["loan_id"] = int(loan)
        if kind:
            form["doc_type"] = kind
        r = call("POST", "/check", files={"file": (file.name, file.getvalue(), "application/pdf")}, data=form)
        if r:
            st.session_state.job, st.session_state.cached = r["job_id"], r["cached"]
        else:
            st.session_state.pop("job", None)
    if "job" not in st.session_state:
        return
    place = st.empty()
    while True:
        job = call("GET", f"/jobs/{st.session_state.job}")
        if job is None or job["status"] in ("done", "failed"):
            break
        place.info(f"{job['status']}, {job['seconds'] or 0:.0f} s. A check takes a few minutes")
        time.sleep(2)
    place.empty()
    if job and job["status"] == "failed":
        st.error(job["error"])
    elif job:
        if st.session_state.cached:
            st.info("This document was checked before, this is the saved report")
        show_report(job)


def ask_tab():
    with st.form("ask"):
        q = st.text_input("Question about the RBI rules or the loan data", max_chars=500)
        private = st.checkbox("The question holds personal data (local model)", value=True)
        sent = st.form_submit_button("Ask")
    if not sent or len(q.strip()) < 3:
        return
    with st.spinner("Searching the RBI texts"):
        body = {"question": q, "data": "private" if private else "public"}
        r = call("POST", "/ask", json=body, timeout=300)
    if r is None:
        return
    st.text(r["answer"])
    if r["kind"] == "loan_data":
        st.dataframe([dict(zip(r["columns"], row, strict=True)) for row in r["rows"]])
        st.code(r["sql"], language="sql")
    for c in r["citations"]:
        with st.expander(f"{c['para_id']}, version {c['version']}: {c['title'] or ''}", expanded=True):
            st.text(c["text"])


st.set_page_config(page_title="RBI compliance checker", layout="wide", menu_items={})
st.title("RBI compliance checker")
one, two = st.tabs(["Check a document", "Ask"])
with one:
    check_tab()
with two:
    ask_tab()
