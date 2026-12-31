import json

from eval import eval_real as er

TYPES = {"R01": "text", "R03": "number", "R05": "cross_check"}

def lab(decision, note=""):
    return dict(decision=decision, note=note, evidence=[])

def saved(*got):
    return {"results": [dict(rule_id=i, decision=d, quote="secret words", reason="", para_id="", error=None)
                        for i, d in got]}


def test_rules_with_a_loan_record_are_counted_apart(monkeypatch):
    monkeypatch.setattr(er, "read_list", lambda: [{"doc_id": "a", "doc_type": "kfs"},
                                                  {"doc_id": "b", "doc_type": "kfs"}])
    labels = {"a": {"R01": lab("violation"), "R03": lab("compliant"), "R05": lab("not_enough_information")},
              "b": {"R01": lab("violation", "unsure"), "R05": lab("not_enough_information")}}
    runs = {"a": saved(("R01", "violation"), ("R03", "violation"), ("R05", "violation")),
            "b": saved(("R01", "compliant"), ("R05", "not_enough_information"))}
    m = er.measure(runs, labels, TYPES)
    assert (m["all"]["tp"], m["all"]["fp"], m["all"]["fn"]) == (1, 1, 1)      # the wrong R05 is not in here
    assert m["loan_record_rules"] == [1, 2]
    assert m["sure_labels"]["fn"] == 0
    assert m["same_answer"] == [1, 3]
    assert "secret" not in json.dumps(m)       #text of the lenders stays out of reports/


def test_first_setup_stays_the_main_result(tmp_path, monkeypatch):
    p = tmp_path / "runs.jsonl"
    rows = [dict(doc_id="a", sha256="x", setup=["m", v]) for v in ("old", "new", "old")]
    rows.append(dict(doc_id="a", sha256="other file", setup=["m", "older"]))
    p.write_text("\n".join(map(json.dumps, rows)))
    monkeypatch.setattr(er, "SAVED", p)
    monkeypatch.setattr(er, "read_list", lambda: [{"doc_id": "a", "sha256": "x"}])
    assert [s for s, _ in er.load_runs()] == [("m", "old"), ("m", "new")]
