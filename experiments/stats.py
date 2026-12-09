"""Small, dependency-free statistics used by the experiments (all unit-tested in tests/test_experiments_stats.py).

* exact McNemar test (two-sided) for paired binary outcomes;
* seeded paired bootstrap CI for a difference of accuracies;
* Wilson interval for one proportion;
* Holm-Bonferroni correction (family-wise error control) - we report ALL comparisons that were run;
* effect sizes: Cohen's h (proportions), discordant-pair odds ratio (b+0.5)/(c+0.5).
"""
from __future__ import annotations

import math
import random
from typing import List, Optional, Sequence, Tuple


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value. ``b``/``c`` = discordant pairs (A right & B wrong / A wrong & B right)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / (2 ** n)
    return min(1.0, 2.0 * tail)


def paired_counts(a: Sequence[bool], b: Sequence[bool]) -> Tuple[int, int, int, int]:
    """(both right, only A right, only B right, both wrong)."""
    if len(a) != len(b):
        raise ValueError("paired vectors must have the same length")
    both = sum(1 for x, y in zip(a, b) if x and y)
    only_a = sum(1 for x, y in zip(a, b) if x and not y)
    only_b = sum(1 for x, y in zip(a, b) if y and not x)
    return both, only_a, only_b, len(a) - both - only_a - only_b


def wilson(k: int, n: int, z: float = 1.959964) -> Tuple[Optional[float], Optional[float]]:
    if n == 0:
        return None, None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def bootstrap_diff_ci(a: Sequence[bool], b: Sequence[bool], seed: int = 1234, reps: int = 5000,
                      alpha: float = 0.05) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """(mean difference acc(b) - acc(a), lo, hi) over paired resamples of the items."""
    n = len(a)
    if n == 0 or len(b) != n:
        return None, None, None
    rng = random.Random(seed)
    diff = [int(y) - int(x) for x, y in zip(a, b)]
    stats: List[float] = []
    for _ in range(reps):
        stats.append(sum(diff[rng.randrange(n)] for _ in range(n)) / n)
    stats.sort()
    lo = stats[int((alpha / 2) * reps)]
    hi = stats[min(reps - 1, int((1 - alpha / 2) * reps))]
    return sum(diff) / n, lo, hi


def holm(pvalues: Sequence[float]) -> List[float]:
    """Holm-adjusted p-values in the original order."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted


def cohens_h(p1: float, p2: float) -> float:
    return 2 * math.asin(math.sqrt(p2)) - 2 * math.asin(math.sqrt(p1))


def discordant_odds_ratio(only_a: int, only_b: int) -> float:
    """Odds that B is right where they disagree, with a 0.5 continuity correction."""
    return (only_b + 0.5) / (only_a + 0.5)
