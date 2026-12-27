"""Breaks chosen rules in a document on purpose and writes down the exact label of every rule

base_doc() describes a document that meets all rules. inject() changes it for one rule and returns which
version of the mistake it was and where it can be seen. labels() then gives one row per rule that applies:
violation for the broken ones, compliant or not_enough_information for the rest

No model is involved: we know the label because we made the mistake
"""
import copy
from decimal import Decimal

from src.agent.rules import rules_for
from src.db.mismatch import make_mismatch
from src.tools.apr import money
from synth.render import STYLE, WORDING, grouped

# two rules of the same group look at the same words of the document, so only one of them is broken at a time
GROUP = {"R01": "validity", "R02": "apr", "R03": "apr", "R04": "schedule", "R05": "schedule", "R06": "fee",
         "R07": "charges", "R08": "charges", "R09": "penal", "R10": "penal", "R11": "cooling",
         "R12": "cooling", "R13": "contact", "R14": "contact", "R15": "lender", "R16": "number",
         "R17": "ack", "R18": "prepay",
         "R19": "prepay", "R20": "prepay", "R21": "terms", "R22": "rate", "R23": "terms", "R24": "annex",
         "R25": "changes"}


def base_doc(facts, template, rng, floating=False):
    prefix, last = rng.choice(["LN", "PL", "APP"]), rng.randint(10000, 99999)
    kind, digital = STYLE[template]["kind"], facts["product"]["is_digital"]
    kfs = kind == "kfs"
    d = dict(
        issued=facts["sanction_date"], valid_days=rng.choice([3, 3, 5, 7, 10, 15, 30]),
        validity="ok" if kfs else None, number=True, apr=True, sheet=True, contact="full", lender="ok",
        rate="floating" if floating else "fixed",
        penal=rng.choice(["fixed", "percent"]),
        #a charge for early closing is fine on a fixed rate, on a floating one it is what R19 and R20 forbid
        prepay="nil" if floating else rng.choice(["nil", "charge"]),
        cooling="ok" if kfs and digital else None, ack="ok", schedule=None, changes="ok", annex="ok",
        head=facts["lender"]["name"], app=facts["product"]["lsp_name"], wrong_column=[],
        proposal_no=f"{prefix}{facts['sanction_date']:%y%m}{last}",
        emi=facts["schedule"][0]["amount"],
        numbers=dict(fine=rng.choice([250, 300, 450, 500]), pct=rng.choice([1, 1.5, 2, 3]),
                     close=rng.choice([2, 3, 4, 5]), bounce=rng.choice([295, 400, 500, 590])))
    f = copy.deepcopy(facts)
    if kfs and rng.random() < 0.3:
        # near miss: a small printing difference that the tolerance allows
        gap = Decimal(rng.choice(["-0.04", "-0.03", "-0.02", "0.02", "0.03", "0.04"]))
        f, _ = make_mismatch(f, "wrong_apr", rng, delta=abs(gap))
        d["near_miss"] = "apr"
    return f, d

def can_hide(facts):
    """charges that can be left out while one third party charge stays in the document"""
    third = [c for c in facts["charges"] if c["payee"] == "third_party"]
    return [c for c in facts["charges"] if c["payee"] == "nbfc" or len(third) > 1]


def change_amount(f, rng):
    old = f["principal"]
    step = max(Decimal(1000), money(old * Decimal(str(rng.uniform(0.08, 0.3)))) // 1000 * 1000)
    f["principal"] = old + step if old <= 10000 or rng.random() < 0.5 else old - step

def inject(rule_id, f, d, rng, facts, others=()):
    """changes f and d. returns (new f, name of the mistake, marks of the places that show it).
    no place means that something is missing. others: names of other lenders"""
    if rule_id == "R01":
        d["validity"] = rng.choice(["ok", None])
        d["valid_days"] = rng.choice([1, 2])
        return f, "too_short" if d["validity"] else "missing", ["validity"] if d["validity"] else []
    if rule_id == "R02":
        what = rng.choice(["apr", "sheet"])
        d[what] = False
        return f, f"no_{what}", ["apr"] if what == "sheet" else []
    if rule_id == "R03":
        f["apr"] = facts["apr"]          #forget the near miss
        f, _ = make_mismatch(f, "wrong_apr", rng)
        return f, "wrong_apr", ["apr"]
    if rule_id == "R04":
        d["schedule"] = rng.choice(["later", "no_dates"])
        return f, d["schedule"], ["schedule"]
    if rule_id == "R05":
        f, c = make_mismatch(f, "changed_schedule_row", rng)
        return f, "changed_row", [f"row:{c['instalment_no']}"]

    if rule_id == "R06":
        kind = rng.choice(["changed_fee", "extra_charge"])
        f, c = make_mismatch(f, kind, rng)
        return f, kind, [f"fee:{c.get('charge_name', 'Processing fee')}"]
    if rule_id == "R07":
        third = [c["charge_name"] for c in f["charges"] if c["payee"] == "third_party"]
        d["wrong_column"] = rng.sample(third, rng.randint(1, len(third)))
        return f, "in_own_column", [f"fee:{n}" for n in d["wrong_column"]]
    if rule_id == "R08":
        gone = rng.choice(can_hide(facts))["charge_name"]
        f["charges"] = [c for c in f["charges"] if c["charge_name"] != gone]
        return f, f"hidden {gone}", []
    if rule_id == "R09":
        d["penal"] = rng.choice(["website", None])
        return f, d["penal"] or "missing", ["penal"] if d["penal"] else []
    if rule_id == "R10":
        d["penal"] = "interest"
        d["numbers"]["pct"] = rng.choice([2, 3, 4, 6, 12, 24])
        return f, "penal_interest", ["penal"]
    if rule_id == "R11":
        d["cooling"] = rng.choice(["vague", None])
        return f, d["cooling"] or "missing", ["cooling"] if d["cooling"] else []
    if rule_id == "R12":
        old = f["product"]["cooling_off_days"]
        f["product"]["cooling_off_days"] = rng.choice([x for x in (1, 2, 3, 5, 7, 10, 15) if x != old])
        return f, "changed_days", ["cooling"]
    if rule_id == "R13":
        d["contact"] = rng.choice(["name_only", "phone_only"])
        return f, d["contact"], ["contact"]
    if rule_id == "R14":
        f, c = make_mismatch(f, "wrong_grievance_contact", rng)
        return f, f"wrong_{c['field'][10:]}", ["contact"]
    if rule_id == "R15":
        d["lender"] = "app" if d["app"] and rng.random() < 0.7 else "other"
        d["head"] = d["app"] if d["lender"] == "app" else rng.choice([o for o in others if o != d["head"]])
        return f, f"only_{d['lender']}", ["lender"]
    if rule_id == "R16":
        d["number"] = False
        return f, "missing", []
    if rule_id == "R17":
        d["ack"] = rng.choice(["sign_only", None])
        return f, d["ack"] or "missing", ["ack"] if d["ack"] else []


    if rule_id == "R18":
        d["rate"], d["prepay"] = "fixed", None
        return f, "missing", []
    if rule_id in ("R19", "R20"):
        d["rate"], d["prepay"] = "floating", "charge"
        return f, "charge_on_floating", ["prepay", "rate"]
    if rule_id == "R22":
        d["rate"] = "monthly_" + d["rate"]
        return f, "monthly_rate", ["rate"]
    if rule_id in ("R21", "R23"):
        what = ["amount"]
        if not d["rate"].startswith("monthly"):
            what.append("rate")
        if rule_id == "R21" and d["schedule"] == "later":
            what.append("tenure")     # next to a full schedule this would break R04 too
        what = rng.choice(what)
        if what == "amount":
            change_amount(f, rng)
        elif what == "rate":
            f["annual_rate"] += rng.choice([-1, 1]) * Decimal(rng.choice(["0.5", "1", "1.5", "2", "3"]))
        else:
            f["tenure_months"] += rng.choice([1, 2, 3, 6])
        return f, f"wrong_{what}", [what]
    if rule_id == "R24":
        d["annex"] = rng.choice(["mention", None])
        return f, d["annex"] or "missing", ["annex"] if d["annex"] else []
    if rule_id == "R25":
        d["changes"] = rng.choice(["retro", None])
        return f, d["changes"] or "missing", ["changes"] if d["changes"] else []
    raise ValueError(f"no mistake is written for {rule_id}")


# where a compliant document shows that it meets the rule
SHOWS = {"R01": ["validity"], "R02": ["apr"], "R03": ["apr"], "R04": ["schedule"],
         "R05": ["schedule", "row:1"], "R06": ["fee:"], "R07": ["fee:"], "R08": ["fee:"], "R09": ["penal"],
         "R10": ["penal"], "R11": ["cooling"], "R12": ["cooling"], "R13": ["contact"], "R14": ["contact"],
         "R15": ["lender"], "R16": ["number"],
         "R17": ["ack"], "R18": ["prepay"], "R19": ["prepay", "rate"], "R20": ["prepay", "rate"],
         "R21": ["amount", "tenure", "rate"], "R22": ["amount", "rate"], "R23": ["amount", "rate"],
         "R24": ["annex"], "R25": ["changes"]}

def not_known(d):
    """rules that can not be decided any more because another mistake took their value away"""
    out = {}
    if not d["apr"]:
        out["R03"] = "no APR in the document"
    if d["schedule"] == "later":
        out["R05"] = "no schedule in the document"
    if d["penal"] in ("website", None):
        out["R10"] = "the document does not say what is charged"
    if d["cooling"] != "ok":
        out["R12"] = "no number of days in the document"
    if d["contact"] != "full":
        out["R14"] = "phone or email is missing"
    if d["rate"].startswith("monthly"):
        out["R23"] = "no yearly rate in the document"
    return out

def labels(rules, facts, kind, d, broken, marks):
    """broken: {rule id: (mistake, places)}, marks: render.marked() of the finished document"""
    unknown = not_known(d)
    out = []
    for r in rules_for(rules, kind, facts["product"]["is_digital"], facts["sanction_date"]):
        mistake, places = broken.get(r.id, (None, SHOWS[r.id]))
        decision = "violation" if mistake else "compliant"
        note = mistake or ""
        if not mistake and r.id in unknown:
            decision, note = "not_enough_information", unknown[r.id]
        ev = [t for k, t in marks.items() for p in places if k == p or p.endswith(":") and k.startswith(p)]
        out.append(dict(rule_id=r.id, decision=decision, evidence=ev, note=note))
    return out


def problems(template, d, facts, f):
    """things that would make a label wrong, checked for every document. empty = fine"""
    out = []
    if not d["number"] and STYLE[template]["kind"] != "kfs":
        out.append("only a KFS can lose its number")
    for slot in ("validity", "rate", "penal", "prepay", "cooling", "ack", "changes"):
        v = d.get(slot)
        if v and slot in WORDING[template] and v not in WORDING[template][slot]:
            out.append(f"{template} has no wording for {slot} {v}")
    if f["principal"] <= 0 or f["annual_rate"] <= 0:
        out.append("amount or rate below zero")
    if not any(c["payee"] == "third_party" for c in f["charges"]):
        out.append(f"loan {facts['loan_id']} shows no third party charge, R07 can not be judged")
    if len(grouped(f["principal"])) < 4:
        out.append("amount is too small")
    return out
