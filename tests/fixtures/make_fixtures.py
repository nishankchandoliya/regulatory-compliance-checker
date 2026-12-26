"""Three small key facts statements for testing the agent, filled from loans of the seeded database

  kfs_clean.html       loan 236, everything matches
  kfs_wrong_apr.html   loan 259, the printed APR is not the real one
  kfs_no_cooling.html  loan 379, a digital loan without the cooling-off row

python -m tests.fixtures.make_fixtures     only needed again when the seed data changes
"""
import html
import random
from datetime import timedelta
from pathlib import Path

import psycopg

from src.config import database_url
from src.db.loan_facts import load_loan
from src.db.mismatch import make_mismatch
from src.tools.dates import working_days_between

HERE = Path(__file__).parent
LOANS = {"kfs_clean": 236, "kfs_wrong_apr": 259, "kfs_no_cooling": 379}


def table(rows):
    body = "\n".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table>\n{body}\n</table>"

def valid_until(given, days=3):
    d = given
    while working_days_between(given, d) < days:
        d += timedelta(days=1)
    return d


def kfs_html(f, cooling_off=True):
    """layout of RBI's KFS format: part 1 (money), part 2 (the rest), then the APR sheet and the schedule"""
    p, le = f["product"], f["lender"]
    name = html.escape(le["name"])
    day = f["sanction_date"]
    fees = f["processing_fee"] + f["other_charges"]
    first = f["schedule"][0]["amount"]
    interest = sum(r["interest_part"] for r in f["schedule"])
    part1 = [
        ["Sr. No.", "Parameter", "Details"],
        ["1", "Loan proposal number", f"KFS-{f['loan_id']:06d}"],
        ["1a", "Type of loan", p["name"] + (" (digital loan)" if p["is_digital"] else "")],
        ["2", "Sanctioned loan amount", f"Rs {f['principal']:,}"],
        ["3", "Disbursal schedule", "100% upfront"],
        ["4", "Loan term", f"{f['tenure_months']} months"],
        ["5", "Instalment details", f"{len(f['schedule'])} monthly instalments of Rs {first:,}"],
        ["6", "Interest rate and type", f"{f['annual_rate']:.2f}% p.a., fixed"],
        ["9", "Annual Percentage Rate (APR)", f"{f['apr']}%"],
        ["10", "Penal charges in case of delayed payment",
         "Rs 300 for every instalment that is paid after its due date"],
        ["10(iii)", "Foreclosure or pre-payment charges", "Nil"],
    ]
    charges = [["Fee or charge", "Payable to the NBFC (A)", "Payable to a third party through the NBFC (B)"],
               ["Processing fee", f"Rs {f['processing_fee']:,}", ""]]
    for c in f["charges"]:
        amount = f"Rs {c['amount']:,}"
        charges.append([c["charge_name"]] + ([amount, ""] if c["payee"] == "nbfc" else ["", amount]))

    part2 = [["Sr. No.", "Parameter", "Details"],
             ["1", "Clause of the loan agreement on recovery agents", "Clause 14"],
             ["2", "Clause of the loan agreement on grievance redressal", "Clause 17"],
             ["3", "Nodal grievance redressal officer",
              f"{le['grievance_officer']}, phone {le['grievance_phone']}, email {le['grievance_email']}"],
             ["4", "Loan may be transferred to other REs or securitised", "No"]]
    if cooling_off and p["cooling_off_days"]:
        part2.append(["6(i)",
                      "Cooling-off / look-up period, no penalty on prepayment of the loan in this time",
                      f"{p['cooling_off_days']} days"])
    if p["lsp_name"]:
        part2.append(["6(ii)", "Lending service provider (LSP)", p["lsp_name"]])
    sheet = [["Parameter", "Details"], ["Sanctioned loan amount", f"Rs {f['principal']:,}"],
             ["Total interest for the whole term", f"Rs {interest:,}"],
             ["Fees and charges payable", f"Rs {fees:,}"],
             ["Net disbursed amount", f"Rs {f['principal'] - fees:,}"],
             ["Annual Percentage Rate (APR), IRR on the net disbursed amount", f"{f['apr']}%"]]
    plan = [["Instalment No.", "Due date", "Principal", "Interest", "Instalment (Rs)"]]
    for r in f["schedule"]:
        plan.append([r["instalment_no"], f"{r['due_date']:%d-%m-%Y}", r["principal_part"], r["interest_part"],
                     r["amount"]])

    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Key Facts Statement</title></head><body>
<h1>{name}</h1>
<h2>Key Facts Statement</h2>
<p>Date of issue: {day:%d-%m-%Y}. Loan sanctioned on: {day:%d-%m-%Y}. Name of the NBFC: {name}</p>
<p>The terms of this statement are valid for 3 working days, until {valid_until(day):%d-%m-%Y}</p>
<h2>Part 1: Interest rate and fees</h2>
{table(part1)}
<h2>Fees and charges (row 8)</h2>
{table(charges)}
<h2>Part 2: Other information</h2>
{table(part2)}
<h2>Computation of APR</h2>
{table(sheet)}
<h2>Repayment schedule</h2>
{table(plan)}
<p>I have read and understood this statement. Signature of the borrower: ____________</p>
</body></html>
"""


def main():
    with psycopg.connect(database_url()) as conn:
        facts = {name: load_loan(conn, i) for name, i in LOANS.items()}
    wrong, change = make_mismatch(facts["kfs_wrong_apr"], "wrong_apr", random.Random(1))
    print("wrong apr:", change["db_value"], "->", change["doc_value"])
    facts["kfs_wrong_apr"] = wrong
    for name, f in facts.items():
        (HERE / f"{name}.html").write_text(kfs_html(f, cooling_off=name != "kfs_no_cooling"))


if __name__ == "__main__":
    main()
