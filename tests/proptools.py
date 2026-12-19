"""Tiny property-test driver.

Every property is a plain function ``check(value)`` plus a generator ``gen(rng: random.Random) -> value``. ``run_cases`` feeds
the generator with a SEEDED ``random.Random`` (always available, fully reproducible: a failure prints the seed and the value),
and ``hypothesis_property`` additionally wraps the same pair in ``@given(st.randoms())`` when the ``hypothesis`` dev dependency
is installed, so CI explores more cases and shrinks, while the stdlib run keeps the suite meaningful without it.
"""
import random
import unittest
from typing import Callable

try:                                                  # optional dev dependency (requirements-dev.txt)
    from hypothesis import HealthCheck, given, settings
    from hypothesis import strategies as st
    HAVE_HYPOTHESIS = True
except ImportError:                                   # pragma: no cover - exercised on machines without hypothesis
    HAVE_HYPOTHESIS = False

DEFAULT_CASES = 300


def run_cases(test: unittest.TestCase, gen: Callable, check: Callable, cases: int = DEFAULT_CASES, seed: int = 20261210) -> None:
    for i in range(cases):
        case_seed = seed + i
        value = gen(random.Random(case_seed))
        try:
            check(value)
        except AssertionError as exc:
            raise AssertionError(f"property failed for seed {case_seed}: value={value!r}\n{exc}") from exc


def hypothesis_property(gen: Callable, check: Callable, max_examples: int = 200):
    """A zero-argument test function running ``check(gen(rng))`` under hypothesis (None when it is not installed)."""
    if not HAVE_HYPOTHESIS:
        return None

    @settings(max_examples=max_examples, deadline=None, suppress_health_check=list(HealthCheck))
    @given(st.randoms(use_true_random=False))
    def prop(rng):
        check(gen(rng))
    return prop
