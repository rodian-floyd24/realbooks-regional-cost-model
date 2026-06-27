"""Credibility weighting and support classification for the median estimator.

Deterministic shrinkage: a cohort's local median is blended toward a broader
prior by weight ``w = n / (n + k)``, so sparse cohorts defer to better-supported
ones instead of asserting precise numbers.
"""
from __future__ import annotations

ENGINEERING_PRIOR_K = 25
HIGH_SUPPORT = 25
MODERATE_SUPPORT = 10


def credibility_weight(n: int, k: int = ENGINEERING_PRIOR_K) -> float:
    if n <= 0:
        return 0.0
    return n / (n + k)


def classify_support(n: int) -> str:
    if n >= HIGH_SUPPORT:
        return "high"
    if n >= MODERATE_SUPPORT:
        return "moderate"
    return "sparse"


def credibility_label(weight: float) -> str:
    if weight >= 0.75:
        return "high"
    if weight >= 0.50:
        return "moderate_high"
    if weight >= 0.25:
        return "moderate"
    return "low"


def blend(local_median: float, prior_median: float, n: int, k: int = ENGINEERING_PRIOR_K) -> float:
    w = credibility_weight(n, k)
    return w * local_median + (1.0 - w) * prior_median
