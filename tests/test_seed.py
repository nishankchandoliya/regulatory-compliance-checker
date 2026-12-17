import random
from decimal import Decimal

import psycopg
import pytest

from src.config import database_ro_url, database_url
from src.db.loan_facts import load_loan
from src.db.mismatch import KINDS, can_apply, make_mismatch
from src.db.seed_loans import generate
from src.tools.apr import loan_apr


@pytest.fixture(scope="module")
def conn():
    c = psycopg.connect(database_url(), connect_timeout=5)
    ok = c.execute("SELECT to_regclass('loans') IS NOT NULL").fetchone()[0]
    if not ok or c.execute("SELECT count(*) FROM loans").fetchone()[0] == 0:
        c.close()
        pytest.skip("loan tables are empty, run make seed-db first")
    yield c
    c.close()


def one(conn, sql):
    return conn.execute(sql).fetchone()[0]


def test_same_seed_same_data():
    a, b = generate(40, seed=7), generate(40, seed=7)
    assert a == b
    assert generate(40, seed=8)["loans"] != a["loans"]


def test_row_counts(conn):
    assert one(conn, "SELECT count(*) FROM loans") >= 2000
    assert one(conn, "SELECT count(*) FROM lenders") == 20
    #every loan has a full schedule
    assert one(conn, """SELECT count(*) FROM loans l WHERE tenure_months <>
                        (SELECT count(*) FROM repayment_schedule s WHERE s.loan_id = l.loan_id)""") == 0


def test_schedule_sums(conn):
    # principal parts add up to the loan exactly, and instalments to principal + interest
    bad = one(conn, """SELECT count(*) FROM loans l JOIN (
                          SELECT loan_id, sum(principal_part) p, sum(interest_part) i, sum(amount) a
                          FROM repayment_schedule GROUP BY loan_id) s USING (loan_id)
                       WHERE s.p <> l.principal OR s.a <> s.p + s.i""")
    assert bad == 0


def test_dates(conn):
    assert one(conn, "SELECT count(*) FROM loans WHERE disbursal_date < sanction_date") == 0
    assert one(conn, """SELECT count(*) FROM repayment_schedule s JOIN loans l USING (loan_id)
                        WHERE s.due_date <= l.disbursal_date""") == 0
    years = {r[0] for r in conn.execute("SELECT DISTINCT extract(year FROM sanction_date)::int FROM loans")}
    assert years == {2024, 2025, 2026}


def test_digital_products_have_cooling_off(conn):
    assert one(conn, """SELECT count(*) FROM products
                        WHERE is_digital AND (cooling_off_days IS NULL OR cooling_off_days < 1)""") == 0
    assert one(conn, "SELECT count(*) FROM products WHERE is_digital") > 0


def test_other_charges_is_sum_of_items(conn):
    bad = one(conn, """SELECT count(*) FROM loans l
                       WHERE other_charges <> coalesce(
                           (SELECT sum(amount) FROM loan_charges c WHERE c.loan_id = l.loan_id), 0)""")
    assert bad == 0


def test_apr_disclosed_matches_recomputed(conn):
    ids = [r[0] for r in conn.execute("SELECT loan_id FROM loans ORDER BY random() LIMIT 50")]
    for i in ids:
        f = load_loan(conn, i)
        got = loan_apr(f["principal"], [f["processing_fee"]] + [c["amount"] for c in f["charges"]],
                       [r["amount"] for r in f["schedule"]])
        assert Decimal(f"{got:.2f}") == f["apr"], i




def test_read_only_user():
    with psycopg.connect(database_ro_url(), connect_timeout=5, autocommit=True) as ro:
        assert ro.execute("SELECT count(*) FROM loans").fetchone()[0] > 0
        assert ro.execute("SHOW statement_timeout").fetchone()[0] == "5s"
        for sql in ["INSERT INTO borrowers (name, city) VALUES ('x', 'y')",
                    "INSERT INTO documents VALUES ('d1', 1, 'kfs', 1, 'x.pdf')",
                    "UPDATE loans SET principal = 1 WHERE loan_id = 1",
                    "DELETE FROM loan_charges",
                    "DROP TABLE loans",
                    "CREATE TABLE t (x int)",
                    "SELECT * FROM borrowers LIMIT 1"]:  # not on the allow list
            with pytest.raises(psycopg.Error):
                ro.execute(sql)
        # the grants alone must block writes too, even if a query turns read-only mode off
        ro.execute("SET default_transaction_read_only = off")
        for sql in ["UPDATE loans SET principal = 1 WHERE loan_id = 1", "DROP TABLE loans",
                    "CREATE TABLE t (x int)", "INSERT INTO documents VALUES ('d1', 1, 'kfs', 1, 'x.pdf')"]:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                ro.execute(sql)



def test_mismatch_changes_one_thing(conn):
    rng = random.Random(0)
    ids = [r[0] for r in conn.execute("SELECT loan_id FROM loans ORDER BY loan_id LIMIT 30")]
    seen = set()
    for i in ids:
        facts = load_loan(conn, i)
        for kind in KINDS:
            if not can_apply(facts, kind):
                continue
            doc, ch = make_mismatch(facts, kind, rng)
            seen.add(kind)
            assert ch["db_value"] != ch["doc_value"]
            assert facts == load_loan(conn, i)  #the db side is never touched
            diff = [k for k in facts if facts[k] != doc[k]]
            if kind in ("hidden_charge", "extra_charge"):
                assert set(diff) == {"charges", "other_charges"}
            else:
                assert len(diff) == 1, (kind, diff)
    assert seen == set(KINDS)


def test_near_miss_apr(conn):
    facts = load_loan(conn, 1)
    doc, ch = make_mismatch(facts, "wrong_apr", random.Random(1), delta=0.03)
    assert abs(doc["apr"] - facts["apr"]) == Decimal("0.03")


def test_mismatch_refuses_wrong_loan(conn):
    sql = "SELECT loan_id FROM loans JOIN products USING (product_id) WHERE NOT is_digital LIMIT 1"
    branch = one(conn, sql)
    with pytest.raises(ValueError):
        make_mismatch(load_loan(conn, branch), "changed_cooling_off")
