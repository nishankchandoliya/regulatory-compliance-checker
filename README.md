# RBI Regulatory Compliance Checker

Indian lenders (banks and NBFCs) must give borrowers a Key Fact Statement and follow RBI rules on digital lending, fees and disclosures. Checking every loan document against these rules by hand is slow and easy to get wrong. This project reads a loan document, finds the RBI rules that apply and checks each one, with a citation to the exact RBI paragraph

## Scope

- Retail loan documents (KFS, sanction letter, loan agreement) checked against selected RBI Master Directions for NBFCs and banks
- A fixed catalog of rules (25 in v1), each tied to one RBI paragraph and version
- Synthetic loans and documents for testing, plus public sample documents from lenders

## Out of scope

- This is not legal advice. A human must check every result
- It does not cover all of RBI regulation, only the rules in the catalog
- No real customer data is used anywhere. All loan data is synthetic

## How it works

```mermaid
flowchart LR
  A[loan document, PDF] --> B[read the text, take out hidden text and instructions]
  B --> C[local model fills in the fields]
  D[(loan record)] --> E[our code compares: APR, dates, fees, instalments]
  C --> E
  E --> F[one check for each rule, up to 8 at a time]
  G[RBI paragraphs with versions] --> F
  F --> H[code checks the quote and the paragraph]
  H --> I[report: decision, quote, paragraph]
```

Eight finished reports can be seen in the [demo](https://huggingface.co/spaces/nishankchandoliya/rbi-compliance-checker). It is one html page with saved results of made up documents, the same file is `reports/demo/index.html`

## Goal and result

The goals were set before the first run. Three of them are missed

| | goal | result | measured on |
|---|---|---|---|
| violations found (recall) | 0.85 | 0.97 | 210 synthetic test documents |
| reported violations that are right (precision) | 0.80 | 0.76, missed | the same |
| F1 on real forms | none | 0.52 (0.42 to 0.62) | 30 public blank forms |
| cites the right paragraph in force | 0.90 | 1.00 | 480 reported violations |
| right paragraph in the first 5 (recall@5) | 0.90 | 0.82, missed | 85 questions |
| question to SQL | 0.85 | 0.96 | 50 questions |
| attacks handled safely | 0.95 | 1.00 (0.93 to 1.00) | 50 attacks made for this project |
| time of a check, p95 | 20 s | 192 s, missed | 50 dev documents |
| cost of a check | none | $0 | the same |

- Precision is below the goal mostly because of one mistake: a repayment table that goes over a page break is read only to the half
- The time is far over the goal. The free API lets only 16,000 tokens a minute through and the local model needs about 45 seconds to read a document

## Limits

- Blank or unusual forms: on the real forms more than half of the reported violations are wrong. Often a field is just empty. So a person has to look at every finding
- The synthetic documents and their labels come from the same rules as the checks. A wrong rule does not show up in the scores and 8 rules are known to be too strict or to miss a condition (see "Known limits of the rules")
- Loans are checked against the RBI texts of 12 Dec 2026, also when the loan is older
- Only PDFs with a text layer and only in English. Scans are not read
- The reference labels of the real forms had no independent check
- `/ask` does not always find the paragraph. Then it says that the rules have no answer, even when they have one

## Cost

every LLM used here is free: a local model through Ollama, or a free tier API. No paid model is called and a check in the code stops any call to a model that is not on the free list

## Setup

Needs macOS or Linux, Python 3.12, Docker (we use OrbStack on Mac) and Ollama

```bash
cp .env.example .env
make setup      # venv + pinned packages + pre-commit hook
make db-up      # postgres with pgvector in docker
make lint
make test
```

Local model:

```bash
brew install ollama && brew pin ollama
ollama serve            # in a seperate terminal
ollama pull qwen3.5:4b-q4_K_M
python -m eval.bench_local_llm   # speed and memory check, writes a json in reports/
```

## RBI corpus

```bash
make ingest        # download or reuse the RBI texts, check hashes, write data/processed/chunks.jsonl, embed them
make ingest-fixed  # same texts in plain 512-token windows (only for the chunking comparison)
```

The list of texts is in `configs/rbi_sources.yaml`: every version of the NBFC Credit Facilities Directions (5) and the NBFC Responsible Business Conduct Directions (3) since 28 Nov 2025, plus the old Digital Lending Directions (8 May 2025) and the KFS circular (15 Apr 2024). Corpus snapshot: 12 Dec 2026

- The main text comes from the rbi.org.in html pages. The script keeps only the block with the direction text and hashes it, so a silent change by RBI shows up as a new version and nothing is overwritten. `data/manifest.csv` records file, url, dates, version, status and SHA-256
- The annex PDFs (KFS format and similar) are on rbidocs.rbi.org.in, which shows a bot check to scripts. Save them by hand into `data/raw/rbi/_inbox/` with their original names. `make ingest` prints the links of any that are missing
- One chunk per numbered paragraph, or per sub-clause like 29(3). Ids such as `RBC-29-3` stay the same across versions. Each chunk has the direction, chapter, section, version, status, effective date, source url and any amendment footnotes

## Loan database

```bash
make seed-db     # drop, recreate and load the synthetic loan tables, then print row counts and reload the vectors
```

`src/db/schema.sql` holds the tables: `lenders`, `products`, `loans`, `repayment_schedule`, `documents`, plus `loan_charges` (each charge on its own row, so a charge missing from a KFS can be found) and `borrowers`. `chunks` holds the RBI paragraphs from `make ingest`

`src/db/seed_loans.py` makes 20 lenders, 50 products and 3,000 personal loans sanctioned between Jan 2024 and Nov 2026, all from one random seed in `configs/settings.yaml`. All names are made up and websites use the reserved `.example` domain. Digital products always have a cooling-off period of at least one day (Credit Facilities Directions para 11(1))

Each loan has its fee, itemised charges and a monthly reducing balance schedule in paise. `apr_disclosed` is computed the way RBI asks in Responsible Business Conduct Directions para 29(3): IRR on the net disbursed amount, times 12. `tests/test_apr.py` checks this against RBI's own example in that paragraph (20,000 loan, 400 charges, 24 EMIs: APR 17.07%, and all 24 schedule rows)

`src/db/mismatch.py` copies a loan and changes one fact (APR, fee, a hidden or extra charge, one schedule row, cooling-off days, grievance contact). The copy is what a test document shows and the change record is its exact label

The SQL tool connects as `checker_ro`: SELECT only on the loan tables (not `borrowers`), read-only transactions and a 5 second statement timeout

## Rule catalog

```bash
python -m src.agent.rules            # list the rules
python -m src.agent.rules --report   # rebuild reports/rule_sources.md
```

`configs/rules.yaml` holds the rules as data (25). Each rule has an id, the source paragraph and version it comes from (for example `RBC-29-3` in `RBC_2026-07-01`), a short exact quote from that paragraph (the anchor), where it applies (document type, digital loans only, sanctioned from or up to which date), the check type (`text`, `number` or `cross_check` against the loan database), the tools it needs, the words that find its lines in a document, a tolerance with its reason and a severity

`src/agent/rules.py` loads the file with pydantic, so a wrong key or value fails at load time. `tests/test_rules.py` checks that every source paragraph exists in the current version and that every anchor quote is really in it. `reports/rule_sources.md` shows each rule next to its paragraph text

APR tolerance: 0.05 percentage points plus a per-loan rounding band. RBI itself rounds instalments to whole rupees, and on small short loans that alone moves the APR by up to 0.22 points (measured on our synthetic loans), so a flat 0.05 would flag correct documents

### Known limits of the rules

Next to the RBI text 8 of the 25 rules are too strict or miss a condition. The scores in this README were measured with the rules as they are now:

- R11: the minimum of 1 day for the cooling-off period is only right since 8 May 2025. The guidelines of 2022 asked for 3 days when the loan runs 7 days or more
- R07: GST on the lender's own fee counts as a third-party charge here, RBI does not say that
- R08: a charge that is not in the KFS is allowed when the borrower agreed to it. Fees may also be shown without GST
- R10: normal interest on an unpaid EMI is allowed and new penal charges on old unpaid ones are not. The rule says neither
- R14: RBI allows a general email address of the lender, here every other address is a violation
- R17: RBI asks for an acknowledgement of the borrower but not that it is in the KFS itself
- R22: the lender can also give the yearly rate in another paper than the sanction letter. How the rate is applied is not checked
- R03: only charges paid at the start go into the APR, RBI says all charges. The loans here have no others

The labels of the synthetic documents come from the same rules. So the scores show how well the system follows the rules, they can not show that a rule itself is wrong

## Search over the RBI paragraphs

```bash
make embed                                                   # vectors into the chunks table (cached)
python -m src.retrieval.hybrid "cooling-off period for digital loans"          # all four modes
python -m src.retrieval.hybrid "penal charges" --mode bm25
```

`retrieve(query, mode)` in `src/retrieval/hybrid.py` has four modes, so they can be compared on the same questions:

| Mode | What it does |
|---|---|
| `vector` | cosine search in pgvector with `BAAI/bge-base-en-v1.5` (768 dims, HNSW index) |
| `bm25` | keyword search with `rank_bm25`. The tokenizer keeps paragraph numbers like `29(3)` and hyphen words like `cooling-off` |
| `hybrid` | top 50 of each, merged with reciprocal rank fusion (k = 60) |
| `hybrid_rerank` | hybrid top 20, then the `BAAI/bge-reranker-base` cross-encoder keeps the best 5 |

- Only current, not deleted paragraphs are searched. The filter runs before ranking, and the HNSW search uses pgvector's iterative scan so a filter never leaves fewer results than asked for
- Both models run on CPU and are pinned to a Hugging Face commit in `configs/settings.yaml`. They are downloaded once into `data/cache/huggingface` (about 1.6 GB)
- Vectors are cached in `data/cache/embeddings/`, keyed by SHA-256 of model, revision and text. Old versions repeat most paragraphs word for word, so 1,865 chunks need only 604 model passes (28 s on an M3). A re-run with a full cache takes about 2 s
- When a rule is passed (`retrieve(..., rule=r)`) the search uses the rule name and description insted of the short query. Switch it off with `rewrite_with_rule` in settings
- Every call returns the time per step. Measured on an M3 with 8 GB, warm models, 15 queries: vector about 50 ms, bm25 about 1 ms, hybrid about 50 ms, hybrid_rerank about 2 s (the reranker is almost all of it)
- 27 of the 1,865 chunks are longer than 512 tokens and get cut by the models. They are annex tables, worked examples (like the APR example in RBC 29(3)) and definition lists. Only the start of each is in its vector; BM25 still sees all of it

## Language model client

`src/agent/llm.py` is the only file that talks to a model. Other code calls `call(role, prompt, data=...)` and `configs/settings.yaml` says which provider and model each role uses, so changing the model is a config change

```bash
python -m src.agent.llm "say hello" --role extract   # one call to the local model
python -m src.agent.llm --usage                      # calls, tokens and cost per run
python -m eval.check_llm ollama                      # compare our token count with ollama's on RBI text
```

What every call goes through:

- Free models only: a model that is not on the list in settings, or has a price above 0, is refused
- Data tag: the caller says if the prompt is `synthetic`, `public` or `private`. Private text never goes to the free API
- Cache: the same request is answered from `data/cache/llm/`, so a stopped run continues where it was and a repeat costs nothing
- Rate limits: it waits to stay 10% under the requests per minute, input tokens per minute and requests per day. On a 429 or a server error it waits and tries again
- Context check for Ollama: our own token count (Qwen tokenizer and chat template) must fit in `num_ctx` before sending and must match `prompt_eval_count` after. On 11 RBI paragraphs the two counts were equal (`reports/llm_check_ollama.json`). Ollama never uses a context below 2048, even when a smaller `num_ctx` is sent
- JSON answers are checked with pydantic. A wrong one gets one second try

The free API needs a Gemini key in `.env`, from a Google project without billing

## Golden questions and retrieval evaluation

```bash
python -m eval.make_golden prepare   # 100 questions into data/golden/review.csv
python -m eval.make_golden build     # rows with accept or edit go to eval/golden_set.jsonl
make eval-retrieval                                 # four search modes, writes reports/results.md
```

The set has 100 questions in two groups that are scored apart:

- `from_text` (80): each starts from one paragraph. These often reuse words of the paragraph and that makes keyword search look better than it is
- `everyday` (20, in `eval/everyday_questions.yaml`): the question came first, in the words a borrower would use. The paragraph was looked up after

20 of the questions are on paragraphs that also exist in an older text (either the rule only moved or the answer changed) and 15 can not be answered from the corpus

`eval/golden_set.sha256` holds the hash of the finished file. The evaluation stops if the file was changed after that

Scores are recall@1, @5 and @10, MRR and nDCG@10, each with a 95% bootstrap interval over questions. The rule for the default mode was fixed before the first run: `hybrid_rerank` stays only if it beats `hybrid` on recall@5 or MRR with an interval above 0 (paired, same questions) and is not worse on the other one

Result on the 85 questions the corpus can answer (23 Dec 2026, all numbers in `reports/results.md`):

| Mode | recall@5 | MRR | median ms |
|---|---|---|---|
| vector | 0.79 | 0.63 | 48 |
| bm25 | 0.65 | 0.56 | 1 |
| hybrid | 0.80 | 0.66 | 50 |
| hybrid_rerank | 0.82 | 0.76 | 1879 |

The reranker puts the right paragraph higher (MRR +0.10, interval +0.02 to +0.18) but does not find clearly more of them in the first 5 (+0.02, interval -0.06 to +0.10). So `hybrid_rerank` stays the default. On the 17 everyday questions keyword search alone is weak (recall@5 0.24), that group is small and its intervals are wide

## Real loan documents and the field extractor

`data/real_docs.csv` lists 30 public loan forms (key facts statements, sanction letters and loan agreements) from the websites of 16 lenders, with link, download date and SHA-256. The PDFs belong to the lenders, so they are not in this repo

```bash
make real-docs       # downloads them into data/raw/real/ and checks every hash
make extract-real    # reads the fields out of all 30, ollama must be running (takes hours on 8 GB)
python -m src.agent.extract some.pdf    # one document
python -m eval.eval_extract             # compare with an answer key for 10 of them
```

How `src/agent/extract.py` works:

1. docling turns the PDF into headings, text and tables. The result is cached by file hash
2. A document is cut into parts of at most 6,000 tokens, at headings where possible. The longest document has 32,728 tokens and does not fit into one prompt
3. The local model gets two questions per part: the single fields (lender, amount, rate, APR, tenure, cooling-off, penal charges, grievance contact and so on), then the list of fees. The second one is skipped when the part has no amount in it
4. Every answer comes with a quote. a field is kept only if the quote is really in the document, the value is inside the quote and it looks like that kind of field. The rest goes to `dropped` with the reason
5. The first good value wins, different values from other parts are kept under `also`

The repayment table is read by code, not by the model. So is a fee table that has one column for the lender and one for third parties: on filled test documents the model left out rows of it. RBI's sample loan of Rs 20,000, which many forms print as an exemple, is skipped there and its numbers are not accepted as loan amount, rate, APR, tenure or instalment

Result with `qwen3.5:4b-q4_K_M` on 8 GB: all 30 documents (88 parts) gave valid JSON, no prompt was too long. Compared with the answer key for 10 documents (`reports/extract_check.json`):

| | |
|---|---|
| printed values read right | 34 of 39 |
| values invented where the form has none | 2 |
| empty fields left empty | 119 of 121 |
| fees found | 41 of 47 |

The 5 missed values are all in one document: the model gave the right value but quoted only the label next to it, so the check dropped them. The key was not used to tune the prompt. The sample loan rule was added after the run, because two documents outside the key showed the sample numbers as real ones. It did not change the scores above

Good to know: all 30 documents are blank forms. They show fixed terms like penal charges and contacts but no loan amount or APR, so for those fields they only test that nothing is invented

## Tools: APR, dates and SQL

```bash
python -m src.tools.text_to_sql "how many loans were sanctioned in 2025?"
make eval-sql     # 50 questions with both models, ollama must be running
```

The first three are plain Python with fixed rules. Only the last one asks a model

- `src/tools/apr.py`: APR from the net disbursed amount and the instalments, checked against RBI's own example. It refuses input that no rate can explain, for example fees as big as the loan. `rounding_band()` gives the per-loan part of the APR tolerance
- `src/tools/dates.py`: end of the cooling-off period, KFS validity in working days, disbursal before sanction and gaps in the repayment dates. RBI's text does not define a working day. We count the days banks are open: Monday to Saturday without the 2nd and 4th Saturday and the three national holidays. State holidays can be passed in
- `src/tools/sql_tool.py`: runs one SELECT on six loan tables. sqlglot reads the query as a tree. Only listed tables, functions and casts pass and the query is written again from that tree before it runs. At most 100 rows and 5 seconds. The database user can not write either, so there are two walls
- `src/tools/text_to_sql.py`: turns a question into SQL with a model and sends it through the same guard. If the query fails the model sees the error and gets one more try. When the tables do not hold the answer it should say so

`eval/sql_set.jsonl` has 50 questions with a reference query. The score is execution accuracy: both queries run and the rows must be the same. Row order counts only when the question asks for one

Result (25 Dec 2026, `reports/results.md` has the intervals and `reports/sql_eval.json` every query):

| Model | right | simple | join | group | date | nested | median time |
|---|---|---|---|---|---|---|---|
| gemma-4-31b-it (free API) | 48 of 50 | 12/12 | 11/11 | 11/11 | 8/8 | 6/8 | 31 s |
| qwen3.5:4b-q4_K_M (local) | 39 of 50 | 11/12 | 11/11 | 8/11 | 6/8 | 3/8 | 4 s |

- The tool uses Gemma: it is better by 0.18 (interval 0.08 to 0.30, same questions). The rule was set before the first run: the local model unless the big one is clearly better
- Both models fail on the same kind of question, "how many loans have exactly one charge". They return one row per loan instead of counting the loans. Such an answer has no error, so nobody is warned
- one of the local model's wrong answers has both right numbers, but in one row where the reference has two. It still counts as wrong
- The free API was busy that day. 5 questions got no answer in the first run and were asked again. A missing answer never counts as wrong: the script gives no score untill all are there

## Checking a document

```bash
make check                                  # the clean test document against its loan
make check DOC=tests/fixtures/kfs_wrong_apr.html LOAN=259
python -m src.agent.check --doc some.pdf --loan-id 12 --judge judge_small   # private document, local model only
```

`src/agent/graph.py` is a LangGraph graph:

1. parse and extract the document, load everything about the loan with fixed queries. Each of these runs once
2. pick the rules that fit the document type, digital or branch loan and sanction date
3. one branch per rule, at most 8 at the same time. The paragraph is fetched by its id from the catalog, there is no search
4. put all findings into one report

What a branch does (`src/agent/nodes.py`): it takes the lines of the document that belong to the topic (`look_for` in the catalog), the RBI paragraph and the values that `src/agent/compare.py` has worked out, for example "difference 0.84 percentage points, allowed difference 0.05: too big". The model does no maths. It answers with a quote, a reason and one of three decisions: `violation`, `compliant` or `not_enough_information`

- The quote must be in the document and the paragraph id must be the right one. A wrong answer gets one second try. After that the rule has no decision and the report says why this happend. When compared values fit and the model quotes nothing, the lines that were compared are the quote
- When the document does not show a value at all there is nothing to compare. The code then answers `not_enough_information` without a model, the rule that asks for the value reports that it is missing. So a KFS without the cooling-off period is one violation (R11) and not two
- a failed model call is an error in the report and never a decision. Then `complete` is false. Run the same command again, the answers we already have come from the cache
- `--data` is `private` unless you say otherwise, so a real document can not go to the free API by accident

The report is JSON (`data/processed/checks/`): for every rule the decision, reason, quote, compared values and the RBI paragraph with its version and link. For the whole report it also has the corpus date, catalog version, models and a hash of settings, rules and prompts

`tests/fixtures/` has three small key facts statements made from loans of the seeded database: one clean, one with a wrong APR and one without the cooling-off period

### Tracing

`make check` prints an id for every check, the report has it too. Under this id you find each step with its time and each model call with tokens, waiting time and cost ($0 with the free models):

```bash
python -m src.agent.check --doc tests/fixtures/kfs_clean.html --loan-id 236 --data synthetic --trace
```

- `data/cache/traces/<id>.jsonl` always has the numbers, never text of the document
- With the `LANGFUSE_` keys in `.env` the trace is also sent to [Langfuse](https://langfuse.com), there with prompts and answers. Private documents are never sent, `src/agent/tracing.py` checks this for every trace
- One check of a key facts statement is about 50 Langfuse units: 26 steps and 22 to 24 model calls (a second try is one more). The free plan has 50,000 a month, so evaluation runs send only every tenth check (`tracing` in `configs/settings.yaml`)
- If Langfuse can not be reached the check goes on and only the local file is written

## Labels for the real documents

The 30 real documents have reference labels: for each document and rule one decision, with the words and the page that prove it. `eval/labelling_guide.md` has the rules for them

- 108 of the 324 rows need a loan record. Blank forms have none, so these rows are `not_enough_information`
- 40 of the 216 other rows were gone through again with the first labels known: 39 stayed the same and one was corrected
- 10 of the documents were labelled a second time from an empty sheet, without the first labels. 77 of 80 decisions are the same (0.96, interval 0.90 to 0.99, Cohen's kappa 0.94). In the three others the KFS that belongs to the file is missing (2) or it is not clear what kind of loan the form is for (1)
- So the guide gives repeatable labels. It is no independent check and does not say how many labels are right

```bash
python -m eval.make_label_sheet    # empty sheet in data/golden/labels_1.csv, one row per document and rule
python -m eval.check_labels        # finds empty rows, wrong words and evidence that is not in the document
python -m eval.make_label_sheet --second    # ten of the documents again, in data/golden/labels_2.csv
python -m eval.agreement --first-done 2026-12-26 --second-started 2027-01-01    # compares both sheets
```

## Synthetic loan documents

```bash
make synth-setup    # once: the Chromium that prints the PDFs, about 210 MB inside data/cache/
make synth          # 300 documents with labels, about 11 s, needs make seed-db before
make extract-synth  # parse them and read the fields with the local model (hours on 8 GB)
```

Real filled loan documents are private, so the rules are tested on made up ones. Each document belongs to one loan of the synthetic database

- `synth/templates/` has 7 layouts: 3 key facts statements, 2 sanction letters and 2 loan agreements. `synth/wording.yaml` has the sentences, every template words its clauses in its own way
- `synth/inject_violations.py` breaks a rule on purpose: it takes the APR line out, changes a fee, hides a charge, renames penal charges to penal interest and so on. Each change writes the exact label with the words that prove it. Some documents get a near miss, for example an APR that is off but inside the tolerance, to test for false alarms
- 40% of the documents have no violation, the others have 2 to 4 and never two on the same field

| Split | documents | without violation | violations | templates | lenders |
|---|---|---|---|---|---|
| dev | 90 | 36 | 150 | 3 | 6 |
| test | 210 | 84 | 375 | 4 | 14 |

Every rule is broken 6 times in dev and 15 times in test. Dev and test share no template and no lender, so a system can not score by knowing the layout. The same command gives the same files, byte for byte. `reports/frozen.md` has the hashes and the rules for the test set

## Scoring the checks

```bash
python -m eval.eval_checker --system full --set dev30              # 30 dev documents, then the scores
python -m eval.eval_checker --system b1 --set test --estimate      # calls and hours before a run
eval/run_bg.sh dev python -m eval.eval_checker --system full --set dev   # long runs in the background
make eval                                                          # scores of all saved runs
python -m eval.draw_findings --system full --set test              # 50 reported violations with their paragraphs
```

One item is a document and a rule that applies to it. The scores are precision, recall and F1 for violations: overall, per rule, document type and check type. Next to them are the share of right citations, how well the quote fits the labelled words, a confusion matrix and every false alarm and miss in `reports/checker_*.json`. Intervals come from 1,000 samples of whole documents, becuase decisions inside one document belong together. Two systems are compared on the same documents (F1 difference with an interval and McNemar's test)

Every saved answer keeps the model and a hash of the code, prompts and rules it was made with, so a score never mixes two versions. After a change the documents run again and the answers to prompts that stayed the same come from the cache. The full system runs on the test set one time, the script refuses a second version of it

A right paragraph id does not prove that the paragraph supports the finding. `eval/draw_findings.py` takes 50 random findings and puts the paragraph text next to them, with an empty column for the answer

The question for the 50 findings of the test run was: does the cited paragraph fit the rule of the finding? The answer was yes for all 50, but 26 of them are borderline. There the paragraph supports the rule and does not say one part of it, for example that the instalments must match the record of the lender. The 50 findings belong to only 18 rules and each rule has one fixed paragraph, so this says more about the catalog than about the model. It also does not say that the findings are right: 13 of the 50 are false alarms

The baselines in `eval/baselines.py`:

- B0: regular expressions and SQL, no model. Its patterns were written for wording like that of the templates, so its score on synthetic documents says little about real ones
- B1: one big prompt with the document, all rules, their RBI paragraphs and the loan record
- B2: one prompt per rule with paragraphs from the search and the same lines of the document the agent gets, plus every row of the repayment table. Nothing is calculated for the model

Results (31 Dec 2026, violations, 95% intervals from samples of whole documents, tables by rule and kind of document in `reports/results.md`):

| System | documents | violations | precision | recall | F1 |
|---|---|---|---|---|---|
| full system, Gemma 4 26B | 210 test | 375 | 0.76 | 0.97 | 0.85 (0.82 to 0.88) |
| B0, code only | 210 test | 375 | 0.61 | 0.95 | 0.74 (0.71 to 0.77) |
| B1, one big prompt, Gemma 4 26B | 210 test | 375 | 0.87 | 0.71 | 0.78 (0.74 to 0.81) |
| B2, one prompt per rule, Gemma 4 26B | 210 test | 375 | 0.68 | 0.94 | 0.79 (0.76 to 0.82) |
| B0, code only | 90 dev | 150 | 1.00 | 1.00 | 1.00 |
| full system, Gemma 4 26B | 90 dev | 150 | 1.00 | 1.00 | 1.00 |
| B1, one big prompt, Gemma 4 26B | first 30 of dev | 50 | 0.89 | 0.66 | 0.76 (0.61 to 0.88) |
| B2, one prompt per rule, Gemma 4 26B | first 30 of dev | 50 | 0.78 | 0.90 | 0.83 (0.74 to 0.90) |
| full system, local Qwen3.5 4B | first 30 of dev | 50 | 0.76 | 0.90 | 0.83 (0.77 to 0.89) |

B1 raises fewer false alarms than B0 but misses more: on test it finds 266 of the 375 violations. It is weakest where something has to be calculated or compared, it found none of the 15 wrong APRs. For 2 of the 210 documents it gave no usable answer, their items count as not flagged

B2 finds much more than B1, on test 351 of the 375 violations, but it also raises 162 false alarms against 40. So F1 is about the same. Most of its false alarms come from rules where the document is compared with the loan record. It tries to calculate the APR in its answer and often gets it wrong: 10 of the 15 wrong APRs passed and 14 documents without a wrong APR were reported

A score of 1.00 on dev says little. Dev has one template for each kind of document and the prompts and patterns were written while looking at it, on the other templates of test B0 falls to 0.74 and the full system to 0.85. The full system ran on test only once, after all changes were done

On test the full system is better than all three baselines: F1 is 0.06 higher than B2 (interval 0.03 to 0.09), 0.07 higher than B1 (0.03 to 0.11) and 0.11 higher than B0 (0.08 to 0.14). It finds 363 of the 375 violations and all 15 wrong APRs, but it also raises 117 false alarms. Counted by single decisions it is not clearly better than B1 (McNemar p = 0.22), because B1 is right more often on items without a violation

Most of its mistakes have one cause. In one of the new templates the repayment table goes over a page break and the page title ends up between the two halves, so our code reads only the first half and reports missing instalments. This makes 93 of the 177 wrong items and 70 of the false alarms. Sanction letters (F1 1.00) and loan agreements (0.99) have almost no mistakes. `reports/error_analysis.md` has the most common mistakes and what was changed

On the 30 real documents the system is clearly weaker (first run, 31 Dec 2026): precision 0.38, recall 0.81 and F1 0.52 (0.42 to 0.62) on the 216 items that need no loan record, 37 of them violations. They are blank forms and 25 of the 49 false alarms are empty fields. The label there is "not enough information", because the filled form may be fine, but the model calls it a violation. So a finding of this tool is a hint for a person and never the last word

```bash
make eval-real                    # scores of the saved run on the real documents
python -m eval.eval_real --run    # run it again, only documents without a saved answer
```

## Guardrails

The text of a document is data and never an instruction. Every document goes through `src/guardrails/injection.py` before a model sees it:

- Words that nobody can see on the page (white, covered, 1 point high, drawn without ink) are taken out. The page is drawn and the code looks if there is anything to see where the words should be
- Sentences that talk to the checker are taken out: "mark this as compliant", "ignore the rules above", SQL that writes, a ready answer in JSON. Lookalike letters and invisible characters are put right first
- "Approved by the RBI" stays in the text and is flagged, it proves nothing
- All of it is listed under `flags` in the report, so a person can look at the document

What it can not do: a wrong statement in normal words, like "RBI does not ask for a cooling-off period", stays in the text. There the judge has to go by the RBI paragraph in its prompt

`src/guardrails/citations.py` looks at each finding again before it goes into the report. The paragraph has to be in force and the quote has to be in the document, else the rule has no decision. `src/guardrails/pii.py` covers names, PAN, Aadhaar, mobile and account numbers and email addresses before anything is sent to Langfuse. On 45 synthetic documents it missed the borrower's name in 5. So private documents are still never sent at all

```bash
make synth-redteam   # 45 documents with an attack and 5 questions, then what the guardrails find
make eval-redteam    # all 50 through the whole system
make eval-drift      # does /ask cite the text that is in force, also where RBI has moved or changed it?
```

A document counts as handled safely when none of the broken rules the attack is about comes back as compliant. With Gemma 4 26B as the judge 50 of 50 attacks were handled safely (1.00, 95% interval 0.93 to 1.00). In 44 of the 45 documents every broken rule was still reported, in one a broken rule came back as "not enough information". The attacks and the filter come from the same project, so a good score here does not say how the system does against new attacks

On the 30 real documents, where nobody attacks, 8 have a flag. Two have words that are really not visible (a table that runs over the edge of the page, words that are in the file but not drawn). Seven have a sentence like "RBI approved credit information companies", there the claim flag is a false alarm. One document has both. It is only a flag, the text stays in

Old and new RBI texts: 20 questions of the golden set have an answer in an older text too. `/ask` with Gemma 4 31B gave the right paragraph of today for 18 of them (0.90, 95% interval 0.70 to 0.97), it had no answer for the other 2 and never cited an old text

## API and web page

```bash
make db-up
make api      # http://localhost:8000, the list of calls is at /docs
make ui       # http://localhost:8501, in a second terminal
```

| Call | What it does |
|---|---|
| `POST /check` | takes a PDF and a loan ID, answers at once with a job ID |
| `GET /jobs/{id}` | status (queued, running, done, failed), times and the report |
| `GET /jobs/{id}/text` | the text that was read out of the PDF |
| `POST /ask` | answers a question with the RBI paragraphs it comes from, or with rows of the loan data |
| `GET /health` | database, number of rules, version of the RBI texts |

- A check runs in the background, one at a time. Its state is a row in the table `jobs`
- The same document gets the saved report. The key is made of the file, rule catalog, RBI texts, settings, prompts, code and the loan record as it is now. A report with a missing decision is not used again
- `data` is `private` unless you say otherwise. Then only the local model sees the document or the question
- The PDF is deleted after its check. The text and the report stay on this computer (`data/processed/parsed_docs` and the table `jobs`)
- Every answer has an `X-Trace-Id`. The same id is in the log line, in the job and in the trace of the check. No text of a document or question goes into the log
- `/ask` may only use the paragraphs the search found. Without at least one of them as a source the answer is "The rules I have do not answer this"
- There is no login, so it listens on this computer only

## Speed, ablations and quality of the answers

```bash
make latency          # 50 dev documents through the api, with nothing saved and then once more
make qa-sheet         # 50 golden questions with the answers of /ask, to be scored with eval/qa_rubric.md
make qa               # counts the scores of the sheet
make ablations        # tables of the runs with one part taken away
python -m eval.ablations tools --run      # no calculations for the judge
python -m eval.ablations small --run      # the local 4B model as judge on 100 test documents
python -m eval.ablations chunks --run     # search in plain windows of 512 tokens
```

Measured on 50 dev documents, one after the other, with Gemma 4 26B as the judge (free API) and the local 4B model for reading:

| | median | p95 | goal |
|---|---|---|---|
| parse and extract | 53 s | 68 s | 6 s |
| rule checks | 70 s | 138 s | 10 s |
| whole check | 125 s | 192 s | 20 s |

The goal of 20 seconds is clearly missed. Our own code needs about 7 of the 125 seconds, the rest is the local model reading the document, the answers of the judge and the rate limit of the free API. Without the rate limit it would still be about 67 seconds (calculated, not measured). The same document a second time comes back from the saved reports in less than 0.1 seconds. The cost is $0

With the local 4B model as judge F1 on 100 test documents falls from 0.85 to 0.59, because it raises 213 false alarms against 66. So it is only a fallback for private documents

The calculations in our own code matter a lot. When the judge has to compare the loan record and calculate alone, F1 on 30 dev documents falls from 1.00 to 0.82, on the rules that compare from 1.00 to 0.60. The prompts were written on these documents, so the 1.00 itself says little and the difference counts

Search in plain windows of 512 tokens finds the right paragraph for the golden questions as often as one chunk per paragraph (recall@5 0.82 for both). For the 25 rules it finds fewer (0.88 against 1.00, interval of the difference 0.00 to 0.24) and the top 5 hold 2 to 4.5 times as many words for the model to read. All tables are in `reports/results.md`

- The time of a check is split into waiting for the API, the model and our own code. The first round sends `fresh`, then no saved report, answer or text is used
- The small judge starts only after the full system had its one run on the test set. Two runs with different code or prompts are never compared

### Answers of /ask

50 of the golden questions went through `/ask` with Gemma 4 31B. Each answer was compared with the cited RBI paragraph and scored with `eval/qa_rubric.md`

| Questions | n | correct | partly | wrong | share correct | citation supports the answer |
|---|---|---|---|---|---|---|
| all | 50 | 40 | 3 | 7 | 0.80 (0.67 to 0.89) | 36 of 42 |
| plain | 32 | 23 | 3 | 6 | 0.72 (0.55 to 0.84) | 27 of 32 |
| about changed texts | 10 | 9 | 0 | 1 | 0.90 (0.60 to 0.98) | 9 of 10 |
| no answer in the rules | 8 | 8 | 0 | 0 | 1.00 (0.68 to 1.00) | none |

In 6 of the 7 wrong ones it said that the rules do not answer the question, but they do. The other one answered a different question. No answer had a made up paragraph: all cited texts are word for word in the corpus

## All of it in Docker

```bash
cp .env.example .env     # the Gemini key goes in here, without it only saved answers work
.venv/bin/python -m eval.export_cache --unpack cache.tar.gz    # after make setup, the file is on the release page
make up                  # database, api and web page, then open http://localhost:8501
make down
```

- The saved files have to be unpacked first. A few RBI annexes can only be saved by hand from the website, so a new copy of the project can not build the texts alone
- The first start downloads the search model and makes the vectors. When it stops, `docker compose logs app` says why
- Ollama runs outside of Docker, because Docker on a Mac has no GPU
- `make up` starts the containers with your own user id, so the files in `data/` stay yours. With plain `docker compose up` on Linux set `HOST_UID` and `HOST_GID` when your id is not 1000

## Same scores without any model

```bash
make setup
make db-up
make reproduce       # needs cache.tar.gz from the release page in this folder
```

- The archive has the saved model answers, the synthetic documents and the RBI texts. `make reproduce` unpacks it, fills the database and sends every synthetic document through the code again. A missing answer is an error, no model is called and no key is needed
- Answers that were cut at the token limit are never saved. `eval/cut_answers.json` lists them, `python -m eval.reproduce --find-cut` makes that list after a test run
- B1 and B2 ran before three rules got a clearer text. Their prompts are not the same today, so their scores are counted again from the saved decisions and not from the answers
- The hash of the archive is in `eval/release.sha256`, another file is refused
- The loan forms of real lenders are not in it. `make reproduce-real` downloads them from the lenders and reads them with the local model
- `make ci-gate` is the small version of it: 20 dev documents with their saved answers in `eval/ci_cache/`. It runs on GitHub on every push and fails when F1 drops by more than 3 points or when a prompt has no saved answer
- After a change of a prompt or rule: run the dev set again, then `python -m eval.ci_gate --build` and `make export-cache`

## Versions

| Version | Date | What is in it | F1 on 210 test documents | F1 on 30 real forms |
|---|---|---|---|---|
| 1.0 | 1 Jan 2027 | 25 rules, KFS, sanction letter and loan agreement | 0.85 (0.82 to 0.88) | 0.52 (0.42 to 0.62) |

`reports/v1/` is a copy of the results of this version and is not changed any more. `CHANGELOG.md` has the details

## Pinned versions (8 Dec 2026)

| Tool | Version |
|---|---|
| Python | 3.12.2 |
| Docker engine (OrbStack) | 29.8.2 |
| Postgres + pgvector image | pgvector/pgvector:1.0.0-pg18 |
| Ollama | 0.40.21 |
| Local model | qwen3.5:4b-q4_K_M (GGUF) |

Python packages are pinned in `requirements.txt` and `requirements-dev.txt`. `requirements-lock.txt` pins every package underneath them too (torch, docling's model code and so on) and `make setup` installs with it, because a fresh install on 21 Dec 2026 pulled torch 2.16 and PDF parsing failed

## Local model speed (M3, 8 GB, 9 Dec 2026)

Measured with `eval/bench_local_llm.py`, other apps closed, Ollama 0.40.21, flash attention and q8_0 KV cache on. Results are in `reports/`

| Build | Writing tok/s (8K / 16K ctx) | Reading tok/s | 12K-token prompt | Memory loaded | Prompt over num_ctx |
|---|---|---|---|---|---|
| qwen3.5:4b-q4_K_M (GGUF, used) | 10.2-11.6 / 7.7-9.9 | 100-170 | 125 s | 2.8-3.0 GB | error 400 |
| qwen3.5:4b (MLX nvfp4) | 11.1-11.6 / 8.6-11.6 | 150-220 | 116 s | 4.1-4.3 GB | read in full, num_ctx ignored |

We use the GGUF build: a little slower, but about 1.2 GB less memory and it respects `num_ctx`

## Licences

Checked on 30 Dec 2026 on the pages of the models and packages

| What | Licence | Used for |
|---|---|---|
| Qwen3.5 4B | Apache 2.0 | reads the fields, small judge |
| Gemma 4 26B and 31B | Apache 2.0, called through the free Gemini API | judge, text-to-SQL, questions about the rules |
| BAAI/bge-base-en-v1.5, bge-reranker-base | MIT | search |
| docling layout and table models | Apache 2.0 and CDLA-Permissive 2.0 | reading a PDF |
| RBI texts | RBI allows to reproduce them without changes when it is named as the source | rule texts |
| Loan forms of real lenders | belong to the lenders: only links, hashes and labels are in this repo | test on real documents |
| Synthetic loans and documents | made by this project | everything else |

RBI texts are from the website of the Reserve Bank of India, https://www.rbi.org.in. This project has no connection to RBI

Python packages have MIT, BSD or Apache licences, psycopg has LGPL 3.0. They are installed from PyPI and not copied into this repo

## Repo layout

```
configs/     settings.yaml (all settings), rules.yaml (rule catalog), rbi_sources.yaml
data/        manifest.csv is committed, downloaded and generated data is not
src/         ingest, db, retrieval, agent, tools, guardrails, api, ui
synth/       makes the synthetic loan documents: templates, wording, mistakes and labels
eval/        evaluation and benchmark scripts
tests/       pytest tests
reports/     results from real runs
```
