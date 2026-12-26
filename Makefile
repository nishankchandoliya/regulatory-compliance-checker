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
	$(PY) -m pytest -q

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

.PHONY: check setup lint test db-up db-down ingest ingest-fixed embed seed-db eval-retrieval eval-sql real-docs extract-real
