"""The scripts that measure speed, ablations, answers and agreement, on small made up cases"""
import json

import pytest

from eval import ablations, agreement, ci_gate, eval_latency, eval_qa
from eval.eval_checker import load_docs
from src.agent import llm


def step(id_, parent, name, start, seconds, kind="span", **more):
    return dict(id=id_, parent=parent, name=name, start=start, seconds=seconds, kind=kind, **more)

def test_time_is_counted_once():
    assert eval_latency.covered([(0, 4), (1, 2), (3, 6), (8, 9)]) == 7
    assert eval_latency.covered([]) == 0


def test_split_adds_up_to_the_whole():
    steps = [step("a", None, "check", 0, 20), step("b", "a", "parse", 0, 2), step("c", "a", "extract", 2, 5),
             step("g1", "c", "llm", 3, 4, "generation", model_s=4, tokens_in=100, tokens_out=10),
             step("d", "a", "load_loan_facts", 7, 1), step("e", "a", "select_rules", 8, 1),
             step("r1", "a", "check_rule:R01", 9, 6), step("r2", "a", "check_rule:R02", 9, 10),
             step("g2", "r1", "llm", 9, 6, "generation", model_s=2, tokens_in=50, tokens_out=5),
             step("g3", "r2", "llm", 9, 10, "generation", model_s=3, tokens_in=50, tokens_out=5),
             step("f", "a", "aggregate", 19, 1)]
    s = eval_latency.split(steps)
    # open calls: 3 to 7 and 9 to 19. answered: 3 to 7, 13 to 15, 16 to 19
    assert (s["model"], s["waiting"], s["our code"], s["total"]) == (9, 5, 6, 20)
    assert s["model"] + s["waiting"] + s["our code"] == s["total"]
    assert s["rule checks"] == 10 and s["load loan and pick rules"] == 2
    assert s["no limit"] == 6 + 4 + 3        # our code, reading, slowest rule
    assert (s["calls"], s["tokens_in"], s["judge_tokens_in"]) == (3, 200, 100)
    assert eval_latency.cost([s], 1, 10) == pytest.approx((200 + 200) / 1e6)

def test_speed_is_measured_on_dev_only():
    dev = {d["doc_id"] for d in load_docs("dev")}
    ids = [d["doc_id"] for d in eval_latency.pick()]
    assert len(set(ids)) == 50 and set(ids) <= dev and ids == [d["doc_id"] for d in eval_latency.pick()]



def test_windows_are_scored_by_place():
    gold = ["A", "B"]
    s = ablations.score_windows([{"X"}, {"A", "B"}, {"A"}], gold)
    assert s["recall@1"] == 0 and s["recall@5"] == 1 and s["mrr"] == 0.5
    # one paragraph for each hit has to give the same as the normal search score
    from eval.eval_retrieval import score
    order = ["X", "B", "Y", "A"]
    assert ablations.score_windows([{x} for x in order], gold) == pytest.approx(score(order, gold))

def test_small_judge_waits_for_the_test_run(monkeypatch):
    test = {d["doc_id"] for d in load_docs("test")}
    assert len(set(ablations.small_set())) == 100 and set(ablations.small_set()) <= test
    monkeypatch.setattr(ablations.ec, "load_run", lambda *a, **k: {})
    monkeypatch.setattr(ablations.ec, "run", lambda *a: pytest.fail("must not start"))
    with pytest.raises(SystemExit, match="has to finish"):
        ablations.run_small()


def test_two_versions_of_the_code_are_not_compared(monkeypatch):
    runs = {"full": {"d1": {"setup": ["m", "one"]}}, "other": {"d1": {"setup": ["m", "two"]}}}
    monkeypatch.setattr(ablations.ec, "load_run", lambda name, split: runs[name])
    with pytest.raises(SystemExit, match="different code"):
        ablations.pair("full", "other", "dev", {"d1"})
    assert ablations.pair("full", "other", "dev", {"d1", "d2"}) is None      # not finished

def test_judge_without_calculations_sees_the_record(monkeypatch):
    from eval import baselines
    from src.agent import extract as ex
    from src.agent.rules import load_paragraphs, load_rules
    from src.config import ROOT
    doc = ex.parse_doc(ROOT / "tests" / "fixtures" / "kfs_clean.html")
    rows = [r.model_dump() for r in ex.read_schedule(doc["blocks"])]
    monkeypatch.setattr(ablations.nodes, "facts_for", lambda rule, ext, facts: ["our own result 99.99"])
    monkeypatch.setattr(baselines, "record", lambda facts, schedule: f"record, schedule {schedule}")
    rule = next(r for r in load_rules() if r.id == "R05")
    para = load_paragraphs()[(rule.source.para_id, rule.source.version_tag)]
    state = {"doc": doc, "ext": {"fields": dict.fromkeys(ex.FIELDS), "schedule": rows}, "facts": {},
             "doc_type": "kfs"}
    assert "99.99" in ablations._normal_prompt(rule, para, state)[0]
    text, compared = ablations.raw_prompt(rule, para, state)
    assert compared == [] and "99.99" not in text and "record, schedule True" in text
    assert all(ablations.nodes.tidy(x) in text for x in ablations.nodes.number_rows(doc))



def test_kappa():
    # 2x2 table 20 5 / 10 15: seen 0.7, luck 0.5
    pairs = [("y", "y")] * 20 + [("y", "n")] * 5 + [("n", "y")] * 10 + [("n", "n")] * 15
    assert agreement.kappa(pairs) == pytest.approx(0.4)
    assert agreement.kappa([("y", "y")] * 3) is None and agreement.kappa([("y", "y"), ("n", "n")]) == 1


def test_agreement_leaves_out_rows_nobody_read():
    def row(rule, label, note=""):
        return {"doc_id": "d", "rule_id": rule, "decision": label, "note": note}
    first = [row("R01", "compliant"), row("R02", "violation"),
             row("R03", "not_enough_information", "no loan record")]
    second = [row("R01", "compliant"), row("R02", "compliant"),
              row("R03", "not_enough_information", "no loan record")]
    r = agreement.results(agreement.join(first, second))
    assert (r["items"], r["same"], [d["rule_id"] for d in r["different"]]) == (2, 1, ["R02"])
    assert "| R02 | violation | compliant | 1 |" in agreement.text_of(r, 8)
    with pytest.raises(SystemExit, match="no valid label"):
        agreement.join(first, [row("R01", "")])

def test_second_round_has_to_wait(monkeypatch):
    monkeypatch.setattr("sys.argv", ["x", "--first-done", "2026-12-26", "--second-started", "2027-01-01"])
    with pytest.raises(SystemExit, match="only 6 days"):
        agreement.main()


def test_answer_sheet_is_mixed_like_the_golden_set():
    items = [{"id": f"q{i}", "kind": "a" if i < 60 else "b" if i < 90 else "c"} for i in range(100)]
    got = eval_qa.pick(items, 10)
    assert [sum(x["kind"] == k for x in got) for k in "abc"] == [6, 3, 1]
    assert got == eval_qa.pick(items, 10)

def test_answer_sheet_scores():
    def row(i, kind, score, ok, gold="CF-9-1", cited="CF-9-1", said="answer"):
        return dict(id=i, kind=kind, score=score, citation_ok=ok, gold_paras=gold, cited=cited,
                    answer_kind=said)
    rows = [row("1", "lookup", "Correct", "yes"), row("2", "lookup", "partly", "no", cited="CF-8"),
            row("3", "unanswerable", "correct", "none", gold="", cited="", said="no_answer")]
    assert eval_qa.problems(rows) == []
    r = eval_qa.results(rows)
    assert (r["all"]["correct"], r["all"]["answerable"], r["all"]["gold_cited"]) == (2, 2, 1)
    assert "none" in eval_qa.table(r, "m").splitlines()[-2]
    wrong = [row("4", "unanswerable", "correct", "yes", gold=""), row("5", "lookup", "good", "")]
    assert len(eval_qa.problems(wrong)) == 3



def test_gate_never_calls_a_model():
    with ci_gate.no_model(), pytest.raises(ci_gate.NotSaved, match="no saved answer"):
        llm.call("judge", "a prompt nobody saved", data="synthetic")
    assert llm.send.__module__ == "src.agent.llm" and llm.send.__qualname__ == "send"


def test_gate_limit(capsys):
    want = {"docs": 20, "pairs": 200, "f1": 0.90}
    assert ci_gate.passed({**want, "f1": 0.87}, want) and not ci_gate.passed({**want, "f1": 0.86}, want)
    assert not ci_gate.passed({**want, "pairs": 199}, want)
    docs = ci_gate.pick()
    assert len(docs) == 20 and {d["split"] for d in docs} == {"dev"}

def test_gate_from_build_to_replay(monkeypatch, tmp_path):
    """all of it with a made up model that never finds anything"""
    from src.agent import extract as ex
    n = [0]

    def fake(req, sleep=None):
        n[0] += 1
        empty = {"quote": "", "value": ""}
        answer = {"decision": "not_enough_information", "quote": "", "reason": "made up"}
        if "decision" not in req["schema"]["properties"]:
            answer = {k: [] if k == "fees" else empty for k in req["schema"]["properties"]}
        return dict(text=json.dumps(answer), tokens_in=1, tokens_out=1, finish="stop", tries=1, wait_s=0,
                    model_s=0)
    docs = ci_gate.pick()[:2]
    for d in docs:
        if not (ex.PARSED / f"{d['sha256']}.json").exists():
            pytest.skip("needs the parsed documents")
    monkeypatch.setattr(ci_gate, "pick", lambda: docs)
    monkeypatch.setattr(ci_gate, "DIR", tmp_path / "ci")
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(ex, "PARSED", ex.PARSED)
    monkeypatch.setattr(llm, "write_log", llm.write_log)
    with monkeypatch.context() as m:
        m.setattr(llm, "send", fake)
        ci_gate.check_all(docs)
    assert n[0] > 0
    ci_gate.build()
    assert ci_gate.gate()
    # one answer less has to be noticed
    next((tmp_path / "ci" / "llm").rglob("*.json")).unlink()
    with pytest.raises(ci_gate.NotSaved, match="no saved answer"):
        ci_gate.gate()
