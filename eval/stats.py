# small statistics helpers, used by every evaluation script
from math import comb, sqrt

import numpy as np


def bootstrap_ci(values, n_boot=10_000, seed=42, level=0.95):
    """percentile bootstrap for a mean. values = one number per question (or per document).
    resample the questions with replacement many times and look at how much the mean moves"""
    v = np.asarray(values, dtype=float)
    if len(v) == 0:
        return None, None
    rng = np.random.default_rng(seed)
    means = v[rng.integers(0, len(v), size=(n_boot, len(v)))].mean(axis=1)
    lo, hi = np.quantile(means, [(1 - level) / 2, (1 + level) / 2])
    return float(lo), float(hi)


def paired_diff(a, b, **kw):
    """mean of a - b with its interval, both measured on the same questions in the same order"""
    d = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    return float(d.mean()), *bootstrap_ci(d, **kw)


# violations found, per document. counts = one row [tp, fp, fn] for each document, because the decisions
# inside one document are not independent, so whole documents are resampled and not single decisions

def prf(tp, fp, fn):
    """0 when there is nothing to divide by"""
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 0.0

def _f1_of_samples(counts, picks):
    tp, fp, fn = np.asarray(counts, dtype=float)[picks].sum(axis=1).T
    below = 2 * tp + fp + fn
    return np.divide(2 * tp, below, out=np.zeros_like(tp), where=below > 0)

def _picks(n, n_boot, seed):
    return np.random.default_rng(seed).integers(0, n, size=(n_boot, n))


def f1_ci(counts, n_boot=1000, seed=42, level=0.95):
    if len(counts) == 0:
        return None, None
    f = _f1_of_samples(counts, _picks(len(counts), n_boot, seed))
    lo, hi = np.quantile(f, [(1 - level) / 2, (1 + level) / 2])
    return float(lo), float(hi)

def f1_diff(a, b, n_boot=1000, seed=42, level=0.95):
    """F1 of system a minus F1 of system b on the same documents in the same order, with its interval"""
    if len(a) != len(b):
        raise ValueError("both systems need the same documents")
    picks = _picks(len(a), n_boot, seed)      # the same documents for both, that is what makes it paired
    d = _f1_of_samples(a, picks) - _f1_of_samples(b, picks)
    lo, hi = np.quantile(d, [(1 - level) / 2, (1 + level) / 2])
    return float(prf(*np.sum(a, axis=0))[2] - prf(*np.sum(b, axis=0))[2]), float(lo), float(hi)


def mcnemar(a_right, b_right):
    """exact two-sided test. returns (only a right, only b right, p). items where both are right or both
    are wrong say nothing about which system is better"""
    # int(): a numpy number would overflow in 2 ** n below
    a = int(sum(x and not y for x, y in zip(a_right, b_right, strict=True)))
    b = int(sum(y and not x for x, y in zip(a_right, b_right, strict=True)))
    n = a + b
    p = min(1.0, 2 * sum(comb(n, k) for k in range(min(a, b) + 1)) / 2 ** n)
    return a, b, p

def wilson(k, n, z=1.96):
    """interval for k of n. the bootstrap gives (1, 1) for 15 of 15, this one does not"""
    if n == 0:
        return None, None
    p, w = k / n, z * z / n
    mid = (p + w / 2) / (1 + w)
    half = z * sqrt(p * (1 - p) / n + w / (4 * n)) / (1 + w)
    return max(0.0, mid - half), min(1.0, mid + half)
