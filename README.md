# RBI Regulatory Compliance Checker

Indian lenders (banks and NBFCs) must give borrowers a Key Fact Statement and follow RBI rules on digital lending, fees and disclosures. Checking every loan document against these rules by hand is slow and easy to get wrong. This project reads a loan document, finds the RBI rules that apply and checks each one, with a citation to the exact RBI paragraph

Work in progress. Day 1 sets up the repo, the database and the local model

## Scope

- Retail loan documents (KFS, sanction letter, loan agreement) checked against selected RBI Master Directions for NBFCs and banks
- A fixed catalog of rules (25 in v1), each tied to one RBI paragraph and version
- Synthetic loans and documents for testing, plus public sample documents from lenders

## Out of scope

- This is not legal advice. A human must check every result
- It does not cover all of RBI regulation, only the rules in the catalog
- No real customer data is used anywhere. All loan data is synthetic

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

## Pinned versions (8 Dec 2026)

| Tool | Version |
|---|---|
| Python | 3.12.2 |
| Docker engine (OrbStack) | 29.8.2 |
| Postgres + pgvector image | pgvector/pgvector:1.0.0-pg18 |
| Ollama | 0.40.21 |
| Local model | qwen3.5:4b-q4_K_M (GGUF) |

Python packages are pinned in `requirements.txt` and `requirements-dev.txt`

## Local model speed (M3, 8 GB, 9 Dec 2026)

Measured with `eval/bench_local_llm.py`, other apps closed, Ollama 0.40.21, flash attention and q8_0 KV cache on. Results are in `reports/`

| Build | Writing tok/s (8K / 16K ctx) | Reading tok/s | 12K-token prompt | Memory loaded | Prompt over num_ctx |
|---|---|---|---|---|---|
| qwen3.5:4b-q4_K_M (GGUF, used) | 10.2-11.6 / 7.7-9.9 | 100-170 | 125 s | 2.8-3.0 GB | error 400 |
| qwen3.5:4b (MLX nvfp4) | 11.1-11.6 / 8.6-11.6 | 150-220 | 116 s | 4.1-4.3 GB | read in full, num_ctx ignored |

We use the GGUF build: a little slower, but about 1.2 GB less memory and it respects `num_ctx`

## Repo layout

```
configs/     settings.yaml, all settings in one place
data/        downloaded and generated data (not committed)
src/         ingest, db, retrieval, agent, tools, guardrails, api, ui
synth/       synthetic loan document templates
eval/        evaluation and benchmark scripts
tests/       pytest tests
reports/     results from real runs
```
