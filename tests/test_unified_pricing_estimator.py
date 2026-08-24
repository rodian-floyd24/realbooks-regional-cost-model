from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys

import pandas as pd
import pytest

from realbooks_cost_model.pricing.unified_serving import (
    UnifiedPricingRequest,
    UnifiedPricingServingAdapter,
)
from realbooks_cost_model.training.unified_pricing import (
    HEAD_EVALUATION_REPORT_VERSION,
    PARTITION_TARGET_KINDS,
    UnifiedPricingEstimator,
    UnifiedPricingSafetyError,
    artifact_json,
    disposition_ledger_logical_sha256,
    assert_no_family_leakage,
    assign_leakage_safe_partitions,
    audit_source_split_overlap,
    build_release_training_controls,
    govern_canonical_evidence,
    head_evaluation_summary_frame,
    render_head_evaluation_markdown,
    source_family_credibility_weights,
    train_and_evaluate_unified_estimator,
)


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def _row(
    index: int,
    *,
    source_system: str = "insurance_2026_q2",
    source_role: str = "authoritative_costbook_training_truth",
    estimator_use: str = "supervised_target",
    partition: str = "base_unit_cost",
    target_kind: str = "unit_cost",
    unit: str = "sf",
    target_value: float | None = None,
) -> dict[str, object]:
    scope_id = f"scope_{index % 12}"
    return {
        "contract_version": "canonical-pricing-evidence.v1",
        "evidence_record_id": f"evidence-{source_system}-{partition}-{index}",
        "source_record_id": f"source-{source_system}-{index}",
        "source_system": source_system,
        "source_version": f"{source_system}.v1",
        "source_role": source_role,
        "authority": "RealBooks_Aaron" if "insurance" in source_system else "RealBooks",
        "financial_stage": "costbook_price",
        "target_kind": target_kind,
        "target_value": target_value if target_value is not None else 25.0 + index % 17,
        "price_adjustment_status": (
            "cpi_adjusted_approved"
            if estimator_use == "prior_anchor"
            else "not_applicable_current_costbook"
        ),
        "price_adjustment_version": (
            "test-cpi-adjustment.v1"
            if estimator_use == "prior_anchor"
            else "not_applicable"
        ),
        "scope_bridge_status": "not_established",
        "scope_bridge_version": "",
        "scope_bridge_method": "",
        "currency": "USD",
        "scope_id": scope_id,
        "scope_namespace": source_system,
        "scope_catalog_version": f"{source_system}.v1",
        "source_scope_key": f"{source_system}:{scope_id}",
        "canonical_scope_key": "",
        "native_scope_status": "approved",
        "category_normalized": f"category_{index % 5}",
        "description_normalized": f"family {index}",
        "work_action": ("repair", "replacement", "new_installation")[index % 3],
        "adjustment_semantic": "none",
        "raw_unit": unit,
        "normalized_unit": unit,
        "quantity": 1,
        "finish_tier": ("economy", "standard", "premium")[index % 3],
        "material_class": f"material_{index % 4}",
        "crew_code": f"crew_{index % 7}",
        "crew_trade": f"trade_{index % 5}",
        "country": "US",
        "state": "",
        "county": "",
        "zip_code": "",
        "metro_area": "",
        "region_id": "",
        "geography_precision": "unknown",
        "eligible_for_geographic_effect": False,
        "evidence_family_id": f"family-{source_system}-{partition}-{index}",
        "leakage_group_id": f"leakage-{source_system}-{partition}-{index}",
        "identity_conflict_group_id": "",
        "estimator_use": estimator_use,
        "training_eligible": estimator_use == "supervised_target",
        "evaluation_eligible": estimator_use == "supervised_target",
        "estimator_eligible": True,
        "compatibility_status": "compatible",
        "compatibility_partition": partition,
        "reason_codes": "",
        "effective_period": "2026-Q2",
        "source_artifact_sha256": (
            "a" * 64 if source_system == "insurance_2026_q2" else "b" * 64
        ),
        "upstream_source_artifact_sha256": "",
        "source_locator": "governed-test-fixture",
        "raw_disposition": "admitted",
    }


def _multi_source_frame() -> pd.DataFrame:
    rows = [_row(index) for index in range(140)]
    rows.extend(
        _row(
            index,
            source_system="faster_freedom",
            source_role="static_catalog_prior",
            estimator_use="prior_anchor",
            target_value=30 + index,
        )
        for index in range(20)
    )
    rows.extend(
        _row(
            index,
            source_system="k5_realbooks",
            source_role="first_party_historical_billing_record",
            estimator_use="supervised_target",
            partition="historical_transaction_total",
            target_kind="transaction_total",
            unit="transaction",
            target_value=100 + index * 3,
        )
        for index in range(140)
    )
    rows.extend(
        _row(
            index,
            source_system="k5_realbooks",
            source_role="first_party_historical_billing_record",
            estimator_use="supervised_target",
            partition="historical_line_item_total",
            target_kind="line_item_total",
            unit="line_item",
            target_value=40 + index * 2,
        )
        for index in range(60)
    )
    return pd.DataFrame(rows)


def test_governance_retains_every_row_with_deterministic_exclusions() -> None:
    rows = [_row(0), _row(1), _row(2)]
    rows[0]["source_system"] = "synthetic_generator"
    rows[1]["normalized_unit"] = ""
    rows[2]["identity_conflict_group_id"] = "conflict-1"
    admission = govern_canonical_evidence(pd.DataFrame(rows))

    assert admission.admitted.empty
    assert len(admission.dispositions) == 3
    reasons = admission.dispositions.set_index("evidence_record_id")[
        "governed_reason_codes"
    ]
    assert "synthetic_evidence_forbidden" in reasons.iloc[0]
    assert "missing_normalized_unit" in reasons.iloc[1]
    assert "unresolved_identity_conflict" in reasons.iloc[2]


def test_contract_and_target_partition_mismatches_fail_closed() -> None:
    mismatch = _row(0, partition="base_unit_cost", target_kind="transaction_total")
    admission = govern_canonical_evidence(pd.DataFrame([mismatch]))
    assert admission.admitted.empty
    assert "target_partition_mismatch" in admission.dispositions.loc[
        0, "governed_reason_codes"
    ]

    missing = pd.DataFrame([_row(1)]).drop(columns=["compatibility_partition"])
    with pytest.raises(UnifiedPricingSafetyError, match="missing columns"):
        govern_canonical_evidence(missing)

    stale_prior = _row(
        2,
        source_system="faster_freedom",
        source_role="static_catalog_prior",
        estimator_use="prior_anchor",
    )
    stale_prior["price_adjustment_status"] = "missing"
    stale_prior["native_scope_status"] = "missing"
    stale = govern_canonical_evidence(pd.DataFrame([stale_prior]))
    assert stale.admitted.empty
    assert "prior_anchor_price_adjustment_not_approved" in stale.dispositions.loc[
        0, "governed_reason_codes"
    ]
    assert "prior_anchor_native_scope_not_approved" in stale.dispositions.loc[
        0, "governed_reason_codes"
    ]

    positive_credit = _row(3, target_value=25)
    positive_credit["adjustment_semantic"] = "credit"
    credit = govern_canonical_evidence(pd.DataFrame([positive_credit]))
    assert credit.admitted.empty
    assert "adjustment_forbidden_from_positive_base_cost" in credit.dispositions.loc[
        0, "governed_reason_codes"
    ]

    adjustment = _row(
        30,
        partition="adjustment_unit_cost",
        target_kind="adjustment_unit_cost",
        target_value=-25,
    )
    adjustment["adjustment_semantic"] = "credit"
    adjustment_admission = govern_canonical_evidence(pd.DataFrame([adjustment]))
    assert adjustment_admission.dispositions.loc[0, "governed_disposition"] == "admitted"
    assert adjustment_admission.admitted.loc[0, "target_value"] == -25

    combined = pd.concat(
        [_multi_source_frame(), pd.DataFrame([adjustment])], ignore_index=True
    )
    adjustment_result = train_and_evaluate_unified_estimator(combined)
    assert "adjustment_unit_cost" not in adjustment_result.estimator.heads
    assert adjustment_result.estimator.head_status["adjustment_unit_cost"]["status"] == (
        "insufficient_support"
    )

    k5_unit_cost = _row(
        4,
        source_system="k5",
        source_role="first_party_historical_billing_record",
    )
    k5_guard = govern_canonical_evidence(pd.DataFrame([k5_unit_cost]))
    assert "k5_non_native_target_forbidden" in k5_guard.dispositions.loc[
        0, "governed_reason_codes"
    ]

    unresolved_realbooks = _row(
        5,
        source_system="realbooks",
        source_role="system_allowance",
        estimator_use="calibration_target",
        partition="system_allowance_calibration",
        target_kind="system_allowance",
        unit="each",
    )
    unresolved_realbooks["scope_bridge_status"] = "unresolved"
    unresolved_realbooks["financial_stage"] = "system_allowance"
    realbooks_guard = govern_canonical_evidence(pd.DataFrame([unresolved_realbooks]))
    assert "realbooks_governed_scope_mapping_required" in realbooks_guard.dispositions.loc[
        0, "governed_reason_codes"
    ]


def test_source_family_weighting_prevents_volume_domination_and_cloning() -> None:
    frame = pd.DataFrame(
        [
            {
                "source_system": "supervised",
                "evidence_family_id": "s1",
                "estimator_use": "supervised_target",
                "compatibility_partition": "base_unit_cost",
            },
            {
                "source_system": "supervised",
                "evidence_family_id": "s2",
                "estimator_use": "supervised_target",
                "compatibility_partition": "base_unit_cost",
            },
            {
                "source_system": "prior",
                "evidence_family_id": "p1",
                "estimator_use": "prior_anchor",
                "compatibility_partition": "base_unit_cost",
            },
        ]
    )
    weights = source_family_credibility_weights(frame)
    source_mass = weights.groupby(frame["source_system"]).sum().to_dict()
    assert source_mass == pytest.approx({"supervised": 0.8, "prior": 0.2})

    cloned = pd.concat([frame, frame.iloc[[0]], frame.iloc[[0]]], ignore_index=True)
    cloned_weights = source_family_credibility_weights(cloned)
    cloned_source_mass = cloned_weights.groupby(cloned["source_system"]).sum().to_dict()
    cloned_family_mass = cloned_weights.groupby(
        [cloned["source_system"], cloned["evidence_family_id"]]
    ).sum()
    assert cloned_source_mass == pytest.approx(source_mass)
    assert cloned_family_mass.loc[("supervised", "s1")] == pytest.approx(0.4)
    assert cloned_family_mass.loc[("supervised", "s2")] == pytest.approx(0.4)


def test_cross_source_family_split_is_deterministic_and_leakage_safe() -> None:
    frame = _multi_source_frame()
    frame.loc[140, "leakage_group_id"] = frame.loc[0, "leakage_group_id"]
    frame.loc[140, "evidence_family_id"] = frame.loc[0, "evidence_family_id"]
    admitted = govern_canonical_evidence(frame).admitted
    first = assign_leakage_safe_partitions(admitted)
    second = assign_leakage_safe_partitions(admitted)
    assert first["model_partition"].tolist() == second["model_partition"].tolist()
    assert first.loc[0, "model_partition"] == first.loc[140, "model_partition"]
    assert_no_family_leakage(first)


def test_source_overlap_audit_enforces_source_specific_split_semantics() -> None:
    insurance = pd.DataFrame(
        {
            "source_system": ["insurance_2026_q2", "insurance_2026_q2"],
            "evidence_family_id": ["assembly-1", "assembly-1"],
            "leakage_group_id": ["assembly-a", "assembly-b"],
            "model_partition": ["training", "evaluation"],
        }
    )
    with pytest.raises(UnifiedPricingSafetyError, match="governed evidence families"):
        audit_source_split_overlap(insurance)

    faster_freedom = insurance.assign(
        source_system="faster_freedom", evidence_family_id="scope-family-1"
    )
    with pytest.raises(UnifiedPricingSafetyError, match="governed evidence families"):
        audit_source_split_overlap(faster_freedom)

    k5 = insurance.assign(
        source_system="k5", evidence_family_id="category-family-1"
    )
    k5_audit = audit_source_split_overlap(k5)["k5"]
    assert k5_audit["weighting_family_partition_overlap_count"] == 1
    assert k5_audit["leakage_group_partition_overlap_count"] == 0
    assert k5_audit["split_key_semantic"] == "property_id"
    assert "property_id-derived" in k5_audit["explanation"]

    realbooks = insurance.assign(
        source_system="realbooks", evidence_family_id="scope-family-1"
    )
    realbooks_audit = audit_source_split_overlap(realbooks)["realbooks"]
    assert realbooks_audit["weighting_family_partition_overlap_count"] == 1
    assert realbooks_audit["leakage_group_partition_overlap_count"] == 0
    assert realbooks_audit["split_key_semantic"] == (
        "project_uid_or_governed_property_identity"
    )


def test_head_support_uses_independent_leakage_groups_not_weighting_families() -> None:
    rows = [
        _row(
            index,
            source_system="k5",
            source_role="first_party_historical_billing_record",
            partition="historical_line_item_total",
            target_kind="line_item_total",
            unit="line_item",
            target_value=50 + index,
        )
        for index in range(12)
    ]
    for index, row in enumerate(rows):
        row["evidence_family_id"] = "one-governed-category-family"
        row["leakage_group_id"] = f"k5-property-{index % 6}"
    estimator = UnifiedPricingEstimator().fit_admitted(
        govern_canonical_evidence(pd.DataFrame(rows)).admitted
    )
    status = estimator.head_status["historical_line_item_total"]
    assert status["status"] == "trained"
    assert status["family_count"] == 1
    assert status["leakage_group_count"] == 6
    head = estimator.heads["historical_line_item_total"]
    assert head.fit_family_count == 1
    assert head.fit_leakage_group_count == 6

    one_group = pd.DataFrame([rows[0], rows[6]])
    one_group["leakage_group_id"] = "one-property"
    line_item_admitted = govern_canonical_evidence(one_group).admitted
    base_admitted = govern_canonical_evidence(
        pd.DataFrame([_row(100), _row(101)])
    ).admitted
    blocked = UnifiedPricingEstimator().fit_admitted(
        pd.concat(
            [line_item_admitted, base_admitted],
            ignore_index=True,
        )
    )
    assert blocked.head_status["historical_line_item_total"]["status"] == (
        "insufficient_support"
    )


def test_equal_raw_scope_ids_do_not_pool_without_an_approved_canonical_bridge() -> None:
    insurance = _row(0, target_value=10)
    prior = _row(
        0,
        source_system="faster_freedom",
        source_role="static_catalog_prior",
        estimator_use="prior_anchor",
        target_value=100,
    )
    admitted = govern_canonical_evidence(pd.DataFrame([insurance, prior])).admitted
    estimator = UnifiedPricingEstimator().fit_admitted(admitted)

    prediction = estimator.predict(pd.DataFrame([insurance, prior]))
    assert prediction["prediction"].tolist() == [10.0, 100.0]
    assert prediction["fallback_level"].tolist() == [
        "scope_action_unit_tier_material",
        "scope_action_unit_tier_material",
    ]

    broad_requests = pd.DataFrame(
        [
            {
                "compatibility_partition": "base_unit_cost",
                "target_kind": "unit_cost",
                "normalized_unit": "sf",
                "scope_namespace": "insurance_2026_q2",
                "source_system": "insurance_2026_q2",
                    "work_action": "repair",
            },
            {
                "compatibility_partition": "base_unit_cost",
                "target_kind": "unit_cost",
                "normalized_unit": "sf",
                "scope_namespace": "faster_freedom",
                "source_system": "faster_freedom",
                    "work_action": "repair",
            },
        ]
    )
    broad = estimator.predict(broad_requests)
    assert broad["prediction"].tolist() == [10.0, 100.0]
    assert broad["fallback_level"].tolist() == [
        "namespace_action_unit",
        "namespace_action_unit",
    ]


def test_crew_rate_head_conditions_on_preserved_crew_identity_only_at_top_level() -> None:
    crew_a = _row(
        0,
        partition="crew_hourly_rate",
        target_kind="embedded_crew_rate",
        target_value=45,
    )
    crew_b = _row(
        12,
        partition="crew_hourly_rate",
        target_kind="embedded_crew_rate",
        target_value=85,
    )
    crew_a.update(crew_code="FC1", crew_trade="Flooring crew")
    crew_b.update(crew_code="PC1", crew_trade="Painting crew")
    frame = pd.DataFrame([crew_a, crew_b, _row(100), _row(101)])
    admitted = govern_canonical_evidence(frame).admitted
    estimator = UnifiedPricingEstimator().fit_admitted(admitted)

    crew_rows = admitted.loc[
        admitted["compatibility_partition"].eq("crew_hourly_rate")
    ]
    predictions = estimator.predict(crew_rows)
    assert predictions["prediction"].tolist() == [45.0, 85.0]
    assert predictions["fallback_level"].tolist() == [
        "crew_scope_action_unit_tier_material",
        "crew_scope_action_unit_tier_material",
    ]

    without_crew = crew_rows.iloc[[0]].copy()
    without_crew[["crew_code", "crew_trade"]] = ""
    broader = estimator.predict(without_crew).iloc[0]
    assert broader.fallback_level == "scope_action_unit_tier_material"

    artifact = estimator.to_artifact(evidence_frame_sha256="e" * 64)
    crew_features = artifact["head_prediction_features"]["crew_hourly_rate"]
    base_features = artifact["head_prediction_features"]["base_unit_cost"]
    assert {"crew_code", "crew_trade"}.issubset(crew_features)
    assert {"crew_code", "crew_trade"}.isdisjoint(base_features)
    assert artifact["heads"]["crew_hourly_rate"]["lookup_levels"][0]["name"] == (
        "crew_scope_action_unit_tier_material"
    )
    restored = UnifiedPricingEstimator.from_artifact(artifact)
    assert restored.predict(crew_rows)["prediction"].tolist() == [45.0, 85.0]

    served = UnifiedPricingServingAdapter.for_internal_research(artifact).estimate(
        UnifiedPricingRequest(
            compatibility_partition="crew_hourly_rate",
            target_kind="embedded_crew_rate",
            normalized_unit="sf",
            quantity=1,
            source_scope_key=crew_a["source_scope_key"],
            scope_namespace=crew_a["scope_namespace"],
            source_system="insurance_2026_q2",
            category_normalized=crew_a["category_normalized"],
            crew_code="FC1",
            crew_trade="Flooring crew",
        )
    )
    assert served.abstention_reason == (
        "quantity_extension_not_defined_for_crew_hourly_rate"
    )
    assert served.lineage["crew_conditioning"] == {
        "crew_code": "FC1",
        "crew_trade": "Flooring crew",
        "requested": True,
        "applied_by_fallback": False,
    }
    assert {"crew_code", "crew_trade"}.issubset(
        served.lineage["head_prediction_features"]
    )


def test_one_estimator_trains_target_aware_heads_without_cross_grain_fallback() -> None:
    frame = _multi_source_frame()
    # One governed-but-under-supported RealBooks allowance remains explicit.
    frame = pd.concat(
        [
            frame,
            pd.DataFrame(
                [
                    _row(
                        999,
                        source_system="realbooks_rehab",
                        source_role="system_allowance",
                        estimator_use="calibration_target",
                        partition="system_allowance_calibration",
                        target_kind="system_allowance",
                        unit="each",
                        target_value=550,
                    )
                ]
            ),
        ],
        ignore_index=True,
    )

    result = train_and_evaluate_unified_estimator(frame)
    assert set(result.estimator.heads) == {
        "base_unit_cost",
        "historical_line_item_total",
        "historical_transaction_total",
    }
    assert result.estimator.head_status["system_allowance_calibration"]["status"] == (
        "insufficient_support"
    )
    assert result.estimator.head_status["base_unit_cost"]["source_mass"] == pytest.approx(
        {"faster_freedom": 0.2, "insurance_2026_q2": 0.8}
    )

    requests = pd.DataFrame(
        [
            {
                "compatibility_partition": "base_unit_cost",
                "target_kind": "unit_cost",
                "normalized_unit": "sf",
                "scope_id": "scope_1",
                "scope_namespace": "insurance_2026_q2",
                "source_scope_key": "insurance_2026_q2:scope_1",
                "source_system": "insurance_2026_q2",
                "category_normalized": "category_1",
                "work_action": "repair",
                "finish_tier": "standard",
                "material_class": "material_1",
            },
            {
                "compatibility_partition": "base_unit_cost",
                "target_kind": "unit_cost",
                "normalized_unit": "transaction",
            },
            {
                "compatibility_partition": "historical_transaction_total",
                "target_kind": "transaction_total",
                "normalized_unit": "transaction",
                "scope_namespace": "k5_realbooks",
                "source_system": "k5_realbooks",
                "category_normalized": "category_1",
            },
        ]
    )
    predictions = result.estimator.predict(requests)
    assert predictions.loc[0, "prediction"] > 0
    assert predictions.loc[1, "abstention_reason"] == "unseen_normalized_unit"
    assert predictions.loc[2, "prediction"] > 0

    model = result.model_artifact
    assert model["source_identity_role"] == (
        "weighting_provenance_scope_namespace_firewall_and_segment_diagnostics; "
        "not_an_unconstrained_prediction_feature"
    )
    assert "raw_scope_labels_never_pool_cross_namespace" in model["scope_identity_role"]
    assert "source_system" not in model["prediction_features"]
    assert "zip_code" in model["excluded_prediction_features"]
    expected_training_controls = build_release_training_controls()
    assert model["training_governance_controls"] == expected_training_controls
    assert result.evaluation_artifact[
        "training_governance_controls"
    ] == expected_training_controls
    controls = result.evaluation_artifact["controls"]
    assert controls["one_estimator_artifact"] is True
    assert controls["cross_partition_pooling"] is False
    assert controls["geographic_features"] == []
    assert controls["raw_source_metadata_unconstrained_prediction_features"] == []
    assert controls["governed_namespace_key_role"] == (
        "scope_identity_compatibility_firewall_and_fallback"
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("evaluation_fraction", 0.30),
        ("min_fit_rows", 1),
        ("min_fit_leakage_groups", 1),
    ],
)
def test_release_training_rejects_ungoverned_split_or_fit_control(
    field: str,
    value: float | int,
) -> None:
    with pytest.raises(ValueError, match="closed governance policy"):
        build_release_training_controls(**{field: value})


def test_evaluation_uses_only_supervised_truth_and_is_deterministic() -> None:
    frame = _multi_source_frame()
    first = train_and_evaluate_unified_estimator(frame)
    second = train_and_evaluate_unified_estimator(frame)
    assert artifact_json(first.model_artifact) == artifact_json(second.model_artifact)
    assert artifact_json(first.evaluation_artifact) == artifact_json(
        second.evaluation_artifact
    )
    ledger = first.evaluation_artifact["disposition_ledger"]
    assert ledger["row_count"] == len(first.dispositions)
    assert ledger["logical_sha256"] == disposition_ledger_logical_sha256(
        first.dispositions
    )
    two_row_ledger = first.dispositions.iloc[:2].copy()
    two_row_ledger.loc[two_row_ledger.index[0], "governed_disposition"] = "admitted"
    two_row_ledger.loc[two_row_ledger.index[1], "governed_disposition"] = "excluded"
    original_digest = disposition_ledger_logical_sha256(two_row_ledger)
    swapped = two_row_ledger.copy()
    swapped.loc[swapped.index[0], "governed_disposition"] = "excluded"
    swapped.loc[swapped.index[1], "governed_disposition"] = "admitted"
    assert disposition_ledger_logical_sha256(swapped) != original_digest
    assert first.evaluation_artifact["split"]["leakage_group_overlap_count"] == 0
    base = first.evaluation_artifact["heads"]["base_unit_cost"]
    assert base["status"] == "evaluated"
    assert base["evaluation_sources"] == ["insurance_2026_q2"]
    assert base["metrics"]["n"] > 0
    assert base["baseline_metrics"]["n"] == base["metrics"]["n"]
    assert base["metrics"]["rmse"] >= base["metrics"]["mae"]
    assert "p99_absolute_error" in base["metrics"]
    assert base["comparison"]["identical_grouped_holdout"] is True
    assert "mae_relative_improvement" in base["comparison"]
    assert base["promotion_decision"]["decision"] in {
        "internal_candidate",
        "not_promoted",
    }
    historical = first.evaluation_artifact["heads"]["historical_transaction_total"]
    assert historical["status"] == "evaluated"
    assert historical["external_historical_comparison"]["status"] == (
        "not_directly_compared"
    )
    line_items = first.evaluation_artifact["heads"]["historical_line_item_total"]
    assert line_items["status"] == "evaluated"
    assert set(first.evaluation_artifact["head_promotion_decisions"]) == set(
        first.evaluation_artifact["heads"]
    )
    assert set(first.evaluation_artifact["heads"]) == set(PARTITION_TARGET_KINDS)
    assert first.evaluation_artifact["heads"]["system_allowance_calibration"][
        "status"
    ] == "no_admitted_evidence"
    assert first.evaluation_artifact["head_evaluation_report_version"] == (
        HEAD_EVALUATION_REPORT_VERSION
    )
    for head in first.evaluation_artifact["heads"].values():
        assert head["readiness"]["classification"] in {
            "eligible",
            "diagnostic",
            "prior_only",
            "rejected",
        }
        assert head["readiness"]["production_promotion_eligible"] is False
        assert head["split_integrity"][
            "leakage_group_partition_overlap_count"
        ] == 0
        assert "source_records_also_represented_in_other_heads" in head["support"]
    summary = head_evaluation_summary_frame(first.evaluation_artifact)
    assert len(summary) == len(PARTITION_TARGET_KINDS)
    assert summary["compatibility_partition"].is_monotonic_increasing
    report = render_head_evaluation_markdown(first.evaluation_artifact)
    assert "# Unified Pricing Head Evaluation" in report
    assert "internal-candidate use" in report
    split_audit = first.evaluation_artifact["split"]["source_overlap_audit"]
    assert split_audit["insurance_2026_q2"][
        "weighting_family_partition_overlap_count"
    ] == 0
    assert split_audit["faster_freedom"][
        "weighting_family_partition_overlap_count"
    ] == 0

    restored = UnifiedPricingEstimator.from_artifact(first.model_artifact)
    request = frame.head(10)
    expected = first.estimator.predict(request)["prediction"].tolist()
    actual = restored.predict(request)["prediction"].tolist()
    assert actual == expected


def test_serving_adapter_extends_quantity_and_returns_support_and_lineage() -> None:
    result = train_and_evaluate_unified_estimator(_multi_source_frame())
    serving = UnifiedPricingServingAdapter.for_internal_research(
        result.model_artifact
    )
    response = serving.estimate(
        UnifiedPricingRequest(
            compatibility_partition="base_unit_cost",
            target_kind="unit_cost",
            normalized_unit="sf",
            quantity="12.5",
            source_scope_key="insurance_2026_q2:scope_1",
            scope_namespace="insurance_2026_q2",
            source_system="insurance_2026_q2",
            category_normalized="category_1",
            work_action="replacement",
            finish_tier="standard",
            material_class="material_1",
        )
    )
    assert response.status == "estimated"
    assert response.unit_estimate is not None
    assert response.extended_estimate is not None
    assert response.extended_estimate.as_tuple().exponent == -2
    assert response.value_unit == "USD/sf"
    assert response.support_count > 0
    assert response.family_count > 0
    assert response.source_count > 0
    assert response.evidence_sources_used == ("Insurance Q2 costbook",)
    assert response.lineage["evidence_sources_used"] == ["Insurance Q2 costbook"]
    assert response.lineage["matching_hierarchy"] == response.fallback_level
    assert response.lineage["model_version"] == result.model_artifact["model_version"]
    assert "Insurance Q2 costbook" in response.lineage["source_lineage"]

    hash_only_artifact = json.loads(json.dumps(result.model_artifact))
    for head in hash_only_artifact["heads"].values():
        head.pop("source_lineage", None)
    hash_only = UnifiedPricingServingAdapter.for_internal_research(
        hash_only_artifact
    ).estimate(
        UnifiedPricingRequest(
            compatibility_partition="base_unit_cost",
            target_kind="unit_cost",
            normalized_unit="sf",
            quantity=1,
            source_scope_key="insurance_2026_q2:scope_1",
            scope_namespace="insurance_2026_q2",
        )
    )
    assert hash_only.lineage["source_lineage"] == {}


def test_lookup_cell_source_lineage_is_serialized_and_validated() -> None:
    result = train_and_evaluate_unified_estimator(_multi_source_frame())
    head = result.model_artifact["heads"]["base_unit_cost"]
    cells = head["lookup_levels"][0]["cells"]
    assert cells
    assert all(cell["source_count"] == len(cell["source_systems"]) for cell in cells)

    tampered = json.loads(json.dumps(result.model_artifact))
    tampered_cell = tampered["heads"]["base_unit_cost"]["lookup_levels"][0][
        "cells"
    ][0]
    tampered_cell["source_systems"] = []
    with pytest.raises(
        UnifiedPricingSafetyError,
        match="lookup-cell source lineage",
    ):
        UnifiedPricingEstimator.from_artifact(tampered)


def test_serving_rounds_currency_after_raw_quantity_extension() -> None:
    rows = [_row(0, target_value=1.005), _row(12, target_value=1.005)]
    admitted = govern_canonical_evidence(pd.DataFrame(rows)).admitted
    artifact = UnifiedPricingEstimator().fit_admitted(admitted).to_artifact(
        evidence_frame_sha256="f" * 64
    )
    response = UnifiedPricingServingAdapter.for_internal_research(artifact).estimate(
        UnifiedPricingRequest(
            compatibility_partition="base_unit_cost",
            target_kind="unit_cost",
            normalized_unit="sf",
            quantity=3,
            source_scope_key="insurance_2026_q2:scope_0",
            scope_namespace="insurance_2026_q2",
            source_system="insurance_2026_q2",
            category_normalized="category_0",
            work_action="repair",
            finish_tier="economy",
            material_class="material_0",
        )
    )
    assert response.status == "estimated"
    assert response.unit_estimate == Decimal("1.01")
    assert response.extended_estimate == Decimal("3.02")


def test_serving_adapter_abstains_on_unsafe_quantity_unit_and_scope_requests() -> None:
    serving = UnifiedPricingServingAdapter.for_internal_research(
        train_and_evaluate_unified_estimator(_multi_source_frame()).model_artifact
    )
    base = dict(
        compatibility_partition="base_unit_cost",
        target_kind="unit_cost",
        normalized_unit="sf",
        source_scope_key="insurance_2026_q2:scope_1",
        scope_namespace="insurance_2026_q2",
    )
    invalid_quantity = serving.estimate(UnifiedPricingRequest(**base, quantity=0))
    assert invalid_quantity.abstention_reason == "invalid_quantity"

    unseen = serving.estimate(
        UnifiedPricingRequest(**{**base, "normalized_unit": "cubic_mile"}, quantity=1)
    )
    assert unseen.abstention_reason == "unseen_normalized_unit"

    missing_scope = serving.estimate(
        UnifiedPricingRequest(
            compatibility_partition="base_unit_cost",
            target_kind="unit_cost",
            normalized_unit="sf",
            quantity=1,
        )
    )
    assert missing_scope.abstention_reason == "missing_controlled_scope_or_category"

    native_total = serving.estimate(
        UnifiedPricingRequest(
            compatibility_partition="historical_transaction_total",
            target_kind="transaction_total",
            normalized_unit="transaction",
            quantity=2,
            category_normalized="repairs_maintenance",
        )
    )
    assert native_total.abstention_reason == "native_total_quantity_must_equal_one"


def test_training_cli_emits_reproducible_model_evaluation_and_dispositions(
    tmp_path: Path,
) -> None:
    input_path = tmp_path / "canonical.csv"
    model_path = tmp_path / "model.json"
    evaluation_path = tmp_path / "evaluation.json"
    disposition_path = tmp_path / "dispositions.csv"
    head_summary_path = tmp_path / "head-summary.csv"
    head_report_path = tmp_path / "head-report.md"
    _multi_source_frame().to_csv(input_path, index=False, lineterminator="\n")
    command = [
        sys.executable,
        "scripts/train_unified_pricing_estimator.py",
        "--input",
        str(input_path),
        "--model-output",
        str(model_path),
        "--evaluation-output",
        str(evaluation_path),
        "--dispositions-output",
        str(disposition_path),
        "--head-summary-output",
        str(head_summary_path),
        "--head-report-output",
        str(head_report_path),
    ]
    completed = subprocess.run(
        command,
        cwd=REPOSITORY_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "one governed estimator" in completed.stdout
    first_model = model_path.read_bytes()
    first_evaluation = evaluation_path.read_bytes()
    first_summary = head_summary_path.read_bytes()
    first_report = head_report_path.read_bytes()

    refused = subprocess.run(command, cwd=REPOSITORY_ROOT, capture_output=True, text=True)
    assert refused.returncode != 0
    assert "refusing to overwrite" in refused.stderr
    subprocess.run(
        [*command, "--check"],
        cwd=REPOSITORY_ROOT,
        check=True,
        capture_output=True,
    )
    assert model_path.read_bytes() == first_model
    assert evaluation_path.read_bytes() == first_evaluation
    assert head_summary_path.read_bytes() == first_summary
    assert head_report_path.read_bytes() == first_report
    model = json.loads(first_model)
    evaluation = json.loads(first_evaluation)
    assert set(model["heads"]) == {
        "base_unit_cost",
        "historical_line_item_total",
        "historical_transaction_total",
    }
    assert evaluation["disposition_counts"] == {"admitted": 360}
    assert len(pd.read_csv(disposition_path)) == 360
    assert len(pd.read_csv(head_summary_path)) == len(PARTITION_TARGET_KINDS)
    assert "Unified Pricing Head Evaluation" in head_report_path.read_text()
