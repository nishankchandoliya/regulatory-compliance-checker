"""Date checks for loan documents. Plain date maths, no model involved

Two things RBI's text leaves open, so they are fixed here in one place:
- cooling-off (CF 11(1)): counting starts on the day after disbursal
- working day (RBC 29(2)): not defined in the directions. We take the days banks are open, most loan
  agreements we read define it that way too. So Sundays, the 2nd and 4th Saturday and the three national
  holidays are off. State holidays differ by place, pass them in if you know them. Without them we count
  a day too many at times, so a KFS is flagged only when it is too short even then
"""
import calendar
from datetime import timedelta

NATIONAL_HOLIDAYS = {(1, 26), (8, 15), (10, 2)}



def cooling_off_end(disbursal, days):
    #last day on which the borrower can still leave the loan without penalty
    if days < 1:
        raise ValueError("cooling-off must be at least one day")
    return disbursal + timedelta(days=days)


def is_working_day(d, holidays=()):
    if d.weekday() == 6 or (d.weekday() == 5 and (d.day - 1) // 7 in (1, 3)):   #sunday, 2nd or 4th saturday
        return False
    return (d.month, d.day) not in NATIONAL_HOLIDAYS and d not in holidays

def working_days_between(given, until, holidays=()):
    # the day the KFS is given does not count, the last day does
    n = (until - given).days
    return sum(is_working_day(given + timedelta(days=i), holidays) for i in range(1, n + 1))

def min_kfs_validity(tenor_days):
    # from RBC 29(2): 3 working days for a tenor of 7 days or more, else 1
    return 3 if tenor_days >= 7 else 1

def kfs_validity_ok(given, until, tenor_days, holidays=()):
    return working_days_between(given, until, holidays) >= min_kfs_validity(tenor_days)


def add_months(d, n):
    # 31 Jan + 1 month = 28 or 29 Feb
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    last = calendar.monthrange(y, m + 1)[1]
    return d.replace(year=y, month=m + 1, day=min(d.day, last))

def date_problems(sanction, disbursal, due_dates, step_months=1):
    """list of plain sentences, empty when all dates make sense"""
    out = []
    if disbursal < sanction:
        out.append(f"disbursed on {disbursal}, before the sanction on {sanction}")
    if not due_dates:
        return out + ["no due dates"]
    if due_dates[0] <= disbursal:
        out.append(f"first instalment on {due_dates[0]} is not after the disbursal on {disbursal}")

    # the latest day of month seen is the real due day, short months only cut it
    day = max(d.day for d in due_dates)
    for i in range(1, len(due_dates)):
        prev, cur = due_dates[i - 1], due_dates[i]
        nxt = add_months(prev.replace(day=1), step_months)
        want = nxt.replace(day=min(day, calendar.monthrange(nxt.year, nxt.month)[1]))
        if cur <= prev:
            out.append(f"instalment {i + 1} on {cur} is not after instalment {i} on {prev}")
        elif cur != want:
            out.append(f"instalment {i + 1} is due on {cur}, expected {want}")
    return out
