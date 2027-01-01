# Frozen test data

Frozen on 27 Dec 2026, before any system was run on the test documents. SHA-256 of the two files:

- synth_labels.jsonl: 4b3ff4ff0362442c1104d20359aa793ff60affa620ac2eefa57d86e79efe070f
- synth_docs.csv: 0193410270d831727a8d897cfc595ed60447be70104834d8dd5470f7208d8c2c

`synth_docs.csv` has the hash of every PDF, so a changed document is noticed too. `make synth` compares both files with these hashes at the end and `eval/eval_checker.py` does not start on the test set when one of them is different

Rules for the test set (210 documents):

- The full system runs on it one time. The baselines B0, B1 and B2 run on it as well
- Settings, prompts, rules and code are changed only because of dev results, never because of test results
- If a wrong label is found later it gets corrected here with the date, the reason and the new hash. All systems are then scored again
