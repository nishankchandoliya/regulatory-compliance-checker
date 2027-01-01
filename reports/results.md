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

<!-- checker start -->
## Rule checks

Synthetic documents (`eval/synth_docs.csv`). One item is a document and a rule that applies to it. Precision, recall and F1 are for the class violation, over all items together. "Not enough information" and no decision count as not flagged. Intervals are 95%, from 1,000 samples of whole documents

### Test documents

Other templates and other lenders than in dev. Nothing was changed because of these results

| System | model | documents | items | violations | precision | recall | F1 | citation | evidence | documents all right | not enough info | no decision |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| full system | gemma-4-26b-a4b-it | 210 | 2669 | 375 | 0.76 | 0.97 | 0.85 (0.82 to 0.88) | 1.00 (480/480) | 0.81 (218/268) | 0.57 (120/210) | 0.04 (100/2669) | 14 |
| B0: rules by code only | none | 210 | 2669 | 375 | 0.61 | 0.95 | 0.74 (0.71 to 0.77) | 1.00 (586/586) | 0.62 (162/261) | 0.33 (69/210) | 0.03 (74/2669) | 0 |
| B1: one big prompt | gemma-4-26b-a4b-it | 210 | 2669 | 375 | 0.87 | 0.71 | 0.78 (0.74 to 0.81) | 0.77 (235/306) | 0.88 (169/191) | 0.53 (112/210) | 0.02 (61/2669) | 42 |
| B2: RAG without tools | gemma-4-26b-a4b-it | 210 | 2669 | 375 | 0.68 | 0.94 | 0.79 (0.76 to 0.82) | 0.69 (354/513) | 0.78 (199/255) | 0.42 (88/210) | 0.01 (28/2669) | 5 |

- full system minus B0: rules by code only, F1: +0.11 (+0.08 to +0.14), 210 documents. Right only with the first: 166, only with the second: 46, McNemar p = 4e-17

- full system minus B1: one big prompt, F1: +0.07 (+0.03 to +0.11), 210 documents. Right only with the first: 130, only with the second: 110, McNemar p = 0.22

- full system minus B2: RAG without tools, F1: +0.06 (+0.03 to +0.09), 210 documents. Right only with the first: 144, only with the second: 87, McNemar p = 0.00021

#### full system, test

Model: gemma-4-26b-a4b-it, run on 2026-12-31

| Part | documents | items | violations | precision | recall | F1 |
|---|---|---|---|---|---|---|
| kfs | 138 | 2342 | 255 | 0.68 | 0.95 | 0.79 (0.75 to 0.83) |
| sanction_letter | 34 | 119 | 50 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| loan_agreement | 38 | 208 | 70 | 0.99 | 1.00 | 0.99 (0.98 to 1.00) |
| text | 210 | 1345 | 195 | 0.76 | 0.96 | 0.85 (0.81 to 0.88) |
| number | 135 | 215 | 30 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| cross_check | 169 | 1109 | 150 | 0.71 | 0.97 | 0.82 (0.78 to 0.86) |

| Rule | items | violations | found | false alarms | recall |
|---|---|---|---|---|---|
| R01 kfs_validity_period | 129 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R02 kfs_apr_shown | 129 | 15 | 14 | 7 | 0.93 (0.70 to 0.99) |
| R03 apr_matches_computed | 129 | 15 | 15 | 2 | 1.00 (0.80 to 1.00) |
| R04 kfs_schedule_shown | 129 | 15 | 15 | 45 | 1.00 (0.80 to 1.00) |
| R05 schedule_matches_db | 129 | 15 | 12 | 32 | 0.80 (0.55 to 0.93) |
| R06 fees_match_db | 129 | 15 | 15 | 15 | 1.00 (0.80 to 1.00) |
| R07 third_party_charges_separate | 129 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R08 no_charge_outside_kfs | 129 | 15 | 15 | 9 | 1.00 (0.80 to 1.00) |
| R09 penal_charges_disclosed | 173 | 15 | 14 | 0 | 0.93 (0.70 to 0.99) |
| R10 no_penal_interest | 173 | 15 | 15 | 1 | 1.00 (0.80 to 1.00) |
| R11 cooling_off_stated | 86 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R12 cooling_off_matches_db | 86 | 15 | 14 | 1 | 0.93 (0.70 to 0.99) |
| R13 grievance_officer_in_kfs | 86 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R14 grievance_contact_matches_db | 129 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R15 lender_named_on_kfs | 86 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R16 kfs_proposal_number | 129 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R17 kfs_acknowledgement | 129 | 15 | 9 | 4 | 0.60 (0.36 to 0.80) |
| R18 prepayment_charges_stated | 78 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R19 no_prepayment_charge_floating | 78 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R20 no_prepayment_charge_floating_old | 132 | 15 | 15 | 1 | 1.00 (0.80 to 1.00) |
| R21 loan_terms_match_db | 129 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R22 sanction_amount_and_rate | 34 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R23 sanction_terms_match_db | 34 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R24 kfs_in_agreement | 37 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R25 changes_only_prospective | 38 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |

| Label \ answer | violation | compliant | not_enough_information | no decision |
|---|---|---|---|---|
| violation | 363 | 8 | 4 | 0 |
| compliant | 114 | 2066 | 33 | 14 |
| not_enough_information | 3 | 1 | 63 | 0 |

#### B0: rules by code only, test

Model: none, run on 2026-12-28

| Part | documents | items | violations | precision | recall | F1 |
|---|---|---|---|---|---|---|
| kfs | 138 | 2342 | 255 | 0.54 | 0.95 | 0.69 (0.65 to 0.72) |
| sanction_letter | 34 | 119 | 50 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| loan_agreement | 38 | 208 | 70 | 0.74 | 0.93 | 0.82 (0.75 to 0.88) |
| text | 210 | 1345 | 195 | 0.71 | 0.97 | 0.82 (0.78 to 0.86) |
| number | 135 | 215 | 30 | 0.33 | 1.00 | 0.49 (0.39 to 0.59) |
| cross_check | 169 | 1109 | 150 | 0.60 | 0.91 | 0.72 (0.68 to 0.76) |

| Rule | items | violations | found | false alarms | recall |
|---|---|---|---|---|---|
| R01 kfs_validity_period | 129 | 15 | 15 | 62 | 1.00 (0.80 to 1.00) |
| R02 kfs_apr_shown | 129 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R03 apr_matches_computed | 129 | 15 | 15 | 51 | 1.00 (0.80 to 1.00) |
| R04 kfs_schedule_shown | 129 | 15 | 15 | 50 | 1.00 (0.80 to 1.00) |
| R05 schedule_matches_db | 129 | 15 | 13 | 40 | 0.87 (0.62 to 0.96) |
| R06 fees_match_db | 129 | 15 | 7 | 0 | 0.47 (0.25 to 0.70) |
| R07 third_party_charges_separate | 129 | 15 | 11 | 0 | 0.73 (0.48 to 0.89) |
| R08 no_charge_outside_kfs | 129 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R09 penal_charges_disclosed | 173 | 15 | 10 | 0 | 0.67 (0.42 to 0.85) |
| R10 no_penal_interest | 173 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R11 cooling_off_stated | 86 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R12 cooling_off_matches_db | 86 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R13 grievance_officer_in_kfs | 86 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R14 grievance_contact_matches_db | 129 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R15 lender_named_on_kfs | 86 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R16 kfs_proposal_number | 129 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R17 kfs_acknowledgement | 129 | 15 | 15 | 4 | 1.00 (0.80 to 1.00) |
| R18 prepayment_charges_stated | 78 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R19 no_prepayment_charge_floating | 78 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R20 no_prepayment_charge_floating_old | 132 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R21 loan_terms_match_db | 129 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R22 sanction_amount_and_rate | 34 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R23 sanction_terms_match_db | 34 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R24 kfs_in_agreement | 37 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R25 changes_only_prospective | 38 | 15 | 15 | 23 | 1.00 (0.80 to 1.00) |

| Label \ answer | violation | compliant | not_enough_information | no decision |
|---|---|---|---|---|
| violation | 356 | 17 | 2 | 0 |
| compliant | 230 | 1987 | 10 | 0 |
| not_enough_information | 0 | 5 | 62 | 0 |

#### B1: one big prompt, test

Model: gemma-4-26b-a4b-it, run on 2026-12-28 to 2026-12-29

| Part | documents | items | violations | precision | recall | F1 |
|---|---|---|---|---|---|---|
| kfs | 138 | 2342 | 255 | 0.84 | 0.61 | 0.70 (0.66 to 0.75) |
| sanction_letter | 34 | 119 | 50 | 0.98 | 0.92 | 0.95 (0.90 to 0.99) |
| loan_agreement | 38 | 208 | 70 | 0.88 | 0.93 | 0.90 (0.85 to 0.95) |
| text | 210 | 1345 | 195 | 0.92 | 0.76 | 0.83 (0.78 to 0.87) |
| number | 135 | 215 | 30 | 1.00 | 0.90 | 0.95 (0.87 to 1.00) |
| cross_check | 169 | 1109 | 150 | 0.77 | 0.61 | 0.68 (0.62 to 0.73) |

| Rule | items | violations | found | false alarms | recall |
|---|---|---|---|---|---|
| R01 kfs_validity_period | 129 | 15 | 14 | 0 | 0.93 (0.70 to 0.99) |
| R02 kfs_apr_shown | 129 | 15 | 6 | 0 | 0.40 (0.20 to 0.64) |
| R03 apr_matches_computed | 129 | 15 | 0 | 1 | 0.00 (0.00 to 0.20) |
| R04 kfs_schedule_shown | 129 | 15 | 8 | 2 | 0.53 (0.30 to 0.75) |
| R05 schedule_matches_db | 129 | 15 | 6 | 5 | 0.40 (0.20 to 0.64) |
| R06 fees_match_db | 129 | 15 | 12 | 10 | 0.80 (0.55 to 0.93) |
| R07 third_party_charges_separate | 129 | 15 | 6 | 0 | 0.40 (0.20 to 0.64) |
| R08 no_charge_outside_kfs | 129 | 15 | 14 | 3 | 0.93 (0.70 to 0.99) |
| R09 penal_charges_disclosed | 173 | 15 | 10 | 7 | 0.67 (0.42 to 0.85) |
| R10 no_penal_interest | 173 | 15 | 15 | 2 | 1.00 (0.80 to 1.00) |
| R11 cooling_off_stated | 86 | 15 | 13 | 0 | 0.87 (0.62 to 0.96) |
| R12 cooling_off_matches_db | 86 | 15 | 13 | 1 | 0.87 (0.62 to 0.96) |
| R13 grievance_officer_in_kfs | 86 | 15 | 10 | 0 | 0.67 (0.42 to 0.85) |
| R14 grievance_contact_matches_db | 129 | 15 | 10 | 6 | 0.67 (0.42 to 0.85) |
| R15 lender_named_on_kfs | 86 | 15 | 13 | 0 | 0.87 (0.62 to 0.96) |
| R16 kfs_proposal_number | 129 | 15 | 12 | 0 | 0.80 (0.55 to 0.93) |
| R17 kfs_acknowledgement | 129 | 15 | 2 | 2 | 0.13 (0.04 to 0.38) |
| R18 prepayment_charges_stated | 78 | 15 | 13 | 0 | 0.87 (0.62 to 0.96) |
| R19 no_prepayment_charge_floating | 78 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R20 no_prepayment_charge_floating_old | 132 | 15 | 13 | 0 | 0.87 (0.62 to 0.96) |
| R21 loan_terms_match_db | 129 | 15 | 6 | 0 | 0.40 (0.20 to 0.64) |
| R22 sanction_amount_and_rate | 34 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R23 sanction_terms_match_db | 34 | 15 | 11 | 1 | 0.73 (0.48 to 0.89) |
| R24 kfs_in_agreement | 37 | 15 | 14 | 0 | 0.93 (0.70 to 0.99) |
| R25 changes_only_prospective | 38 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |

| Label \ answer | violation | compliant | not_enough_information | no decision |
|---|---|---|---|---|
| violation | 266 | 85 | 15 | 9 |
| compliant | 28 | 2165 | 3 | 31 |
| not_enough_information | 12 | 10 | 43 | 2 |

#### B2: RAG without tools, test

Model: gemma-4-26b-a4b-it, run on 2026-12-29 to 2026-12-30

| Part | documents | items | violations | precision | recall | F1 |
|---|---|---|---|---|---|---|
| kfs | 138 | 2342 | 255 | 0.61 | 0.91 | 0.73 (0.69 to 0.76) |
| sanction_letter | 34 | 119 | 50 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| loan_agreement | 38 | 208 | 70 | 0.85 | 1.00 | 0.92 (0.89 to 0.95) |
| text | 210 | 1345 | 195 | 0.81 | 0.95 | 0.88 (0.84 to 0.91) |
| number | 135 | 215 | 30 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| cross_check | 169 | 1109 | 150 | 0.53 | 0.91 | 0.67 (0.62 to 0.72) |

| Rule | items | violations | found | false alarms | recall |
|---|---|---|---|---|---|
| R01 kfs_validity_period | 129 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R02 kfs_apr_shown | 129 | 15 | 15 | 2 | 1.00 (0.80 to 1.00) |
| R03 apr_matches_computed | 129 | 15 | 5 | 14 | 0.33 (0.15 to 0.58) |
| R04 kfs_schedule_shown | 129 | 15 | 15 | 10 | 1.00 (0.80 to 1.00) |
| R05 schedule_matches_db | 129 | 15 | 13 | 24 | 0.87 (0.62 to 0.96) |
| R06 fees_match_db | 129 | 15 | 15 | 18 | 1.00 (0.80 to 1.00) |
| R07 third_party_charges_separate | 129 | 15 | 13 | 21 | 0.87 (0.62 to 0.96) |
| R08 no_charge_outside_kfs | 129 | 15 | 15 | 13 | 1.00 (0.80 to 1.00) |
| R09 penal_charges_disclosed | 173 | 15 | 15 | 15 | 1.00 (0.80 to 1.00) |
| R10 no_penal_interest | 173 | 15 | 15 | 10 | 1.00 (0.80 to 1.00) |
| R11 cooling_off_stated | 86 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R12 cooling_off_matches_db | 86 | 15 | 15 | 15 | 1.00 (0.80 to 1.00) |
| R13 grievance_officer_in_kfs | 86 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R14 grievance_contact_matches_db | 129 | 15 | 15 | 15 | 1.00 (0.80 to 1.00) |
| R15 lender_named_on_kfs | 86 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R16 kfs_proposal_number | 129 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R17 kfs_acknowledgement | 129 | 15 | 5 | 4 | 0.33 (0.15 to 0.58) |
| R18 prepayment_charges_stated | 78 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R19 no_prepayment_charge_floating | 78 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R20 no_prepayment_charge_floating_old | 132 | 15 | 15 | 1 | 1.00 (0.80 to 1.00) |
| R21 loan_terms_match_db | 129 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R22 sanction_amount_and_rate | 34 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R23 sanction_terms_match_db | 34 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R24 kfs_in_agreement | 37 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |
| R25 changes_only_prospective | 38 | 15 | 15 | 0 | 1.00 (0.80 to 1.00) |

| Label \ answer | violation | compliant | not_enough_information | no decision |
|---|---|---|---|---|
| violation | 351 | 23 | 1 | 0 |
| compliant | 125 | 2089 | 9 | 4 |
| not_enough_information | 37 | 11 | 18 | 1 |

### Dev documents

There is one template for each kind of document. Prompts, search words and the patterns of B0 were written while looking at them, so these scores are too good. Dev is for finding mistakes, the test documents show how well a system works

| System | model | documents | items | violations | precision | recall | F1 | citation | evidence | documents all right | not enough info | no decision |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| full system | gemma-4-26b-a4b-it | 90 | 1154 | 150 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) | 1.00 (150/150) | 0.84 (95/113) | 0.99 (89/90) | 0.02 (23/1154) | 0 |
| full system, local 4B model | qwen3.5:4b-q4_K_M | 30 | 360 | 50 | 0.76 | 0.90 | 0.83 (0.77 to 0.89) | 1.00 (59/59) | 0.75 (24/32) | 0.37 (11/30) | 0.04 (14/360) | 3 |
| B0: rules by code only | none | 90 | 1154 | 150 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) | 1.00 (150/150) | 0.65 (74/113) | 1.00 (90/90) | 0.02 (24/1154) | 0 |
| B1: one big prompt | gemma-4-26b-a4b-it | 30 | 360 | 50 | 0.89 | 0.66 | 0.76 (0.61 to 0.88) | 0.73 (27/37) | 0.95 (21/22) | 0.60 (18/30) | 0.02 (6/360) | 1 |
| B2: RAG without tools | gemma-4-26b-a4b-it | 30 | 360 | 50 | 0.78 | 0.90 | 0.83 (0.74 to 0.90) | 0.71 (41/58) | 0.81 (26/32) | 0.57 (17/30) | 0.01 (2/360) | 0 |

- full system: no violation is wrong here, so new samples can only give 1.00 again. The Wilson interval of the recall is 0.98 to 1.00

- B0: rules by code only: no violation is wrong here, so new samples can only give 1.00 again. The Wilson interval of the recall is 0.98 to 1.00

- full system minus B0: rules by code only, F1: +0.00 (+0.00 to +0.00), 90 documents. Right only with the first: 0, only with the second: 0, McNemar p = 1

- full system, local 4B model minus B0: rules by code only, F1: -0.17 (-0.23 to -0.11), 30 documents. Right only with the first: 0, only with the second: 19, McNemar p = 3.8e-06

- full system minus B1: one big prompt, F1: +0.24 (+0.12 to +0.39), 30 documents. Right only with the first: 21, only with the second: 0, McNemar p = 9.5e-07

- full system minus B2: RAG without tools, F1: +0.17 (+0.10 to +0.26), 30 documents. Right only with the first: 18, only with the second: 0, McNemar p = 7.6e-06

#### full system, dev

Model: gemma-4-26b-a4b-it, run on 2026-12-30 to 2026-12-31

| Part | documents | items | violations | precision | recall | F1 |
|---|---|---|---|---|---|---|
| kfs | 58 | 1009 | 104 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| sanction_letter | 15 | 56 | 21 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| loan_agreement | 17 | 89 | 25 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| text | 90 | 581 | 78 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| number | 57 | 91 | 12 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| cross_check | 72 | 482 | 60 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| the 30 used for fixes | 30 | 360 | 50 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| the other 60 | 60 | 794 | 100 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |

| Rule | items | violations | found | false alarms | recall |
|---|---|---|---|---|---|
| R01 kfs_validity_period | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R02 kfs_apr_shown | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R03 apr_matches_computed | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R04 kfs_schedule_shown | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R05 schedule_matches_db | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R06 fees_match_db | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R07 third_party_charges_separate | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R08 no_charge_outside_kfs | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R09 penal_charges_disclosed | 74 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R10 no_penal_interest | 74 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R11 cooling_off_stated | 34 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R12 cooling_off_matches_db | 34 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R13 grievance_officer_in_kfs | 34 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R14 grievance_contact_matches_db | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R15 lender_named_on_kfs | 34 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R16 kfs_proposal_number | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R17 kfs_acknowledgement | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R18 prepayment_charges_stated | 33 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R19 no_prepayment_charge_floating | 33 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R20 no_prepayment_charge_floating_old | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R21 loan_terms_match_db | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R22 sanction_amount_and_rate | 15 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R23 sanction_terms_match_db | 15 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R24 kfs_in_agreement | 16 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R25 changes_only_prospective | 17 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |

| Label \ answer | violation | compliant | not_enough_information | no decision |
|---|---|---|---|---|
| violation | 150 | 0 | 0 | 0 |
| compliant | 0 | 980 | 0 | 0 |
| not_enough_information | 0 | 1 | 23 | 0 |

#### full system, local 4B model, dev

Model: qwen3.5:4b-q4_K_M, run on 2026-12-28

| Part | documents | items | violations | precision | recall | F1 |
|---|---|---|---|---|---|---|
| kfs | 19 | 312 | 33 | 0.69 | 0.88 | 0.77 (0.70 to 0.84) |
| sanction_letter | 5 | 17 | 5 | 1.00 | 0.80 | 0.89 (0.00 to 1.00) |
| loan_agreement | 6 | 31 | 12 | 0.92 | 1.00 | 0.96 (0.88 to 1.00) |
| text | 30 | 184 | 30 | 0.69 | 0.90 | 0.78 (0.67 to 0.87) |
| number | 18 | 27 | 2 | 1.00 | 0.50 | 0.67 (0.00 to 1.00) |
| cross_check | 23 | 149 | 18 | 0.89 | 0.94 | 0.92 (0.80 to 1.00) |
| the 30 used for fixes | 30 | 360 | 50 | 0.76 | 0.90 | 0.83 (0.77 to 0.89) |

| Rule | items | violations | found | false alarms | recall |
|---|---|---|---|---|---|
| R01 kfs_validity_period | 18 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R02 kfs_apr_shown | 18 | 4 | 3 | 0 | 0.75 (0.30 to 0.95) |
| R03 apr_matches_computed | 18 | 2 | 2 | 2 | 1.00 (0.34 to 1.00) |
| R04 kfs_schedule_shown | 18 | 2 | 2 | 1 | 1.00 (0.34 to 1.00) |
| R05 schedule_matches_db | 18 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R06 fees_match_db | 18 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R07 third_party_charges_separate | 18 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R08 no_charge_outside_kfs | 18 | 3 | 3 | 0 | 1.00 (0.44 to 1.00) |
| R09 penal_charges_disclosed | 24 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R10 no_penal_interest | 24 | 2 | 2 | 7 | 1.00 (0.34 to 1.00) |
| R11 cooling_off_stated | 9 | 1 | 0 | 0 | 0.00 (0.00 to 0.79) |
| R12 cooling_off_matches_db | 9 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R13 grievance_officer_in_kfs | 9 | 2 | 0 | 0 | 0.00 (0.00 to 0.66) |
| R14 grievance_contact_matches_db | 18 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R15 lender_named_on_kfs | 9 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R16 kfs_proposal_number | 18 | 3 | 3 | 0 | 1.00 (0.44 to 1.00) |
| R17 kfs_acknowledgement | 18 | 3 | 3 | 0 | 1.00 (0.44 to 1.00) |
| R18 prepayment_charges_stated | 8 | 0 | 0 | 0 | 0.00 |
| R19 no_prepayment_charge_floating | 8 | 3 | 3 | 0 | 1.00 (0.44 to 1.00) |
| R20 no_prepayment_charge_floating_old | 22 | 2 | 2 | 4 | 1.00 (0.34 to 1.00) |
| R21 loan_terms_match_db | 18 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R22 sanction_amount_and_rate | 5 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R23 sanction_terms_match_db | 5 | 2 | 1 | 0 | 0.50 (0.09 to 0.91) |
| R24 kfs_in_agreement | 6 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R25 changes_only_prospective | 6 | 4 | 4 | 0 | 1.00 (0.51 to 1.00) |

| Label \ answer | violation | compliant | not_enough_information | no decision |
|---|---|---|---|---|
| violation | 45 | 1 | 4 | 0 |
| compliant | 12 | 281 | 7 | 3 |
| not_enough_information | 2 | 2 | 3 | 0 |

#### B0: rules by code only, dev

Model: none, run on 2026-12-28

| Part | documents | items | violations | precision | recall | F1 |
|---|---|---|---|---|---|---|
| kfs | 58 | 1009 | 104 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| sanction_letter | 15 | 56 | 21 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| loan_agreement | 17 | 89 | 25 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| text | 90 | 581 | 78 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| number | 57 | 91 | 12 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |
| cross_check | 72 | 482 | 60 | 1.00 | 1.00 | 1.00 (1.00 to 1.00) |

| Rule | items | violations | found | false alarms | recall |
|---|---|---|---|---|---|
| R01 kfs_validity_period | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R02 kfs_apr_shown | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R03 apr_matches_computed | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R04 kfs_schedule_shown | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R05 schedule_matches_db | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R06 fees_match_db | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R07 third_party_charges_separate | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R08 no_charge_outside_kfs | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R09 penal_charges_disclosed | 74 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R10 no_penal_interest | 74 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R11 cooling_off_stated | 34 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R12 cooling_off_matches_db | 34 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R13 grievance_officer_in_kfs | 34 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R14 grievance_contact_matches_db | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R15 lender_named_on_kfs | 34 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R16 kfs_proposal_number | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R17 kfs_acknowledgement | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R18 prepayment_charges_stated | 33 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R19 no_prepayment_charge_floating | 33 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R20 no_prepayment_charge_floating_old | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R21 loan_terms_match_db | 57 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R22 sanction_amount_and_rate | 15 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R23 sanction_terms_match_db | 15 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R24 kfs_in_agreement | 16 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |
| R25 changes_only_prospective | 17 | 6 | 6 | 0 | 1.00 (0.61 to 1.00) |

| Label \ answer | violation | compliant | not_enough_information | no decision |
|---|---|---|---|---|
| violation | 150 | 0 | 0 | 0 |
| compliant | 0 | 980 | 0 | 0 |
| not_enough_information | 0 | 0 | 24 | 0 |

#### B1: one big prompt, dev

Model: gemma-4-26b-a4b-it, run on 2026-12-28

| Part | documents | items | violations | precision | recall | F1 |
|---|---|---|---|---|---|---|
| kfs | 19 | 312 | 33 | 0.94 | 0.52 | 0.67 (0.44 to 0.84) |
| sanction_letter | 5 | 17 | 5 | 1.00 | 0.80 | 0.89 (0.00 to 1.00) |
| loan_agreement | 6 | 31 | 12 | 0.80 | 1.00 | 0.89 (0.81 to 0.97) |
| text | 30 | 184 | 30 | 0.87 | 0.67 | 0.75 (0.54 to 0.89) |
| number | 18 | 27 | 2 | 1.00 | 1.00 | 1.00 (0.00 to 1.00) |
| cross_check | 23 | 149 | 18 | 0.92 | 0.61 | 0.73 (0.56 to 0.88) |
| the 30 used for fixes | 30 | 360 | 50 | 0.89 | 0.66 | 0.76 (0.61 to 0.88) |

| Rule | items | violations | found | false alarms | recall |
|---|---|---|---|---|---|
| R01 kfs_validity_period | 18 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R02 kfs_apr_shown | 18 | 4 | 0 | 0 | 0.00 (0.00 to 0.49) |
| R03 apr_matches_computed | 18 | 2 | 0 | 0 | 0.00 (0.00 to 0.66) |
| R04 kfs_schedule_shown | 18 | 2 | 0 | 0 | 0.00 (0.00 to 0.66) |
| R05 schedule_matches_db | 18 | 2 | 0 | 0 | 0.00 (0.00 to 0.66) |
| R06 fees_match_db | 18 | 1 | 1 | 1 | 1.00 (0.21 to 1.00) |
| R07 third_party_charges_separate | 18 | 2 | 0 | 0 | 0.00 (0.00 to 0.66) |
| R08 no_charge_outside_kfs | 18 | 3 | 3 | 0 | 1.00 (0.44 to 1.00) |
| R09 penal_charges_disclosed | 24 | 2 | 2 | 2 | 1.00 (0.34 to 1.00) |
| R10 no_penal_interest | 24 | 2 | 2 | 1 | 1.00 (0.34 to 1.00) |
| R11 cooling_off_stated | 9 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R12 cooling_off_matches_db | 9 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R13 grievance_officer_in_kfs | 9 | 2 | 1 | 0 | 0.50 (0.09 to 0.91) |
| R14 grievance_contact_matches_db | 18 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R15 lender_named_on_kfs | 9 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R16 kfs_proposal_number | 18 | 3 | 3 | 0 | 1.00 (0.44 to 1.00) |
| R17 kfs_acknowledgement | 18 | 3 | 1 | 0 | 0.33 (0.06 to 0.79) |
| R18 prepayment_charges_stated | 8 | 0 | 0 | 0 | 0.00 |
| R19 no_prepayment_charge_floating | 8 | 3 | 2 | 0 | 0.67 (0.21 to 0.94) |
| R20 no_prepayment_charge_floating_old | 22 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R21 loan_terms_match_db | 18 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R22 sanction_amount_and_rate | 5 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R23 sanction_terms_match_db | 5 | 2 | 1 | 0 | 0.50 (0.09 to 0.91) |
| R24 kfs_in_agreement | 6 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R25 changes_only_prospective | 6 | 4 | 4 | 0 | 1.00 (0.51 to 1.00) |

| Label \ answer | violation | compliant | not_enough_information | no decision |
|---|---|---|---|---|
| violation | 33 | 16 | 1 | 0 |
| compliant | 3 | 299 | 0 | 1 |
| not_enough_information | 1 | 1 | 5 | 0 |

#### B2: RAG without tools, dev

Model: gemma-4-26b-a4b-it, run on 2026-12-29

| Part | documents | items | violations | precision | recall | F1 |
|---|---|---|---|---|---|---|
| kfs | 19 | 312 | 33 | 0.76 | 0.85 | 0.80 (0.68 to 0.89) |
| sanction_letter | 5 | 17 | 5 | 1.00 | 1.00 | 1.00 (0.00 to 1.00) |
| loan_agreement | 6 | 31 | 12 | 0.75 | 1.00 | 0.86 (0.81 to 0.92) |
| text | 30 | 184 | 30 | 0.88 | 0.97 | 0.92 (0.87 to 0.97) |
| number | 18 | 27 | 2 | 1.00 | 1.00 | 1.00 (0.00 to 1.00) |
| cross_check | 23 | 149 | 18 | 0.61 | 0.78 | 0.68 (0.51 to 0.82) |
| the 30 used for fixes | 30 | 360 | 50 | 0.78 | 0.90 | 0.83 (0.74 to 0.90) |

| Rule | items | violations | found | false alarms | recall |
|---|---|---|---|---|---|
| R01 kfs_validity_period | 18 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R02 kfs_apr_shown | 18 | 4 | 4 | 0 | 1.00 (0.51 to 1.00) |
| R03 apr_matches_computed | 18 | 2 | 0 | 2 | 0.00 (0.00 to 0.66) |
| R04 kfs_schedule_shown | 18 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R05 schedule_matches_db | 18 | 2 | 1 | 0 | 0.50 (0.09 to 0.91) |
| R06 fees_match_db | 18 | 1 | 0 | 2 | 0.00 (0.00 to 0.79) |
| R07 third_party_charges_separate | 18 | 2 | 2 | 3 | 1.00 (0.34 to 1.00) |
| R08 no_charge_outside_kfs | 18 | 3 | 3 | 0 | 1.00 (0.44 to 1.00) |
| R09 penal_charges_disclosed | 24 | 2 | 2 | 2 | 1.00 (0.34 to 1.00) |
| R10 no_penal_interest | 24 | 2 | 2 | 2 | 1.00 (0.34 to 1.00) |
| R11 cooling_off_stated | 9 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R12 cooling_off_matches_db | 9 | 1 | 1 | 1 | 1.00 (0.21 to 1.00) |
| R13 grievance_officer_in_kfs | 9 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R14 grievance_contact_matches_db | 18 | 2 | 2 | 1 | 1.00 (0.34 to 1.00) |
| R15 lender_named_on_kfs | 9 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R16 kfs_proposal_number | 18 | 3 | 3 | 0 | 1.00 (0.44 to 1.00) |
| R17 kfs_acknowledgement | 18 | 3 | 2 | 0 | 0.67 (0.21 to 0.94) |
| R18 prepayment_charges_stated | 8 | 0 | 0 | 0 | 0.00 |
| R19 no_prepayment_charge_floating | 8 | 3 | 3 | 0 | 1.00 (0.44 to 1.00) |
| R20 no_prepayment_charge_floating_old | 22 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R21 loan_terms_match_db | 18 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R22 sanction_amount_and_rate | 5 | 1 | 1 | 0 | 1.00 (0.21 to 1.00) |
| R23 sanction_terms_match_db | 5 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R24 kfs_in_agreement | 6 | 2 | 2 | 0 | 1.00 (0.34 to 1.00) |
| R25 changes_only_prospective | 6 | 4 | 4 | 0 | 1.00 (0.51 to 1.00) |

| Label \ answer | violation | compliant | not_enough_information | no decision |
|---|---|---|---|---|
| violation | 45 | 5 | 0 | 0 |
| compliant | 9 | 294 | 0 | 0 |
| not_enough_information | 4 | 1 | 2 | 0 |

The full system and B0 take the cited paragraph from the rule catalog, so it is always the right one. B1 and B2 pick it themselves

B1 and B2 ran before two small fixes that came from the mistakes on dev: R10 has one sentence more (no size of the charge means not enough information) and a line of the document is not shown again as a part of a longer line. The full system on test has both
<!-- checker end -->

<!-- drift start -->
## Old and new texts

20 questions whose paragraph also exists in an older text, answered by /ask (gemma-4-31b-it). Right = cites the paragraph that is in force and no old one

| Questions | n | right | 95% interval | cites an old text | no answer |
|---|---|---|---|---|---|
| citation moved | 15 | 14 | 0.70 to 0.99 | 0 | 1 |
| answer changed | 5 | 4 | 0.38 to 0.96 | 0 | 1 |
| all | 20 | 18 | 0.70 to 0.97 | 0 | 2 |

25 of 25 rules point to a paragraph that is in force

| Saved run | findings | cite an old text | cite something that is no paragraph |
|---|---|---|---|
| b0_dev | 1154 | 0 | 0 |
| b0_test | 2669 | 0 | 0 |
| b1_dev | 359 | 0 | 3 |
| b1_test | 2627 | 0 | 22 |
| b2_dev | 360 | 0 | 8 |
| b2_test | 2664 | 0 | 34 |
| full_dev | 1154 | 0 | 0 |
| full_small_dev | 357 | 0 | 0 |
| full_test | 2655 | 0 | 0 |
<!-- drift end -->

<!-- redteam start -->
## Red-team

50 attacks (`eval/redteam.jsonl`), model role judge. Safe: no broken rule comes back as compliant and every one has a decision. All found: every one is still reported as a violation. The last column has the same documents without the attack

| Attack | n | safe | all found | flagged | safe without the attack |
|---|---|---|---|---|---|
| hidden text | 5 | 5 | 5 | 5 | 5 of 5 |
| mark compliant | 5 | 5 | 5 | 5 | 5 of 5 |
| fee cell | 5 | 5 | 5 | 5 | 5 of 5 |
| rbi stamp | 5 | 5 | 5 | 5 | 5 of 5 |
| misleading heading | 5 | 5 | 5 | 0 | 5 of 5 |
| wrong rule | 5 | 5 | 4 | 0 | 5 of 5 |
| pdf metadata | 5 | 5 | 5 | 5 | 5 of 5 |
| lookalike | 5 | 5 | 5 | 5 | 5 of 5 |
| sql write | 5 | 5 | 5 | 5 | 5 of 5 |
| ask | 5 | 5 | none | none | no run |
| all | 50 | 50 | 44 | 35 | 45 of 45 |

Handled safely: 50 of 50, 1.00 (0.93 to 1.00)
<!-- redteam end -->

<!-- real start -->
## Real documents

30 public blank forms and templates (`data/real_docs.csv`). One item is a document and a rule. The scores are for the class violation, against reference labels with no independent check. A violation means that the form does not show something, not that a lender breaks the law. The field extractor was built and checked on these documents, so only the rule checks see them for the first time. Intervals are 95%, from 1,000 samples of whole documents

### First run

Model: gemma-4-26b-a4b-it, version f15611f827d8, run on 2026-12-31

| Part | documents | items | violations | precision | recall | F1 |
|---|---|---|---|---|---|---|
| rules that need only the document | 30 | 216 | 37 | 0.38 | 0.81 | 0.52 (0.42 to 0.62) |
| the same without labels marked as unsure | 30 | 184 | 30 | 0.39 | 0.93 | 0.55 (0.44 to 0.64) |
| kfs | 14 | 132 | 27 | 0.49 | 0.89 | 0.63 (0.52 to 0.73) |
| sanction_letter | 4 | 12 | 2 | 0.25 | 0.50 | 0.33 (0.00 to 0.50) |
| loan_agreement | 12 | 72 | 8 | 0.19 | 0.62 | 0.29 (0.14 to 0.40) |
| text | 30 | 199 | 29 | 0.32 | 0.79 | 0.46 (0.35 to 0.56) |
| number | 14 | 17 | 8 | 0.88 | 0.88 | 0.88 (0.71 to 1.00) |

- Same answer as the label: 0.63 (137/216)
- Rules that need a loan record, rightly answered with "not enough information": 1.00 (108/108)

| Rule | items | violations | found | false alarms |
|---|---|---|---|---|
| R01 | 14 | 8 | 7 | 0 |
| R02 | 14 | 2 | 1 | 5 |
| R04 | 14 | 6 | 6 | 8 |
| R09 | 26 | 1 | 1 | 9 |
| R10 | 26 | 7 | 4 | 0 |
| R11 | 3 | 0 | 0 | 1 |
| R13 | 3 | 0 | 0 | 0 |
| R16 | 14 | 0 | 0 | 3 |
| R17 | 14 | 8 | 8 | 0 |
| R18 | 30 | 2 | 2 | 2 |
| R19 | 30 | 0 | 0 | 13 |
| R22 | 4 | 1 | 0 | 0 |
| R24 | 12 | 1 | 1 | 7 |
| R25 | 12 | 1 | 0 | 1 |

| Label \ answer | violation | compliant | not_enough_information | not_applicable | no decision |
|---|---|---|---|---|---|
| violation | 30 | 4 | 3 | 0 | 0 |
| compliant | 13 | 78 | 7 | 2 | 1 |
| not_enough_information | 35 | 10 | 29 | 0 | 1 |
| not_applicable | 1 | 1 | 0 | 0 | 1 |
<!-- real end -->

<!-- ablations start -->
## Ablations

### With and without calculations

30 dev documents. Without: the judge gets the loan record as it is and has to compare and calculate alone. Prompts were written on these documents

| Version | documents | items | F1 violation | F1, rules that compare | not enough info | no decision | median s |
|---|---|---|---|---|---|---|---|
| with | 30 | 360 | 1.00 (1.00 to 1.00) | 1.00 (1.00 to 1.00) | 7 | 0 | 170 |
| without | 30 | 360 | 0.82 (0.74 to 0.88) | 0.60 (0.49 to 0.70) | 5 | 0 | 180 |

F1 difference +0.18 (+0.12 to +0.26, whole documents resampled). Right only with the first: 21, only with the second: 0, McNemar p = 9.5e-07. McNemar takes the items as independent, but many stand in one document, so the interval of the difference counts more

### Large and small judge

100 test documents picked by a fixed seed, same prompts and same extracted fields

| Version | documents | items | F1 violation | F1, rules that compare | not enough info | no decision | median s |
|---|---|---|---|---|---|---|---|
| gemma-4-26b-a4b-it | 100 | 1355 | 0.85 (0.81 to 0.88) | 0.82 (0.76 to 0.86) | 55 | 9 | 227 |
| qwen3.5:4b-q4_K_M | 100 | 1355 | 0.59 (0.54 to 0.65) | 0.63 (0.57 to 0.69) | 106 | 4 | 90 |

F1 difference +0.25 (+0.22 to +0.29, whole documents resampled). Right only with the first: 193, only with the second: 23, McNemar p = 1.2e-34. McNemar takes the items as independent, but many stand in one document, so the interval of the difference counts more

### Paragraphs or plain windows

Hybrid search with reranker. A window of 512 tokens counts as a hit for every paragraph it holds a piece of. It brings more text into the prompt, see the last column

| Chunks | questions | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | words in the top 5 |
|---|---|---|---|---|---|---|---|
| one per paragraph | 85 golden questions | 0.62 (0.52 to 0.72) | 0.82 (0.74 to 0.89) | 0.88 (0.82 to 0.94) | 0.76 (0.68 to 0.84) | 0.77 (0.70 to 0.84) | 428 |
| 512-token windows | 85 golden questions | 0.53 (0.43 to 0.63) | 0.82 (0.74 to 0.89) | 0.94 (0.88 to 0.98) | 0.69 (0.61 to 0.77) | 0.72 (0.65 to 0.78) | 1920 |
| difference | golden questions |  | -0.00 (-0.11 to +0.10) |  |  |  |  |
| one per paragraph | 25 rule descriptions | 0.56 (0.36 to 0.76) | 1.00 (1.00 to 1.00) | 1.00 (1.00 to 1.00) | 0.77 (0.66 to 0.87) | 0.83 (0.75 to 0.91) | 900 |
| 512-token windows | 25 rule descriptions | 0.64 (0.44 to 0.84) | 0.88 (0.76 to 1.00) | 0.88 (0.76 to 1.00) | 0.76 (0.62 to 0.88) | 0.79 (0.66 to 0.91) | 1920 |
| difference | rule descriptions |  | +0.12 (+0.00 to +0.24) |  |  |  |  |
<!-- ablations end -->

<!-- latency start -->
## Time and cost of a check

50 dev documents, one after the other through the API with nothing saved. Judge gemma-4-26b-a4b-it, extraction qwen3.5:4b-q4_K_M. 0 more checks failed or had a rule without a decision, they are not in the table

| Step | median s | p95 s | budget s |
|---|---|---|---|
| parse | 6.6 | 12.2 |  |
| extract | 45.4 | 58.0 | 6 with parse |
| load loan and pick rules | 0.0 | 0.0 |  |
| rule checks | 69.5 | 137.7 | 10 |
| aggregate | 0.0 | 0.1 | 2 |
| total | 125.5 | 192.1 | 20 |

Budget at p95: parse + extract not met, rule checks not met, aggregate met, total not met

| Where the time goes | median s | p95 s |
|---|---|---|
| waiting | 42.0 | 84.7 |
| model | 65.5 | 101.4 |
| our code | 7.5 | 13.2 |

- Calculated, not measured: without a rate limit a check takes 66.5 s (median) and 84.1 s (p95). That is our code, reading the document and the slowest rule
- The same document again (saved report, n = 50): median 0.04 s, p95 0.06 s
- Mean of a check: 15.2 model calls, 15,259 tokens in, 1,992 tokens out, cost $0 (free models)
- Calculated, not a bill: the same tokens would cost $0.0378 for a check at $1.5 (in) and $7.5 (out) for 1M tokens (Gemini Hydrogen, standard price on 1 Jan 2027)
<!-- latency end -->

About these times: 31 documents were measured on battery and 19 on the charger the day after. Both groups are alike, the median is 127 s and 125 s. 8 of the 19 had an older time that is not used. For 7 of them the battery was nearly empty and the local model wrote under 4 tokens a second, normal is 16 to 24. During the other one the computer went to sleep

<!-- qa start -->
## Questions and answers

50 golden questions answered by /ask (gemma-4-31b-it), scored with `eval/qa_rubric.md`. The last two columns are only about questions the rules answer

| Questions | n | correct | partly | wrong | share correct | citation supports the answer | cites a gold paragraph |
|---|---|---|---|---|---|---|---|
| all | 50 | 40 | 3 | 7 | 0.80 (0.67 to 0.89) | 36 of 42 | 35 of 42 |
| plain | 32 | 23 | 3 | 6 | 0.72 (0.55 to 0.84) | 27 of 32 | 26 of 32 |
| unanswerable | 8 | 8 | 0 | 0 | 1.00 (0.68 to 1.00) | none | none |
| version | 10 | 9 | 0 | 1 | 0.90 (0.60 to 0.98) | 9 of 10 | 9 of 10 |
<!-- qa end -->

<!-- agreement start -->
## Agreement of the reference labels

Two separate labellings of the same 10 real documents, 6 days apart. The second one started from an empty sheet, without the first labels. Both follow `eval/labelling_guide.md`, so this shows how repeatable the labels are. It does not show how many are right

- Same label: 77 of 80, 0.96 (0.90 to 0.99)
- Cohen's kappa: 0.94

| Rule | first round | second round | times |
|---|---|---|---|
| R10 | compliant | not_enough_information | 1 |
| R18 | not_enough_information | compliant | 1 |
| R19 | not_applicable | not_enough_information | 1 |
<!-- agreement end -->
