"""Cross-encoder reranker: reads query and passage together and gives one relevance score

Much slower than a vector lookup (one model pass per pair), so it only sees the top 20
of the hybrid list and keeps the best 5
"""
from src.config import settings

cfg = settings["retrieval"]
_model = None


def get_model():
    global _model
    if _model is None:
        from sentence_transformers import CrossEncoder
        _model = CrossEncoder(cfg["rerank_model"], revision=cfg["rerank_revision"], device="cpu",
                              max_length=cfg["max_tokens"])
    return _model


def rerank(query, hits, k):
    """hits: list of dicts with a "passage" key. returns the best k, each with "rerank_score" added"""
    if not hits:
        return []
    scores = get_model().predict([(query, h["passage"]) for h in hits], batch_size=8)
    for h, s in zip(hits, scores, strict=True):
        h["rerank_score"] = float(s)
    return sorted(hits, key=lambda h: -h["rerank_score"])[:k]
