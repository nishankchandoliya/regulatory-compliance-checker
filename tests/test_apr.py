from decimal import ROUND_HALF_UP, Decimal

import pytest

from src.tools.apr import amortise, apr, emi, loan_apr, money, rounding_band

# rbi's hypothetical loan from RBC Directions para 29(3), illustration (i) and (ii)
# (same numbers in the 28 Nov 2025, 1 Apr 2026 and 1 Jul 2026 versions)
RBI_LOAN = 20000
RBI_RATE = 15
RBI_MONTHS = 24
RBI_CHARGES = [240, 160]  # A: payable to the NBFC, B: third party via the NBFC
RBI_APR = "17.07"

# illustration (ii): outstanding, principal, interest for each of the 24 rows, in rupees
RBI_SCHEDULE = [
    (20000, 720, 250), (19280, 729, 241), (18552, 738, 232), (17814, 747, 223),
    (17067, 756, 213), (16310, 766, 204), (15544, 775, 194), (14769, 785, 185),
    (13984, 795, 175), (13189, 805, 165), (12384, 815, 155), (11569, 825, 145),
    (10744, 835, 134), (9909, 846, 124), (9063, 856, 113), (8206, 867, 103),
    (7339, 878, 92), (6461, 889, 81), (5572, 900, 70), (4672, 911, 58),
    (3761, 923, 47), (2838, 934, 35), (1904, 946, 24), (958, 958, 12),
]


def rupees(x):
    return int(Decimal(x).quantize(Decimal(1), rounding=ROUND_HALF_UP))




def test_rbi_apr_example():
    rows = amortise(RBI_LOAN, RBI_RATE, RBI_MONTHS)
    got = loan_apr(RBI_LOAN, RBI_CHARGES, [r[3] for r in rows])
    #rbi prints 2 decimals, so we compare at 2 decimals
    assert f"{got:.2f}" == RBI_APR


def test_rbi_emi_and_total_interest():
    assert money(emi(RBI_LOAN, RBI_RATE, RBI_MONTHS)) == Decimal("969.73")  # from RBI's footnote
    rows = amortise(RBI_LOAN, RBI_RATE, RBI_MONTHS)
    assert rupees(sum(r[2] for r in rows)) == 3274  # row 5 of the illustration


def test_rbi_schedule_rows():
    rows = amortise(RBI_LOAN, RBI_RATE, RBI_MONTHS)
    mine = [(rupees(o), rupees(p), rupees(i)) for o, p, i, _ in rows]
    assert mine == RBI_SCHEDULE


def test_rounded_emi_gives_a_different_apr():
    # rbi's 17.07% uses the exact EMI 969.73. the rounded 970 x 24 in their table gives 17.10%
    # this is why the schedule is stored in paise and not whole rupees
    assert f"{apr(19600, [970] * 24):.2f}" == "17.10"



def test_no_charges_apr_equals_rate():
    rows = amortise(100000, 12, 36)
    assert abs(loan_apr(100000, [], [r[3] for r in rows]) - 12) < 0.01


def test_zero_rate_zero_fee():
    rows = amortise(12000, 0, 12)
    assert all(r[3] == Decimal("1000.00") for r in rows)
    assert abs(loan_apr(12000, [], [r[3] for r in rows])) < 1e-6


def test_fees_push_apr_up():
    rows = amortise(50000, 18, 12)
    pays = [r[3] for r in rows]
    assert loan_apr(50000, [1000], pays) > loan_apr(50000, [500], pays) > 18


def test_schedule_adds_up():
    for p, rate, n in [(20000, 15, 24), (75000, 21.5, 37), (5000, 30, 3), (999999, 9.99, 60)]:
        rows = amortise(p, rate, n)
        assert sum(r[1] for r in rows) == money(p)
        assert all(r[1] + r[2] == r[3] for r in rows)
        # last row can differ from the emi by a few paise only
        assert abs(rows[-1][3] - rows[0][3]) < Decimal("1.00")


def test_bad_input():
    with pytest.raises(ValueError):
        apr(0, [100])
    with pytest.raises(ValueError):
        apr(1000, [])


@pytest.mark.parametrize("months", [1, 7, 37])
@pytest.mark.parametrize("rate", [0, 9.75, 36])
def test_odd_tenures_without_fees(months, rate):
    pays = [r[3] for r in amortise(80000, rate, months)]
    assert len(pays) == months
    assert loan_apr(80000, [], pays) == pytest.approx(rate, abs=0.01)     #no fees, so the APR is the rate


def test_one_instalment_by_hand():
    # get 9,800, pay back 10,200 after one month: 400 / 9800 = 4.0816% a month
    assert loan_apr(10000, [200], [10200]) == pytest.approx(400 / 9800 * 12 * 100)
    # two instalments: with v = 1/(1+r) we solve 600 v^2 + 600 v = 1000
    v = (-600 + (600 ** 2 + 4 * 600 * 1000) ** 0.5) / 1200
    assert apr(1000, [600, 600]) == pytest.approx((1 / v - 1) * 1200)


def test_zero_rate_loan_still_has_apr_from_its_fee():
    pays = [r[3] for r in amortise(12000, 0, 12)]
    got = loan_apr(12000, [600], pays)
    assert got > 0
    # the rate must bring the instalments back to the 11,400 the borrower got
    assert sum(float(p) / (1 + got / 1200) ** t for t, p in enumerate(pays, start=1)) == pytest.approx(11400)



def test_very_large_fees():
    pays = [r[3] for r in amortise(10000, 24, 12)]
    # fees of 9,990 on a loan of 10,000: 10 rupees in hand, 945.60 a month to pay
    assert loan_apr(10000, [9990], pays) == pytest.approx(945.60 / 10 * 1200, rel=0.02)
    for fee in (10000, 12000):         # nothing left to disburse
        with pytest.raises(ValueError):
            loan_apr(10000, [fee], pays)


def test_paying_back_less_than_received():
    assert apr(1000, [990]) == pytest.approx(-12)
    assert apr(100000, [100] * 360) < 0
    for pays in ([0] * 5, [0.0001] * 3):   #no rate fits these, before they gave -1188%
        with pytest.raises(ValueError):
            apr(1000, pays)


def test_rounding_band():
    pays = [r[3] for r in amortise(RBI_LOAN, RBI_RATE, RBI_MONTHS)]
    # rbi's own example moves from 17.07 to 17.10
    assert rounding_band(RBI_LOAN, RBI_CHARGES, pays) == pytest.approx(0.03, abs=0.005)
    assert rounding_band(12000, [100], [1010] * 12) == 0
