"""Puts the values of the document next to the loan record and does the maths


Every function returns plain lines of text. They go into the prompt of the judge and into the report, so
the model never has to calculate anything, it only reads the result
"""
import re
from datetime import datetime
from decimal import Decimal
from difflib import SequenceMatcher

from src.tools.apr import loan_apr, rounding_band
from src.tools.dates import min_kfs_validity, working_days_between

WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7, "ten": 10,
         "fifteen": 15, "thirty": 30}

def number(text):
    """first number in a printed value: "Rs. 1,20,000/-" gives 120000. None if there is none"""
    m = re.search(r"\d[\d,]*(?:\.\d+)?", text or "")
    if m:
        return Decimal(m.group().replace(",", ""))
    for w in re.findall(r"[a-z]+", (text or "").lower()):
        if w in WORDS:
            return Decimal(WORDS[w])
    return None

def months(text):
    n = number(text)
    if n is None:
        return None
    if re.search(r"year|yr", text, re.I):
        return n * 12
    return n if re.search("month", text, re.I) else None    # days or no unit: we can not tell


def yearly(text):
    #"1.5% per month" next to a yearly rate says nothing, a monthly rate is the business of R22
    if re.search(r"month|\bp\.? ?m\b", text, re.I) and not re.search(r"year|annu|\bp\.? ?a\b", text, re.I):
        return None
    return number(text)


def days(text):
    n = number(text)
    if n is None:
        return None
    unit = re.search("hour|week|month|year", text, re.I)
    if not unit:
        return n
    return n * 7 if unit.group().lower() == "week" else None


def read_date(text):
    """indian documents write the day first"""
    text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", (text or "").strip(), flags=re.I)
    m = re.search(r"\d{1,2}[-/. ]\w+[-/., ]+\d{4}|\d{4}-\d\d-\d\d", text)
    if not m:
        return None
    clean = re.sub(r"[-/., ]+", "-", m.group())
    for fmt in ("%d-%m-%Y", "%d-%b-%Y", "%d-%B-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(clean, fmt).date()
        except ValueError:
            pass
    return None

def phone(text):
    d = re.sub(r"\D", "", text)
    return d[-10:] if len(d) > 11 else d.lstrip("0")     # +91 or a leading 0

def plain(text):
    #"Pvt. Ltd." and "Private Limited" are the same company
    t = text.lower().replace("ltd", "limited").replace("pvt", "private")
    return re.sub(r"[^a-z0-9@]", "", t)

# extracted field -> (value in the loan record, how to make both sides comparable)
STORED = {
    "lender_name": (lambda f: f["lender"]["name"], plain),
    "lsp_name": (lambda f: f["product"]["lsp_name"], plain),
    "loan_amount": (lambda f: f["principal"], number),
    "interest_rate": (lambda f: f["annual_rate"], yearly),
    "tenure": (lambda f: f"{f['tenure_months']} months", months),
    "sanction_date": (lambda f: f["sanction_date"], read_date),
    "disbursal_date": (lambda f: f["disbursal_date"], read_date),
    "cooling_off": (lambda f: f["product"]["cooling_off_days"], days),
    "grievance_name": (lambda f: f["lender"]["grievance_officer"], plain),
    "grievance_phone": (lambda f: f["lender"]["grievance_phone"], phone),
    "grievance_email": (lambda f: f["lender"]["grievance_email"], plain),
}


def value_of(ext, field):
    hit = ext["fields"].get(field)
    return hit["value"] if hit else None


def fits(gap, allowed):
    # the model once read "difference 2, allowed difference 0" as the same, so the code says that too
    return "fine" if gap <= allowed else "too big"

def compare_fields(rule, ext, facts):
    limits = rule.tolerance.fields if rule.tolerance else {}
    out = []
    for f in rule.doc_fields:
        doc = value_of(ext, f)
        if f not in STORED:
            continue
        get, clean = STORED[f]
        stored = get(facts)
        line = f"{f}: document \"{doc}\"" if doc else f"{f}: not read from the document"
        line += f", loan record \"{stored}\"" if stored is not None else ", nothing stored in the loan record"
        if doc and stored is not None:
            a, b = clean(doc), clean(str(stored))
            if a is None:
                line += ", can not be compared"
            elif isinstance(a, Decimal):
                allowed = limits.get(f, rule.tolerance.value if rule.tolerance else 0)
                line += f", difference {abs(a - b)}, allowed {allowed:g}: {fits(abs(a - b), allowed)}"
            else:
                line += ", same: " + ("yes" if a == b else "no")
        out.append(line)
    return out

def compare_apr(rule, ext, facts):
    charges = [facts["processing_fee"], *(c["amount"] for c in facts["charges"])]
    pays = [r["amount"] for r in facts["schedule"]]
    real = loan_apr(facts["principal"], charges, pays)
    allowed = rule.tolerance.value
    if rule.tolerance.add_rounding_band:
        allowed += rounding_band(facts["principal"], charges, pays)
    out = [f"APR computed from the loan record: {real:.2f}%"]
    doc = number(value_of(ext, "apr"))
    if doc is None:
        return out + ["APR in the document: not found"]
    #compare what is printed: everything with 2 decimals
    gap, allowed = round(abs(float(doc) - round(real, 2)), 2), round(allowed, 2)
    return out + [f"APR in the document: {doc}%", f"difference {gap:.2f} percentage points, "
                  f"allowed difference {allowed:.2f}: {fits(gap, allowed)}"]

def match_fees(doc_fees, stored):
    """pairs of (document fee, stored fee), one side is None when nothing fits"""
    score = []
    for i, d in enumerate(doc_fees):
        for j, s in enumerate(stored):
            r = SequenceMatcher(None, plain(d["name"]), plain(s["charge_name"])).ratio()
            #"GST" for "GST on processing fee": same words at the start and the same amount
            if r < 0.75 and plain(s["charge_name"]).startswith(plain(d["name"])[:3]) \
                    and number(d["amount"]) == s["amount"]:
                r = 0.75
            score.append((r, -i, -j))
    pairs, left_d, left_s = [], set(range(len(doc_fees))), set(range(len(stored)))
    for r, i, j in sorted(score, reverse=True):
        if r >= 0.75 and -i in left_d and -j in left_s:
            pairs.append((doc_fees[-i], stored[-j]))
            left_d.remove(-i)
            left_s.remove(-j)
    return pairs + [(None, stored[j]) for j in sorted(left_s)] + [(doc_fees[i], None) for i in sorted(left_d)]


# paid only if something happens later (foreclosure, a bounced payment). the loan record can not have them
LATER = re.compile("foreclos|pre-?pay|part.?pay|bounce|dishono|penal|late|overdue|switch|cancel", re.I)
PAYEE = {"nbfc": "the NBFC", "lender": "the NBFC", "third_party": "a third party", "not_stated": "not stated"}

def compare_fees(rule, ext, facts):
    """every rule gets only its own part: R06 the amounts, R07 who is paid, R08 the charges the KFS does not
    list. with all of it in one prompt the judge blames R06 for a mistake that belongs to R07 or R08. The last
    line sums it up, a small model gets lost in the single ones"""
    stored = [dict(charge_name="Processing fee", amount=facts["processing_fee"], payee="nbfc")]
    stored += facts["charges"]
    stored = [s for s in stored if s["amount"] > 0]
    allowed = rule.tolerance.value if rule.tolerance else 1
    out, bad = [], 0
    for d, s in match_fees(ext["fees"], stored):
        if rule.id == "R08":
            if s:
                there = "listed in the document" if d else "NOT in the list of fees read from the document"
                out.append(f"{s['charge_name']}: loan record Rs {s['amount']}, {there}")
                bad += d is None
        elif d is None:
            continue
        elif s is None:
            if rule.id == "R06" and not LATER.search(d["name"]):
                out.append(f"{d['name']}: document \"{d['amount']}\", NOT in the loan record")
                bad += 1
        elif rule.id == "R07":
            out.append(f"{s['charge_name']}: in the document paid to {PAYEE[d['payee']]}, "
                       f"in the loan record paid to {PAYEE[s['payee']]}")
            bad += s["payee"] == "third_party" and d["payee"] != "third_party"
        else:
            gap = "a percentage, can not be compared"
            if "%" not in d["amount"]:
                gap = abs(number(d["amount"]) - s["amount"])
                bad += gap > allowed
                gap = f"difference {gap}"
            out.append(f"{s['charge_name']}: document \"{d['amount']}\", loan record Rs {s['amount']}, {gap}")

    if rule.id == "R06":
        out.append(f"allowed difference: Rs {allowed:g}")
    says = {"R06": "charges in the document with another amount or not in the loan record",
            "R07": "third-party charges that the document does not show as paid to a third party",
            "R08": "charges of the loan record that the document does not list"}
    return out + [f"{says[rule.id]}: {bad or 'none'}"]

def wrong_instalments(rule, rows, facts):
    """[(row of the document, amount in the loan record)] where the two do not fit"""
    stored = {r["instalment_no"]: r["amount"] for r in facts["schedule"]}
    out = []
    for r in rows:
        s = stored.get(r["instalment_no"])
        if s is None or abs(number(r["amount"]) - s) > Decimal(str(rule.tolerance.value)):
            out.append((r, s))
    return out

def compare_schedule(rule, ext, facts):
    rows = ext["schedule"]
    if not rows:
        return ["repayment table with one row per instalment: none found in the document"]
    out = [f"repayment table in the document: {len(rows)} rows, instalment {rows[0]['instalment_no']} "
           f"to {rows[-1]['instalment_no']}"]
    if not rule.tolerance:       #only R04 is about the dates, R05 is about the amounts
        dated = sum(bool(r["due_date"]) for r in rows)
        some = "each" if dated == len(rows) else f"{dated or 'none'} of them"
        out[0] += f", {some} with a due date"
    if facts is None:
        return out
    stored = {r["instalment_no"]: r["amount"] for r in facts["schedule"]}
    missing = set(stored) - {r["instalment_no"] for r in rows}
    gone = f"{len(missing)} of them are missing in the table" if missing else "all of them are in the table"
    out.append(f"loan term in the loan record: {len(stored)} instalments, {gone}")
    if not rule.tolerance:
        return out
    wrong = [f"instalment {r['instalment_no']}: document {r['amount']}, loan record {s or 'no such row'}"
             for r, s in wrong_instalments(rule, rows, facts)]
    out.append(f"instalments with another amount than in the loan record (more than Rs "
               f"{rule.tolerance.value:g} off): {len(wrong) or 'none'}")
    return out + wrong[:5]


def compare_validity(rule, ext, facts):
    n = months(value_of(ext, "tenure"))
    n = facts["tenure_months"] if facts else n
    if n is None:
        out, need = ["loan tenor: not known"], 3
    else:
        need = min_kfs_validity(int(n * 30))
        out = [f"loan tenor: {n} months"]
    out.append(f"validity needed: at least {need} working days")
    given, hit = read_date(value_of(ext, "document_date")), ext["fields"].get("kfs_validity")
    until = hit and (read_date(hit["value"]) or read_date(hit["quote"]))
    if given and until:
        n = working_days_between(given, until)
        out.append(f"from the issue date {given} to {until} there are {n} working days")
    return out


TOOLS = {"apr": compare_apr, "fees": compare_fees, "schedule": compare_schedule, "dates": compare_validity}
NEEDS_LOAN = {"apr", "fees"}

def facts_for(rule, ext, facts):
    """all lines for one rule. facts is None when the document has no loan record"""
    out = []
    for t in rule.tools:
        if t in TOOLS and (facts or t not in NEEDS_LOAN):
            out += TOOLS[t](rule, ext, facts)
    if facts and rule.tools == ["loan_facts"]:      # no special tool, compare field by field
        out += compare_fields(rule, ext, facts)
    return out
