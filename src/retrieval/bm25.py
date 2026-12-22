"""Keyword search with real BM25 (rank_bm25, Okapi variant)

The index is built only over the chunks that pass the filter (current, not deleted), so old
versions never get a score. Building it takes well under a second for our corpus, so we build
it in memory on first use and keep it for the process
"""
import re

from rank_bm25 import BM25Okapi

# small stopword list. we keep "not", "no", "without", "less", "more": they change legal meaning
STOP = set("""a an the of to in on for by with and or as at be is are was were been this that these those
it its from such any all shall may which who whom whose under than into upon also other per""".split())

# 29(3), 11(1)(a), 9(3) first, then words that may have hyphens like cooling-off, e-mail
TOKEN = re.compile(r"\d+(?:\([0-9a-z]+\))+|[a-z0-9]+(?:-[a-z0-9]+)*")


def stem(w):
    # very light plural strip, enough for loans/loan, charges/charge. no library needed
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def tokenize(text):
    text = text.lower().replace("\u2013", "-").replace("\u2014", "-")
    out = []
    for t in TOKEN.findall(text):
        if t in STOP:
            continue
        if "(" in t:          # 29(3)(a) -> also 29(3) and 29, so "para 29" and "29(3)" both match
            out.append(t)
            base = t.split("(")[0]
            out.append(base)
            if t.count("(") > 1:
                out.append(t[:t.index(")") + 1])
            continue
        if "-" in t:          # keep the joined word and its parts: cooling-off, cooling, off
            out.append(t.replace("-", ""))
            out += [stem(p) for p in t.split("-") if p not in STOP]
            continue
        out.append(stem(t))
    return out


class BM25Index:
    def __init__(self, chunks, texts):
        self.chunks = chunks
        self.bm25 = BM25Okapi([tokenize(t) for t in texts])

    def search(self, query, k):
        q = tokenize(query)
        if not q:
            return []
        scores = self.bm25.get_scores(q)
        order = sorted(range(len(scores)), key=lambda i: -scores[i])[:k]
        return [(self.chunks[i], float(scores[i])) for i in order if scores[i] > 0]
