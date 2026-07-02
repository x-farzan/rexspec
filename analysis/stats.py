"""Small statistics helpers used across the receipts: Wilson intervals for rates
and a bootstrap interval for mean reward. No third-party dependencies."""

from __future__ import annotations

import math
import random


def wilson(k: int, n: int, z: float = 1.96) -> tuple:
    """Wilson score interval for a binomial rate. Returns (phat, low, high)."""
    if n == 0:
        return (0.0, 0.0, 1.0)
    phat = k / n
    denom = 1 + z * z / n
    center = (phat + z * z / (2 * n)) / denom
    half = (z * math.sqrt(phat * (1 - phat) / n + z * z / (4 * n * n))) / denom
    return (phat, max(0.0, center - half), min(1.0, center + half))


def bootstrap_mean_ci(xs, iters: int = 5000, seed: int = 0,
                      alpha: float = 0.05) -> tuple:
    """Percentile bootstrap CI for the mean of `xs`. Returns (mean, low, high)."""
    xs = list(xs)
    n = len(xs)
    if n == 0:
        return (0.0, 0.0, 0.0)
    mean = sum(xs) / n
    rng = random.Random(seed)
    means = []
    for _ in range(iters):
        s = 0.0
        for _ in range(n):
            s += xs[rng.randrange(n)]
        means.append(s / n)
    means.sort()
    lo = means[int((alpha / 2) * iters)]
    hi = means[min(iters - 1, int((1 - alpha / 2) * iters))]
    return (mean, lo, hi)


def fmt_ci(triple, pct: bool = True) -> str:
    v, lo, hi = triple
    if pct:
        return f"{v*100:.1f}% [{lo*100:.1f}, {hi*100:.1f}]"
    return f"{v:.3f} [{lo:.3f}, {hi:.3f}]"
