from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "data/manifests/unified_pricing_source_inputs.v1.json"


def test_unified_pricing_source_inputs_pin_four_required_sources() -> None:
    payload = json.loads(PATH.read_text(encoding="utf-8"))
    assert payload["schema_version"] == "unified-pricing-source-inputs.v1"
    assert payload["source_record_count"] == 13_520
    assert set(payload["sources"]) == {
        "insurance_2026_q2",
        "faster_freedom",
        "k5",
        "realbooks",
    }
    assert all(source["required"] for source in payload["sources"].values())
    assert payload["validation_policy"] == {
        "fail_closed_on_missing_required_source": True,
        "fail_closed_on_artifact_hash_mismatch": True,
        "fail_closed_on_row_count_mismatch": True,
        "fail_closed_on_schema_version_mismatch": True,
        "allow_path_substitution_with_identical_hash": True,
        "partial_source_check_allowed": True,
        "partial_source_check_requires": "--allow-partial with --check",
        "partial_source_write_allowed": False,
        "synthetic_fallback_allowed": False,
        "source_role_substitution_allowed": False,
    }


def test_unified_pricing_source_input_hashes_and_lineage_are_exact() -> None:
    sources = json.loads(PATH.read_text(encoding="utf-8"))["sources"]
    assert sources["insurance_2026_q2"]["artifact"]["sha256"] == (
        "9e9d2a8bfb098f4d1109ac40ef2ff197217310fabc0aca780d68c54a168be989"
    )
    assert sources["insurance_2026_q2"]["upstream"]["sha256"] == (
        "6076ef5ac258d1cea816d93fc9f90a4b23cb6f441b5a507a7d0a6c19bde0f08b"
    )
    assert sources["faster_freedom"]["artifact"]["sha256"] == (
        "5cc8820d0f3147a371a233426462f085e26d860d830caac282cedae5fc8543d5"
    )
    assert sources["faster_freedom"]["upstream"]["sha256"] == (
        "7016e4c46d413d8cd8b644aa23f5a90ff8386b5dadcb97374baf918bcaee8533"
    )
    assert sources["k5"]["artifact"]["sha256"] == (
        "fbff105186bba3db75dc14d3d98e5b1aa96c12d57657bc7af1b34ac8a5536be4"
    )
    assert sources["k5"]["artifact"]["schema_version"] == (
        "canonical-expense-transactions.local-v1"
    )
    assert sources["realbooks"]["artifact"]["sha256"] == (
        "9ab1c861a8496dead1cf43c03f285b2e582ba322a9763fc06df757708ae99100"
    )
    assert sources["realbooks"]["upstream"]["sha256"] == (
        "e6e572a2a546ce3e91d245d0bc5a90a9f7b14658d8be2941930ae27f4efb6eda"
    )
    assert sources["realbooks"]["governed_crosswalk"]["sha256"] == (
        "604e7eecc94deb2c381ffa2faf0bd0c2c994796371ce551fb0dc9dd8d96b09a3"
    )
    assert sources["realbooks"]["governed_crosswalk"][
        "approved_mapping_count"
    ] == 0


def test_source_input_manifest_does_not_claim_geography_or_production_identity() -> None:
    payload = json.loads(PATH.read_text(encoding="utf-8"))
    governance = payload["governance"]
    realbooks = payload["sources"]["realbooks"]["upstream"]
    assert governance["source_systems_are_competing_applications"] is False
    assert governance["canonical_table_count"] == 1
    assert governance["estimator_artifact_count"] == 1
    assert governance[
        "raw_source_metadata_unconstrained_prediction_allowed"
    ] is False
    assert governance["governed_namespace_key_role"] == (
        "scope_identity_compatibility_firewall_and_fallback"
    )
    assert governance["geographic_prediction_authorized"] is False
    assert realbooks["production_point_in_time_verified"] is False
    assert realbooks["historical_membership_verified"] is False
