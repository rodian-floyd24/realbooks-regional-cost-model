"""Binding geography promotion policy: multi-metro evidence required.

No zone vocabulary may be promoted beyond ``provisional`` / ``experimental``
— and no geography may be described as a validated pricing zone — until the
*multi-metro evidence precondition* below holds AND the segment clears the
statistical promotion bar in ``docs/EVALUATION_PROTOCOL.md`` AND a human
reviews the result. This module encodes only the data precondition; the
statistical bar lives in ``evaluation/statistical_validation.py``.

Precondition: at least ``MIN_DISTINCT_METROS`` distinct metro areas, each
with at least ``MIN_REAL_ROWS_PER_METRO`` real observed transactions
(seed/synthetic rows never count — same exclusion as
``pricing.geographic_support.exclude_non_observed_sources``).

Thresholds are strengthen-only engineering constants (see
``tests/test_geography_promotion_policy.py``): they may be raised with
evidence, never lowered to let a promotion through.
"""

from __future__ import annotations

import pandas as pd

from realbooks_cost_model.pricing.geographic_support import exclude_non_observed_sources

MIN_DISTINCT_METROS = 2
MIN_REAL_ROWS_PER_METRO = 100

METRO_COLUMN = "metro_area"


def qualified_metro_support(df: pd.DataFrame) -> pd.Series:
    """Real observed transaction counts per metro, largest first."""
    observed = exclude_non_observed_sources(df)
    metro = observed[METRO_COLUMN].fillna("").astype(str).str.strip()
    counts = observed[metro != ""].groupby(metro[metro != ""]).size()
    return counts.sort_values(ascending=False)


def multi_metro_evidence_met(df: pd.DataFrame) -> bool:
    """True only when >= MIN_DISTINCT_METROS metros each carry
    >= MIN_REAL_ROWS_PER_METRO real observed transactions."""
    counts = qualified_metro_support(df)
    return int((counts >= MIN_REAL_ROWS_PER_METRO).sum()) >= MIN_DISTINCT_METROS
