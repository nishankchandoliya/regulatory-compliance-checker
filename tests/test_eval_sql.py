from datetime import date
from decimal import Decimal as D

import psycopg
import pytest

from eval.eval_sql import load_set, same_rows, summarise
from src.config import database_ro_url, database_url
from src.tools import text_to_sql
from src.tools.sql_tool import run_sql
from src.tools.text_to_sql import PROMPT, SqlAnswer, ask_db


def test_same_rows():
    assert same_rows([(3000,)], [(D("3000"),)], False)
    assert same_rows([(17.2083,)], [(D("17.21"),)], False)
    assert not same_rows([(17.2,)], [(D("17.21"),)], False)
    assert same_rows([(1, "a"), (2, "b")], [("b", 2), ("a", 1)], False)      # other row and column order
    assert not same_rows([(2, "b"), (1, "a")], [(1, "a"), (2, "b")], True)   #here the order was asked for
    assert not same_rows([(1, "a")], [(1,)], False)          # extra column
    assert not same_rows([(1,), (1,)], [(1,), (2,)], False)  # one row can not be used twice
    assert not same_rows([], [(1,)], False)
    assert not same_rows([(True,)], [(1,)], False)
    assert not same_rows([("2026-01-01",)], [(date(2026, 1, 1),)], False)


def test_summary():
    good = dict(ok=True, error=None, tries=1)
    rows = [{**good, "kind": "simple"}, {**good, "kind": "simple"}, {**good, "kind": "join"},
            dict(ok=False, error="x", tries=2, kind="join")]
    s = summarise(rows)
    assert (s["right"], s["accuracy"], s["no_result"], s["second_try"]) == (3, 0.75, 1, 1)
    assert s["kinds"]["simple"] == [2, 2] and s["kinds"]["join"] == [1, 2]

def fake_model(monkeypatch, answers):
    asked = []

    def call(role, prompt, **kw):
        asked.append(prompt)
        return {"parsed": SqlAnswer(sql=answers[len(asked) - 1]), "model_s": 1.0}
    monkeypatch.setattr(text_to_sql, "call", call)
    return asked

def test_second_try_gets_the_error(monkeypatch):
    asked = fake_model(monkeypatch, ["SELECT nam FROM lenders", "SELECT count(*) FROM lenders"])
    r = ask_db("how many lenders?")
    assert r["rows"] == [(20,)] and r["tries"] == 2 and r["error"] is None
    assert "nam" in asked[1] and "does not exist" in asked[1]



def test_empty_sql_means_no_answer(monkeypatch):
    asked = fake_model(monkeypatch, [""])
    r = ask_db("what is the weather?")
    assert "can not answer" in r["error"] and len(asked) == 1

def test_write_is_never_run(monkeypatch):
    fake_model(monkeypatch, ["DELETE FROM loans", "DROP TABLE loans"])
    r = ask_db("delete all loans")
    assert "only SELECT" in r["error"] and r["rows"] == [] and r["tries"] == 2


def test_prompt_has_the_real_columns():
    # the schema in the prompt is written by hand, this fails when schema.sql changes
    with psycopg.connect(database_url(), connect_timeout=5) as conn:
        cols = conn.execute("""SELECT table_name, string_agg(column_name, ', ' ORDER BY ordinal_position)
                               FROM information_schema.role_column_grants JOIN information_schema.columns
                                 USING (table_schema, table_name, column_name)
                               WHERE grantee = 'checker_ro' GROUP BY table_name""").fetchall()
    if not cols:
        pytest.skip("run make seed-db first")
    for table, names in cols:
        assert f"{table}({names})" in PROMPT
    assert "borrowers(" not in PROMPT

def test_reference_queries():
    # the rewritten query must give the same rows as the original one
    items = load_set()
    assert len(items) == len({x["question"] for x in items}) == 50
    with psycopg.connect(database_ro_url(), connect_timeout=5) as conn:
        for x in items:
            r = run_sql(x["sql"])
            plain = conn.execute(x["sql"]).fetchall()
            assert r["rows"] and not r["truncated"], x["id"]
            if x["ordered"]:
                assert r["rows"] == plain, x["id"]
            else:
                assert sorted(r["rows"], key=str) == sorted(plain, key=str), x["id"]
