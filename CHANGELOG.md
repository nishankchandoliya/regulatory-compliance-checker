# Changelog

The rule catalog, the RBI texts and the results belong to a version. Results of a released version stay in `reports/v1/` and are not edited later

## 1.0 (1 January 2027)

- Reads a KFS, sanction letter or loan agreement (PDF with a text layer) and checks it against 25 rules, each one tied to one RBI paragraph and version
- Search over the RBI texts with vectors, BM25 and a reranker
- Tools for the APR, working days and read-only SQL on the loan records
- 300 synthetic loan documents with labels, split into dev and test. Three baselines to compare with
- Guardrails for loan documents: hidden text, instructions to the checker, citations and personal data
- API with a job queue in Postgres and a web page
- Docker compose for the whole system, a check on every push that replays saved answers of 20 documents
- A demo page with eight saved reports

Known limits: 8 of the 25 rules are too strict or miss a condition, they are listed in the README. A repayment table over a page break can be read only to the half. Both will be corrected in a later version and scored next to this one
