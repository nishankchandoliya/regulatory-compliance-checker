import csv
import math

import pytest

from eval import make_golden as G
from eval.eval_retrieval import END, START, choose_mode, put_in_results, ranked_paras, score
from eval.stats import bootstrap_ci, paired_diff
from src.agent.rules import CHUNKS_PATH, load_paragraphs

needs_corpus = pytest.mark.skipif(not CHUNKS_PATH.exists(), reason="run make ingest first")


def test_scores_one_gold_paragraph():
    s = score(["A", "B", "C"], ["B"])
    assert (s["recall@1"], s["recall@5"], s["mrr"]) == (0, 1, 0.5)
    assert s["ndcg@10"] == pytest.approx(1 / math.log2(3))


def test_scores_two_gold_paragraphs():
    # found at 1 and 3, by hand: dcg = 1 + 1/2, best = 1 + 1/log2(3)
    s = score(["A", "x", "B"], ["A", "B"])
    assert (s["recall@1"], s["recall@5"], s["mrr"]) == (0.5, 1, 1)
    assert s["ndcg@10"] == pytest.approx(1.5 / (1 + 1 / math.log2(3)))


def test_nothing_found():
    assert set(score(["x"] * 10, ["A"]).values()) == {0.0}
    assert score([f"x{i}" for i in range(10)] + ["A"], ["A"])["mrr"] == 0     # rank 11 is outside


def test_pieces_of_one_paragraph_count_once():
    hits = [{"para_id": p} for p in ("RBC-29-3-p2", "CF-1", "RBC-29-3", "CF-2")]
    assert ranked_paras(hits) == ["RBC-29-3", "CF-1", "CF-2"]


def test_bootstrap():
    lo, hi = bootstrap_ci([0, 1] * 50)
    # for 100 coin flips the normal interval is 0.5 +- 0.098
    assert lo == pytest.approx(0.402, abs=0.02) and hi == pytest.approx(0.598, abs=0.02)
    assert bootstrap_ci([0, 1] * 50) == (lo, hi)          # fixed seed
    assert bootstrap_ci([1, 1, 1]) == (1, 1)
    d, lo, hi = paired_diff([1, 1, 1, 0], [0, 1, 1, 0])
    assert d == 0.25 and lo <= d <= hi


def fake_rows(recall, mrr):
    return [{"scores": {"recall@5": a, "mrr": b}} for a, b in zip(recall, mrr, strict=True)]


def test_default_mode_rule():
    n = 40
    base = fake_rows([0.5] * n, [0.5] * n)
    rows = {"vector": base, "bm25": base, "hybrid": base, "hybrid_rerank": fake_rows([0.5] * n, [0.9] * n)}
    assert choose_mode(rows)[0] == "hybrid_rerank"
    rows["hybrid_rerank"] = base             # no gain: all equal, so the fastest one
    assert choose_mode(rows)[0] == "bm25"
    rows["hybrid"] = fake_rows([0.8] * n, [0.5] * n)
    assert choose_mode(rows)[0] == "hybrid"


def test_results_file_keeps_other_blocks(tmp_path):
    p = tmp_path / "results.md"
    put_in_results(f"{START}\none\n{END}", p)
    p.write_text(p.read_text() + "\n## Other\nkeep me\n")
    put_in_results(f"{START}\ntwo\n{END}", p)
    t = p.read_text()
    assert "two" in t and "one" not in t and "keep me" in t



# --- building the set

def write_review(path, **change):
    row = dict.fromkeys(G.FIELDS, "")
    row.update(id="T01", group="from_text", kind="plain", decision="accept", question="q?",
               paras="RBC-29-2", answer="a")
    row.update(change)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, G.FIELDS)
        w.writeheader()
        w.writerow(row)


@needs_corpus
def test_build_golden(tmp_path):
    review = tmp_path / "r.csv"
    write_review(review, label="citation_moved", old_paras="KFS_2024-04-15:KFS-5", old_answer="same")
    items, errors, _ = G.build(review)
    assert errors == []
    assert (items[0]["id"], items[0]["group"], items[0]["kind"]) == ("T01", "from_text", "version")
    write_review(review, paras="none", answer="")
    x = G.build(review)[0][0]
    assert x["kind"] == "unanswerable" and x["paras"] == [] and x["answer"] == G.NO_ANSWER
    write_review(review, decision="reject")
    assert G.build(review) == ([], [], 1)


@needs_corpus
def test_everyday_questions_point_to_real_paragraphs():
    paras = load_paragraphs()
    cur = {G.base_id(p): v for (p, v), c in paras.items() if c["is_current"] and not c["deleted"]}
    rows = G.everyday_rows(G.full_texts(paras), cur)     # a wrong id is a KeyError
    assert [r["id"] for r in rows] == [f"S{i:02d}" for i in range(1, 21)]
    assert [r["id"] for r in rows if r["kind"] == "unanswerable"] == ["S18", "S19", "S20"]
    assert all(r["answer"] for r in rows)


@needs_corpus
@pytest.mark.parametrize("change, msg", [
    ({"decision": ""}, "decision"), ({"paras": "RBC-999"}, "not found"), ({"paras": ""}, "no paragraph"),
    ({"question": " "}, "empty"), ({"label": "maybe"}, "label")])
def test_build_catches_mistakes(tmp_path, change, msg):
    review = tmp_path / "r.csv"
    write_review(review, **change)
    _, errors, _ = G.build(review)
    assert len(errors) == 1 and msg in errors[0]


@needs_corpus
def test_question_plan():
    import random
    paras = load_paragraphs()
    now = G.current_ids(paras)
    texts = G.full_texts(paras)
    picked = G.pick_plain(paras, G.N_PLAIN, random.Random(G.SEED))
    assert len(picked) == len(set(picked)) == 48 and set(picked) <= now
    assert picked == G.pick_plain(load_paragraphs(), G.N_PLAIN, random.Random(G.SEED))
    for old, new in G.VERSION_PAIRS:
        ver, pid = old.split(":")
        assert new in now and (pid, ver) in texts
    assert len(G.VERSION_PAIRS) + len(G.NO_ANSWER_TOPICS) + len(picked) == 80


def test_frozen_set_cannot_change_quietly(tmp_path, monkeypatch):
    p, h = tmp_path / "g.jsonl", tmp_path / "g.sha256"
    p.write_text('{"id": "D001"}\n')
    h.write_text(G.file_hash(p) + "\n")
    monkeypatch.setattr(G, "GOLDEN", p)
    monkeypatch.setattr(G, "HASH", h)
    assert G.load_golden(p) == [{"id": "D001"}]
    p.write_text('{"id": "D002"}\n')
    with pytest.raises(RuntimeError, match="hash"):
        G.load_golden(p)
