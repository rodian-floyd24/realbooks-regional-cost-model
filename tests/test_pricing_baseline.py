from __future__ import annotations

import hashlib
import json
import csv
from pathlib import Path

from realbooks_cost_model.pricing.market_benchmarks import MARKET_BENCHMARK_VERSION
from realbooks_cost_model.pricing.property_estimator import (
    FINISH_ADJUSTMENT_POLICY_VERSION,
    PROPERTY_APPLICATION_VERSION,
    PROPERTY_ESTIMATE_SCHEMA_VERSION,
    PERSISTENCE_SCHEMA_VERSION,
    PROPERTY_PRICING_POLICY_VERSION,
    PROPERTY_PRODUCT_CONTRACT_VERSION,
)
from realbooks_cost_model.pricing.regional_adjustment import (
    GEOGRAPHIC_PRECEDENCE_VERSION,
)
from realbooks_cost_model.evaluation.property_operations import (
    GATE_POLICY_VERSION,
    OPERATIONAL_SCHEMA_VERSION,
    PERFORMANCE_POLICY_VERSION,
)


ROOT = Path(__file__).resolve().parents[1]


def test_frozen_pre_geography_baseline_matches_served_catalog_bytes() -> None:
    manifest_path = ROOT / "data/reference/regional_pricing_baseline.v1.json"
    catalog_path = ROOT / "data/reference/faster_freedom_scope_catalog.csv"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["status"] == "frozen_reproducible_pre_geography_baseline"
    assert manifest["calculation_version"] == "scope-basket-calculation.v1"
    assert manifest["catalog_version"] == "faster-freedom-scope-catalog.v2"
    assert hashlib.sha256(catalog_path.read_bytes()).hexdigest() == manifest[
        "catalog_sha256"
    ]
    assert (
        manifest["served_median_artifact_version"]
        == "catalog-fallback.no-median-artifact"
    )
    assert manifest["research_only_candidate_production_eligible"] is False


def test_frozen_baseline_discloses_source_market_and_no_accuracy_claim() -> None:
    manifest = json.loads(
        (ROOT / "data/reference/regional_pricing_baseline.v1.json").read_text(
            encoding="utf-8"
        )
    )

    assert manifest["operational_policy_anchor"] == "Sarasota County, Florida"
    assert manifest["operational_anchor_status"] == "unvalidated geographic transfer"
    assert manifest["historical_source_geography"] == "St. Louis / Midwest"
    assert manifest["finish_adjustment"] == "none; finish input was capture-only"
    assert manifest["geographic_adjustment"] == "none; identity multiplier"
    assert manifest["accuracy_claim"].startswith("none;")


def test_current_pricing_contract_pins_reference_hashes_and_runtime_versions() -> None:
    manifest = json.loads(
        (ROOT / "data/reference/property_pricing_contract.v1.json").read_text(
            encoding="utf-8"
        )
    )
    expected_artifacts = {
        manifest["frozen_baseline"]["path"]: manifest["frozen_baseline"]["sha256"],
        manifest["catalog"]["path"]: manifest["catalog"]["sha256"],
        manifest["market_guardrail"]["path"]: manifest["market_guardrail"]["sha256"],
        manifest["geography"]["florida_zone_path"]: manifest["geography"][
            "florida_zone_sha256"
        ],
        manifest["geography"]["florida_zone_manifest_path"]: manifest[
            "geography"
        ]["florida_zone_manifest_sha256"],
        manifest["geography"]["florida_county_identity_path"]: manifest[
            "geography"
        ]["florida_county_identity_sha256"],
        manifest["geography"]["state_multiplier_path"]: manifest["geography"][
            "state_multiplier_sha256"
        ],
        manifest["geography"]["state_multiplier_manifest_path"]: manifest[
            "geography"
        ]["state_multiplier_manifest_sha256"],
        manifest["geography"]["zip_crosswalk_path"]: manifest["geography"][
            "zip_crosswalk_sha256"
        ],
    }

    for relative_path, expected_hash in expected_artifacts.items():
        assert hashlib.sha256((ROOT / relative_path).read_bytes()).hexdigest() == (
            expected_hash
        )
    assert manifest["pricing_contract_version"] == PROPERTY_PRODUCT_CONTRACT_VERSION
    assert manifest["property_estimate_schema_version"] == PROPERTY_ESTIMATE_SCHEMA_VERSION
    assert manifest["application_version"] == PROPERTY_APPLICATION_VERSION
    assert manifest["persistence_schema_version"] == PERSISTENCE_SCHEMA_VERSION
    assert manifest["pricing_policy_version"] == PROPERTY_PRICING_POLICY_VERSION
    assert manifest["finish_adjustment"]["version"] == FINISH_ADJUSTMENT_POLICY_VERSION
    assert manifest["market_guardrail"]["version"] == MARKET_BENCHMARK_VERSION
    assert manifest["geography"]["precedence_version"] == GEOGRAPHIC_PRECEDENCE_VERSION
    zone_review = manifest["geography"]["florida_zone_review"]
    assert zone_review["technical_review_status"] == "complete"
    assert zone_review["technical_reviewed_by"] == "Codex-assisted technical review"
    assert zone_review["stakeholder_review_status"] == "approved"
    assert zone_review["stakeholder_reviewed_by"] == "Raymond Odian-Floyd"
    assert "county-to-zone assignments only" in zone_review["review_scope"]
    assert manifest["operational_validation"]["demonstrated_local_accuracy"] is False
    assert manifest["operational_validation"]["operational_schema_version"] == (
        OPERATIONAL_SCHEMA_VERSION
    )
    assert manifest["operational_validation"]["performance_policy_version"] == (
        PERFORMANCE_POLICY_VERSION
    )
    assert manifest["operational_validation"]["gate_policy_version"] == (
        GATE_POLICY_VERSION
    )

    state_path = ROOT / manifest["geography"]["state_multiplier_path"]
    with state_path.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 51
    required = set(manifest["geography"]["state_row_required_lineage"])
    assert required <= set(rows[0])
    assert all(
        row["validation_status"] == "active_official_state_benchmark"
        for row in rows
    )
    assert all(row["cost_role"] == "benchmark_prior" for row in rows)
    assert all(row["eligible_for_training_truth"] == "False" for row in rows)
