"""Provenance enforcement tests (Invariant 9 — honest cost-role labeling)."""

from __future__ import annotations

import pandas as pd
import pytest

from realbooks_cost_model.data.provenance import (
    MAX_NON_REALBOOKS_CREDIBILITY_WEIGHT,
    CostRole,
    DataProvenance,
    SourceType,
    stamp_frame,
    validate_cost_frame_provenance,
    validate_provenance_rules,
)


def test_only_realbooks_transactions_may_be_ground_truth():
    DataProvenance(
        source_type=SourceType.REALBOOKS_TRANSACTION,
        cost_role=CostRole.GROUND_TRUTH_LABEL,
        credibility_weight=1.0,
    )
    for source in (
        SourceType.PERMIT_VALUATION,
        SourceType.PUBLIC_PROCUREMENT_AWARD,
        SourceType.PUBLIC_COST_GUIDE,
        SourceType.MANUAL_QUOTE_RANGE,
    ):
        with pytest.raises(ValueError, match="ground_truth_label"):
            DataProvenance(
                source_type=source,
                cost_role=CostRole.GROUND_TRUTH_LABEL,
                credibility_weight=0.3,
            )


def test_context_sources_must_be_context_features():
    for source in (
        SourceType.PARCEL_CONTEXT,
        SourceType.CENSUS_CONTEXT,
        SourceType.FLOOD_CONTEXT,
        SourceType.SUPPLIER_CONTEXT,
        SourceType.MACRO_CONTEXT,
    ):
        DataProvenance(
            source_type=source, cost_role=CostRole.CONTEXT_FEATURE, credibility_weight=0.0
        )
        with pytest.raises(ValueError, match="context_feature"):
            DataProvenance(
                source_type=source, cost_role=CostRole.WEAK_COST_LABEL, credibility_weight=0.1
            )


def test_weak_labels_carry_strictly_lower_weight_than_realbooks():
    permit = DataProvenance(
        source_type=SourceType.PERMIT_VALUATION,
        cost_role=CostRole.WEAK_COST_LABEL,
        credibility_weight=MAX_NON_REALBOOKS_CREDIBILITY_WEIGHT,
    )
    realbooks = DataProvenance(
        source_type=SourceType.REALBOOKS_TRANSACTION,
        cost_role=CostRole.GROUND_TRUTH_LABEL,
        credibility_weight=1.0,
    )
    assert permit.credibility_weight < realbooks.credibility_weight
    with pytest.raises(ValueError, match="capped"):
        DataProvenance(
            source_type=SourceType.PERMIT_VALUATION,
            cost_role=CostRole.WEAK_COST_LABEL,
            credibility_weight=0.9,
        )


def test_context_rows_may_never_populate_the_target_variable():
    frame = pd.DataFrame(
        {
            "amount": [1000.0, None],
            "source_type": ["realbooks_transaction", "parcel_context"],
            "cost_role": ["ground_truth_label", "context_feature"],
        }
    )
    assert validate_cost_frame_provenance(frame) == []

    bad = frame.copy()
    bad.loc[1, "amount"] = 250.0  # context row carrying a cost target
    with pytest.raises(ValueError, match="populate the target"):
        validate_cost_frame_provenance(bad)


def test_unstamped_frames_are_rejected():
    with pytest.raises(ValueError, match="provenance columns"):
        validate_cost_frame_provenance(pd.DataFrame({"amount": [1.0]}))


def test_stamp_frame_round_trips_through_validation():
    provenance = DataProvenance(
        source_type=SourceType.PERMIT_VALUATION,
        cost_role=CostRole.WEAK_COST_LABEL,
        source_name="Sarasota County permits",
        geography_precision="parcel",
        credibility_weight=0.3,
    )
    stamped = stamp_frame(pd.DataFrame({"amount": [5000.0, 7500.0]}), provenance)
    assert set(stamped["source_type"]) == {"permit_valuation"}
    assert set(stamped["credibility_weight"]) == {0.3}
    assert validate_cost_frame_provenance(stamped) == []


def test_geography_precision_vocabulary_enforced():
    with pytest.raises(ValueError, match="geography_precision"):
        DataProvenance(
            source_type=SourceType.CENSUS_CONTEXT,
            cost_role=CostRole.CONTEXT_FEATURE,
            geography_precision="galaxy",
            credibility_weight=0.0,
        )


def test_string_inputs_validate_like_enums():
    validate_provenance_rules(
        source_type="realbooks_transaction", cost_role="ground_truth_label"
    )
    with pytest.raises(ValueError):
        validate_provenance_rules(source_type="flood_context", cost_role="weak_cost_label")
