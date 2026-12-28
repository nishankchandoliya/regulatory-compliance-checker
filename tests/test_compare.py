import copy
from datetime import date
from decimal import Decimal as D

import pytest

from src.agent import compare as C
from src.agent.rules import load_rules

RULES = {r.name: r for r in load_rules()}



def field(value, quote=None):
    return {"value": value, "quote": quote or value, "part": 1, "also": []}


@pytest.fixture
def facts():
    # RBI's own example loan: 20,000 at 15% over 24 months with 400 of charges, APR 17.07
    from src.tools.apr import amortise
    rows = [dict(instalment_no=i, due_date=date(2026, 1, 5), amount=r[3])
            for i, r in enumerate(amortise(20000, 15, 24), 1)]
    return dict(principal=D(20000), annual_rate=D(15), tenure_months=24, processing_fee=D("240.00"),
                charges=[dict(charge_name="GST on processing fee", amount=D("43.20"), payee="third_party"),
                         dict(charge_name="Stamp duty", amount=D("116.80"), payee="third_party")],
                schedule=rows, sanction_date=date(2025, 12, 5), disbursal_date=date(2025, 12, 5),
                lender=dict(name="Asha Finance Private Limited", grievance_officer="R. Rao",
                            grievance_phone="1800-111-2222", grievance_email="help@asha.example"),
                product=dict(is_digital=True, cooling_off_days=3, lsp_name=None))


@pytest.fixture
def ext():
    fees = [dict(name="Processing fees", amount="Rs. 240/-", payee="lender"),
            dict(name="GST", amount="43.20", payee="third_party"),
            dict(name="Stamp duty", amount="Rs 116.80", payee="third_party")]
    return dict(fields={}, fees=fees, schedule=[])


def lines(name, ext, facts):
    return "\n".join(C.facts_for(RULES[name], ext, facts))



@pytest.mark.parametrize("text, want", [("Rs. 1,20,000/-", 120000), ("17.07% p.a.", D("17.07")),
                                        ("three days", 3), ("nil", None), (None, None)])
def test_number(text, want):
    assert C.number(text) == want

def test_units():
    assert C.months("2 years") == 24 and C.months("18 Months") == 18
    assert C.months("90 days") is None
    assert C.days("3 days") == 3 and C.days("1 week") == 7
    assert C.days("24 hours") is None

@pytest.mark.parametrize("text, want", [
    ("15-09-2026", date(2026, 9, 15)), ("5th March 2026", date(2026, 3, 5)),
    ("05/03/2026", date(2026, 3, 5)),
    ("2026-03-05", date(2026, 3, 5)), ("1 Sep, 2026", date(2026, 9, 1)), ("32-01-2026", None),
    ("soon", None)])
def test_read_date(text, want):
    assert C.read_date(text) == want


def test_contacts():
    assert C.phone("+91 98765 43210") == C.phone("098765-43210") == "9876543210"
    assert C.phone("1800-111-2222") != C.phone("1800-111-2223")
    assert C.plain("Asha Finance Pvt. Ltd.") == C.plain("ASHA Finance Private Limited")

def test_apr_right_and_wrong(ext, facts):
    ext["fields"]["apr"] = field("17.07%")
    text = lines("apr_matches_computed", ext, facts)
    assert "difference 0.00" in text and text.endswith(": fine")
    ext["fields"]["apr"] = field("15%")
    text = lines("apr_matches_computed", ext, facts)
    assert "computed from the loan record: 17.07%" in text and "difference 2.07" in text
    assert text.endswith("too big")
    ext["fields"]["apr"] = None
    assert "not found" in lines("apr_matches_computed", ext, facts)



def test_fees_are_paired_by_name(ext, facts):
    text = lines("fees_match_db", ext, facts)
    assert text.count("difference 0") == 3 and "NOT" not in text and "not in the loan record: none" in text

def test_hidden_extra_and_changed_fee(ext, facts):
    ext["fees"].pop()                               # stamp duty is not in the document
    ext["fees"][0]["amount"] = "Rs 300"
    ext["fees"].append(dict(name="Platform fee", amount="Rs 199", payee="lender"))
    ext["fees"].append(dict(name="Foreclosure charges", amount="4%", payee="not_stated"))
    text = lines("no_charge_outside_kfs", ext, facts)
    assert "Stamp duty: loan record Rs 116.80, NOT in the list" in text and "does not list: 1" in text
    assert "Platform fee" not in text              # each rule sees only its own part
    text = lines("fees_match_db", ext, facts)
    assert "difference 60" in text and "Stamp duty" not in text
    assert "Platform fee" in text and "NOT in the loan record" in text and text.endswith("record: 2")
    assert "Foreclosure" not in text               #only paid if it happens, nothing to compare

def test_who_is_paid(ext, facts):
    ext["fees"][1]["payee"] = "lender"
    text = lines("third_party_charges_separate", ext, facts)
    assert "GST on processing fee: in the document paid to the NBFC, in the loan record paid to a" in text
    assert "Rs" not in text and text.endswith("paid to a third party: 1")


def test_schedule(ext, facts):
    assert "none found" in lines("kfs_schedule_shown", ext, facts)
    rows = [dict(instalment_no=i, due_date="05-01-2026", amount="970") for i in range(1, 25)]
    ext["schedule"] = rows
    text = lines("schedule_matches_db", ext, facts)
    assert "(more than Rs 1 off): none" in text and "due date" not in text      # 969.73 printed as 970
    assert "each with a due date" in lines("kfs_schedule_shown", ext, facts)
    ext["schedule"] = copy.deepcopy(rows)
    ext["schedule"][4]["amount"] = "1,070"
    text = lines("schedule_matches_db", ext, facts)
    assert "(more than Rs 1 off): 1" in text and "instalment 5: document 1,070" in text
    del ext["schedule"][-3:]
    assert "3 of them are missing in the table" in lines("schedule_matches_db", ext, facts)

def test_validity_counts_working_days(ext, facts):
    # friday to tuesday, the saturday between is a 3rd one and the banks are open: 3 working days
    ext["fields"].update(document_date=field("18-09-2026"), kfs_validity=field("until 22-09-2026"))
    assert "there are 3 working days" in lines("kfs_validity_period", ext, facts)
    ext["fields"]["kfs_validity"] = field("3 working days", "valid for 3 working days, until 19-09-2026")
    assert "there are 1 working days" in lines("kfs_validity_period", ext, facts)


def test_plain_fields(ext, facts):
    ext["fields"].update(grievance_phone=field("1800 111 2223"), grievance_email=field("Help@asha.example"))
    text = lines("grievance_contact_matches_db", ext, facts)
    assert 'grievance_phone: document "1800 111 2223", loan record "1800-111-2222", same: no' in text
    assert "same: yes" in text
    ext["fields"]["cooling_off"] = field("5 days")
    text = lines("cooling_off_matches_db", ext, facts)
    assert "difference 2, allowed 0: too big" in text


def test_without_a_loan(ext):
    for r in RULES.values():
        C.facts_for(r, ext, None)       # must not fail
    assert lines("apr_matches_computed", ext, None) == ""


def test_loan_terms_have_their_own_limits():
    rule = RULES["loan_terms_match_db"]
    f = {"principal": D("90000.00"), "annual_rate": D("16.50"), "tenure_months": 12}
    ext = {"fields": {"loan_amount": {"value": "Rs 90,000"}, "tenure": {"value": "18 months"},
                      "interest_rate": {"value": "16.5% p.a."}}}
    text = "\n".join(C.facts_for(rule, ext, f))
    assert "difference 0.00, allowed 1: fine" in text and "difference 6, allowed 0: too big" in text
    assert "allowed 0.01: fine" in text
    ext["fields"]["interest_rate"] = {"value": "1.375% per month"}      # not a yearly rate at all
    assert "16.50\", can not be compared" in "\n".join(C.facts_for(rule, ext, f))


@pytest.mark.parametrize("text, want", [("18% p.a. on the monthly reducing balance", 18), ("2% p.m.", None),
                                        ("24.5%", D("24.5")), ("1.17% per month (floating)", None)])
def test_only_a_yearly_rate_counts(text, want):
    assert C.yearly(text) == want
