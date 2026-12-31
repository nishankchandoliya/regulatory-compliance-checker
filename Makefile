PY = .venv/bin/python
# models (docling now, embeddings later) are cached inside the project, not in ~/.cache
export HF_HOME := $(CURDIR)/data/cache/huggingface

# creates the venv and installs pinned packages
setup:
	python3 -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r requirements-dev.txt -c requirements-lock.txt
	.venv/bin/pre-commit install

lint:
	.venv/bin/ruff check .

test:
	$(PY) -m pytest -q tests

#starts postgres + pgvector and waits until it is healthy
db-up:
	docker compose up -d --wait db

db-down:
	docker compose down

# rbi texts: download (or reuse), check hashes, parse and cut into chunks, embed them
ingest:
	$(PY) -m src.ingest.download
	$(PY) -m src.ingest.chunk
	$(PY) -m src.ingest.embed

# vectors for every chunk (cached by text hash), written into the chunks table with an hnsw index
embed:
	$(PY) -m src.ingest.embed

# same corpus with plain 512-token windows, only for the chunking ablation
ingest-fixed:
	$(PY) -m src.ingest.chunk --chunker fixed

# drops and rebuilds the loan tables with synthetic data (same seed = same rows), prints counts
seed-db:
	$(PY) -m src.db.seed_loans
	$(PY) -m src.ingest.embed

# compares the four search modes on the golden questions, writes reports/retrieval_eval.json and results.md
eval-retrieval:
	$(PY) -m eval.eval_retrieval

# public loan forms from lender websites (data/real_docs.csv), checked against their hashes
real-docs:
	$(PY) -m src.ingest.real_docs

# reads the fields out of these documents with the local model, ollama must be running
# parses first and on its own: docling and the model together do not fit into 8 GB
extract-real: real-docs
	-ollama stop qwen3.5:4b-q4_K_M
	$(PY) -m src.agent.extract --real --count
	$(PY) -m src.agent.extract --real

# question to sql on 50 questions with both models, writes reports/sql_eval.json and results.md
eval-sql:
	$(PY) -m eval.eval_sql

# checks one document: make check DOC=tests/fixtures/kfs_clean.html LOAN=236
# DATA=synthetic lets the free api see it, without it only the local model would be allowed
DOC ?= tests/fixtures/kfs_clean.html
LOAN ?= 236
DATA ?= synthetic
check:
	$(PY) -m src.agent.check --doc $(DOC) --loan-id $(LOAN) --data $(DATA)

# the chromium that prints the synthetic documents, about 210 MB, goes into data/cache/playwright
synth-setup:
	PLAYWRIGHT_BROWSERS_PATH=$(CURDIR)/data/cache/playwright $(PY) -m playwright install --only-shell chromium

#300 synthetic loan documents with labels and their rows in the documents table (needs seed-db)
# same seed = same files, their hashes are compared with reports/frozen.md
synth:
	$(PY) -m synth.make_dataset

# reads all of them, first docling alone and then the local model. 4 to 6 hours on 8 GB, ollama must be running
extract-synth:
	-ollama stop qwen3.5:4b-q4_K_M
	$(PY) -m src.agent.extract --count data/synth/pdf/*.pdf
	$(PY) -m src.agent.extract --data synthetic data/synth/pdf/*.pdf

# scores of all saved runs, writes reports/checker_*.json and results.md
# a run itself: eval/run_bg.sh dev python -m eval.eval_checker --system full --set dev
eval:
	$(PY) -m eval.eval_checker

# the service on port 8000 and its web page on port 8501, each in a terminal of its own
api:
	$(PY) -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000

ui:
	$(PY) -m streamlit run src/ui/app.py

# 50 attacks: the pdf files, then what the guardrails find (no model). the full run asks the judge about 700 times
synth-redteam:
	$(PY) -m synth.make_redteam
	$(PY) -m eval.eval_redteam --guard

eval-redteam:
	$(PY) -m eval.eval_redteam

# version questions of the golden set through /ask, then the citations of all saved runs
eval-drift:
	$(PY) -m eval.eval_drift

# the 30 real documents, needs their pdfs and the label sheet (both not in git)
eval-real:
	$(PY) -m eval.eval_real

# everything in docker: database, api and web page on http://localhost:8501. the first start takes long
up:
	HOST_UID=$$(id -u) HOST_GID=$$(id -g) docker compose up -d --build --wait

down:
	docker compose down

# speed of 50 dev documents through the api (make api and ollama have to run), then only the tables
latency:
	$(PY) -m eval.eval_latency --run

ablations:
	$(PY) -m eval.ablations

# sheet with 50 answers to score by hand. make qa counts the scores when it is filled in
qa-sheet:
	$(PY) -m eval.eval_qa --make

qa:
	$(PY) -m eval.eval_qa

# saved answers for a release, looks through all of them for text of real documents first
export-cache:
	$(PY) -m eval.export_cache

# the check that also runs on github
ci-gate:
	$(PY) -m eval.ci_gate

demo:
	$(PY) -m src.ui.demo_page

# scores of the rule checks again from the saved answers of the release, no model and no key needed
# needs make setup, make db-up and the file cache.tar.gz from the release page
reproduce:
	$(PY) -m eval.export_cache --unpack cache.tar.gz
	$(PY) -m src.db.fill_if_empty
	$(PY) -m eval.reproduce

# the 30 public loan forms are not in the archive. this loads them from the lenders and reads them again
reproduce-real: extract-real
	$(PY) -m eval.eval_extract

.PHONY: up down export-cache ci-gate demo reproduce reproduce-real eval-real api ui synth-redteam eval-redteam eval-drift latency ablations qa-sheet qa synth-setup synth extract-synth eval check setup lint test db-up db-down ingest ingest-fixed embed seed-db eval-retrieval eval-sql real-docs extract-real
