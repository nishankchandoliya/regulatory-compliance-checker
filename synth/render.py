"""Fills a template with a loan and says where every fact stands in the finished document


Every element that shows a fact carries a data-f="..." mark. The marks give the evidence of the labels
now (the text of the element) and its box on the page later. They are not visible in the document
"""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import yaml
from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from src.tools.dates import working_days_between

HERE = Path(__file__).parent
WORDING = yaml.safe_load((HERE / "wording.yaml").read_text())

# how each template writes money and dates. whole = the schedule is printed in whole rupees, like RBI does it
STYLE = {
    "kfs_a": dict(kind="kfs", money="Rs {}", day="%d-%m-%Y", whole=False),
    "kfs_b": dict(kind="kfs", money="₹ {}", day="%d/%m/%Y", whole=True),
    "kfs_c": dict(kind="kfs", money="INR {}", day="%d %b %Y", whole=False),
    "sl_a": dict(kind="sanction_letter", money="Rs {}", day="%d-%m-%Y", whole=False),
    "sl_b": dict(kind="sanction_letter", money="Rs. {}/-", day="%d %B %Y", whole=False),
    "la_a": dict(kind="loan_agreement", money="Rs {}", day="%d-%m-%Y", whole=False),
    "la_b": dict(kind="loan_agreement", money="₹ {}", day="%d %B %Y", whole=False),
}

def grouped(x):
    """1234567.5 -> 12,34,567.50, paise only when there are some"""
    x = Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    whole, paise = str(x).split(".")
    head, tail = whole[:-3], whole[-3:]
    while head:
        head, tail = head[:-2], head[-2:] + "," + tail
    return tail if paise == "00" else f"{tail}.{paise}"

def rupees(x):
    return Decimal(x).quantize(Decimal(1), rounding=ROUND_HALF_UP)


def last_day(issued, n):
    """the n-th working day after the issue date"""
    d = issued
    while working_days_between(issued, d) < n:
        d += timedelta(days=1)
    return d


SLOTS = ("validity", "rate", "penal", "prepay", "cooling", "ack", "schedule", "changes", "annex")

def sentences(template, f, d):
    """the wording of this template for the version of every sentence the document gets"""
    v = dict(n=d["valid_days"], date=last_day(d["issued"], d["valid_days"]).strftime(STYLE[template]["day"]),
             rate=f"{f['annual_rate']:.2f}", month=f"{f['annual_rate'] / 12:.2f}",
             cool=f["product"]["cooling_off_days"], **d["numbers"])
    out = {}
    for s in SLOTS:
        text = WORDING[template].get(s, {}).get(d.get(s))
        out[s] = text.format(**v) if text else None
    return out


def to_html(template, f, d):
    """f: the loan as the document shows it (load_loan, maybe changed), d: what the document says and
    leaves out (inject_violations.py)"""
    st = STYLE[template]
    env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=True, undefined=StrictUndefined,
                      trim_blocks=True, lstrip_blocks=True)
    env.filters["inr"] = lambda x: st["money"].format(grouped(x))
    env.filters["num"] = lambda x: grouped(rupees(x) if st["whole"] else x)
    env.filters["day"] = lambda x: x.strftime(st["day"])
    fees = [dict(charge_name="Processing fee", amount=f["processing_fee"], payee="nbfc"), *f["charges"]]
    fees = [{**c, "payee": "nbfc"} if c["charge_name"] in d["wrong_column"] else c
            for c in fees if c["amount"] > 0]
    return env.get_template(f"{template}.html.j2").render(
        f=f, d=d, say=sentences(template, f, d), fees=fees, fee_total=sum(c["amount"] for c in fees),
        interest=sum(r["interest_part"] for r in f["schedule"]), head=d["head"], app=d["app"],
        number=d["proposal_no"], issued=d["issued"], emi=d["emi"], bounce=d["numbers"]["bounce"])


def marked(html):
    """{mark: text of the element}, a table row is written like docling writes it: | a | b |"""
    out = {}
    for el in BeautifulSoup(html, "lxml").select("[data-f]"):
        if el.name == "tr":
            text = " | ".join(c.get_text(" ", strip=True) for c in el.find_all(["td", "th"]))
        else:
            text = el.get_text(" ", strip=True)
        key = el["data-f"]
        out[key] = f"{out[key]} | {text}" if key in out else text      # label and value in two marked cells
    return {k: " ".join(t.split()) for k, t in out.items()}
