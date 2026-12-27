import json

import pytest

from eval.eval_extract import fee_found, judge
from src.agent import extract as ex
from src.agent import llm
from src.agent.schemas import FIELDS, Fees, Fields

DOC = ("Key Facts Statement | Sanctioned Loan amount | Rs 50,000 | Annual Percentage Rate (APR) | 27.4% | "
       "Email: gro@abcfinance.in Contact No.: 080 4000 5000 | Loan term | ____ months | "
       "Processing fees | Rs 500 |")


def block(kind, text):
    return {"kind": kind, "text": text, "page": 1}


def found(**given):
    # all fields empty, except the given ones: apr=(quote, value)
    pairs = {f: given.get(f, ("", "")) for f in FIELDS}
    return {f: {"quote": q, "value": v} for f, (q, v) in pairs.items()}

def fee(name, quote, amount, payee="lender"):
    return Fees(fees=[{"name": name, "quote": quote, "amount": amount, "payee": payee}])



@pytest.fixture
def words(monkeypatch):
    # one token per word is enough for the splitter, no tokenizer needed
    monkeypatch.setattr(ex, "tokens", lambda text: len(text.split()))

@pytest.mark.parametrize("field, quote, value, why", [
    ("loan_amount", "Sanctioned Loan amount | Rs 50,000", "Rs 50,000", None),
    ("loan_amount", "Sanctioned loan  amount Rs 50,000", "50,000", None),  # bars and case do not matter
    ("apr", "Annual Percentage Rate (APR) | 29.4%", "29.4%", "quote not in the document"),
    ("apr", "Annual Percentage Rate (APR) | 27.4%", "24.7%", "value not in its quote"),
    ("apr", "Annual Percentage Rate (APR): 27.4%", "27.4%", None),   #a colon for the table bar
    ("tenure", "Loan term | ____ months", "____", "blank or NA"),
    ("tenure", "Loan term | ____ months", "months", "does not look like this field"),
    ("grievance_email", "Email: gro@abcfinance.in", "gro@abcfinance.in", None),
    ("grievance_phone", "Contact No.: 080 4000 5000", "080 4000 5000", None),
    ("apr", "", "27.4%", "quote not in the document"),
])
def test_field_check(field, quote, value, why):
    assert ex.why_bad(field, quote, value, ex.norm(DOC)) == why

@pytest.mark.parametrize("quote, value, want", [
    ("Officer | For Lender - ABC GRO Name: A Rao", "A Rao", "For Lender - ABC GRO Name: A Rao"),
    ("Penal charge is 24%", "24%", "Penal charge is 24%"),   # only the number is in the text, not enough
    ("Name: A Rao", "", "Name: A Rao"),
])
def test_exact_part_of_a_quote(quote, value, want):
    source = ex.norm("Officer | For LSP - XYZ GRO Name: B Sen For Lender - ABC GRO Name: A Rao | rate 24%")
    assert ex.exact_part(quote, value, source) == want

def test_email_and_amount_that_were_quoted_almost_right():
    # both from the synthetic dev documents: the phone left out of the line, the commas out of the amount
    doc = ex.norm("Officer | A Rao, phone 1800-111-2222, email gro@abc.example | Rs 86,000 for personal use")
    a = Fields(**found(grievance_email=("Officer | A Rao, email gro@abc.example", "gro@abc.example"),
                       loan_amount=("Rs 86,000 for personal use", "86000")))
    fields, _, dropped = ex.merge([(1, a)], [], doc)
    assert fields["grievance_email"]["quote"] == "email gro@abc.example" and not dropped
    assert fields["loan_amount"]["value"] == "86,000"
    assert ex.as_printed("8600", "Rs 86,000") == "8600"       # another number stays what it is


def test_merge_keeps_first_good_value_and_lists_the_rest():
    a = Fields(**found(apr=("Annual Percentage Rate (APR) | 99%", "99%")))      # not in the text
    b = Fields(**found(apr=("Annual Percentage Rate (APR) | 27.4%", "27.4%")))
    c = Fields(**found(apr=("Percentage Rate (APR) | 27.4", "27.4")))
    f2 = fee("Processing fees", "Processing fees | Rs 500", "Rs 500")
    f3 = fee("processing fees", "Processing fees | Rs 500", "Rs 500")
    fields, fees, dropped = ex.merge([(1, a), (2, b), (3, c)], [(2, f2), (3, f3)], ex.norm(DOC))
    assert (fields["apr"]["value"], fields["apr"]["part"]) == ("27.4%", 2)
    assert [x["value"] for x in fields["apr"]["also"]] == ["27.4"]
    assert len(fees) == 1            #the same fee in two parts counts once
    assert [d["part"] for d in dropped] == [1]
    assert fields["loan_amount"] is None


def test_split_loses_nothing_and_respects_the_limit(words):
    blocks = [block("heading", "Part one"), block("text", "a " * 20), block("heading", "Part two"),
              block("table", "\n".join(f"| row {i} |" for i in range(30))), block("text", "end")]
    parts = ex.split_parts(blocks, 30)
    assert all(len(p.split()) <= 30 for p in parts)
    assert " ".join(parts).split() == " ".join(b["text"] for b in blocks).split()
    assert parts[1].startswith("Part two")     # the heading moved on with its table

def test_schedule_from_table():
    t = ("| Instalment No. | Due date | Outstanding principal | Principal | Interest | Instalment (Rs) |\n"
         "| 1 | 05/02/2026 | 20,000 | 720 | 250 | 970 |\n| 2 | 05/03/2026 | 19,280 | 729 | 241 | 970 |\n"
         "| Total |  |  | 1,449 | 491 | 1,940 |")
    rows = ex.read_schedule([block("text", "x"), block("table", t)])
    assert [(r.instalment_no, r.principal, r.interest, r.amount) for r in rows] == [
        (1, "720", "250", "970"), (2, "729", "241", "970")]
    sample = block("text", "Illustrative Repayment Schedule for the hypothetical loan")
    assert ex.read_schedule([sample, block("table", t)]) == []
    empty = "| Instalment No. | Principal | Interest | Instalment |\n| 1 |  |  |  |"
    assert ex.read_schedule([block("table", empty)]) == []

#the whole way with a fake model

@pytest.fixture
def fake_model(monkeypatch, tmp_path, words):
    prompts, texts = [], []

    def backend(req):
        prompts.append(req["prompt"])
        return {"text": texts.pop(0), "tokens_in": 5, "tokens_out": 5, "finish": "stop"}

    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    monkeypatch.setitem(llm.BACKENDS, "ollama", backend)
    doc = {"sha256": "x", "pages": 1, "blocks": [block("text", DOC)], "raw": DOC}
    monkeypatch.setattr(ex, "parse_doc", lambda path: doc)
    return prompts, texts

GOOD = json.dumps(found(apr=("(APR) | 27.4%", "27.4%")))
NO_FEES = '{"fees": []}'


def test_bad_json_gets_one_second_try(fake_model):
    prompts, texts = fake_model
    texts += ['{"lender_name": {"quote"', GOOD, NO_FEES]
    out = ex.extract("some.pdf")
    assert out["fields"]["apr"]["value"] == "27.4%" and out["errors"] == []
    assert len(prompts) == 3 and "not valid" in prompts[1]    # fields, fields again, fees


def test_bad_json_twice_is_logged_not_hidden(fake_model):
    prompts, texts = fake_model
    texts += ["sorry", "sorry again", NO_FEES]
    out = ex.extract("some.pdf")
    assert len(prompts) == 3 and out["fields"]["apr"] is None
    assert len(out["errors"]) == 1
    assert out["errors"][0]["asked"] == "Fields" and "invalid json twice" in out["errors"][0]["error"]

def test_fees_are_only_asked_when_the_part_has_an_amount(fake_model, monkeypatch):
    prompts, texts = fake_model
    doc = {"sha256": "y", "pages": 1, "blocks": [block("text", "Courts of Pune")], "raw": ""}
    monkeypatch.setattr(ex, "parse_doc", lambda path: doc)
    texts.append(json.dumps(found()))
    out = ex.extract("some.pdf")
    assert len(prompts) == 1 and out["fees"] == [] and not any(out["fields"].values())

@pytest.mark.parametrize("got, allowed, want", [
    ("Rs 24% p.a.", ["24 %"], "right"), ("+91-9000050000", ["9000050000"], "right"), (None, None, "empty_ok"),
    (None, ["5 days"], "missed"), ("3 days", ["5 days"], "wrong"), ("20,000", None, "invented"),
    (None, ["ABC", None], "empty_ok"),
    ("Ms. A Rao", ["A Rao"], "right"), ("1.5%", ["5%"], "wrong"),
    ("24% p.a.", ["4%"], "wrong"), ("15 days", ["5 days"], "wrong"),
])
def test_judge(got, allowed, want):
    assert judge(got, allowed) == want

def test_values_of_the_sample_loan_are_dropped():
    blocks = [block("text", "Loan of 24 kinds"),
              block("table", "| 1 | Loan Term (Serial No.5 of the KFS template) | 24 |")]
    assert not ex.is_sample(blocks, 0) and ex.is_sample(blocks, 1)
    rest, sample = (ex.norm(b["text"]) for b in blocks)
    for quote in ("of the KFS template) | 24", "24"):
        a = Fields(**found(tenure=(quote, "24")))
        fields, _, dropped = ex.merge([(1, a)], [], rest + sample, sample, rest)
        assert fields["tenure"] is None and dropped[0]["why"] == "from the sample loan"

def test_fee_amount_after_a_dot():
    fees = [{"name": "Login Fee", "quote": "One time Rs.2000 plus GST", "amount": "Rs.2000"}]
    assert fee_found(fees, "login", "2000") and not fee_found(fees, "login", "200")

def test_fee_table_is_read_by_code():
    rows = ["| Fee | Payable to the RE (A) | Payable to a third party through the RE (B) |",
            "| Processing fee | Rs 740.00 |  |", "| (ii) | Stamp duty |  | Rs 100.00 |",  # 4 cells
            "| GST |  | 133.20 |", "| Insurance | NA | NA |"]
    table = ex.read_fee_table([block("table", ""), block("table", "\n".join(rows))])
    got = [(f["name"], f["amount"], f["payee"]) for f in table]
    assert got == [("Processing fee", "Rs 740.00", "lender"), ("GST", "133.20", "third_party")]
    # the model found one of them with the wrong payee and one the table does not have
    model = [{"name": "GST", "amount": "133.20", "payee": "lender"}, {"name": "Login fee", "amount": "50"}]
    assert ex.add_table_fees(model, table) == table + model[1:]


def test_short_fee_quote_with_words_that_are_not_there():
    source = ex.norm("| Stamp duty |  | Rs 100.00 |")
    quote = "Stamp duty Rs 100.00 Payable to a third party"
    assert ex.exact_part(quote, "Rs 100.00", source, "stamp duty") == "Stamp duty Rs 100.00"
    assert ex.exact_part(quote, "Rs 100.00", source) == quote      # without the name it is too short


def test_table_over_a_page_break():
    def t(page, *rows, kind="table"):
        return {"kind": kind, "page": page, "text": "\n".join(rows)}

    head = "| Instalment No. | Due date | Principal | Interest | Instalment |"
    row = "| {0} | 0{0}-01-2026 | 90 | 10 | 100 |"
    rows = [row.format(i) for i in (1, 2, 3)]
    again = [t(1, head, rows[0]), t(2, head, rows[1]), t(3, rows[2])]
    assert [r.instalment_no for r in ex.read_schedule(again)] == [1, 2, 3]
    assert len(ex.read_schedule([t(1, head), t(2, *rows)])) == 3   # first page has the header only
    #a heading in between, another width or the same page: that is a new table
    assert len(ex.read_schedule([t(1, head, rows[0]), t(2, "Annex", kind="heading"), t(2, rows[1])])) == 1
    assert len(ex.read_schedule([t(1, head, rows[0]), t(1, rows[1])])) == 1
    sample = [t(1, "Illustration", kind="text"), t(1, head, rows[0]), t(2, rows[1])]
    assert ex.read_schedule(sample) == []
    top = "| Fee | Payable to the NBFC (A) | Payable to a third party (B) |"
    fees = [t(1, top, "| Processing fee | Rs 9 | |"),
            t(2, "| Stamp duty | | Rs 5 |")]
    assert [f["payee"] for f in ex.read_fee_table(fees)] == ["lender", "third_party"]
