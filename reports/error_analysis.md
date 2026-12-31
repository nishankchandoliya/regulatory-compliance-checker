# Error analysis

The groups and fixes below come only from the dev documents. The test documents and the real documents were read after their first run was finished and its scores were written down, that is in the last two sections. The system that made these scores was not changed because of them. All scores with their intervals are in `reports/results.md`

## How it was done

1. the full system ran on the first 30 dev documents: 360 items (one document and one rule), 50 of them violations
2. every answer was compared with its label. Each wrong item was read together with the prompt the model got
3. wrong items with the same cause went into one group
4. starting with the biggest group: find the step where it went wrong, change that step, run again

The judge is Gemma 4 26B in all numbers here. The first version had precision 0.88, recall 0.76 and F1 0.82 (0.75 to 0.88) with 36 wrong items

## The top 5 failure types

| | What went wrong | items | missed violations | false alarms |
|---|---|---|---|---|
| 1 | no usable quote, so no decision | 16 | 1 | 0 |
| 2 | a missing statement is called "not enough information" | 10 | 10 | 0 |
| 3 | the three rules about fees are mixed up | 4 | 0 | 3 |
| 4 | the repayment table is misread | 2 | 0 | 1 |
| 5 | penal charges without an amount are called compliant | 2 | 0 | 0 |
| | single cases | 2 | 1 | 1 |

"No decision" and "not enough information" count as not flagged. So types 1, 4 and 5 hardly change the F1 score, but a user of the report would see them

### 1. No usable quote

A decision needs a quote that is really in the document. After two wrong quotes the rule has no decision

- 9 times the answer to R06 (fees) never ended and was cut at 500 tokens. The fee table has empty cells, a row looks like `Stamp duty |  | Rs 100`. The model copied the bars and did not stop
- 5 times the quote joined several rows into one line, for example `Processing fee | Rs 513 | GST on processing fee | Rs 92.34`. This text is nowhere in the document. Most of these were R08 (hidden charges): when nothing is hidden there is no line that says so
- once a phrase was copied twice ("the date of the date of foreclosure") and once the paragraph id was wrong

Fixes: empty cells are written as `(empty)`, an answer that was cut is asked again one time and must be short. When a comparing rule is compliant and the model has no quote, the lines that were compared are the quote

### 2. A missing statement is called "not enough information"

Example: syn_005 is a loan agreement without the clause that rate changes only work forward (R25). The model wrote "The document is silent on this requirement" and answered `not_enough_information`. The label is `violation`, because RBI asks for this clause

The model read the document right. It had the wrong idea of the answer: "not enough information" is only for a value that has to be compared and is missing. The prompt did not say this clearly

Fix: one sentence in the prompt says that a missing statement is a violation when the rule asks for it. B1 and B2 got the same sentence

### 3. The three rules about fees are mixed up

R06 compares the amounts, R07 asks who is paid and R08 looks for charges that the document hides. All three got the same full comparison. In syn_010 the insurance premium was hidden, that is a violation of R08. The model also blamed R06 for it

Fix: `src/agent/compare.py` gives each rule only its own part and ends with a line that sums it up, for example "charges of the loan record that the document does not list: none"

### 4. The repayment table is misread

In syn_014 (R05: do the instalments fit the loan record?) the table has 42 rows. The model answered "The document does not provide a detailed repayment schedule". It never saw the rows: the lines for a prompt are picked by the words of the rule, the header has such words and a row has only numbers. So the table looked empty

The other case is syn_018 (R04: is there one row for each instalment?). This loan has only one instalment and the table has one row. The code said "1 instalments, 0 of them are missing in the table" and the model still read this as a table that is not complete

Fixes: the prompt has the first row too and says how many more there are. The comparison now writes "all of them are in the table"

### 5. Penal charges without an amount are called compliant

syn_012 and syn_015 say that the borrower pays penal charges "at the rates that the Lender publishes on its website". For R10 (no penal interest on top of the loan rate) the label is `not_enough_information`: nobody can say from this document what is charged. The model says compliant, because the words are "penal charges" and not "penal interest"

Not fixed. The missing amount is a violation of R09 and the system finds that one, so the document is still flagged

### Single cases

- syn_026, R12: 3 days in the document, 1 day in the loan record. The model was told "difference 2, allowed difference 0" and answered "The values match within the allowed difference". Now the code writes "too big" or "fine" behind every difference
- syn_009, R20: a foreclosure charge on a loan that is "fixed for the whole term". The word search looked for "fixed rate", so this line was not shown and the model took the loan for a floating one. Now it looks for "fixed"

## After the fixes

| Version | documents | items | precision | recall | F1 | wrong items |
|---|---|---|---|---|---|---|
| first version | the 30 | 360 | 0.88 | 0.76 | 0.82 (0.75 to 0.88) | 36 |
| after the fixes | the same 30 | 360 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) | 2 |
| after the fixes | the other 60 | 794 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) | 4 |
| after the fixes | all 90 | 1154 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) | 6 |

This looks perfect and it is not. Dev has one template for each kind of document, so the other 60 have the same wording as the 30 that were read. They only show that the fixes are not tied to single documents. Also, the values that the code compares were checked on all 90. B0, which has no model at all, also gets 1.00 on dev. So dev can not say any more which system is better, only the test documents with their other templates can

## Three more fixes, before the test run

After the version above 6 of 1,154 items were wrong, none of them a violation. Three small things were changed and all 90 dev documents ran again, now also with the guardrails in front

- R10, 4 wrong items: always the clause of type 5 with the rates "on its website". The rule has one more sentence: when the document does not say how much the charge is, the answer is `not_enough_information`
- R13, 2 items without a decision (syn_080 and syn_086): the phone and the email are found one by one, so the prompt had them on two short lines and once more in the full row of the table. The model joined the short lines to one quote and that text is nowhere in the document. Now a short line is left out when it is a part of a longer one
- R05, right decision with the wrong quote: one row of the repayment table has a wrong amount, but the model quoted `54 monthly instalments of Rs 5,297.58`, which is the right amount. The code knows the wrong row anyway, so this row is the quote now

| Version | documents | items | precision | recall | F1 | wrong items |
|---|---|---|---|---|---|---|
| with the three fixes and the guardrails | all 90 | 1154 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) | 1 |

All 6 items are right now and one new one is wrong: syn_040, R23. The sanction letter has only a monthly rate (1.31% per month) and the loan record a yearly one. The code does not compare them and the label is `not_enough_information`. The model did the maths by itself, got 15.72% against 15.75% and said compliant. It was told not to calculate, so this is a weak spot and not only bad luck

## What is left

The quotes are weaker than the decisions. For 113 violations the label has the words in the document that prove it, 95 times the quote of the system fits them (93 before the three fixes). The other 18:

- 10 have no quote. Mostly something is missing, for example the due dates in the repayment table (R04, 5 times), so there is nothing to copy. The label then has the line where it should be
- 6 are R12 (cooling-off period) with only the end of the row as the quote, `3 days from disbursal`. The words are right but short. 5 of them had the full row before, so this came with the fix for R13
- 2 are R11, also with only the end of the row

All 6 wrong rows of R05 are the quote now


## The test documents

The full system ran one time on the 210 test documents, with the guardrails and all fixes above. Test has other templates than dev on purpose: two other key facts statements (`kfs_b` and `kfs_c`), another sanction letter and another loan agreement

| Template | documents | items | wrong items | precision | recall | F1 |
|---|---|---|---|---|---|---|
| kfs_b | 69 | 1132 | 133 | 0.54 | 0.97 | 0.69 |
| kfs_c | 69 | 1210 | 43 | 0.83 | 0.94 | 0.88 |
| loan agreement | 38 | 208 | 1 | 0.99 | 1.00 | 0.99 |
| sanction letter | 34 | 119 | 0 | 1.00 | 1.00 | 1.00 |
| all | 210 | 2669 | 177 | 0.76 | 0.97 | 0.85 |

So the 1.00 on dev was too good, as expected above. The system still finds 363 of 375 violations, but it reports 117 more that are none. Where they come from:

| Cause | wrong items | rules |
|---|---|---|
| only the first half of the repayment table was read | 93 | R04, R05 |
| the last row of the repayment table was lost | 10 | R04, R05 |
| the charge for a failed payment is taken for a fee of the loan | 14 | R06 |
| the answer did not end and was cut | 12 | R07 |
| "2% a month of the unpaid EPI" is not recognised as a charge | 10 | R10 |
| fees of the table were not read | 9 | R08 |
| the sentence that the borrower has understood the KFS | 10 | R17 |
| all other | 19 | |

### Half of the repayment table

In `kfs_b` the repayment table starts at the end of page 1 and goes on after the page break. The parser gives two tables then and `whole_tables()` in `src/agent/extract.py` puts them together, but only if nothing stands between them. In 53 documents the parser puts the title of page 1 (KEY FACTS STATEMENT) exactly there. So the code sees 2 of 12 instalments and reports the other 10 as missing. The dev template never had a title at this place

This is a mistake in the code and not in the model. It makes 70 of the 117 false alarms

In 6 documents of `kfs_c` the parser itself lost the last row of the table, so one instalment is missing there too

### The other causes

- R06: `Return of a NACH mandate or cheque` costs Rs 590 when a payment fails. It is not a fee of this loan, so the loan record does not have it. The extractor put it into the list of fees and the code then said "NOT in the loan record"
- R07: the comparison was right in all of them, but the model did not finish its answer in 500 tokens
- R10: the row is called "Late payment of an EPI" and never says "penal charge". The model did not know if this is a charge or more interest
- R08: the extractor missed one or two rows of the fee table in `kfs_c`. The code then says that the document hides them. The model sometimes even quoted the row that was called missing
- R17: 6 times "Accepted electronically" was enough for the model. RBI wants that the borrower confirms to have understood the KFS. 4 times the sentence was there and the model did not see it

What this says about the design: the rules in code are only as good as the text they get. When a part of a document can not be read, the answer should be "not enough information" and not "violation". That is the most useful thing to change next


## The real documents

The same system ran on the 30 real documents, public blank forms of lenders. Here it is much weaker: precision 0.38 (30 of 79), recall 0.81 (30 of 37) and F1 0.52 (0.42 to 0.62) for the 216 items that need only the document. The 108 items that need a loan record were all right, but that is easy, the code answers them without a model

Both sides are small numbers and 32 of the 216 labels are marked as unsure. The big groups are still clear:

| Cause | wrong items | rules |
|---|---|---|
| an empty field of the form is called a violation | 25 | R04, R09, R02, R16, R11 |
| the type of rate is not given, the model takes it for floating | 7 | R19 |
| the KFS is an annex at the end and the model did not see it | 5 | R24 |
| the charge is allowed (fixed rate or an exception), the model says it is not | 5 | R19 |
| the interest rate goes up in another clause, this was missed | 3 | R10 |
| all other | 34 | |

- Empty fields: a blank form has the row "Penal charges" and nothing in it. The label is `not_enough_information`, because the filled form may be fine. The model says that the document does not state the amount. On dev we told it that a missing statement is a violation (type 2 above). For a filled document this is right, for a blank form it is wrong. The synthetic documents have no empty fields, so nothing showed it before
- R19 forbids prepayment charges on floating rate loans to individuals. When the form does not say fixed or floating, the model often writes "for a floating rate loan" as if it was there
- R24: the judge gets only the lines that belong to the topic. It got the definition of the KFS and not the title of the annex further back
- R10: the late payment charge itself is fine in these three. Another clause raises the interest rate after a default or lets the charge carry interest, the model stopped at the first one

A real form is longer, has more than one kind of loan in it and is worded in its own way. That is the gap between 0.85 and 0.52. The number that counts for daily use would need filled real documents and those are private
