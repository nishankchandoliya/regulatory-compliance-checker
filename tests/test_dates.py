from datetime import date

import psycopg
import pytest

from src.config import database_url
from src.tools.dates import (
    add_months,
    cooling_off_end,
    date_problems,
    is_working_day,
    kfs_validity_ok,
    working_days_between,
)

FRI = date(2026, 12, 11)



def test_cooling_off_end():
    assert cooling_off_end(date(2026, 12, 30), 3) == date(2027, 1, 2)
    assert cooling_off_end(date(2028, 2, 28), 1) == date(2028, 2, 29)   # leap year
    with pytest.raises(ValueError):
        cooling_off_end(FRI, 0)


def test_working_days():
    assert not is_working_day(date(2026, 12, 12)) and not is_working_day(date(2026, 12, 13))
    assert not is_working_day(date(2026, 10, 2))          #a friday, Gandhi Jayanti
    # saturdays of january 2027: only the 2nd and the 4th are off
    assert [is_working_day(date(2027, 1, x)) for x in (2, 9, 16, 23, 30)] == [True, False, True, False, True]
    assert working_days_between(date(2026, 12, 4), date(2026, 12, 8)) == 3     # sat, mon, tue
    assert working_days_between(FRI, FRI) == 0
    assert working_days_between(FRI, date(2026, 12, 13)) == 0
    assert working_days_between(FRI, date(2026, 12, 16)) == 3
    assert working_days_between(FRI, date(2026, 12, 16), holidays={date(2026, 12, 15)}) == 2
    assert working_days_between(FRI, date(2026, 12, 9)) == 0       # until is before given

def test_kfs_validity():
    # 3 working days from a friday end on wednesday
    assert kfs_validity_ok(FRI, date(2026, 12, 16), tenor_days=365)
    assert not kfs_validity_ok(FRI, date(2026, 12, 15), tenor_days=365)
    assert not kfs_validity_ok(FRI, date(2026, 12, 14), tenor_days=7)      # 7 days is already the long case
    assert kfs_validity_ok(FRI, date(2026, 12, 14), tenor_days=6)
    assert not kfs_validity_ok(FRI, date(2026, 12, 13), tenor_days=6)

def test_add_months():
    assert add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert add_months(date(2026, 12, 5), 1) == date(2027, 1, 5)
    assert add_months(date(2026, 11, 30), 14) == date(2028, 1, 30)


def test_good_schedules():
    due = [date(2026, 11, 5), date(2026, 12, 5), date(2027, 1, 5)]
    assert date_problems(date(2026, 10, 1), date(2026, 10, 3), due) == []
    # month end: 31 Jan, 28 Feb, 31 Mar, 30 Apr is a regular schedule
    due = [date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31), date(2027, 4, 30)]
    assert date_problems(date(2027, 1, 1), date(2027, 1, 1), due) == []
    due = [date(2026, 3, 10), date(2026, 6, 10)]
    assert date_problems(date(2026, 1, 1), date(2026, 1, 1), due, step_months=3) == []

def test_bad_schedules():
    s, d = date(2026, 10, 1), date(2026, 10, 3)
    due = [date(2026, 11, 5), date(2026, 12, 5), date(2027, 1, 5)]
    assert "before the sanction" in date_problems(d, s, due)[0]
    assert "not after the disbursal" in date_problems(s, date(2026, 11, 5), due)[0]
    assert date_problems(s, d, []) == ["no due dates"]
    #one month skipped
    got = date_problems(s, d, [due[0], due[2]])
    assert got == ["instalment 2 is due on 2027-01-05, expected 2026-12-05"]
    assert "is not after instalment 1" in date_problems(s, d, [due[1], due[0]])[0]
    assert len(date_problems(s, d, [due[0], due[0]])) == 1       # same date twice


def test_all_stored_loans_have_good_dates():
    with psycopg.connect(database_url(), connect_timeout=5) as conn:
        if not conn.execute("SELECT to_regclass('loans') IS NOT NULL").fetchone()[0]:
            pytest.skip("run make seed-db first")
        rows = conn.execute("""SELECT l.loan_id, sanction_date, disbursal_date,
                                      array_agg(due_date ORDER BY instalment_no)
                               FROM loans l JOIN repayment_schedule USING (loan_id)
                               GROUP BY l.loan_id""").fetchall()
    assert len(rows) >= 2000
    assert [r[0] for r in rows if date_problems(*r[1:])] == []
