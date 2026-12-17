"""Make a document's facts differ from the database on purpose

make_mismatch(facts, kind) takes a loan dict from load_loan(), copies it and
changes one thing. The copy is what a document will show, the database stays
as it is. The returned change record is the exact label: which field, the
database value and the value the document shows
"""
import copy
import random
from decimal import Decimal

from src.tools.apr import money

KINDS = ["wrong_apr", "changed_fee", "hidden_charge", "extra_charge", "changed_schedule_row",
         "changed_cooling_off", "wrong_grievance_contact"]

EXTRA_CHARGES = ["Convenience fee", "Platform fee", "Account handling charges", "Verification charges"]


def can_apply(facts, kind):
    if kind == "hidden_charge":
        return len(facts["charges"]) > 0
    if kind == "changed_cooling_off":
        return facts["product"]["is_digital"]
    return kind in KINDS



def make_mismatch(facts, kind, rng=None, delta=None):
    """returns (doc_facts, change)

    delta is only for wrong_apr: the gap in percentage points. leave it None for a
    clear error (0.5 to 3 pp), or pass a small one for a near miss inside the tolerance
    """
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind}")
    if not can_apply(facts, kind):
        raise ValueError(f"{kind} does not apply to loan {facts['loan_id']}")
    rng = rng or random.Random(facts["loan_id"])
    doc = copy.deepcopy(facts)
    change = dict(kind=kind, loan_id=facts["loan_id"])

    if kind == "wrong_apr":
        d = Decimal(str(delta)) if delta is not None else Decimal(str(round(rng.uniform(0.5, 3.0), 2)))
        sign = 1 if rng.random() < 0.5 or facts["apr"] - d <= 0 else -1  # never show a negative apr
        doc["apr"] = facts["apr"] + sign * d
        change.update(field="apr", db_value=facts["apr"], doc_value=doc["apr"])

    elif kind == "changed_fee":
        old = facts["processing_fee"]
        new = money(old * Decimal(str(rng.uniform(1.1, 1.5)))) if old > 0 else money(rng.choice([499, 999]))
        doc["processing_fee"] = new
        change.update(field="processing_fee", db_value=old, doc_value=new)

    elif kind == "hidden_charge":
        i = rng.randrange(len(facts["charges"]))
        gone = doc["charges"].pop(i)
        doc["other_charges"] = money(sum((c["amount"] for c in doc["charges"]), Decimal(0)))
        change.update(field="charges", db_value=gone, doc_value=None, charge_name=gone["charge_name"])

    elif kind == "extra_charge":
        names = {c["charge_name"] for c in facts["charges"]}
        name = rng.choice([n for n in EXTRA_CHARGES if n not in names])
        extra = dict(charge_name=name, amount=money(rng.choice([99, 199, 299, 499])), payee="nbfc")
        doc["charges"].append(extra)
        doc["other_charges"] = money(doc["other_charges"] + extra["amount"])
        change.update(field="charges", db_value=None, doc_value=extra, charge_name=name)

    elif kind == "changed_schedule_row":
        i = rng.randrange(len(facts["schedule"]))
        row = doc["schedule"][i]
        old = row["amount"]
        row["amount"] = money(old + rng.choice([-1, 1]) * rng.choice([50, 100, 250, 500]))
        if row["amount"] <= 0:
            row["amount"] = money(old + 100)
        change.update(field="schedule", instalment_no=row["instalment_no"],
                      db_value=old, doc_value=row["amount"])

    elif kind == "changed_cooling_off":
        old = facts["product"]["cooling_off_days"]
        new = rng.choice([d for d in [0, 1, 2, 3, 5, 7, 10, 15, 30] if d != old])
        doc["product"]["cooling_off_days"] = new
        change.update(field="cooling_off_days", db_value=old, doc_value=new)

    elif kind == "wrong_grievance_contact":
        part = rng.choice(["grievance_phone", "grievance_email"])
        old = facts["lender"][part]
        if part == "grievance_phone":
            new = old
            while new == old:  #last 4 digits changed, same shape
                new = old[:-4] + str(rng.randint(1000, 9999))
        else:
            new = old.replace("grievance@", rng.choice(["support@", "care@", "help@"]))
        doc["lender"][part] = new
        change.update(field=part, db_value=old, doc_value=new)

    return doc, change
