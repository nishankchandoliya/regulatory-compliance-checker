# small statistics helpers, used by every evaluation script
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
