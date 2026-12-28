"""Scores on tiny examples with known answers"""
import numpy as np
import pytest

from eval import eval_checker as ec
from eval.stats import f1_ci, f1_diff, mcnemar, prf, wilson


def item(doc, rule, want, got, **kw):
    return {**dict(doc_id=doc, rule_id=rule, want=want, got=got, note="", evidence=[], quote="", reason="",
                   para_id="", error=None), **kw}

V, C, N = ec.DECISIONS

def test_prf():
    assert prf(3, 1, 2) == (0.75, 0.6, pytest.approx(2 / 3))
    assert prf(0, 0, 0) == (0.0, 0.0, 0.0)

def test_counts_and_unknown_answers():
    rows = [item("a", "R01", V, V), item("a", "R02", V, N), item("a", "R03", C, V), item("b", "R01", C, None),
            item("b", "R02", N, C), item("b", "R03", V, None)]
    #not enough information and no answer are both "not flagged"
    assert ec.counts(rows, ["a", "b"]) == [[1, 1, 1], [0, 0, 1]]
    s = ec.score(rows)
    assert (s["tp"], s["fp"], s["fn"], s["docs"], s["pairs"]) == (1, 1, 2, 2, 6)
    assert s["f1"] == pytest.approx(0.4)


def test_bootstrap_over_documents():
    same = [[2, 0, 0]] * 10
    assert f1_ci(same) == (1.0, 1.0)
    mixed = [[1, 0, 0], [0, 1, 1]] * 20
    lo, hi = f1_ci(mixed)
    assert lo < 0.5 < hi and f1_ci(mixed) == (lo, hi)      # seeded, so always the same
    # ten decisions in one document are one draw, not ten: the interval has to be wide
    few = f1_ci([[10, 0, 0], [0, 10, 10]] * 2)
    assert few[1] - few[0] > hi - lo

def test_paired_difference():
    a, b = [[1, 0, 0], [1, 0, 0], [0, 0, 1]] * 10, [[1, 0, 0], [0, 0, 1], [0, 0, 1]] * 10
    d, lo, hi = f1_diff(a, b)
    assert d == pytest.approx(0.8 - 0.5) and 0 < lo < d < hi
    assert f1_diff(a, a) == (0.0, 0.0, 0.0)
    with pytest.raises(ValueError):
        f1_diff(a, b[:-1])

def test_mcnemar():
    # 1 against 7: p = 2 * (1 + 8) / 2^8
    a, b = [True] * 7 + [False] + [True] * 5, [False] * 7 + [True] + [True] * 5
    assert mcnemar(a, b) == (7, 1, pytest.approx(2 * 9 / 256))
    assert mcnemar([True, False], [True, False]) == (0, 0, 1.0)
    assert mcnemar([True, False], [False, True])[2] == 1.0
    # many items as numpy values, 0.41599 is what scipy's binomtest says for 33 of 74
    a = np.array([True] * 41 + [False] * 33)
    assert mcnemar(a, ~a) == (41, 33, pytest.approx(0.41599, abs=1e-5))


def test_wilson():
    lo, hi = wilson(13, 15)       # 13 of 15 found: about 62% to 96%
    assert lo == pytest.approx(0.62, abs=0.01) and hi == pytest.approx(0.96, abs=0.01)
    assert wilson(15, 15)[1] == 1.0 and wilson(15, 15)[0] < 0.85


def test_token_f1():
    assert ec.token_f1("APR | 24.5%", "apr 24.5 %") == 1.0
    assert ec.token_f1("a b", "b c") == 0.5 and ec.token_f1("a", "b") == 0.0 and ec.token_f1("", "b") == 0.0


def test_measure(monkeypatch):
    rules = ec.load_rules()[:3]
    right = rules[0].source.para_id
    paras = {(right, "x"): {"is_current": True}, ("OLD-1", "x"): {"is_current": False}}
    rows = [item("a", "R01", V, V, para_id=right, evidence=["valid 2 working days"], quote="valid 2 days"),
            item("a", "R02", C, C), item("b", "R02", N, C),
            item("b", "R01", V, V, para_id="OLD-1", evidence=["valid for one day"], quote="something else")]
    m = ec.measure(rows, rules, paras, {"a": "kfs", "b": "kfs"})
    assert m["f1"] == 1.0 and m["citation"] == [1, 2] and m["evidence"] == [1, 2]
    assert m["documents_all_right"] == [1, 2]       # b has an unknown value that was called compliant
    assert m["confusion"][N][C] == 1 and m["by_rule"]["R01"]["tp"] == 2 and m["by_kind"]["kfs"]["docs"] == 2


def test_run_goes_on_where_it_stopped(monkeypatch, tmp_path):
    docs = [{"doc_id": i, "split": "dev", "sha256": i * 3} for i in ("a", "b", "c")]
    monkeypatch.setattr(ec, "RUNS", tmp_path)
    monkeypatch.setattr(ec, "load_docs", lambda which: docs)
    busy, asked = {"b"}, []

    def fake(doc, judge):
        asked.append(doc["doc_id"])
        err = "gemma failed 8 times, last 503" if doc["doc_id"] in busy else None
        return [{**ec.NOTHING, "rule_id": "R01", "decision": None if err else C, "error": err}], []

    monkeypatch.setattr(ec, "runner", lambda system: fake)
    assert ec.run("full", "full", "dev30", "judge") == 1
    assert set(ec.load_run("full", "dev")) == {"a", "c"}
    busy.clear()
    assert ec.run("full", "full", "dev", "judge") == 0
    assert sorted(asked[:3]) == ["a", "b", "c"] and asked[3:] == ["b"]     # only the open one again
    assert len((tmp_path / "full_dev.jsonl").read_text().splitlines()) == 3
    docs[0]["sha256"] = "new"      # a changed document has to run again
    assert set(ec.load_run("full", "dev")) == {"b", "c"}


def test_two_versions_are_never_mixed(monkeypatch, tmp_path):
    docs = [{"doc_id": i, "split": "x", "sha256": "s"} for i in ("a", "b")]
    monkeypatch.setattr(ec, "RUNS", tmp_path)
    monkeypatch.setattr(ec, "load_docs", lambda which: docs)
    monkeypatch.setattr(ec, "runner", lambda system: lambda doc, judge: ([{**ec.NOTHING, "error": None}], []))
    now = ["small", "v1"]
    monkeypatch.setattr(ec, "setup_of", lambda system, judge: now)
    assert ec.run("full", "full", "test", "judge") == 0
    first = ec.load_run("full", "test")
    now = ["small", "v2"]
    assert ec.run("b1", "b1", "test", "judge") == 0
    with pytest.raises(SystemExit):         # one run on test, a new prompt does not get a second one
        ec.run("full", "full", "test", "judge")
    assert ec.load_run("full", "test") == first and len(first) == 2
    assert ec.run("full", "full", "dev", "judge") == 0
    now = ["small", "v3"]
    docs.append({"doc_id": "c", "split": "x", "sha256": "s"})
    assert ec.run("full", "full", "dev", "judge") == 0         # all three again
    assert {r["setup"][1] for r in ec.load_run("full", "dev").values()} == {"v3"}
    assert len(ec.load_run("full", "dev", ["small", "v2"])) == 2


def test_version_changes_with_the_prompts(monkeypatch, tmp_path):
    a = ec.setup_of("b1", "judge")
    assert a == ec.setup_of("b1", "judge") and a[0] and a != ec.setup_of("b2", "judge")
    assert ec.setup_of("b0", "judge")[0] == ""
    monkeypatch.setitem(ec.settings["agent"], "judge_max_tokens", 1)
    assert ec.setup_of("b1", "judge")[1] != a[1]


def test_run_stops_when_the_model_is_gone(monkeypatch, tmp_path):
    docs = [{"doc_id": str(i), "split": "dev", "sha256": "x"} for i in range(10)]
    monkeypatch.setattr(ec, "RUNS", tmp_path)
    monkeypatch.setattr(ec, "load_docs", lambda which: docs)
    asked = []

    def dead(doc, judge):
        asked.append(doc["doc_id"])
        return [{**ec.NOTHING, "rule_id": "R01", "error": "failed 8 times, last 503"}], []

    monkeypatch.setattr(ec, "runner", lambda system: dead)
    assert ec.run("full", "full", "dev", "judge") == 10
    assert 3 <= len(asked) < 7      # 4 at a time, so a few may be on their way already


def test_refused_answer_is_a_result_but_a_busy_server_is_not():
    assert not ec.no_answer(None) and not ec.no_answer("answer refused twice, para_id must be X")
    assert ec.no_answer("gemma-4-31b-it failed 8 times, last 503")


def test_frozen_files_are_unchanged():
    ec.check_frozen()

def test_quick_set():
    docs = ec.load_docs("dev30")
    assert len(docs) == 30 and {d["split"] for d in docs} == {"dev"}


def test_baseline_sees_no_calculated_values(monkeypatch):
    from decimal import Decimal

    from eval import baselines
    facts = dict(product=dict(name="P", is_digital=True, cooling_off_days=3, lsp_name=None),
                 lender=dict(name="L", grievance_officer="O", grievance_phone="1", grievance_email="e"),
                 principal=Decimal(1000), annual_rate=Decimal(12), tenure_months=1,
                 sanction_date="2026-01-01", processing_fee=Decimal(10), charges=[], apr=Decimal("99.99"),
                 schedule=[dict(instalment_no=1, due_date="2026-02-01", amount=Decimal(1010))])
    text = baselines.record(facts)
    assert "99.99" not in text and "1, 2026-02-01, 1010" in text      # the APR would be the answer
    said = {r.id: baselines.asks(r) for r in baselines.RULES}
    assert said["R03"].endswith("(allowed difference: 0.05 percentage points)")
    assert "allowed" not in said["R14"]


def test_baseline_gets_the_whole_schedule(monkeypatch):
    from eval import baselines
    parsed = baselines.ex.parse_doc(ec.ROOT / "tests" / "fixtures" / "kfs_clean.html")
    monkeypatch.setattr(baselines, "record", lambda facts, schedule: f"record, schedule {schedule}")
    rule = next(r for r in baselines.RULES if r.id == "R05")
    ext = {"fields": dict.fromkeys(baselines.ex.FIELDS)}
    text = baselines.b2_prompt(rule, {"doc_type": "kfs"}, parsed, {}, ext)
    rows = baselines.ex.read_schedule(parsed["blocks"])
    assert len(rows) == 6 and all(f"{r.instalment_no} | " in text and r.interest in text for r in rows)
    assert "schedule True" in text and "more rows like this one" not in text


def test_draw_for_the_citation_check():
    from eval.draw_findings import draw
    one = dict(rule_id="R01", quote="q", reason="r", para_id="RBC-29-2")
    saved = {f"d{i}": {"results": [{**one, "decision": d} for d in ("violation", "compliant")]}
             for i in range(30)}
    a = draw(saved, dict.fromkeys(saved, "x.pdf"), n=10)
    assert len(a) == 10 and a == draw(saved, dict.fromkeys(saved, "x.pdf"), n=10)    # same seed, same draw
    assert a[0]["paragraph"].startswith("(2)") and a[0]["supports"] == ""
    assert len(draw(saved, dict.fromkeys(saved, "x.pdf"))) == 30      # never the compliant ones
