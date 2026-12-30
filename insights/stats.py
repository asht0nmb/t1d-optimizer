"""Chance tests used to decide whether a difference is a pattern.

Permutation tests ask: if the labels meant nothing, how often would shuffling
them give a difference at least this large? They need no assumption about the
shape of glucose data. Definitions are in ``docs/decisions/0401``.
"""

from __future__ import annotations

from itertools import combinations
from math import comb

import numpy as np

_TIE = 1e-9
_EXACT_MAX_N = 12
_EXACT_MAX_SPLITS = 5000


def sign_flip_p(diffs, *, permutations: int, blocks=None, seed: int = 0) -> float:
    """Two-sided p for paired differences having mean zero.

    ``blocks`` labels differences that may resemble each other, such as
    neighbouring days. Each block flips as one, so a run of similar days counts
    as one piece of evidence and not several.
    """
    d = np.asarray(diffs, dtype=float)
    if d.size == 0:
        return 1.0
    if blocks is not None:
        _, index = np.unique(np.asarray(blocks), return_inverse=True)
        d = np.bincount(index, weights=d)
    observed = abs(d.sum())
    if d.size <= _EXACT_MAX_N:
        bits = (np.arange(2**d.size)[:, None] >> np.arange(d.size)) & 1
        return float(np.mean(np.abs((1 - 2 * bits) @ d) >= observed - _TIE))
    rng = np.random.default_rng(seed)
    signs = rng.integers(0, 2, size=(permutations, d.size)) * 2 - 1
    hits = int(np.sum(np.abs(signs @ d) >= observed - _TIE))
    return (hits + 1) / (permutations + 1)


def two_group_p(a, b, *, permutations: int, seed: int = 0) -> float:
    """Two-sided p for two independent groups having the same mean."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if a.size == 0 or b.size == 0:
        return 1.0
    pooled = np.concatenate([a, b])
    observed = abs(a.mean() - b.mean())
    total, n, na = pooled.sum(), pooled.size, a.size

    def gap(sum_a):
        return np.abs(sum_a / na - (total - sum_a) / (n - na))

    if comb(n, na) <= _EXACT_MAX_SPLITS:
        sums = np.array([pooled[list(c)].sum() for c in combinations(range(n), na)])
        return float(np.mean(gap(sums) >= observed - _TIE))
    rng = np.random.default_rng(seed)
    order = rng.permuted(np.tile(np.arange(n), (permutations, 1)), axis=1)[:, :na]
    hits = int(np.sum(gap(pooled[order].sum(axis=1)) >= observed - _TIE))
    return (hits + 1) / (permutations + 1)


def within_day_p(values, in_group, days, *, permutations: int, seed: int = 0) -> float:
    """Two-sided p for a group difference, shuffling labels only within a day.

    Each value has its day's mean removed first, so a day that ran high for its
    own reasons adds nothing. Days holding only one group carry no information
    about the difference and drop out.
    """
    v = np.asarray(values, dtype=float)
    g = np.asarray(in_group, dtype=bool)
    d = np.asarray(days)
    rng = np.random.default_rng(seed)
    observed, shuffled = 0.0, np.zeros(permutations)
    for day in np.unique(d):
        m = d == day
        x, k = v[m] - v[m].mean(), int(g[m].sum())
        if k == 0 or k == x.size:
            continue
        observed += x[g[m]].sum()
        order = rng.permuted(np.tile(np.arange(x.size), (permutations, 1)), axis=1)
        shuffled += x[order[:, :k]].sum(axis=1)
    hits = int(np.sum(np.abs(shuffled) >= abs(observed) - _TIE))
    return (hits + 1) / (permutations + 1)


def benjamini_hochberg(p_values) -> list[float]:
    """Adjusted p-values that account for how many patterns were checked."""
    p = np.asarray(p_values, dtype=float)
    if p.size == 0:
        return []
    order = np.argsort(p)
    ranked = p[order] * p.size / np.arange(1, p.size + 1)
    ranked = np.minimum(np.minimum.accumulate(ranked[::-1])[::-1], 1.0)
    out = np.empty_like(ranked)
    out[order] = ranked
    return out.tolist()
