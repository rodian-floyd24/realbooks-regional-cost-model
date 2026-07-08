"""Guardrails: geography stays unpromoted until multi-metro evidence exists.

Policy (docs/MODEL_CARD.md, geo/promotion_policy.py): no zone vocabulary may
carry a pricing-validated status, and none may leave provisional/experimental
standing, until >= 2 distinct metros each hold >= 100 real observed
transactions AND the statistical promotion bar clears AND a human signs off.
These tests enforce the machine-checkable parts.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from realbooks_cost_model.geo import promotion_policy as pp
from realbooks_cost_model.geo import zone_registry as zr

CLEANED_CSV = Path("data/processed/k5_2023_historical_transactions_cleaned.csv")

# Statuses a geographic pricing zone may hold while unpromoted. There is
# deliberately no "validated" member; adding one requires changing this test.
UNPROMOTED_ZONE_STATUSES = {"experimental", "provisional", "diagnostic_only"}
FORBIDDEN_STATUS_WORDS = ("validated", "promoted", "production", "canonical")


def test_thresholds_are_strengthen_only() -> None:
    assert pp.MIN_DISTINCT_METROS >= 2
    assert pp.MIN_REAL_ROWS_PER_METRO >= 100


def test_no_pricing_validated_status_exists_in_vocabulary() -> None:
    for status in zr.ZONE_STATUSES | zr.VALIDATION_STATUSES:
        for word in FORBIDDEN_STATUS_WORDS:
            # "administrative_only"/"conservative_baseline" are fine; a status
            # that *claims* pricing validation is not.
            assert not status.startswith(word), (
                f"Status {status!r} looks like a pricing-validation claim; "
                "the controlled vocabulary must not contain one until the "
                "multi-metro precondition and promotion bar are met."
            )


def test_all_geographic_zones_remain_unpromoted() -> None:
    for entry in zr.ZONE_REGISTRY:
        if entry.is_geographic_pricing_zone:
            assert entry.status in UNPROMOTED_ZONE_STATUSES, entry.registry_id
            assert entry.validation_status in {"not_validated", "experimental"}, entry.registry_id
            assert not entry.canonical_for_pricing, entry.registry_id


def test_only_canonical_entry_is_the_non_geographic_baseline() -> None:
    canonical = [e for e in zr.ZONE_REGISTRY if e.canonical_for_pricing]
    assert len(canonical) == 1
    assert not canonical[0].is_geographic_pricing_zone


@pytest.mark.skipif(not CLEANED_CSV.exists(), reason="private cleaned CSV not present")
def test_current_data_does_not_meet_multi_metro_precondition() -> None:
    """If this ever fails, the data changed: re-run the promotion analysis
    instead of editing the policy constants."""
    df = pd.read_csv(CLEANED_CSV)
    assert not pp.multi_metro_evidence_met(df), (
        "Multi-metro evidence precondition now holds — do NOT auto-promote; "
        "run the statistical promotion bar (docs/EVALUATION_PROTOCOL.md) and "
        "obtain human review, then update the zone registry deliberately."
    )


def test_synthetic_and_seed_rows_never_count_toward_metro_evidence() -> None:
    df = pd.DataFrame(
        {
            "metro_area": ["Orlando"] * 200 + ["Tampa"] * 200 + ["Miami"] * 200,
            "source_type": ["synthetic"] * 200 + ["seed"] * 200 + ["live_transaction"] * 200,
        }
    )
    counts = pp.qualified_metro_support(df)
    assert list(counts.index) == ["Miami"]
    assert not pp.multi_metro_evidence_met(df)
