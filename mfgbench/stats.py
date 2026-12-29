"""Frozen decision rule for paired trials. Lower is better for all latency metrics."""

from hashlib import sha256
from fractions import Fraction
from math import ceil, comb
from statistics import median

from .jsonio import integer


def pair_plan(count, seed):
    """Randomize the first order within each block of two, then reverse it."""
    integer(count, "pairs", 1, 1000)
    integer(seed, "order seed")
    labels = ("baseline", "candidate")
    for i in range(count):
        bit = sha256(f"pairs/1:{seed}:{i // 2}".encode()).digest()[0] & 1
        yield labels[::-1] if bit ^ (i % 2) else labels


def distribution(series):
    values = sorted(series)
    n = len(values)
    if not n:
        raise ValueError("no samples")
    center = median(values)
    result = dict(
        count=n,
        min=values[0],
        median=center,
        max=values[-1],
        mad=median(abs(v - center) for v in values),
    )
    if n >= 40:
        result["p95"] = values[ceil(0.95 * n) - 1]
    if n >= 200:
        result["p99"] = values[ceil(0.99 * n) - 1]
    return result


def paired(baseline, candidate):
    if not baseline or len(baseline) != len(candidate) or len(baseline) > 1000:
        raise ValueError("expected 1 to 1000 complete pairs")
    if any(type(v) is not int or v <= 0 for v in [*baseline, *candidate]):
        raise ValueError("times must be positive integer nanoseconds")
    ratios = [Fraction(c, b) for b, c in zip(baseline, candidate)]
    slower, faster = sum(r > 1 for r in ratios), sum(r < 1 for r in ratios)
    n = slower + faster
    tail = sum(comb(n, i) for i in range(min(slower, faster) + 1))
    probability = min(1, 2 * tail / (1 << n))
    typical = median(ratios)
    left, right = distribution(baseline), distribution(candidate)
    decision = "inconclusive"
    if len(ratios) >= 20 and probability <= 0.01:
        if typical * 10 >= 11 and right["median"] * 10 >= 11 * left["median"]:
            decision = "regression"
        elif typical * 10 <= 9 and right["median"] * 10 <= 9 * left["median"]:
            decision = "improvement"
    return dict(
        decision=decision,
        baseline=left,
        candidate=right,
        median_difference=right["median"] - left["median"],
        change_pct=100 * (right["median"] - left["median"]) / left["median"],
        paired_change_pct=float(100 * (typical - 1)),
        faster=faster,
        slower=slower,
        ties=len(ratios) - n,
        sign_p=probability,
    )
