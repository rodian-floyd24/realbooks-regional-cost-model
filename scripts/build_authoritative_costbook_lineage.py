"""Generate the authoritative costbook/RealBooks integration version lineage."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data/manifests/authoritative_costbook_version_lineage.v1.json"
GENERATOR_VERSION = "authoritative-costbook-lineage-generator.v1"
GENERATED_AT = "2026-08-19T00:00:00Z"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tracked_input(path: str, version: str) -> dict[str, Any]:
    absolute = ROOT / path
    if not absolute.is_file():
        raise FileNotFoundError(f"required tracked lineage input is missing: {path}")
    return {"path": path, "sha256": sha256_file(absolute), "version": version}


def validate_shared_release_lineage(
    lineage: Mapping[str, Any], release: Mapping[str, Any]
) -> None:
    """Require shared tracked inputs to have one path/hash/version identity."""

    def by_path(payload: Mapping[str, Any], label: str) -> dict[str, Mapping[str, Any]]:
        records = payload.get("input_fingerprint")
        if not isinstance(records, list):
            raise ValueError(f"{label} input_fingerprint must be a list")
        result: dict[str, Mapping[str, Any]] = {}
        for record in records:
            if not isinstance(record, Mapping):
                raise ValueError(f"{label} input fingerprint record is malformed")
            path = record.get("path")
            if not isinstance(path, str) or not path:
                raise ValueError(f"{label} input fingerprint path is malformed")
            if path in result:
                raise ValueError(f"{label} input fingerprint path is duplicated: {path}")
            result[path] = record
        return result

    lineage_by_path = by_path(lineage, "authoritative lineage")
    release_by_path = by_path(release, "unified pricing release")
    shared_paths = sorted(lineage_by_path.keys() & release_by_path.keys())
    if not shared_paths:
        raise ValueError("authoritative lineage and release have no shared inputs")
    for path in shared_paths:
        for field in ("path", "sha256", "version"):
            lineage_value = lineage_by_path[path].get(field)
            release_value = release_by_path[path].get(field)
            if lineage_value != release_value:
                raise ValueError(
                    "authoritative lineage/release mismatch for "
                    f"{path} {field}: lineage={lineage_value!r}, "
                    f"release={release_value!r}"
                )


def build_payload() -> dict[str, Any]:
    active_path = ROOT / "data/reference/property_pricing_contract.v1.json"
    active = json.loads(active_path.read_text(encoding="utf-8"))
    release_path = ROOT / "data/manifests/unified_pricing_release.v2.json"
    release = json.loads(release_path.read_text(encoding="utf-8"))
    insurance_governance = release.get("source_governance", {}).get(
        "insurance_2026_q2", {}
    )
    mapping_family_count = insurance_governance.get("scope_mapping_family_count")
    mapping_approved_count = insurance_governance.get(
        "scope_mapping_approved_family_count"
    )
    mapping_human_approved_count = insurance_governance.get(
        "scope_mapping_human_reviewed_approved_family_count"
    )
    mapping_human_decision_count = insurance_governance.get(
        "scope_mapping_human_reviewed_decision_family_count"
    )
    if any(
        isinstance(value, bool) or not isinstance(value, int) or value < 0
        for value in (
            mapping_family_count,
            mapping_approved_count,
            mapping_human_approved_count,
            mapping_human_decision_count,
        )
    ):
        raise ValueError(
            "unified release lacks valid Insurance mapping review counts"
        )
    payload = {
        "schema_version": "authoritative-costbook-version-lineage.v1",
        "generator_version": GENERATOR_VERSION,
        "generated_at": GENERATED_AT,
        "serving_effect": "internal_unified_candidate_not_production_promoted",
        "active_property_contract": {
            "path": "data/reference/property_pricing_contract.v1.json",
            "sha256": sha256_file(active_path),
            "property_product_contract_version": active["pricing_contract_version"],
            "calculation_version": active["calculation_version"],
            "property_estimate_schema_version": active["property_estimate_schema_version"],
            "taxonomy_version": "construction-taxonomy.v1.1",
            "catalog_version": active["catalog"]["version"],
            "geographic_reference_version": active["geography"]["precedence_version"],
            "model_version": active["application_version"],
            "status": "frozen_reference_unchanged_by_unified_candidate",
        },
        "candidate_integration": {
            "pricing_architecture_version": "one-source-aware-table-estimator.v2",
            "canonical_source_count": 4,
            "canonical_source_record_count": 13_520,
            "canonical_evidence_record_count": 53_191,
            "insurance_costbook_version": "insurance-2026-q2.v1",
            "insurance_source_sha256": (
                "6076ef5ac258d1cea816d93fc9f90a4b23cb6f441b5a507a7d0a6c19bde0f08b"
            ),
            "realbooks_schema_contract_version": "realbooks_rehab_schema_contract.v1",
            "realbooks_export_contract_version": "realbooks-rehab-export.v1",
            "crosswalk_version": "realbooks-scope-property-crosswalk.v1",
            "insurance_job_scope_crosswalk_version": (
                "insurance-job-scope-crosswalk.v1"
            ),
            "insurance_job_scope_mapping_family_count": mapping_family_count,
            "insurance_job_scope_approved_family_count": mapping_approved_count,
            "insurance_job_scope_human_reviewed_approved_family_count": (
                mapping_human_approved_count
            ),
            "insurance_scope_review_ledger_version": (
                "insurance-job-scope-review-decisions.v1"
            ),
            "realbooks_reviewed_item_sidecar_version": (
                "realbooks-item-scope-reviewed-sidecar.v1"
            ),
            "geographic_production_readiness_policy_version": (
                "geographic-production-readiness.v1"
            ),
            "faster_freedom_source_catalog_version": (
                "faster-freedom-scope-catalog.v2"
            ),
            "faster_freedom_price_adjustment_version": (
                "faster-freedom-stl-cpi-adjustment.v1"
            ),
            "canonical_pricing_evidence_version": "canonical-pricing-evidence.v1",
            "reporting_calculation_version": "insurance-costbook-reporting.v1",
            "reporting_rounding_policy_version": "usd-cent-half-up.v1",
            "training_dataset_version": "canonical-pricing-evidence.v1",
            "training_target_version": "target-aware-compatibility-heads.v1",
            "model_version": "unified-source-aware-pricing-hierarchy.v2",
            "evaluation_policy_version": "unified-pricing-evidence-holdout.v1",
            "weighting_policy_version": "source-family-credibility-weighting.v1",
            "split_policy_version": "cross-source-leakage-group-hash-split.v1",
            "streamlit_application_version": "unified-pricing-calculator.v9",
            "production_promotion_summary": {
                "status": "no_production_heads_promoted",
                "production_promoted_heads": [],
            },
        },
        "input_fingerprint": [
            tracked_input(
                "data/manifests/unified_pricing_source_inputs.v1.json",
                "unified-pricing-source-inputs.v1",
            ),
            tracked_input(
                "data/contracts/training/canonical_pricing_evidence.v1.json",
                "canonical-pricing-evidence.v1",
            ),
            tracked_input(
                "data/contracts/training/unified_pricing_estimator.v1.json",
                "unified-pricing-estimator.v1",
            ),
            tracked_input(
                "data/manifests/unified_pricing_release.v2.json",
                "unified-pricing-release-manifest.v2",
            ),
            tracked_input(
                "data/reference/faster_freedom_scope_catalog_cpi_2026_06.v1.csv",
                "faster-freedom-cpi-catalog.v1",
            ),
            tracked_input(
                "data/reference/faster_freedom_scope_catalog_cpi_2026_06.v1.manifest.json",
                "faster-freedom-cpi-catalog-manifest.v1",
            ),
            tracked_input(
                "data/manifests/insurance_2026_q2_costbook_manifest.v1.json",
                "insurance-costbook-manifest.v1",
            ),
            tracked_input(
                "data/manifests/realbooks_rehab_ingestion_manifest.v1.json",
                "realbooks_rehab_ingestion_manifest.v1",
            ),
            tracked_input(
                "data/contracts/realbooks/realbooks_rehab_schema_contract.v1.json",
                "realbooks_rehab_schema_contract.v1",
            ),
            tracked_input(
                "data/contracts/realbooks/realbooks_rehab_export_contract.v1.json",
                "realbooks-rehab-export.v1",
            ),
            tracked_input(
                "data/contracts/realbooks/realbooks_rehab_export_payload.schema.v1.json",
                "realbooks-rehab-export-payload-schema.v1",
            ),
            tracked_input(
                "data/crosswalks/realbooks_scope_to_rehab_property_crosswalk.v1.csv",
                "realbooks-scope-property-crosswalk.v1",
            ),
            tracked_input(
                "data/contracts/insurance/insurance_costbook_training_table.v1.json",
                "insurance-costbook-training-table.v1",
            ),
            tracked_input(
                "data/crosswalks/insurance_2026_q2_unit_crosswalk.v1.csv",
                "insurance-unit-crosswalk.v1",
            ),
            tracked_input(
                "data/contracts/training/insurance_costbook_targets.v1.json",
                "insurance-costbook-targets.v1",
            ),
            tracked_input(
                "data/contracts/reporting/insurance_reporting_calculation.v1.json",
                "insurance-costbook-reporting.v1",
            ),
            tracked_input(
                "data/manifests/insurance_2026_q2_training_evaluation.v1.json",
                "insurance-costbook-evaluation-manifest.v1",
            ),
            tracked_input(
                "data/manifests/insurance_2026_q2_reporting_validation.v1.json",
                "insurance-costbook-reporting-validation.v1",
            ),
            tracked_input(
                "data/reference/realbooks_data_role_registry.v1.csv",
                "realbooks-data-role-registry.v1",
            ),
            tracked_input(
                "src/realbooks_cost_model/ingestion/insurance_costbook.py",
                "insurance-costbook-adapter.v1",
            ),
            tracked_input(
                "src/realbooks_cost_model/training/insurance_costbook.py",
                "insurance-costbook-hierarchy-ridge.v1",
            ),
            tracked_input(
                "src/realbooks_cost_model/reporting/insurance_costbook.py",
                "insurance-costbook-reporting.v1",
            ),
            tracked_input(
                "src/realbooks_cost_model/integration/realbooks_rehab.py",
                "realbooks-rehab-adapter.v1",
            ),
            tracked_input(
                "src/realbooks_cost_model/integration/realbooks_rehab_export.py",
                "realbooks-rehab-read-only-exporter.v1",
            ),
            tracked_input(
                "src/realbooks_cost_model/integration/realbooks_uid_crosswalk_candidates.py",
                "realbooks-production-uid-candidate-builder.v1",
            ),
            tracked_input(
                "src/realbooks_cost_model/integration/realbooks_reviewed_sidecar.py",
                "realbooks-item-scope-reviewed-sidecar.v1",
            ),
            tracked_input(
                "scripts/compile_realbooks_reviewed_sidecar.py",
                "realbooks-reviewed-item-sidecar-compiler.v1",
            ),
            tracked_input(
                "scripts/reconcile_realbooks_rehab_export.py",
                "realbooks-rehab-reconciliation-cli.v1",
            ),
            tracked_input(
                "src/realbooks_cost_model/taxonomy/rehab_taxonomy.py",
                "construction-taxonomy.v1.1",
            ),
            tracked_input(
                "src/realbooks_cost_model/pricing/canonical_evidence.py",
                "canonical-pricing-evidence-builder.v1",
            ),
            tracked_input(
                "src/realbooks_cost_model/pricing/insurance_scope_mapping.py",
                "insurance-job-scope-crosswalk.v1",
            ),
            tracked_input(
                "src/realbooks_cost_model/pricing/insurance_scope_review.py",
                "insurance-job-scope-review-decisions.v1",
            ),
            tracked_input(
                "src/realbooks_cost_model/pricing/component_breakdown.py",
                "pricing-component-breakdown.v2",
            ),
            tracked_input(
                "data/reference/calculator_presentation_taxonomy.v2.json",
                "realbooks-calculator-presentation.2026-08.v2",
            ),
            tracked_input(
                "src/realbooks_cost_model/pricing/presentation_taxonomy.py",
                "calculator-presentation-taxonomy.v2",
            ),
            tracked_input(
                "data/reference/pricing_evidence_quorum_policy.v1.json",
                "pricing-evidence-quorum-policy.2026-08.v1",
            ),
            tracked_input(
                "data/contracts/governance/scope_mapping_governance.v2.json",
                "scope-mapping-governance-contract.v2",
            ),
            tracked_input(
                "data/manifests/scope_mapping_governance_state.v2.json",
                "scope-mapping-governance-state.v2",
            ),
            tracked_input(
                "src/realbooks_cost_model/training/unified_pricing.py",
                "unified-source-aware-pricing-hierarchy.v2",
            ),
            tracked_input(
                "src/realbooks_cost_model/pricing/unified_serving.py",
                "unified-pricing-serving-adapter.v2",
            ),
            tracked_input(
                "scripts/build_insurance_scope_mapping.py",
                "insurance-job-scope-crosswalk-cli.v1",
            ),
            tracked_input(
                "src/realbooks_cost_model/evaluation/geographic_production_readiness.py",
                "geographic-production-readiness.v1",
            ),
            tracked_input(
                "scripts/assess_geographic_production_readiness.py",
                "geographic-production-readiness-cli.v1",
            ),
            tracked_input(
                "app/unified_pricing_calculator.py",
                "unified-pricing-calculator.v9",
            ),
        ],
        "governance": {
            "application_count": 1,
            "estimator_artifact_count": 1,
            "source_systems_are_competing_applications": False,
            "cross_partition_pooling": False,
            "costbook_role": "authoritative_costbook_training_truth",
            "reporting_costbook_role": "authoritative_reporting_costbook",
            "costbook_observed_outcome": False,
            "costbook_geography_precision": "unknown",
            "insurance_scope_mapping_family_count": mapping_family_count,
            "insurance_scope_mapping_approved_family_count": mapping_approved_count,
            "insurance_scope_mapping_human_reviewed_approved_family_count": (
                mapping_human_approved_count
            ),
            "insurance_scope_mapping_human_reviewed_decision_family_count": (
                mapping_human_decision_count
            ),
            "insurance_scope_mapping_unseen_key_policy": (
                "fail_closed_to_manual_review"
            ),
            "component_breakdown_non_additive": True,
            "realbooks_typical_cost_role": "system_allowance",
            "realbooks_estimator_eligible_count": 0,
            "raw_source_metadata_unconstrained_prediction_allowed": False,
            "governed_namespace_key_role": (
                "scope_identity_compatibility_firewall_and_fallback"
            ),
            "geography_prediction_feature": False,
            "synthetic_default_eligible": False,
            "accuracy_claim": False,
            "production_database_writes_authorized": False,
        },
    }
    validate_shared_release_lineage(payload, release)
    return payload


def serialize(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    expected = serialize(build_payload())
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != expected:
            parser.error(
                "version-lineage manifest is missing or stale; run this command without --check"
            )
        print(f"Validated {OUTPUT.relative_to(ROOT)}")
        return 0
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(expected, encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
