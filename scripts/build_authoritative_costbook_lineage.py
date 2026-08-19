"""Generate the authoritative costbook/RealBooks integration version lineage."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data/manifests/authoritative_costbook_version_lineage.v1.json"
GENERATOR_VERSION = "authoritative-costbook-lineage-generator.v1"
GENERATED_AT = "2026-08-18T00:00:00Z"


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


def build_payload() -> dict[str, Any]:
    active_path = ROOT / "data/reference/property_pricing_contract.v1.json"
    active = json.loads(active_path.read_text(encoding="utf-8"))
    return {
        "schema_version": "authoritative-costbook-version-lineage.v1",
        "generator_version": GENERATOR_VERSION,
        "generated_at": GENERATED_AT,
        "serving_effect": "none_not_promoted",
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
            "status": "unchanged_by_costbook_candidate",
        },
        "candidate_integration": {
            "insurance_costbook_version": "insurance-2026-q2.v1",
            "insurance_source_sha256": (
                "6076ef5ac258d1cea816d93fc9f90a4b23cb6f441b5a507a7d0a6c19bde0f08b"
            ),
            "realbooks_schema_contract_version": "realbooks_rehab_schema_contract.v1",
            "realbooks_export_contract_version": "realbooks-rehab-export.v1",
            "crosswalk_version": "realbooks-scope-property-crosswalk.v1",
            "reporting_calculation_version": "insurance-costbook-reporting.v1",
            "reporting_rounding_policy_version": "usd-cent-half-up.v1",
            "training_dataset_version": "insurance-costbook-training-table.v1",
            "training_target_version": "insurance-costbook-targets.v1",
            "model_version": "insurance-costbook-hierarchy-ridge.v1",
            "evaluation_policy_version": "insurance-costbook-grouped-evaluation.v1",
            "promotion_status": "not_promoted_separate_target",
        },
        "input_fingerprint": [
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
                "src/realbooks_cost_model/taxonomy/rehab_taxonomy.py",
                "construction-taxonomy.v1.1",
            ),
        ],
        "governance": {
            "costbook_role": "authoritative_costbook_training_truth",
            "reporting_costbook_role": "authoritative_reporting_costbook",
            "costbook_observed_outcome": False,
            "costbook_geography_precision": "unknown",
            "realbooks_typical_cost_role": "system_allowance",
            "synthetic_default_eligible": False,
        },
    }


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
