# Results

Every number here comes from a saved run in `reports/`

<!-- retrieval start -->
## Retrieval

Golden set 75b43b2237de, 2026-12-23, current versions only, no rule rewrite. Each cell is the mean with its 95% bootstrap interval over questions. 15 questions the corpus can not answer are left out

### All answerable questions (n = 85)

| Mode | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | median ms |
|---|---|---|---|---|---|---|
| vector | 0.48 (0.38 to 0.58) | 0.79 (0.70 to 0.87) | 0.87 (0.80 to 0.94) | 0.63 (0.55 to 0.72) | 0.68 (0.61 to 0.75) | 48 |
| bm25 | 0.42 (0.32 to 0.53) | 0.65 (0.55 to 0.75) | 0.79 (0.70 to 0.87) | 0.56 (0.47 to 0.65) | 0.61 (0.52 to 0.69) | 1 |
| hybrid | 0.49 (0.39 to 0.59) | 0.80 (0.71 to 0.88) | 0.85 (0.77 to 0.92) | 0.66 (0.58 to 0.74) | 0.70 (0.62 to 0.77) | 50 |
| hybrid_rerank | 0.62 (0.52 to 0.72) | 0.82 (0.74 to 0.89) | 0.88 (0.82 to 0.94) | 0.76 (0.68 to 0.84) | 0.77 (0.70 to 0.84) | 1879 |

### Started from a paragraph (n = 68)

| Mode | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | median ms |
|---|---|---|---|---|---|---|
| vector | 0.51 (0.40 to 0.63) | 0.78 (0.68 to 0.87) | 0.88 (0.80 to 0.94) | 0.66 (0.56 to 0.75) | 0.70 (0.62 to 0.78) | 48 |
| bm25 | 0.51 (0.39 to 0.62) | 0.75 (0.65 to 0.85) | 0.87 (0.79 to 0.95) | 0.65 (0.55 to 0.74) | 0.70 (0.61 to 0.78) | 1 |
| hybrid | 0.54 (0.43 to 0.65) | 0.82 (0.73 to 0.91) | 0.87 (0.79 to 0.94) | 0.70 (0.61 to 0.79) | 0.73 (0.65 to 0.81) | 50 |
| hybrid_rerank | 0.65 (0.54 to 0.76) | 0.85 (0.76 to 0.92) | 0.91 (0.85 to 0.97) | 0.79 (0.71 to 0.87) | 0.81 (0.73 to 0.88) | 1845 |

### Everyday wording, paragraph looked up after (n = 17)

| Mode | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | median ms |
|---|---|---|---|---|---|---|
| vector | 0.35 (0.12 to 0.59) | 0.82 (0.65 to 1.00) | 0.85 (0.68 to 1.00) | 0.53 (0.35 to 0.71) | 0.61 (0.45 to 0.77) | 50 |
| bm25 | 0.06 (0.00 to 0.18) | 0.24 (0.06 to 0.44) | 0.47 (0.24 to 0.71) | 0.19 (0.07 to 0.32) | 0.24 (0.12 to 0.38) | 1 |
| hybrid | 0.29 (0.12 to 0.53) | 0.71 (0.50 to 0.88) | 0.76 (0.56 to 0.94) | 0.50 (0.33 to 0.67) | 0.55 (0.39 to 0.72) | 50 |
| hybrid_rerank | 0.50 (0.26 to 0.74) | 0.71 (0.50 to 0.88) | 0.76 (0.56 to 0.94) | 0.62 (0.42 to 0.82) | 0.63 (0.44 to 0.81) | 1912 |

### Paragraphs that also exist in an older text (n = 20)

| Mode | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | median ms |
|---|---|---|---|---|---|---|
| vector | 0.65 (0.45 to 0.85) | 0.85 (0.70 to 1.00) | 0.90 (0.75 to 1.00) | 0.73 (0.56 to 0.89) | 0.77 (0.61 to 0.91) | 48 |
| bm25 | 0.78 (0.60 to 0.95) | 0.95 (0.85 to 1.00) | 1.00 (1.00 to 1.00) | 0.88 (0.75 to 0.97) | 0.90 (0.81 to 0.98) | 1 |
| hybrid | 0.78 (0.60 to 0.95) | 0.90 (0.75 to 1.00) | 0.90 (0.75 to 1.00) | 0.85 (0.70 to 0.97) | 0.86 (0.71 to 0.98) | 55 |
| hybrid_rerank | 0.93 (0.80 to 1.00) | 0.95 (0.85 to 1.00) | 0.95 (0.85 to 1.00) | 0.95 (0.85 to 1.00) | 0.94 (0.84 to 1.00) | 2008 |

- hybrid_rerank minus hybrid, recall@5: +0.022 (-0.055 to +0.098), paired
- hybrid_rerank minus hybrid, mrr: +0.098 (+0.019 to +0.179), paired
- Default mode from these numbers: `hybrid_rerank`
<!-- retrieval end -->

<!-- sql start -->
## Text-to-SQL

50 questions on the synthetic loan database (2026-12-25, question file 3f804a109a96). Execution accuracy with its 95% bootstrap interval over questions. A query that is refused or fails gets one second try with the error message

| Model | right | accuracy | simple | join | group | date | nested | second try | no result | median s |
|---|---|---|---|---|---|---|---|---|---|---|
| gemma-4-31b-it | 48/50 | 0.96 (0.90 to 1.00) | 12/12 | 11/11 | 11/11 | 8/8 | 6/8 | 0 | 0 | 30.9 |
| qwen3.5:4b-q4_K_M | 39/50 | 0.78 (0.66 to 0.88) | 11/12 | 11/11 | 8/11 | 6/8 | 3/8 | 1 | 2 | 3.6 |

- gemma-4-31b-it minus qwen3.5:4b-q4_K_M: +0.18 (+0.08 to +0.30), paired
- Model for the tool from these numbers: `gemma-4-31b-it`
<!-- sql end -->
