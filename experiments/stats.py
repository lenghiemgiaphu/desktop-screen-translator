"""Small, dependency-free statistics used by the experiments (all unit-tested in tests/test_experiments_stats.py).

* exact McNemar test (two-sided) for paired binary outcomes - ITEM level, so only valid if items are independent;
* seeded paired bootstrap CI for a difference of accuracies - ITEM level, same caveat;
* CLUSTER-AWARE counterparts (4.0.1): UICT items are not independent (167 items, only 65 distinct terms), so the
  primary numbers resample / permute whole TERMS: ``cluster_bootstrap_*``, ``term_sign_test``,
  ``sign_flip_permutation_test``. The item-level numbers stay as a secondary, clearly labelled column;
* Wilson interval for one proportion, exact one-sided upper bound (Clopper-Pearson);
* Holm-Bonferroni correction (family-wise error control) - we report ALL comparisons that were run;
* effect sizes: Cohen's h (proportions), discordant-pair odds ratio (b+0.5)/(c+0.5).
"""
from __future__ import annotations

import itertools
import math
import random
from typing import Dict, Hashable, List, Optional, Sequence, Tuple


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


def clopper_pearson_upper(k: int, n: int, alpha: float = 0.05) -> float:
    """One-sided exact upper bound of a proportion: the largest p for which ``k`` or fewer of ``n`` still has probability ``alpha``."""
    if not 0 <= k <= n:
        raise ValueError("need 0 <= k <= n")
    if n == 0 or k == n:
        return 1.0
    logs = [math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) for i in range(k + 1)]
    lo, hi = k / n, 1.0
    for _ in range(50):
        p = (lo + hi) / 2
        if sum(math.exp(c + i * math.log(p) + (n - i) * math.log1p(-p)) for i, c in enumerate(logs)) > alpha:
            lo = p
        else:
            hi = p
    return hi


def bootstrap_diff_ci(a: Sequence[bool], b: Sequence[bool], seed: int = 1234, reps: int = 5000,
                      alpha: float = 0.05) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """(mean difference acc(b) - acc(a), lo, hi) over paired resamples of the items."""
    n = len(a)
    if n == 0 or len(b) != n:
        return None, None, None
    rng = random.Random(seed)
    diff = [int(y) - int(x) for x, y in zip(a, b)]
    if not any(diff):                                  # A and B agree on every item: every resample is exactly 0
        return 0.0, 0.0, 0.0
    stats: List[float] = []
    for _ in range(reps):
        stats.append(sum(rng.choices(diff, k=n)) / n)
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


# ------------------------------------------------------------------------------------------ cluster-aware
def _clusters_of(n: int, clusters: Sequence[Hashable]) -> None:
    if len(clusters) != n:
        raise ValueError("one cluster label per item is required")


def cluster_table(a: Sequence[bool], b: Sequence[bool], clusters: Sequence[Hashable]) -> List[Tuple[int, int, int]]:
    """Per cluster ``(n_items, right_in_A, right_in_B)``, clusters in first-seen order."""
    if len(a) != len(b):
        raise ValueError("paired vectors must have the same length")
    _clusters_of(len(a), clusters)
    acc: Dict[Hashable, List[int]] = {}
    for x, y, c in zip(a, b, clusters):
        row = acc.setdefault(c, [0, 0, 0])
        row[0] += 1
        row[1] += int(bool(x))
        row[2] += int(bool(y))
    return [(r[0], r[1], r[2]) for r in acc.values()]


def n_clusters(clusters: Sequence[Hashable]) -> int:
    return len(set(clusters))


def cluster_bootstrap_diff_ci(a: Sequence[bool], b: Sequence[bool], clusters: Sequence[Hashable], seed: int = 1234,
                              reps: int = 5000, alpha: float = 0.05
                              ) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """(pooled difference acc(B) - acc(A), lo, hi): percentile CI from resampling whole clusters (terms) with
    replacement. The statistic is the pooled item-level difference (a ratio estimator), so a term with more items
    weighs more, exactly like in the point estimate."""
    table = cluster_table(a, b, clusters)
    if not table:
        return None, None, None
    m = len(table)
    total = sum(t[0] for t in table)
    point = sum(t[2] - t[1] for t in table) / total
    if all(t[1] == t[2] for t in table):             # A and B agree everywhere: every resample gives exactly 0
        return point, point, point
    rng = random.Random(seed)
    stats_: List[float] = []
    for _ in range(reps):
        sample = rng.choices(table, k=m)
        stats_.append(sum(t[2] - t[1] for t in sample) / sum(t[0] for t in sample))
    stats_.sort()
    lo = stats_[int((alpha / 2) * reps)]
    hi = stats_[min(reps - 1, int((1 - alpha / 2) * reps))]
    return point, lo, hi


def cluster_bootstrap_ci(x: Sequence[bool], clusters: Sequence[Hashable], seed: int = 1234, reps: int = 5000,
                         alpha: float = 0.05) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """(accuracy, lo, hi) of ONE condition with the same cluster resampling (a Wilson interval would assume iid items)."""
    _clusters_of(len(x), clusters)
    if not x:
        return None, None, None
    table = cluster_table(x, x, clusters)
    m = len(table)
    point = sum(1 for v in x if v) / len(x)
    if all(t[1] in (0, t[0]) for t in table) and len({t[1] == t[0] for t in table}) == 1:
        return point, point, point                    # every cluster is all-right or all-wrong, and all alike
    rng = random.Random(seed)
    stats_: List[float] = []
    for _ in range(reps):
        sample = rng.choices(table, k=m)
        stats_.append(sum(t[1] for t in sample) / sum(t[0] for t in sample))
    stats_.sort()
    lo = stats_[int((alpha / 2) * reps)]
    hi = stats_[min(reps - 1, int((1 - alpha / 2) * reps))]
    return point, lo, hi


def term_diffs(a: Sequence[bool], b: Sequence[bool], clusters: Sequence[Hashable]) -> List[float]:
    """Per-cluster accuracy difference acc_B - acc_A (each cluster counts once, whatever its number of items)."""
    return [(rb - ra) / n for n, ra, rb in cluster_table(a, b, clusters)]


def term_sign_test(diffs: Sequence[float]) -> Tuple[int, int, int, float]:
    """(terms where B is better, terms where A is better, ties, two-sided exact sign-test p). Ties are dropped."""
    pos = sum(1 for d in diffs if d > 1e-12)
    neg = sum(1 for d in diffs if d < -1e-12)
    return pos, neg, len(diffs) - pos - neg, mcnemar_exact(neg, pos)           # same exact binomial(n, 1/2) tail


def sign_flip_permutation_test(diffs: Sequence[float], seed: int = 1234, reps: int = 20000,
                               exact_limit: int = 16) -> float:
    """Two-sided paired permutation (sign-flip) test of H0 'mean per-term difference = 0' on the NON-ZERO per-term
    differences. Exact enumeration up to ``exact_limit`` non-zero terms, else a seeded Monte-Carlo estimate
    ``(extreme + 1) / (reps + 1)`` (never exactly 0)."""
    nz = [d for d in diffs if abs(d) > 1e-12]
    m = len(nz)
    if m == 0:
        return 1.0
    observed = abs(sum(nz))
    eps = 1e-9
    if m <= exact_limit:
        extreme = 0
        for signs in itertools.product((1, -1), repeat=m):
            if abs(sum(s * d for s, d in zip(signs, nz))) >= observed - eps:
                extreme += 1
        return extreme / (2 ** m)
    rng = random.Random(seed)
    extreme = 0
    for _ in range(reps):
        if abs(sum(d if rng.random() < 0.5 else -d for d in nz)) >= observed - eps:
            extreme += 1
    return (extreme + 1) / (reps + 1)


def design_effect(a: Sequence[bool], clusters: Sequence[Hashable]) -> Optional[float]:
    """Kish design effect from the cluster sizes only (1 + (mean size - 1) * rho is unknowable here, so this is the
    size-only effective-sample-size ratio n_terms / n_items: 1.0 = independent items, small = heavy clustering)."""
    if not a:
        return None
    return n_clusters(clusters) / len(a)


def bootstrap_mean_ci(values: Sequence[float], seed: int = 1234, reps: int = 5000,
                      alpha: float = 0.05) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """(mean, lo, hi): percentile bootstrap CI of the mean of independent per-unit values (e.g. per-image CER differences)."""
    n = len(values)
    if n == 0:
        return None, None, None
    mean = sum(values) / n
    if len(set(values)) == 1:
        return mean, mean, mean
    rng = random.Random(seed)
    means = sorted(sum(rng.choices(list(values), k=n)) / n for _ in range(reps))
    return mean, means[int((alpha / 2) * reps)], means[min(reps - 1, int((1 - alpha / 2) * reps))]


def cluster_bootstrap_mean_ci(values: Sequence[float], clusters: Sequence[Hashable], seed: int = 1234, reps: int = 5000,
                              alpha: float = 0.05) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """(mean, lo, hi) of per-unit values, resampling whole clusters (e.g. all screenshots of one application).

    With fewer than two clusters the variation between clusters is unknown, so the interval is (None, None).
    With few clusters (under about 20) a percentile interval tends to be too narrow: say so next to the number."""
    if len(values) != len(clusters):
        raise ValueError("values and clusters must have the same length")
    if not values:
        return None, None, None
    mean = sum(values) / len(values)
    groups: Dict[Hashable, List[float]] = {}
    for value, cluster in zip(values, clusters):
        groups.setdefault(cluster, []).append(value)
    if len(groups) < 2:
        return mean, None, None
    if len(set(values)) == 1:
        return mean, mean, mean
    table = [(len(g), sum(g)) for g in groups.values()]
    rng = random.Random(seed)
    means: List[float] = []
    for _ in range(reps):
        sample = rng.choices(table, k=len(table))
        means.append(sum(total for _, total in sample) / sum(n for n, _ in sample))
    means.sort()
    return mean, means[int((alpha / 2) * reps)], means[min(reps - 1, int((1 - alpha / 2) * reps))]
