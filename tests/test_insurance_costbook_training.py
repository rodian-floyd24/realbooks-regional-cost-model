from __future__ import annotations

import pandas as pd
import pytest

from realbooks_cost_model.training.insurance_costbook import (
    AUTHORITATIVE_COSTBOOK_ROLE,
    HierarchicalCostbookRegressor,
    TrainingSafetyError,
    assert_partition_disjoint,
    assign_grouped_partitions,
    evaluate_costbook_models,
    source_balanced_family_weights,
    validate_costbook_training_rows,
)


def _rows(count: int = 240) -> pd.DataFrame:
    units = ("each", "sqft", "linear_ft")
    actions = ("new_installation", "repair", "replacement")
    rows: list[dict[str, object]] = []
    for index in range(count):
        unit = units[index % len(units)]
        action = actions[index % len(actions)]
        category = f"category_{index % 12}"
        rows.append(
            {
                "source_record_id": f"record-{index}",
                "source_file_sha256": "a" * 64,
                "source_role": AUTHORITATIVE_COSTBOOK_ROLE,
                "training_eligible": True,
                "geography_precision": "unknown",
                "category_normalized": category,
                "description_normalized": f"assembly family {index}",
                "scope_id": f"scope_{index % 24}",
                "work_action": action,
                "finish_tier": ("economy", "standard", "deluxe")[index % 3],
                "material_class": f"material_{index % 8}",
                "normalized_unit": unit,
                "adjustment_semantic": "none",
                "identity_conflict_group_id": pd.NA,
                "lump_sum_cost": 50.0 + (index % 24) * 8 + (index % 5),
                "material_cost_per_unit": 25.0 + index % 10,
                "labor_cost_per_unit": 20.0 + index % 8,
                "equipment_cost_per_unit": 5.0,
                "manhours_per_unit": 0.5 + (index % 7) / 10,
                "embedded_hourly_rate": 55.0 + index % 4,
                "crew_trade": f"trade_{index % 5}",
            }
        )
    return pd.DataFrame(rows)


def test_training_role_synthetic_and_geography_firewalls() -> None:
    frame = _rows(5)
    assert len(validate_costbook_training_rows(frame)) == 5

    wrong_role = frame.copy()
    wrong_role["source_role"] = "external_benchmark_prior"
    with pytest.raises(TrainingSafetyError, match="authoritative_costbook_training_truth"):
        validate_costbook_training_rows(wrong_role)

    synthetic = frame.copy()
    synthetic["source_type"] = "synthetic"
    with pytest.raises(TrainingSafetyError, match="synthetic"):
        validate_costbook_training_rows(synthetic)

    invented_geo = frame.copy()
    invented_geo["geography_precision"] = "state"
    with pytest.raises(TrainingSafetyError, match="unknown"):
        validate_costbook_training_rows(invented_geo)

    unresolved_action = frame.copy()
    unresolved_action.loc[0, "work_action"] = "unspecified"
    with pytest.raises(TrainingSafetyError, match="unresolved work actions"):
        validate_costbook_training_rows(unresolved_action)


def test_ineligible_adjustments_and_identity_conflicts_cannot_train() -> None:
    frame = _rows(3)
    frame.loc[0, ["adjustment_semantic", "lump_sum_cost"]] = ["deduction", -5.0]
    admitted = validate_costbook_training_rows(frame)
    assert set(admitted["source_record_id"]) == {"record-1", "record-2"}

    conflicting = frame.iloc[[1]].copy()
    conflicting["identity_conflict_group_id"] = "conflict-1"
    with pytest.raises(TrainingSafetyError, match="identity-conflict"):
        validate_costbook_training_rows(conflicting)

    positive_credit = frame.iloc[[1]].copy()
    positive_credit["adjustment_semantic"] = "deduction_or_credit"
    assert validate_costbook_training_rows(
        pd.concat([positive_credit, frame.iloc[[2]]], ignore_index=True)
    )["source_record_id"].tolist() == ["record-2"]


def test_family_group_split_prevents_variant_leakage() -> None:
    frame = _rows(200)
    frame.loc[1, "category_normalized"] = frame.loc[0, "category_normalized"]
    frame.loc[0, "description_normalized"] = "window deluxe grade"
    frame.loc[1, "description_normalized"] = "window economy grade"
    split = assign_grouped_partitions(frame)
    assert split.loc[0, "evaluation_group_id"] == split.loc[1, "evaluation_group_id"]
    assert split.loc[0, "partition"] == split.loc[1, "partition"]
    assert_partition_disjoint(split)


def test_source_and_family_weighting_is_clone_invariant() -> None:
    frame = pd.DataFrame(
        [
            {"source_file_sha256": "a", "evaluation_group_id": "a1"},
            {"source_file_sha256": "a", "evaluation_group_id": "a2"},
            {"source_file_sha256": "b", "evaluation_group_id": "b1"},
        ]
    )
    weights = source_balanced_family_weights(frame)
    assert weights.groupby(frame["source_file_sha256"]).sum().to_dict() == pytest.approx(
        {"a": 0.5, "b": 0.5}
    )

    cloned = pd.concat([frame, frame.loc[[0]]], ignore_index=True)
    clone_weights = source_balanced_family_weights(cloned)
    source_mass = clone_weights.groupby(cloned["source_file_sha256"]).sum().to_dict()
    family_mass = clone_weights.groupby(
        [cloned["source_file_sha256"], cloned["evaluation_group_id"]]
    ).sum()
    assert source_mass == pytest.approx({"a": 0.5, "b": 0.5})
    assert family_mass.loc[("a", "a1")] == pytest.approx(0.25)
    assert family_mass.loc[("a", "a2")] == pytest.approx(0.25)


def test_hierarchy_and_grouped_evaluation_are_deterministic() -> None:
    frame = validate_costbook_training_rows(_rows())
    split = assign_grouped_partitions(frame)
    train = split.loc[split["partition"].eq("training")]
    model = HierarchicalCostbookRegressor().fit(
        train,
        source_balanced_family_weights(train),
    )
    prediction, levels = model.predict(split.head(8))
    assert len(prediction) == 8
    assert all(value >= 0 for value in prediction)
    assert len(levels) == 8

    first = evaluate_costbook_models(_rows())
    second = evaluate_costbook_models(_rows())
    assert first == second
    assert first["split"]["family_overlap_count"] == 0
    assert first["controls"]["synthetic_rows"] == 0
    assert first["controls"]["geographic_features"] == []
    segments = first["models"]["costbook_deterministic_hierarchy"]["segmented_metrics"]
    assert set(segments) == {
        "scope",
        "work_action",
        "unit",
        "cost_range",
        "source",
        "duplicate_conflict_status",
        "reporting_eligibility",
    }
    assert "identity_conflict" not in segments["duplicate_conflict_status"]
    assert first["models"]["frozen_positive_billing_estimator"]["status"] == (
        "not_scientifically_comparable"
    )


def test_string_extension_missing_values_are_model_safe() -> None:
    frame = _rows().astype(
        {
            "category_normalized": "string",
            "description_normalized": "string",
            "crew_trade": "string",
        }
    )
    frame.loc[0, "crew_trade"] = pd.NA
    frame.loc[1, "embedded_hourly_rate"] = pd.NA

    result = evaluate_costbook_models(frame)

    assert result["models"]["costbook_interpretable_ridge"]["metrics"]["n"] > 0
