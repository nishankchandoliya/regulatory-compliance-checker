# How to score the answers of /ask

`python -m eval.eval_qa --make` writes 50 questions with the answers of the system into `data/golden/qa_sheet.csv`. Fill two columns for each row and write a short note when it was a close call

**score**

- `correct`: says what the gold answer says. All numbers, limits and conditions that matter are there and nothing in it is wrong. Other words are fine
- `partly`: the main point is right, but a condition, limit or exception is missing or not clear
- `wrong`: something in it is false, it answers another question or it gives no answer although the rules have one

**citation_ok**

- `yes`: the cited paragraph really says what the answer says. It does not have to be the gold paragraph, some things stand in two places
- `no`: no paragraph is cited or the cited one does not support the answer
- `none`: only for questions that the rules do not answer, when the system said so

Questions the rules can not answer (kind `unanswerable`): "The rules I have do not answer this" is `correct` with citation `none`. Any other answer is `wrong`

Rules for scoring:

- Read the cited paragraph and not only the answer
- One wrong number makes the whole answer `wrong`
- An answer with extra facts that are true and in the paragraph stays `correct`
- Score all 50 before you look at the totals
