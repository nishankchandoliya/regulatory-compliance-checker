"""Everything the database knows about one loan, as one plain dict

The document generator fills its templates from this dict, and the agent
compares a document against it. Fixed, parameterised queries only
"""
import psycopg
from psycopg.rows import dict_row

LOAN_SQL = """
SELECT l.*, p.name AS product_name, p.is_digital, p.cooling_off_days, p.lsp_name,
       le.lender_id, le.name AS lender_name, le.type AS lender_type, le.grievance_officer,
       le.grievance_phone, le.grievance_email, le.website,
       b.name AS borrower_name, b.city AS borrower_city
FROM loans l
JOIN products p USING (product_id)
JOIN lenders le ON le.lender_id = p.lender_id
JOIN borrowers b USING (borrower_id)
WHERE l.loan_id = %s
"""

CHARGES_SQL = "SELECT charge_name, amount, payee FROM loan_charges WHERE loan_id = %s ORDER BY charge_name"

SCHEDULE_SQL = """
SELECT instalment_no, due_date, amount, principal_part, interest_part
FROM repayment_schedule WHERE loan_id = %s ORDER BY instalment_no
"""




def load_loan(conn, loan_id):
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(LOAN_SQL, (loan_id,)).fetchone()
        if row is None:
            raise KeyError(f"no loan {loan_id}")
        charges = cur.execute(CHARGES_SQL, (loan_id,)).fetchall()
        schedule = cur.execute(SCHEDULE_SQL, (loan_id,)).fetchall()
    return dict(
        loan_id=row["loan_id"],
        lender=dict(name=row["lender_name"], type=row["lender_type"],
                    grievance_officer=row["grievance_officer"],
                    grievance_phone=row["grievance_phone"], grievance_email=row["grievance_email"],
                    website=row["website"]),
        product=dict(name=row["product_name"], is_digital=row["is_digital"],
                     cooling_off_days=row["cooling_off_days"], lsp_name=row["lsp_name"]),
        borrower=dict(name=row["borrower_name"], city=row["borrower_city"]),
        principal=row["principal"], annual_rate=row["annual_rate"], tenure_months=row["tenure_months"],
        processing_fee=row["processing_fee"], other_charges=row["other_charges"],
        apr=row["apr_disclosed"], sanction_date=row["sanction_date"], disbursal_date=row["disbursal_date"],
        charges=charges, schedule=schedule,
    )


if __name__ == "__main__":
    import sys
    from pprint import pprint

    from src.config import database_url

    with psycopg.connect(database_url()) as c:
        f = load_loan(c, int(sys.argv[1]) if len(sys.argv) > 1 else 1)
    f["schedule"] = f["schedule"][:3] + ["..."]
    pprint(f, sort_dicts=False)
