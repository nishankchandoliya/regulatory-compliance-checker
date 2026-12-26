# Labelling guide

These rules are written before any document is labelled. A label is one row: document, rule, decision, evidence

## The question

For every row ask only this: does this document meet this rule? Read the rule in the column `rule` and, when in doubt, its paragraph in `reports/rule_sources.md`. Judge what is printed. Do not guess what the lender does in practice

## The four decisions

| Decision | When |
|---|---|
| `violation` | the document breaks the rule, or the rule says something must be stated and the document has neither the text nor a place for it |
| `compliant` | every part of the rule is met and you can point at the words |
| `not_enough_information` | the document has a place for it but the place is empty, or a value we need is not known |
| `not_applicable` | the rule is not meant for this document or loan, for example a rule about term loans on a credit line |

Go through them in this order:

1. Is the rule meant for this document? If not: `not_applicable`
2. Does the rule compare with a loan record and there is none? Then `not_enough_information`. These rows are filled already
3. Are the words there and right? `compliant`. Are they there and wrong? `violation`
4. Nothing there: is there an empty field, a line of ____ or a "please refer to the schedule" that is also blank? Then `not_enough_information`. If there is not even a field for it: `violation`

## Blank forms

All 30 real documents are blank forms. Fixed text (penal charges, contacts, clauses) is judged like in a filled document. Fields for the borrower's own numbers are empty and that is no mistake of the lender

- "Penal charges: 24% p.a. on the overdue amount" is fixed text, judge it
- "APR (%): ____" is an empty field: `not_enough_information`
- RBI's sample loan (Rs 20,000, 24 instalments, 17.07%) belongs to nobody. Do not use its numbers as evidence. That the form has a page for the computation counts as a field

## Evidence

- Copy the shortest piece that proves the decision, letter by letter, at most 40 words. In a table copy the label and the value
- One place is enough. If two places say different things, copy the one that breaks the rule and write the other page into `note`
- When something is missing leave the evidence empty and write into `note` what you looked for
- `page` is the page number of the PDF, not the number printed on it

## One example for each rule

| Rule | Example | Decision |
|---|---|---|
| R01 | "valid for 3 working days" on a 12 month loan | compliant |
| R02 | the APR row is there with 26.5% but no computation sheet | violation |
| R03 | APR printed 24.00%, computed 26.40% | violation |
| R04 | "a repayment schedule will be shared later" and no table | violation |
| R05 | the table has 12 rows, the loan has 12, all amounts equal | compliant |
| R06 | processing fee printed Rs 999, stored Rs 749 | violation |
| R07 | insurance is listed inside "processing and other fees" | violation |
| R08 | stamp duty is stored for the loan and the KFS never mentions it | violation |
| R09 | "penal charges as per our website" | violation |
| R10 | "2% p.a. additional interest on the overdue amount" | violation |
| R11 | "Cooling-off period: ____ days" | not_enough_information |
| R12 | printed 3 days, stored 5 days | violation |
| R13 | only the officer's name, no phone and no email | violation |
| R14 | one digit of the phone number is different | violation |
| R15 | only the name of the loan app at the top, the NBFC is nowhere | violation |
| R16 | "Loan proposal No.: ____" | not_enough_information |
| R17 | "I have read and understood the above. Borrower's signature" | compliant |
| R18 | "Foreclosure charges: Nil" | compliant |
| R19 | "floating rate" and "foreclosure charges 4%" on a personal loan | violation |
| R20 | the same in a loan of 2024 | violation |
| R21 | printed 18 months, stored 12 months | violation |
| R22 | the letter has the amount but no yearly rate | violation |
| R23 | printed rate 14%, stored 16% | violation |
| R24 | the agreement has the KFS as its annex | compliant |
| R25 | "revised rates will apply from the date of the notice" | compliant |

## Cases that are easy to mix up

- A percentage for late payment: "charges of 2% per month on the overdue amount" is a penal charge, so R10 is fine with it. "Additional interest", "penal interest" or "over and above the interest rate" is what R10 forbids. If the text says both, take `violation`
- RBI wants an acknowledgement from the borrower but does not say that it must stand on the KFS. When the KFS has no text for it, R17 is a `violation` here and means "look for it in the other papers of the loan"
- R24 is about the agreement: a KFS as an annex or a summary box counts, a sentence that only mentions one does not
- "As per the schedule of charges" is enough only when that schedule is part of the same document and is filled in
- R13 and R15 are for digital loans only. The sheet has them only for those documents
- Not sure between two decisions: take the one you lean to and write "unsure" into `note`. Do not leave the row empty

## How to work

1. `python -m eval.make_label_sheet` writes `data/golden/labels_1.csv`, one row for each document and rule that applies
2. The documents are in `data/raw/real/`, `real_01.pdf` and so on. Open the sheet with Numbers or Excel, fill `decision`, `evidence`, `page` and `note`, save it as CSV again
3. `python -m eval.check_labels` says what is missing or wrong, for example evidence that is not in the document
4. Do not look at the results of the system before you are done. The labels are only useful when they are your own
5. Ten documents are labelled a second time, at least 7 days later and without looking at the first labels: `python -m eval.make_label_sheet --second`
