# Error analysis on the dev documents

Only dev documents are used here. The test documents were not read for this and nothing was changed because of a test result. All scores with their intervals are in `reports/results.md`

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

## What is left

6 of 1,154 items are wrong, none of them is a violation

- R10, 4 times: type 5 from above, always the clause with the rates "on its website". Proposed fix: say in the rule that a charge nobody can read in the document is `not_enough_information`
- R13, 2 times (syn_080 and syn_086): no usable quote. The phone and the email are found one by one, so the prompt has them on two short lines and once more in the full row of the table. The model joins the short lines to one quote and that text is nowhere in the document. Proposed fix: leave out a short line when it is a part of a longer one

The quotes are weaker than the decisions. For 113 violations the label has the words in the document that prove it, 93 times the quote of the system fits them. The other 20:

- 10 have no quote. Mostly something is missing, for example the due dates in the repayment table (R04, 5 times), so there is nothing to copy. The label then has the line where it should be
- 6 are R05: all R05 violations in dev. One row of the repayment table has a wrong amount, but the model quotes `54 monthly instalments of Rs 5,297.58`, which is the right amount. The report has the wrong row anyway: the compared values say "instalment 24: document 5,347.58, loan record 5297.58". Proposed fix: take the row that our code found as the quote
- 4 are too short or too long: `2 days from disbursal` without the start of the line
