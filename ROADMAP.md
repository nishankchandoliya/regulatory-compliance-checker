# Roadmap

Ideas that are not built and why they wait

## Service

- Redis and a separate worker: now a check runs inside the api process, one after the other and its state is a row in the table `jobs`. That is enough for one computer. A worker makes sense when several people send documents at once or when a check has to go on after the api was restarted
- Login and users: there is none, so the api only listens on this computer
- A Next.js page instead of Streamlit

## Checks

- More rules from the same RBI texts: fees of a loan app have to be paid by the lender (Credit Facilities para 10(4)), a prepayment charge may only be taken on the prepaid amount (Responsible Business Conduct para 34(5)), the clause numbers in part 2 of the KFS (recovery agents, transfer of the loan), the language of the KFS (para 29(1)). Every rule needs about 15 test documents that break it, 25 rules is what fits now
- Scanned documents: text comes only from the text layer of the PDF
- Loans are checked against the rules of today. A loan of 2024 should be checked against the text that was in force when it was given
- Key facts statements in Hindi and other languages
- A repayment table over a page break is read only to the half when the page title stands between the two parts. When a part can not be read, the answer should be "not enough information"

## Guardrails

- A larger attack test like AgentDojo, with attacks that were not written next to the filter
- Hidden text inside form objects of a PDF. Only text that stands directly on the page is looked at
- Names: the small spaCy model misses some Indian names. A larger model or one trained on Indian names would find more
