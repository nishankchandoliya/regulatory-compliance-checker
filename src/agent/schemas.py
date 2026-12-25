"""What we read out of a loan document



Every field is asked for by name and "" means not found. With null instead of "" the 4B model said
null to almost everything and with a free list it forgot fields. quote comes before value on
purpose, the model writes in this order, so it has to find the sentence before it picks the value
"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# the server enforces these lengths while the model writes. without them it can repeat the same words
# until the time is up
Quote = Annotated[str, StringConstraints(max_length=400)]
Short = Annotated[str, StringConstraints(max_length=200)]

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")



class Found(Strict):
    quote: Quote
    value: Short

class Fields(Strict):
    lender_name: Found
    lsp_name: Found
    loan_amount: Found
    interest_rate: Found
    apr: Found
    tenure: Found
    instalment: Found
    document_date: Found
    sanction_date: Found
    disbursal_date: Found
    kfs_validity: Found
    cooling_off: Found
    penal_charges: Found
    grievance_name: Found
    grievance_phone: Found
    grievance_email: Found

FIELDS = list(Fields.model_fields)


class Fee(Strict):
    name: Short
    quote: Quote
    amount: Short    #as printed: "Rs 500", "2% + GST"
    payee: Literal["lender", "third_party", "not_stated"]

class Fees(Strict):
    fees: Annotated[list[Fee], Field(max_length=25)]

class ScheduleRow(Strict):
    """one line of the repayment table, read by code and not by the model"""
    instalment_no: int
    due_date: str | None
    principal: str | None
    interest: str | None
    amount: str
