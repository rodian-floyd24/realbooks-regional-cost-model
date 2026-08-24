from __future__ import annotations

from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pandas as pd
import pytest

from realbooks_cost_model.integration.realbooks_rehab import (
    DispositionCounts,
    DispositionReason,
    DispositionStatus,
    IngestionDisposition,
    RehabCalculationItemRecord,
    RehabIngestionResult,
    ResolvedRelationshipLineage,
)
from realbooks_cost_model.pricing.canonical_evidence import (
    CANONICAL_EVIDENCE_COLUMNS,
    DEFAULT_MACHINE_CONTRACT_PATH,
    CanonicalEvidenceError,
    RequiredPricingSourceMissing,
    adapt_faster_freedom_evidence,
    adapt_insurance_evidence,
    adapt_k5_evidence,
    adapt_realbooks_evidence,
    build_canonical_pricing_evidence,
    build_canonical_pricing_evidence_from_paths,
    sha256_file,
    validate_canonical_pricing_evidence,
    validate_canonical_pricing_evidence_machine_contract,
    write_canonical_pricing_evidence,
)


def _insurance_rows() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "source_record_id": "icb_1",
                "source_role": "authoritative_costbook_training_truth",
                "costbook_version": "insurance-2026-q2.v1",
                "authority": "RealBooks_Aaron",
                "source_artifact_sha256": "a" * 64,
                "source_sheet": "Costbook Export",
                "source_excel_row": 2,
                "currency": "USD",
                "effective_period": "2026-Q2",
                "category_normalized": "flooring",
                "description_normalized": "tile replace",
                "scope_id": "flooring",
                "work_action": "replacement",
                "adjustment_semantic": "none",
                "normalized_unit": "square_foot",
                "raw_unit": "sf",
                "normalized_unit_cost": "10.00",
                "material_cost_per_unit": "6.00",
                "labor_cost_per_unit": "4.00",
                "equipment_cost_per_unit": None,
                "manhours_per_unit": "0.10",
                "embedded_hourly_rate": "40.00",
                "crew_code": "FC1",
                "crew_trade": "Flooring crew",
                "finish_tier": "standard",
                "material_class": "tile",
                "duplicate_family_id": "family_tile",
                "identity_conflict_group_id": None,
                "taxonomy_mapping_status": "approved_controlled_taxonomy_mapping",
                "training_eligible": True,
                "row_disposition": "training",
                "reason_codes": None,
                "geography_precision": "unknown",
            },
            {
                "source_record_id": "icb_2",
                "source_role": "authoritative_costbook_training_truth",
                "costbook_version": "insurance-2026-q2.v1",
                "authority": "RealBooks_Aaron",
                "source_artifact_sha256": "a" * 64,
                "source_sheet": "Costbook Export",
                "source_excel_row": 3,
                "currency": "USD",
                "effective_period": "2026-Q2",
                "category_normalized": "other_review",
                "description_normalized": "ambiguous",
                "scope_id": None,
                "work_action": "replacement",
                "adjustment_semantic": "none",
                "normalized_unit": None,
                "raw_unit": "mystery",
                "normalized_unit_cost": "25.00",
                "material_cost_per_unit": None,
                "labor_cost_per_unit": None,
                "equipment_cost_per_unit": None,
                "manhours_per_unit": None,
                "embedded_hourly_rate": None,
                "crew_code": None,
                "crew_trade": None,
                "finish_tier": None,
                "material_class": None,
                "duplicate_family_id": "family_ambiguous",
                "identity_conflict_group_id": "conflict_1",
                "taxonomy_mapping_status": "manual_review_required",
                "training_eligible": False,
                "row_disposition": "quarantine",
                "reason_codes": "taxonomy_mapping_requires_review;unit_not_approved",
                "geography_precision": "unknown",
            },
        ]
    )


def _faster_rows(*, adjusted: bool = False) -> pd.DataFrame:
    row = {
        "catalog_version": "catalog.v2",
        "effective_date": "2026-07-28",
        "scope_id": "kitchen__paint_cabinets",
        "category": "Kitchen",
        "scope_name": "Paint Cabinets",
        "work_action": "maintenance",
        "unit": "job",
        "basis_quantity": 1,
        "static_unit_cost": 1500,
        "labor_share_prior": 0.4,
        "material_share_prior": 0.6,
        "source_role": "static_catalog_prior",
        "source_snapshot_sha256": "b" * 64,
        "source_sheet": "Rehab",
        "source_cell": "A7:C7",
        "currency": "USD",
        "active": True,
        "finish_tier": "unknown",
        "material_class": "cabinet",
        "metadata_json": json.dumps(
            {
                "catalog_base_geography": (
                    "north_port_sarasota_bradenton_florida_policy_anchor"
                )
            }
        ),
    }
    if adjusted:
        row.update(
            {
                "cpi_adjusted_unit_cost": 1600,
                "cpi_adjustment_status": "approved",
                "price_adjustment_version": "cpi.v1",
                "historical_market": "st_louis_mo_il",
                "geography_precision": "historical_market_reference_only",
                "pricing_basis": "investor_delivery",
                "cost_inclusion": "all_inclusive",
                "scope_namespace": "faster_freedom",
                "scope_catalog_version": "catalog.v2",
                "native_scope_status": "approved",
                "scope_bridge_status": "not_established",
                "eligible_as_prior": True,
            }
        )
    return pd.DataFrame([row])


def _k5_rows() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "canonical_transaction_id": "k5_1",
                "observation_id": "k5_1",
                "amount": 100,
                "service_category": "repairs_maintenance",
                "sub_category": "general_materials",
                "source_type": "live_transaction",
                "cost_unit": "total_project",
                "primary_source": "k5_historical",
                "property_id": "property_1",
                "transaction_date": "2023-01-01",
                "state": "FL",
                "county": "Sarasota",
                "zip_code": "00342",
                "metro_area": "Sarasota",
                "region_zone_id": "zone_1",
                "region_zone_name": "Zone 1",
                "geo_assignment_method": "zip_exact",
            },
            {
                "canonical_transaction_id": "line_1",
                "observation_id": "line_1",
                "amount": 25,
                "service_category": "materials",
                "sub_category": None,
                "source_type": "internal_realbooks",
                "cost_unit": None,
                "primary_source": "k5_expense_report",
                "property_id": "property_1",
                "transaction_date": "2023-01-02",
                "state": "FL",
                "county": "Sarasota",
                "zip_code": "00342",
                "metro_area": "Sarasota",
                "region_zone_id": "zone_1",
                "region_zone_name": "Zone 1",
                "geo_assignment_method": "zip_exact",
            },
        ]
    )


def _item(uid: int, typical_cost: Decimal) -> RehabCalculationItemRecord:
    return RehabCalculationItemRecord(
        uid=uid,
        calculation_id=10,
        category_name="kitchen",
        property_name="paint_cabinets",
        property_display_name="Paint Cabinets",
        typical_cost=typical_cost,
        quantity=Decimal("1"),
        notes=None,
        create_timestamp=None,
        update_timestamp=None,
        delete_timestamp=None,
        is_archived=False,
    )


def _realbooks_result() -> RehabIngestionResult:
    admitted_item = _item(1, Decimal("1500"))
    rejected_item = _item(2, Decimal("1700"))
    admitted_disposition = IngestionDisposition(
        status=DispositionStatus.admitted,
        reason_codes=[DispositionReason.admitted],
        source_record_id="realbooks:item:1",
        source_row=None,
        rehab_calculation_item_uid=1,
        raw_category_name="kitchen",
        raw_property_name="paint_cabinets",
        raw_property_display_name="Paint Cabinets",
        raw_notes=None,
        canonical_item=admitted_item,
        resolved_relationship_lineage=ResolvedRelationshipLineage(),
    )
    rejected_disposition = IngestionDisposition(
        status=DispositionStatus.rejected,
        reason_codes=[DispositionReason.project_inactive],
        source_record_id="realbooks:item:2",
        source_row=None,
        rehab_calculation_item_uid=2,
        raw_category_name="kitchen",
        raw_property_name="paint_cabinets",
        raw_property_display_name="Paint Cabinets",
        raw_notes=None,
        canonical_item=rejected_item,
        resolved_relationship_lineage=ResolvedRelationshipLineage(),
    )
    admitted_record = SimpleNamespace(
        canonical_realbooks_fields=SimpleNamespace(
            rehab_calculation_item=admitted_item,
            asset=SimpleNamespace(state="MO", zip="63101"),
            rehab_region=SimpleNamespace(uid=7),
            project=SimpleNamespace(uid=20),
        ),
        governed_sidecar_evidence=SimpleNamespace(
            scope_id="kitchen__paint_cabinets",
            catalog_version="catalog.v2",
            mapping_method="approved_uid_crosswalk",
        ),
        proposed_future_production_fields=SimpleNamespace(controlled_unit="job"),
        derived_estimator_fields=SimpleNamespace(
            scope_line_input=SimpleNamespace(work_action="maintenance")
        ),
    )
    return RehabIngestionResult.model_construct(
        source_snapshot_sha256="c" * 64,
        dispositions=[admitted_disposition, rejected_disposition],
        admitted_records=[admitted_record],
        property_estimates=[],
        counts=DispositionCounts(admitted=1, rejected=1, total=2),
    )


def test_insurance_long_form_preserves_rows_targets_and_governance() -> None:
    evidence = adapt_insurance_evidence(_insurance_rows())

    assert set(evidence["source_record_id"]) == {"icb_1", "icb_2"}
    assert set(evidence.loc[evidence.source_record_id == "icb_1", "target_kind"]) == {
        "unit_cost",
        "material_unit_cost",
        "labor_unit_cost",
        "manhours_per_unit",
        "embedded_crew_rate",
    }
    quarantined = evidence.loc[evidence.source_record_id == "icb_2"].iloc[0]
    assert quarantined.compatibility_status == "quarantined"
    assert quarantined.training_eligible is False or not quarantined.training_eligible
    assert "unresolved_identity_conflict" in quarantined.reason_codes
    assert not evidence["eligible_for_geographic_effect"].any()
    assert set(evidence["financial_stage"]) == {
        "approved_costbook_unit_and_component_cost"
    }
    admitted = evidence.loc[evidence.source_record_id == "icb_1"]
    assert set(admitted["crew_code"]) == {"FC1"}
    assert set(admitted["crew_trade"]) == {"Flooring crew"}


def test_faster_freedom_is_retained_but_stale_catalog_is_not_admitted() -> None:
    evidence = adapt_faster_freedom_evidence(_faster_rows())
    row = evidence.loc[evidence.target_kind == "unit_cost"].iloc[0]

    assert row.raw_target_value == Decimal("1500")
    assert row.compatibility_status == "quarantined"
    assert not row.estimator_eligible
    assert not row.training_eligible
    assert "stale_unadjusted_catalog_price" in row.reason_codes
    assert "native_scope_not_approved" in row.reason_codes
    assert "cross_source_scope_bridge_not_established" in row.reason_codes
    assert row.geography_precision == "policy_anchor"
    assert not row.eligible_for_geographic_effect


def test_explicit_adjusted_native_catalog_can_be_a_prior_anchor() -> None:
    evidence = adapt_faster_freedom_evidence(_faster_rows(adjusted=True))
    row = evidence.loc[evidence.target_kind == "unit_cost"].iloc[0]

    assert row.target_value == Decimal("1600")
    assert row.raw_target_value == Decimal("1500")
    assert row.price_adjustment_factor == Decimal("1600") / Decimal("1500")
    assert row.compatibility_status == "compatible"
    assert row.estimator_use == "prior_anchor"
    assert row.estimator_eligible
    assert not row.training_eligible
    assert not row.evaluation_eligible
    assert row.source_scope_key == (
        "faster_freedom:catalog.v2:kitchen__paint_cabinets"
    )
    assert row.canonical_scope_key is None
    assert not row.eligible_for_cross_source_scope_pooling
    assert row.geography_label == "st_louis_mo_il"
    assert row.geography_precision == "historical_market_reference_only"
    assert not row.eligible_for_geographic_effect
    assert row.pricing_basis == "investor_delivery"
    assert row.cost_inclusion == "all_inclusive"


def test_faster_freedom_emits_deterministic_component_planning_priors() -> None:
    source = _faster_rows(adjusted=True)
    evidence = adapt_faster_freedom_evidence(source)
    repeated = adapt_faster_freedom_evidence(source)

    pd.testing.assert_frame_equal(evidence, repeated)
    validate_canonical_pricing_evidence(evidence)
    validate_canonical_pricing_evidence_machine_contract(evidence)
    assert len(evidence) == 3
    assert evidence["source_record_id"].nunique() == 1
    assert evidence["evidence_record_id"].is_unique
    assert evidence["compatibility_partition"].is_unique

    by_target = evidence.set_index("target_kind")
    assert set(by_target.index) == {
        "unit_cost",
        "labor_unit_cost",
        "material_unit_cost",
    }
    assert by_target.loc["unit_cost", "compatibility_partition"] == "scope_job_cost"
    assert by_target.loc["labor_unit_cost", "compatibility_partition"] == (
        "labor_unit_cost"
    )
    assert by_target.loc["material_unit_cost", "compatibility_partition"] == (
        "material_unit_cost"
    )
    assert by_target.loc["labor_unit_cost", "source_basis_value"] == Decimal("600")
    assert by_target.loc["labor_unit_cost", "raw_target_value"] == Decimal("600")
    assert by_target.loc["labor_unit_cost", "target_value"] == Decimal("640")
    assert by_target.loc["material_unit_cost", "source_basis_value"] == Decimal(
        "900"
    )
    assert by_target.loc["material_unit_cost", "raw_target_value"] == Decimal("900")
    assert by_target.loc["material_unit_cost", "target_value"] == Decimal("960")

    assert set(evidence["source_role"]) == {"static_catalog_prior"}
    assert set(evidence["financial_stage"]) == {"investor_planning_prior"}
    assert set(evidence["estimator_use"]) == {"prior_anchor"}
    assert set(evidence["compatibility_status"]) == {"compatible"}
    assert evidence["estimator_eligible"].all()
    assert not evidence["training_eligible"].any()
    assert not evidence["evaluation_eligible"].any()
    components = evidence.loc[evidence.target_kind != "unit_cost"]
    assert components["reason_codes"].str.contains(
        "derived_from_engineering_planning_share_prior", regex=False
    ).all()


def test_zero_component_share_is_a_valid_nonnegative_planning_prior() -> None:
    source = _faster_rows(adjusted=True)
    source.loc[0, "labor_share_prior"] = 0
    source.loc[0, "material_share_prior"] = 1

    evidence = adapt_faster_freedom_evidence(source)
    by_target = evidence.set_index("target_kind")

    assert by_target.loc["labor_unit_cost", "target_value"] == Decimal("0")
    assert by_target.loc["material_unit_cost", "target_value"] == Decimal("1600")
    assert set(evidence["compatibility_status"]) == {"compatible"}
    assert set(evidence["estimator_use"]) == {"prior_anchor"}
    assert not evidence["training_eligible"].any()
    assert not evidence["evaluation_eligible"].any()


@pytest.mark.parametrize(
    ("labor_share", "material_share", "expected_reason"),
    [
        (None, 0.6, "missing_labor_share_prior"),
        (0.6, 0.5, "component_share_priors_do_not_sum_to_one"),
        (-0.1, 1.1, "negative_labor_share_prior"),
        ("Infinity", 0, "nonfinite_or_invalid_labor_share_prior"),
    ],
)
def test_invalid_component_shares_quarantine_only_component_targets(
    labor_share: object,
    material_share: object,
    expected_reason: str,
) -> None:
    source = _faster_rows(adjusted=True)
    source[["labor_share_prior", "material_share_prior"]] = source[
        ["labor_share_prior", "material_share_prior"]
    ].astype(object)
    source.at[0, "labor_share_prior"] = labor_share
    source.at[0, "material_share_prior"] = material_share

    evidence = adapt_faster_freedom_evidence(source)
    base = evidence.loc[evidence.target_kind == "unit_cost"].iloc[0]
    components = evidence.loc[evidence.target_kind != "unit_cost"]

    assert base.target_value == Decimal("1600")
    assert base.estimator_use == "prior_anchor"
    assert base.compatibility_status == "compatible"
    assert base.estimator_eligible
    assert "invalid_component_share_priors" not in base.reason_codes
    assert len(components) == 2
    assert set(components["compatibility_status"]) == {"quarantined"}
    assert set(components["estimator_use"]) == {"excluded"}
    assert not components["estimator_eligible"].any()
    assert not components["training_eligible"].any()
    assert not components["evaluation_eligible"].any()
    assert components["target_value"].isna().all()
    assert components["reason_codes"].str.contains(expected_reason, regex=False).all()
    assert components["reason_codes"].str.contains(
        "invalid_component_share_priors", regex=False
    ).all()


def test_faster_freedom_component_priors_preserve_56_source_records() -> None:
    catalog_path = (
        Path(__file__).resolve().parents[1]
        / "data/reference/faster_freedom_scope_catalog_cpi_2026_06.v1.csv"
    )
    catalog = pd.read_csv(catalog_path)
    result = build_canonical_pricing_evidence(
        faster_freedom=catalog,
        source_hashes={"faster_freedom": "b" * 64},
    )
    evidence = result.evidence

    assert len(catalog) == 56
    assert evidence["source_record_id"].nunique() == 56
    assert len(evidence) == 168
    assert result.summary["source_record_counts"] == {"faster_freedom": 56}
    assert result.summary["evidence_record_counts_by_source"] == {
        "faster_freedom": 168
    }
    assert evidence["evidence_record_id"].is_unique
    assert evidence["target_kind"].value_counts().to_dict() == {
        "unit_cost": 56,
        "labor_unit_cost": 56,
        "material_unit_cost": 56,
    }


def test_adjusted_catalog_normalizes_multi_quantity_source_basis() -> None:
    source = _faster_rows(adjusted=True)
    source.loc[0, "unit"] = "cubic_yard"
    source.loc[0, "basis_quantity"] = 10
    source.loc[0, "static_unit_cost"] = 250
    source.loc[0, "original_basis_price"] = 250
    source.loc[0, "cpi_adjusted_unit_cost"] = 30
    source.loc[0, "cpi_factor"] = 1.2
    evidence = adapt_faster_freedom_evidence(source)
    row = evidence.loc[evidence.target_kind == "unit_cost"].iloc[0]

    assert row.source_basis_value == Decimal("250")
    assert row.raw_target_value == Decimal("25")
    assert row.target_value == Decimal("30")
    assert row.quantity == Decimal("10")
    assert row.price_adjustment_factor == Decimal("1.2")


def test_k5_retains_transaction_and_line_item_grains_without_unit_cost_claim() -> None:
    evidence = adapt_k5_evidence(_k5_rows(), source_artifact_sha256="d" * 64)

    assert set(evidence["target_kind"]) == {"transaction_total", "line_item_total"}
    assert set(evidence["compatibility_partition"]) == {
        "historical_transaction_total",
        "historical_line_item_total",
    }
    assert "unit_cost" not in set(evidence["target_kind"])
    assert evidence["training_eligible"].all()
    assert set(evidence["source_version"]) == {
        "canonical-expense-transactions.local-v1"
    }
    assert set(evidence["scope_catalog_version"]) == {
        "canonical-expense-transactions.local-v1"
    }
    assert evidence["zip_code"].tolist() == ["00342", "00342"]
    assert set(evidence["normalized_unit"]) == {"total_project", "line_item"}


def test_realbooks_typical_cost_remains_system_allowance_and_uses_disposition() -> None:
    evidence = adapt_realbooks_evidence(_realbooks_result())

    assert len(evidence) == 2
    assert set(evidence["financial_stage"]) == {"system_allowance"}
    assert set(evidence["target_kind"]) == {"system_allowance"}
    admitted = evidence.loc[evidence.source_record_id == "realbooks:item:1"].iloc[0]
    rejected = evidence.loc[evidence.source_record_id == "realbooks:item:2"].iloc[0]
    assert admitted.compatibility_status == "compatible"
    assert admitted.estimator_use == "calibration_target"
    assert admitted.training_eligible
    assert not admitted.evaluation_eligible
    assert admitted.normalized_unit == "job"
    assert admitted.target_value == Decimal("1500")
    assert admitted.authority == "RealBooks_development_database_export"
    assert rejected.compatibility_status == "incompatible"
    assert not rejected.estimator_eligible
    assert "project_inactive" in rejected.reason_codes


def test_realbooks_allowance_cannot_be_relabelled_as_unit_cost() -> None:
    evidence = adapt_realbooks_evidence(_realbooks_result())
    admitted_index = evidence.loc[
        evidence.source_record_id == "realbooks:item:1"
    ].index[0]
    evidence.loc[admitted_index, "target_kind"] = "unit_cost"
    evidence.loc[admitted_index, "compatibility_partition"] = "base_unit_cost"

    with pytest.raises(CanonicalEvidenceError, match="system-allowance target"):
        validate_canonical_pricing_evidence(evidence)


def test_combined_builder_keeps_target_partitions_separate() -> None:
    result = build_canonical_pricing_evidence(
        insurance=_insurance_rows(),
        faster_freedom=_faster_rows(),
        k5=_k5_rows(),
        realbooks_ingestion=_realbooks_result(),
    )

    assert tuple(result.evidence.columns) == CANONICAL_EVIDENCE_COLUMNS
    assert result.summary["source_record_counts"] == {
        "faster_freedom": 1,
        "insurance_2026_q2": 2,
        "k5": 2,
        "realbooks": 2,
    }
    assert {
        "base_unit_cost",
        "scope_job_cost",
        "labor_unit_cost",
        "material_unit_cost",
        "historical_transaction_total",
        "historical_line_item_total",
        "system_allowance_calibration",
    }.issubset(set(result.evidence["compatibility_partition"]))
    insurance_namespaces = set(
        result.evidence.loc[
            result.evidence.source_system == "insurance_2026_q2", "scope_namespace"
        ].dropna()
    )
    faster_namespaces = set(
        result.evidence.loc[
            result.evidence.source_system == "faster_freedom", "scope_namespace"
        ].dropna()
    )
    assert insurance_namespaces.isdisjoint(faster_namespaces)


def test_required_private_input_fails_cleanly_and_optional_input_is_reported(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "missing.csv"
    optional = build_canonical_pricing_evidence_from_paths(
        insurance_path=missing,
        faster_freedom_path=None,
        k5_path=None,
        realbooks_export_path=None,
        realbooks_crosswalk_path=None,
    )
    statuses = {row.source_system: row.status for row in optional.source_statuses}
    assert statuses == {
        "faster_freedom": "missing_optional",
        "insurance_2026_q2": "missing_optional",
        "k5": "missing_optional",
        "realbooks": "missing_optional",
    }

    with pytest.raises(RequiredPricingSourceMissing, match="insurance_2026_q2"):
        build_canonical_pricing_evidence_from_paths(
            insurance_path=missing,
            faster_freedom_path=None,
            k5_path=None,
            realbooks_export_path=None,
            realbooks_crosswalk_path=None,
            required_sources={"insurance_2026_q2"},
        )


@pytest.mark.parametrize(
    ("state_mutation", "message"),
    [
        ({"queue.unseen_or_stale_binding_count": 1}, "mapping drift"),
        ({"decision_ledger.decision_count": 1}, "stale relative to private v2 ledger"),
    ],
)
def test_path_builder_is_bound_to_scope_governance_state(
    tmp_path: Path,
    state_mutation: dict[str, int],
    message: str,
) -> None:
    state = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "data/manifests/scope_mapping_governance_state.v2.json"
        ).read_text(encoding="utf-8")
    )
    dotted_path, value = next(iter(state_mutation.items()))
    section, field = dotted_path.split(".")
    state[section][field] = value
    if section == "decision_ledger":
        state["compiled_candidate"]["canonical_rebuild_allowed"] = False
    state_path = tmp_path / "scope-state.json"
    state_path.write_text(json.dumps(state), encoding="utf-8")

    with pytest.raises(CanonicalEvidenceError, match=message):
        build_canonical_pricing_evidence_from_paths(
            insurance_path=None,
            faster_freedom_path=None,
            k5_path=None,
            realbooks_export_path=None,
            realbooks_crosswalk_path=None,
            scope_governance_state_path=state_path,
        )


def test_path_builder_fails_closed_on_source_manifest_hash_mismatch(
    tmp_path: Path,
) -> None:
    insurance_path = tmp_path / "insurance.csv"
    _insurance_rows().to_csv(insurance_path, index=False, lineterminator="\n")

    def source_entry(sha256: str, rows: int, columns: int) -> dict[str, object]:
        return {
            "required": True,
            "artifact": {
                "sha256": sha256,
                "row_count": rows,
                "column_count": columns,
                "schema_version": "test.v1",
            }
        }

    manifest = {
        "schema_version": "unified-pricing-source-inputs.v1",
        "sources": {
            "insurance_2026_q2": source_entry(
                sha256_file(insurance_path), 2, len(_insurance_rows().columns)
            ),
            "faster_freedom": source_entry("b" * 64, 0, 0),
            "k5": source_entry("c" * 64, 0, 0),
            "realbooks": source_entry("d" * 64, 0, 0),
        },
    }
    manifest_path = tmp_path / "sources.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    result = build_canonical_pricing_evidence_from_paths(
        insurance_path=insurance_path,
        faster_freedom_path=None,
        k5_path=None,
        realbooks_export_path=None,
        realbooks_crosswalk_path=None,
        source_input_manifest_path=manifest_path,
        allow_partial_sources=True,
    )
    assert result.summary["source_record_counts"] == {"insurance_2026_q2": 2}

    with pytest.raises(RequiredPricingSourceMissing, match="faster_freedom"):
        build_canonical_pricing_evidence_from_paths(
            insurance_path=insurance_path,
            faster_freedom_path=None,
            k5_path=None,
            realbooks_export_path=None,
            realbooks_crosswalk_path=None,
            source_input_manifest_path=manifest_path,
        )

    insurance_path.write_bytes(insurance_path.read_bytes() + b"\n")
    with pytest.raises(CanonicalEvidenceError, match="SHA-256 mismatch"):
        build_canonical_pricing_evidence_from_paths(
            insurance_path=insurance_path,
            faster_freedom_path=None,
            k5_path=None,
            realbooks_export_path=None,
            realbooks_crosswalk_path=None,
            source_input_manifest_path=manifest_path,
            allow_partial_sources=True,
        )

def test_contract_rejects_geography_invention_and_identity_conflict_training() -> None:
    evidence = adapt_insurance_evidence(_insurance_rows())
    evidence.loc[evidence.index[0], "eligible_for_geographic_effect"] = True
    with pytest.raises(CanonicalEvidenceError, match="Insurance evidence"):
        validate_canonical_pricing_evidence(evidence)

    evidence = adapt_insurance_evidence(_insurance_rows())
    conflict_index = evidence.loc[evidence.source_record_id == "icb_2"].index[0]
    evidence.loc[conflict_index, "compatibility_status"] = "compatible"
    evidence.loc[conflict_index, "estimator_eligible"] = True
    evidence.loc[conflict_index, "training_eligible"] = True
    evidence.loc[conflict_index, "estimator_use"] = "supervised_target"
    evidence.loc[conflict_index, "normalized_unit"] = "each"
    with pytest.raises(CanonicalEvidenceError, match="identity-conflict"):
        validate_canonical_pricing_evidence(evidence)


def test_writer_refuses_unrequested_overwrite(tmp_path: Path) -> None:
    result = build_canonical_pricing_evidence(k5=_k5_rows())
    table = tmp_path / "evidence.csv"
    summary = tmp_path / "summary.json"
    write_canonical_pricing_evidence(
        result, table_path=table, summary_path=summary
    )
    reloaded = pd.read_csv(table)
    assert len(reloaded) == 2
    assert tuple(reloaded.columns) == CANONICAL_EVIDENCE_COLUMNS
    validate_canonical_pricing_evidence_machine_contract(reloaded)
    assert json.loads(summary.read_text())["source_record_count"] == 2
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        write_canonical_pricing_evidence(
            result, table_path=table, summary_path=summary
        )


def test_machine_contract_has_no_private_rows_and_locks_native_grains() -> None:
    contract = json.loads(DEFAULT_MACHINE_CONTRACT_PATH.read_text(encoding="utf-8"))

    assert tuple(contract["column_order"]) == CANONICAL_EVIDENCE_COLUMNS
    assert contract["privacy"]["contains_private_row_values"] is False
    assert contract["source_semantics"]["k5"]["direct_unit_cost_labels"] == 0
    assert contract["partition_target_kinds"]["historical_transaction_total"] == [
        "transaction_total"
    ]
    assert contract["partition_target_kinds"]["historical_line_item_total"] == [
        "line_item_total"
    ]
    assert contract["scope_identity_rules"]["namespaces_are_distinct"] is True
    assert contract["source_semantics"]["insurance_2026_q2"][
        "crew_identity_columns"
    ] == ["crew_code", "crew_trade"]
    assert contract["source_semantics"]["realbooks"][
        "allowed_compatibility_partitions"
    ] == ["system_allowance_calibration"]
    assert contract["source_semantics"]["realbooks"][
        "unit_cost_conversion_allowed"
    ] is False


def test_machine_contract_rejects_wrong_partition_target_pair() -> None:
    result = build_canonical_pricing_evidence(k5=_k5_rows())
    invalid = result.evidence.copy()
    invalid.loc[invalid.index[0], "target_kind"] = "unit_cost"

    with pytest.raises(CanonicalEvidenceError, match="incompatible target kinds"):
        validate_canonical_pricing_evidence_machine_contract(invalid)


def test_cli_runs_from_clean_clone_path_without_pythonpath_or_private_inputs(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "not-in-clean-clone.csv"
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    completed = subprocess.run(
        [
            sys.executable,
            "scripts/build_canonical_pricing_evidence.py",
            "--insurance",
            str(missing),
            "--faster-freedom",
            str(missing),
            "--k5",
            str(missing),
            "--realbooks-export",
            str(missing),
            "--allow-partial",
            "--check",
        ],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["evidence_record_count"] == 0
    assert {row["status"] for row in payload["source_statuses"]} == {
        "missing_optional"
    }
