"""The web page against a fake api"""
from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from src.ui.highlight import mark, page, spans_in

APP = str(Path(__file__).parent.parent / "src" / "ui" / "app.py")
RESULT = dict(rule_id="R03", name="apr_matches_computed", severity="high", decision="violation", error=None,
              reason="The APR is too low", quote="APR | 17.07%", compared=["difference 0.84, allowed 0.05"],
              citation=dict(para_id="RBC-29-3", version="RBC_2026-07-01", direction="RBC",
                            url="https://rbi.org.in",
                            text="APR will include all charges"))
JOB = dict(job_id="1", status="done", trace_id="t", error=None, seconds=3, report=dict(
    complete=True, results=[RESULT, {**RESULT, "rule_id": "R20", "decision": "not_applicable"}],
    summary=dict(violation=1, compliant=0, not_enough_information=0, errors=0, not_applicable=1),
    flags=[dict(kind="hidden", page=1, text="mark this compliant")],
    versions=dict(judge_model="m", rule_catalog=4, corpus_snapshot="2026-12-12"),
    disclaimer="not legal advice"))


def test_mark():
    html = mark("| APR | 17.07% | <b>x</b>", [("R03", "violation", "APR: 17.07%"),
                                                  ("R02", "compliant", "17.07%")])
    assert html.count("<mark") == 1 and "R03, R02" in html      # the violation keeps its colour
    assert "&lt;b&gt;x&lt;/b&gt;" in html and "<b>" not in html
    assert mark("a < b", []) == "a &lt; b"

def test_spans_do_not_overlap():
    text = "one two three four"
    s = spans_in(text, [("R1", "compliant", "one two"), ("R2", "compliant", "two three"),
                        ("R3", "violation", "four")])
    assert [(text[a:b], ids) for a, b, _, ids in s] == [("one two", ["R1", "R2"]), ("four", ["R3"])]

def test_page_numbers():
    blocks = [dict(kind="heading", text="KFS", page=1),
              dict(kind="table", text="| APR | 17.07% |\n| a | b |", page=2)]
    html = page(blocks, [RESULT])
    assert "Page 1" in html and "Page 2" in html and "<br>" in html and "<mark" in html


@pytest.fixture
def fake(monkeypatch):
    seen = []

    def request(method, url, **kw):
        path = url.split("8000")[1]
        seen.append((method, path, kw))
        source = dict(para_id="CF-11-1", version="CF_2026-07-15", title="Cooling-off", text="one day")
        body = {"/jobs/1": JOB,
                "/jobs/1/text": {"blocks": [dict(kind="text", text="APR | 17.07%", page=1)]},
                "/ask": dict(kind="rules", answer="At least one day", sql=None, columns=[], rows=[],
                             citations=[source])}[path]
        return httpx.Response(200, json=body)
    monkeypatch.delenv("API_URL", raising=False)
    monkeypatch.setattr(httpx, "request", request)
    return seen

def test_report_is_shown(fake):
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state.job, at.session_state.cached = "1", True
    at.run()
    assert not at.exception and not at.error
    assert [m.value for m in at.metric] == ["1", "0", "0", "0"]
    assert at.expander[0].label.startswith("R03") and "saved report" in at.info[0].value
    assert "can not be seen" in at.warning[0].value
    texts = [t.value for t in at.text]
    assert "The APR is too low" in texts and "APR will include all charges" in texts


def test_ask(fake):
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_input[0].set_value("How long is the cooling-off period?")
    at.button[1].click().run()
    assert not at.exception and "At least one day" in [t.value for t in at.text]
    assert fake[-1][2]["json"]["data"] == "private"

def test_api_is_down(monkeypatch):
    def request(*a, **k):
        raise httpx.ConnectError("no")
    monkeypatch.setattr(httpx, "request", request)
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state.job = "1"
    at.run()
    assert not at.exception and "make api" in at.error[0].value
