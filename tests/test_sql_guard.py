import psycopg
import pytest

from src.config import database_url
from src.tools import sql_tool
from src.tools.sql_tool import MAX_ROWS, TABLES, SQLBlocked, check_sql, run_sql

BLOCKED = {
    "drop": "DROP TABLE loans",
    "update": "UPDATE loans SET principal = 1",
    "insert": "INSERT INTO lenders (name) VALUES ('x')",
    "delete": "DELETE FROM loans",
    "create": "CREATE TABLE t AS SELECT * FROM loans",
    "truncate": "TRUNCATE loans",
    "grant": "GRANT ALL ON loans TO checker_ro",
    "copy": "COPY loans TO '/tmp/x'",
    "set": "SET statement_timeout = 0",
    "explain": "EXPLAIN ANALYZE SELECT * FROM loans",
    "do block": "DO $$ BEGIN DELETE FROM loans; END $$",
    "empty": "",
    "only a comment": "-- nothing here",
    "not sql": "how many loans are there?",
    "two statements": "SELECT 1; SELECT 2",
    "second one hidden": "SELECT count(*) FROM loans; DROP TABLE loans --",
    "line comment trick": "SELECT 1 -- hi\n; DROP TABLE loans",
    "block comment trick": "SELECT 1 /* a */ ; /* b */ DELETE FROM loans",
    "nested comment": "SELECT 1 /* /* */ */; DROP TABLE loans",
    "write in cte": "WITH x AS (DELETE FROM loans RETURNING *) SELECT * FROM x",
    "update in cte": "WITH x AS (UPDATE loans SET principal = 1 RETURNING loan_id) SELECT count(*) FROM x",
    "merge in cte": "WITH x AS (MERGE INTO loans l USING loans m ON l.loan_id = m.loan_id "
                    "WHEN MATCHED THEN DELETE RETURNING *) SELECT * FROM x",
    "select into": "SELECT * INTO new_table FROM loans",
    "row lock": "SELECT * FROM loans FOR UPDATE",
    "borrowers": "SELECT name FROM borrowers",
    "chunks": "SELECT text FROM public.chunks",
    "borrowers as a table command": "TABLE borrowers",
    "borrowers in subquery": "SELECT * FROM loans WHERE borrower_id IN (SELECT borrower_id FROM borrowers)",
    "borrowers in union": "SELECT name FROM lenders UNION SELECT name FROM borrowers",
    "borrowers quoted": 'SELECT * FROM "borrowers"',
    "cte with the same name": "WITH borrowers AS (SELECT * FROM borrowers) SELECT * FROM borrowers",
    "cte used too early": "WITH a AS (SELECT * FROM borrowers), borrowers AS (SELECT 1) SELECT * FROM a",
    "name only known deeper": "SELECT * FROM borrowers WHERE EXISTS "
                              "(WITH borrowers AS (SELECT 1) SELECT 1 FROM borrowers)",
    "cte name with schema": "WITH borrowers AS (SELECT 1) SELECT * FROM public.borrowers",
    "recursive": "WITH RECURSIVE t AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM t) SELECT * FROM t",
    "pg_catalog": "SELECT * FROM pg_catalog.pg_tables",
    "pg table without schema": "SELECT * FROM pg_user",
    "information_schema": "SELECT * FROM information_schema.tables",
    "other schema, allowed name": "SELECT * FROM pg_temp.loans",
    "sleep": "SELECT pg_sleep(10)",
    "sleep with schema": "SELECT pg_catalog.pg_sleep(10)",
    "sleep as a table": "SELECT * FROM loans, LATERAL pg_sleep(10) s",
    "sleep in where": "SELECT * FROM loans WHERE pg_sleep(10) IS NULL",
    "dblink": "SELECT * FROM dblink('host=x', 'SELECT 1') AS t(a int)",
    "read a file": "SELECT pg_read_file('/etc/passwd')",
    "query inside xml": "SELECT query_to_xml('SELECT * FROM borrowers', true, true, '')",
    "change a setting": "SELECT set_config('statement_timeout', '0', false)",
    "who am i": "SELECT current_user",
    "big series": "SELECT * FROM generate_series(1, 1000000000)",
    "regclass": "SELECT 'borrowers'::regclass",
    "regclass in front": "SELECT regclass 'borrowers'",
    "limit all": "SELECT * FROM loans LIMIT ALL",
    "limit from query": "SELECT * FROM loans LIMIT (SELECT 5000)",
}


@pytest.mark.parametrize("name", BLOCKED)
def test_blocked(name):
    with pytest.raises(SQLBlocked):
        check_sql(BLOCKED[name])

def test_normal_queries_pass():
    for sql in ["SELECT count(*) FROM loans;",
                "SELECT l.loan_id FROM public.loans AS l ORDER BY 1 LIMIT 5",
                "WITH a AS (SELECT * FROM loans), b AS (SELECT * FROM a) SELECT count(*) FROM b",
                "SELECT name FROM lenders UNION SELECT name FROM products",
                "SELECT CASE WHEN principal > 5 THEN 'x' END, date_trunc('month', sanction_date) FROM loans",
                "SELECT rank() OVER (ORDER BY principal) FROM loans WHERE sanction_date > DATE '2025-01-01'"]:
        assert run_sql(sql)["rows"]
    assert run_sql("SELECT 1; -- done")["rows"] == [(1,)]


def test_text_stays_text():
    # quotes and backslashes are the classic way to smuggle in a second query
    assert run_sql("SELECT 'DROP TABLE loans; --' AS t")["rows"] == [("DROP TABLE loans; --",)]
    second = " ; SELECT usename FROM pg_user --"
    assert run_sql(rf"SELECT E'\'{second}'")["rows"] == [("'" + second,)]
    assert run_sql(rf"SELECT E'\x27{second}'")["rows"] == [("'" + second,)]
    assert run_sql(f"SELECT $$'{second}$$")["rows"] == [("'" + second,)]
    with pytest.raises(SQLBlocked):
        run_sql(rf"SELECT 'a\'{second}'")      #here the backslash is a normal sign, so the text ends early


def test_limit():
    assert check_sql("SELECT loan_id FROM loans").endswith(f"LIMIT {MAX_ROWS + 1}")
    assert check_sql("SELECT loan_id FROM loans LIMIT 7").endswith("LIMIT 7")
    r = run_sql("SELECT loan_id FROM loans ORDER BY loan_id")
    assert len(r["rows"]) == MAX_ROWS == 100 and r["truncated"]
    assert r["rows"][0] == (1,) and r["rows"][-1] == (100,)
    r = run_sql("SELECT loan_id FROM loans LIMIT 5000")
    assert len(r["rows"]) == 100 and r["truncated"]
    r = run_sql("SELECT loan_id FROM loans LIMIT 100")
    assert len(r["rows"]) == 100 and not r["truncated"]
    r = run_sql("SELECT loan_id FROM loans UNION ALL SELECT loan_id FROM loans")
    assert len(r["rows"]) == 100 and r["truncated"]
    # a limit deeper inside does not replace the outer one
    r = run_sql("SELECT a.loan_id FROM loans a, (SELECT loan_id FROM loans LIMIT 2) b")
    assert len(r["rows"]) == 100 and r["truncated"]


def test_timeout(monkeypatch):
    monkeypatch.setitem(sql_tool.cfg, "statement_timeout_s", 0.2)
    slow = "SELECT count(*) FROM repayment_schedule a, repayment_schedule b, repayment_schedule c"
    with pytest.raises(psycopg.errors.QueryCanceled):
        run_sql(slow)

def test_allow_list_is_the_same_as_the_grants():
    with psycopg.connect(database_url(), connect_timeout=5) as conn:
        got = conn.execute("""SELECT table_name, privilege_type FROM information_schema.role_table_grants
                              WHERE grantee = 'checker_ro'""").fetchall()
    assert {t for t, _ in got} == TABLES
    assert {p for _, p in got} == {"SELECT"}
