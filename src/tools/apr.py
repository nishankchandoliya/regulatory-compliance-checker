"""APR and EMI maths for loan checks

RBI's method (RBC Directions para 29(3), note under row 9 of the APR illustration):
APR is computed on the net disbursed amount using the IRR approach and the reducing
balance method. So we find the periodic rate r where

    net_disbursed = sum(instalment_t / (1 + r) ** t)

and APR = r * periods per year (a nominal yearly rate, not (1+r)^12 - 1).
This reproduces RBI's own example (20,000 loan, 400 charges, 24 EMIs, 17.07%)
"""
from decimal import ROUND_HALF_UP, Decimal

PAISA = Decimal("0.01")


def money(x):
    return Decimal(str(x)).quantize(PAISA, rounding=ROUND_HALF_UP)


def emi(principal, annual_rate_pct, months):
    # exact equated monthly instalment, not rounded
    p = Decimal(str(principal))
    if months <= 0:
        raise ValueError("months must be positive")
    r = Decimal(str(annual_rate_pct)) / Decimal(1200)
    if r == 0:
        return p / months
    return p * r / (1 - (1 + r) ** -months)


def amortise(principal, annual_rate_pct, months):
    """reducing balance schedule rounded to paise

    returns a list of (outstanding, principal_part, interest_part, instalment).
    every row uses the same EMI (rounded to paise) and the last row takes the
    leftover principal, so principal parts always add up to the loan exactly
    """
    p = money(principal)
    r = Decimal(str(annual_rate_pct)) / Decimal(1200)
    pay = money(emi(p, annual_rate_pct, months))
    rows = []
    left = p
    for t in range(1, months + 1):
        interest = money(left * r)
        if t == months:
            prin = left  # last one clears what is left
        else:
            prin = pay - interest
        rows.append((left, prin, interest, prin + interest))
        left = left - prin
    return rows




def _pv(rate, flows):
    return sum(cf / (1 + rate) ** t for t, cf in enumerate(flows, start=1))


def periodic_irr(net_disbursed, instalments):
    """rate per period that makes the instalments worth net_disbursed today

    bisection on floats: the present value falls as the rate goes up, so it
    always converges. 200 steps is far more than enough for 1e-12
    """
    net = float(net_disbursed)
    flows = [float(x) for x in instalments]
    if net <= 0:
        raise ValueError("net disbursed must be positive")
    if not flows or min(flows) < 0:
        raise ValueError("need at least one instalment and no negative ones")
    total = sum(flows)
    if total < net:
        # borrower pays back less than they recieved, so the rate is negative. search below 0
        lo, hi = -0.5, 0.0
        if _pv(lo, flows) < net:   # not even -50% a period explains it, so an input is wrong
            raise ValueError("instalments are far too small for this loan")
    else:
        lo, hi = 0.0, 1.0
        while _pv(hi, flows) > net:  #very high fee loans, widen the range
            hi *= 2
            if hi > 1e6:
                raise ValueError("rate too high to solve")
    for _ in range(200):
        mid = (lo + hi) / 2
        if _pv(mid, flows) > net:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def apr(net_disbursed, instalments, periods_per_year=12):
    #apr in percent, full precision. round only when showing it
    return periodic_irr(net_disbursed, instalments) * periods_per_year * 100



def loan_apr(principal, upfront_charges, instalments, periods_per_year=12):
    # upfront charges are taken out of what the borrower actually gets
    net = Decimal(str(principal)) - sum(Decimal(str(c)) for c in upfront_charges)
    return apr(net, instalments, periods_per_year)


def rounding_band(principal, upfront_charges, instalments):
    """how far the APR moves (in percentage points) when every instalment is rounded to whole
    rupees, the way RBI prints them. rule R03 adds this to its fixed tolerance"""
    whole = [Decimal(str(x)).quantize(Decimal(1), rounding=ROUND_HALF_UP) for x in instalments]
    exact = loan_apr(principal, upfront_charges, instalments)
    return abs(loan_apr(principal, upfront_charges, whole) - exact)
