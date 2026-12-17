"""Synthetic lenders, products, borrowers and loans for the test database

python -m src.db.seed_loans            # drop, recreate and load, then print row counts
python -m src.db.seed_loans --n 500    # fewer loans

Everything comes from one random seed (configs/settings.yaml), so the same
command gives the same database on any machine. All names are made up
"""
import argparse
import json
import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import psycopg
from faker import Faker

from src.config import ROOT, database_url, settings
from src.tools.apr import amortise, loan_apr, money

SCHEMA = Path(__file__).with_name("schema.sql")
CHUNKS = ROOT / "data" / "processed" / "chunks.jsonl"

# invented words for lender names. the .example domain is reserved, so no site is real
NAME_WORDS = ["Ambar", "Dhruvi", "Kesarwala", "Neelkanth", "Saralpath", "Tulsiyan", "Vayuveg", "Haritak",
              "Chandrika", "Mrigank", "Parijat", "Sindhuvan", "Trivikram", "Ushakiran", "Yashodhan",
              "Kalpavriksh", "Navrangi", "Rajhans", "Suryodaya", "Vishwamitra", "Jaldhara", "Meghdoot"]
NAME_ENDS = ["Finance Limited", "Fincorp Private Limited", "Credit Limited", "Capital Private Limited"]
LSP_WORDS = ["Chakra", "Paisaplus", "Udaan", "Kuber", "Tejas", "Bijli", "Sikka", "Jhatpat"]

# product kinds: principal range, tenures (months), yearly rate range, processing fee % range and floor
KINDS = {
    "Instant Personal Loan": dict(digital=True, lo=5000, hi=200000, tenures=[3, 6, 9, 12, 18, 24],
                                  rate=(18, 36), fee=(2.0, 4.0), min_fee=499),
    "Salary Advance": dict(digital=True, lo=5000, hi=50000, tenures=[1, 2, 3],
                           rate=(24, 36), fee=(1.5, 3.0), min_fee=199),
    "Personal Loan": dict(digital=False, lo=50000, hi=1500000, tenures=list(range(12, 61, 6)),
                          rate=(10.5, 24), fee=(0.5, 2.5), min_fee=999),
    "Top-up Personal Loan": dict(digital=False, lo=25000, hi=500000, tenures=[12, 18, 24, 36, 48],
                                 rate=(12, 22), fee=(0.5, 2.0), min_fee=499),
}


def add_months(d, n, day):
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, day)


def round_to(x, step):
    return int(round(x / step)) * step




def make_lenders(rng, fake, n):
    words = rng.sample(NAME_WORDS, n)
    out = []
    for i, w in enumerate(words, start=1):
        slug = w.lower()
        out.append(dict(
            lender_id=i,
            name=f"{w} {rng.choice(NAME_ENDS)}",
            type=rng.choices(["NBFC-BL", "NBFC-ML", "NBFC-UL"], weights=[5, 4, 1])[0],
            grievance_officer=fake.name(),
            grievance_phone=f"1800-{rng.randint(100, 999)}-{rng.randint(1000, 9999)}",  #toll free style
            grievance_email=f"grievance@{slug}.example",
            website=f"https://www.{slug}.example",
        ))
    return out


def make_products(rng, lenders):
    out = []
    for lender in lenders:
        # every lender has at least one digital and one branch product
        names = [rng.choice(["Instant Personal Loan", "Salary Advance"]), "Personal Loan"]
        if rng.random() < 0.5:
            names.append(rng.choice([k for k in KINDS if k not in names]))
        for name in names:
            digital = KINDS[name]["digital"]
            lsp = None
            if digital and rng.random() < 0.6:
                lsp = f"{rng.choice(LSP_WORDS)} Digital Services Private Limited"
            out.append(dict(
                product_id=len(out) + 1, lender_id=lender["lender_id"], name=name, is_digital=digital,
                cooling_off_days=rng.choice([1, 3, 5, 7, 10, 15]) if digital else None,
                lsp_name=lsp,
            ))
    return out


def make_charges(rng, kind, principal, fee, digital):
    #itemised charges taken out at disbursal, like rows 8A and 8B of the KFS
    ch = []
    if fee > 0:
        ch.append(("GST on processing fee", money(fee * Decimal("0.18")), "third_party"))
    if not digital or rng.random() < 0.5:
        stamp = [100, 200] if digital else [100, 200, 300, 500]  # e-stamp on app loans is cheaper
        ch.append(("Stamp duty", money(rng.choice(stamp)), "third_party"))
    if not digital and rng.random() < 0.6:
        ch.append(("Documentation charges", money(rng.choice([250, 500, 750, 1000])), "nbfc"))
    if rng.random() < 0.3 and kind != "Salary Advance":
        pct = Decimal(str(rng.choice([0.5, 1.0, 1.5])))
        ch.append(("Credit insurance premium", money(principal * pct / 100), "third_party"))
    if rng.random() < 0.2:
        ch.append(("Credit report fee", money(rng.choice([50, 99, 149])), "nbfc"))
    return ch


def make_loan(rng, loan_id, product, borrower_id, start, end):
    k = KINDS[product["name"]]
    # log-uniform principal: many small loans, few big ones, like real books
    principal = round_to(k["lo"] * (k["hi"] / k["lo"]) ** rng.random(), 1000)
    principal = Decimal(max(principal, k["lo"]))
    rate = Decimal(str(round_to(rng.uniform(*k["rate"]), 0.25))).quantize(Decimal("0.001"))
    tenure = rng.choice(k["tenures"])
    if not k["digital"] and rng.random() < 0.1:
        fee = Decimal(0)  # some branch offers waive the fee
    else:
        pct = Decimal(str(rng.uniform(*k["fee"])))
        fee = money(max(round(principal * pct / 100), k["min_fee"]))  # whole rupees, gst on top is not
    charges = make_charges(rng, product["name"], principal, fee, k["digital"])

    sanction = start + timedelta(days=rng.randint(0, (end - start).days))
    disbursal = sanction + timedelta(days=rng.randint(0, 1) if k["digital"] else rng.randint(0, 5))
    due_day = min(disbursal.day, 28)  # keeps every month valid

    rows = amortise(principal, rate, tenure)
    schedule = [dict(loan_id=loan_id, instalment_no=t, due_date=add_months(disbursal, t, due_day),
                     amount=amt, principal_part=p, interest_part=i)
                for t, (_, p, i, amt) in enumerate(rows, start=1)]
    other = sum((c[1] for c in charges), Decimal(0))
    apr = loan_apr(principal, [fee] + [c[1] for c in charges], [r["amount"] for r in schedule])
    loan = dict(loan_id=loan_id, product_id=product["product_id"], borrower_id=borrower_id,
                principal=principal, annual_rate=rate, tenure_months=tenure, processing_fee=fee,
                other_charges=money(other), apr_disclosed=Decimal(f"{apr:.2f}"),  # correct by default
                sanction_date=sanction, disbursal_date=disbursal)
    charge_rows = [dict(loan_id=loan_id, charge_name=n, amount=a, payee=p) for n, a, p in charges]
    return loan, charge_rows, schedule



def generate(n_loans, seed, n_lenders=20, start=date(2024, 1, 1), end=date(2026, 11, 30)):
    rng = random.Random(seed)
    fake = Faker("en_IN")
    fake.seed_instance(seed)
    lenders = make_lenders(rng, fake, n_lenders)
    products = make_products(rng, lenders)

    # about 1 in 8 borrowers has two or more loans
    n_borrowers = int(n_loans * 0.88)
    borrowers = [dict(borrower_id=i, name=fake.name(), city=fake.city()) for i in range(1, n_borrowers + 1)]

    #digital loans are more common than branch loans
    weights = [3 if p["is_digital"] else 2 for p in products]
    loans, charges, schedule = [], [], []
    for loan_id in range(1, n_loans + 1):
        product = rng.choices(products, weights=weights)[0]
        b = rng.randint(1, n_borrowers)
        loan, ch, sch = make_loan(rng, loan_id, product, b, start, end)
        loans.append(loan)
        charges += ch
        schedule += sch
    return dict(lenders=lenders, borrowers=borrowers, products=products, loans=loans,
                loan_charges=charges, repayment_schedule=schedule)


def copy_rows(cur, table, rows):
    if not rows:
        return
    cols = list(rows[0])
    with cur.copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN") as cp:
        for r in rows:
            cp.write_row([r[c] for c in cols])


def load_chunks(cur):
    if not CHUNKS.exists():
        print("no chunks.jsonl yet, run make ingest to fill the chunks table")
        return
    cols = ["para_id", "version_tag", "short", "direction", "part", "chapter", "section", "para_no", "title",
            "lead", "text", "notes", "deleted", "status", "effective_date", "is_current", "source_url"]
    rows = []
    for line in open(CHUNKS):
        c = json.loads(line)
        c["notes"] = json.dumps(c.get("notes") or [])
        c["effective_date"] = c.get("effective_date") or None
        rows.append({k: c.get(k) for k in cols})
    copy_rows(cur, "chunks", rows)




def main():
    cfg = settings["synth_db"]
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=cfg["n_loans"])
    ap.add_argument("--seed", type=int, default=cfg["seed"])
    args = ap.parse_args()

    data = generate(args.n, args.seed, cfg["n_lenders"],
                    date.fromisoformat(cfg["sanction_from"]), date.fromisoformat(cfg["sanction_to"]))
    order = ["lenders", "borrowers", "products", "loans", "loan_charges", "repayment_schedule"]
    with psycopg.connect(database_url()) as conn, conn.cursor() as cur:
        cur.execute(SCHEMA.read_text())
        for t in order:
            copy_rows(cur, t, data[t])
        load_chunks(cur)
        # ids were given by us, so move the serial counters past them
        for t, col in [("lenders", "lender_id"), ("borrowers", "borrower_id"),
                       ("products", "product_id"), ("loans", "loan_id")]:
            seq = f"pg_get_serial_sequence('{t}', '{col}')"
            cur.execute(f"SELECT setval({seq}, (SELECT max({col}) FROM {t}))")
        conn.commit()
        for t in order + ["documents", "chunks"]:
            n = cur.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            print(f"{t:20s} {n:7d}")


if __name__ == "__main__":
    main()
