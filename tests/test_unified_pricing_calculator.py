"""Serving/UI tests for the governed unified pricing calculator."""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import sys

import pandas as pd
import pytest
from jsonschema import Draft202012Validator
from streamlit.testing.v1 import AppTest

from realbooks_cost_model.training.unified_pricing import (
    UnifiedPricingEstimator,
    artifact_json,
    govern_canonical_evidence,
)
from realbooks_cost_model.pricing.unified_serving import (
    HEAD_ARTIFACT_DEPENDENCIES,
    production_promotion_summary,
)


REPO = Path(__file__).resolve().parents[1]
APP = REPO / "app/unified_pricing_calculator.py"
SPEC = importlib.util.spec_from_file_location("unified_pricing_calculator", APP)
assert SPEC is not None and SPEC.loader is not None
CALCULATOR = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = CALCULATOR
SPEC.loader.exec_module(CALCULATOR)
PUBLIC_BUNDLE_SCRIPT = REPO / "scripts/build_public_pricing_calculator_bundle.py"
PUBLIC_SPEC = importlib.util.spec_from_file_location(
    "build_public_pricing_calculator_bundle", PUBLIC_BUNDLE_SCRIPT
)
assert PUBLIC_SPEC is not None and PUBLIC_SPEC.loader is not None
PUBLIC_BUILDER = importlib.util.module_from_spec(PUBLIC_SPEC)
sys.modules[PUBLIC_SPEC.name] = PUBLIC_BUILDER
PUBLIC_SPEC.loader.exec_module(PUBLIC_BUILDER)


def _row(index: int, **overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "contract_version": "canonical-pricing-evidence.v1",
        "evidence_record_id": f"evidence-{index}",
        "source_record_id": f"source-{index}",
        "source_system": "insurance_2026_q2",
        "source_version": "insurance-2026-q2.v1",
        "source_role": "authoritative_costbook_training_truth",
        "authority": "RealBooks_Aaron",
        "financial_stage": "costbook_price",
        "target_kind": "unit_cost",
        "target_value": 10 + index * 10,
        "price_adjustment_status": "not_applicable_current_costbook",
        "price_adjustment_version": "not_applicable",
        "scope_bridge_status": "not_established",
        "scope_bridge_version": "",
        "scope_bridge_method": "",
        "currency": "USD",
        "scope_id": "paint__interior",
        "scope_namespace": "insurance_controlled_taxonomy",
        "scope_catalog_version": "insurance-costbook-taxonomy.v1",
        "source_scope_key": (
            "insurance_controlled_taxonomy:insurance-costbook-taxonomy.v1:"
            "paint__interior"
        ),
        "canonical_scope_key": "",
        "native_scope_status": "approved",
        "category_normalized": "paint",
        "description_normalized": "Interior paint",
        "work_action": "replacement",
        "adjustment_semantic": "none",
        "raw_unit": "square_foot",
        "normalized_unit": "square_foot",
        "quantity": 1,
        "finish_tier": "standard",
        "material_class": "interior_paint",
        "crew_code": "",
        "crew_trade": "",
        "country": "US",
        "state": "",
        "county": "",
        "zip_code": "",
        "metro_area": "",
        "region_id": "",
        "geography_precision": "unknown",
        "eligible_for_geographic_effect": False,
        "evidence_family_id": f"family-{index}",
        "leakage_group_id": f"leakage-{index}",
        "identity_conflict_group_id": "",
        "estimator_use": "supervised_target",
        "training_eligible": True,
        "evaluation_eligible": True,
        "estimator_eligible": True,
        "compatibility_status": "compatible",
        "compatibility_partition": "base_unit_cost",
        "reason_codes": "",
        "effective_period": "2026-Q2",
        "source_artifact_sha256": "a" * 64,
        "upstream_source_artifact_sha256": "a" * 64,
        "source_locator": "governed-test-fixture",
        "raw_disposition": "training",
    }
    row.update(overrides)
    return row


def _assets(
    tmp_path: Path,
    *,
    extra_rows: list[dict[str, object]] | None = None,
    promoted_heads: frozenset[str] | None = None,
) -> tuple[object, pd.DataFrame, dict[str, object]]:
    rows = [_row(0), _row(1)]
    rows.append(
        _row(
            2,
            source_system="faster_freedom",
            source_role="static_catalog_prior",
            authority="RealBooks",
            financial_stage="investor_planning_prior",
            price_adjustment_status="not_applied",
            scope_namespace="faster_freedom",
            scope_catalog_version="faster-freedom-scope-catalog.v2",
            source_scope_key=(
                "faster_freedom:faster-freedom-scope-catalog.v2:paint__interior"
            ),
            estimator_use="prior_anchor",
            training_eligible=False,
            evaluation_eligible=False,
            source_artifact_sha256="b" * 64,
        )
    )
    rows.extend(extra_rows or [])
    rows.append(
        _row(
            3,
            source_system="synthetic_generator",
            source_role="synthetic_scenario_prior",
            source_artifact_sha256="c" * 64,
        )
    )
    evidence = pd.DataFrame(rows)
    evidence_path = tmp_path / "canonical_pricing_evidence.v1.csv"
    evidence.to_csv(evidence_path, index=False, lineterminator="\n")
    evidence_sha = CALCULATOR.sha256_file(evidence_path)

    admitted = govern_canonical_evidence(evidence).admitted
    dispositions = govern_canonical_evidence(evidence).dispositions
    estimator = UnifiedPricingEstimator().fit_admitted(admitted)
    artifact = estimator.to_artifact(evidence_frame_sha256=evidence_sha)
    artifact["evidence_table"] = {
        "file_name": evidence_path.name,
        "sha256": evidence_sha,
        "row_count": len(evidence),
    }
    model_path = tmp_path / "unified_pricing_estimator.v1.json"
    model_path.write_text(artifact_json(artifact), encoding="utf-8")
    dispositions_path = tmp_path / "unified_pricing_dispositions.v1.csv"
    dispositions.to_csv(dispositions_path, index=False, lineterminator="\n")
    state_path = tmp_path / "florida_rebased_state_multipliers.v1.csv"
    state_path.write_bytes(CALCULATOR.DEFAULT_STATE_MULTIPLIERS_PATH.read_bytes())
    current_hashes = {
        "model": CALCULATOR.sha256_file(model_path),
        "evaluation": "9" * 64,
        "canonical_evidence": evidence_sha,
        "dispositions": CALCULATOR.sha256_file(dispositions_path),
        "state_adjustment": CALCULATOR.sha256_file(state_path),
    }
    promoted = (
        frozenset(
            partition
            for partition in artifact["heads"]
            if partition != "scope_job_cost"
        )
        if promoted_heads is None
        else promoted_heads
    )
    head_roles = {
        "base_unit_cost": "all_in_unit_cost_predictive",
        "scope_job_cost": "job_scope_planning_prior",
        "labor_unit_cost": "explanatory_component",
        "material_unit_cost": "explanatory_component",
        "equipment_unit_cost": "explanatory_component",
        "crew_hourly_rate": "labor_rate_diagnostic",
        "crew_manhours_per_unit": "labor_productivity_diagnostic",
        "historical_line_item_total": "historical_billing_line_item",
        "historical_transaction_total": "historical_billing_total",
    }
    head_policies: dict[str, object] = {}
    for partition in artifact["heads"]:
        is_promoted = partition in promoted
        classification = (
            "prior_only"
            if partition == "scope_job_cost"
            else "eligible" if is_promoted else "rejected"
        )
        decision = "internal_candidate" if is_promoted else "not_promoted"
        promotion = (
            {
                "decision": "production_promoted",
                "decision_id": f"fixture-{partition}-promotion",
                "reviewer_id": "pricing_governance_reviewer",
                "reviewed_at": "2026-08-23T00:00:00+00:00",
                "compatibility_partition": partition,
                "evaluation_version": "unified-pricing-head-evaluation.v1",
                "release_version": CALCULATOR.RELEASE_VERSION,
                "artifact_hashes": {
                    name: digest
                    for name, digest in current_hashes.items()
                    if HEAD_ARTIFACT_DEPENDENCIES[partition][name]
                    != "not_applicable"
                },
            }
            if is_promoted
            else None
        )
        head_policies[partition] = {
            "schema_version": CALCULATOR.HEAD_SERVING_POLICY_VERSION,
            "compatibility_partition": partition,
            "head_role": head_roles[partition],
            "classification": classification,
            "evaluation_decision": decision,
            "decision_reason_codes": [
                "internal_candidate_only_not_a_production_or_accuracy_claim"
            ],
            "production_blockers": (
                []
                if is_promoted
                else ["no_recorded_human_production_promotion_decision"]
            ),
            "evaluation_version": "unified-pricing-head-evaluation.v1",
            "release_version": CALCULATOR.RELEASE_VERSION,
            "artifact_hash_bindings": {
                name: {
                    "requirement": HEAD_ARTIFACT_DEPENDENCIES[partition][name],
                    "sha256": (
                        digest
                        if HEAD_ARTIFACT_DEPENDENCIES[partition][name]
                        != "not_applicable"
                        else None
                    ),
                }
                for name, digest in current_hashes.items()
            },
            "production_promotion": promotion,
        }
    release_path = tmp_path / "unified_pricing_release.v2.json"
    release_path.write_text(
        json.dumps(
            {
                "schema_version": CALCULATOR.RELEASE_MANIFEST_VERSION,
                "release_version": CALCULATOR.RELEASE_VERSION,
                "evaluation_version": "unified-pricing-head-evaluation.v1",
                "generator_version": "unified-pricing-release-builder.v2",
                "architecture": {
                    "application_count": 1,
                    "estimator_artifact_count": 1,
                    "cross_partition_pooling": False,
                    "geography_is_prediction_feature": False,
                    "raw_source_metadata_unconstrained_prediction_allowed": False,
                    "accuracy_claim": False,
                    "production_database_writes_authorized": False,
                    "production_promotion_summary": production_promotion_summary(
                        head_policies
                    ),
                    "streamlit_calculator_version": CALCULATOR.CALCULATOR_VERSION,
                    "streamlit_allowance_calculation_version": (
                        CALCULATOR.ALLOWANCE_CALCULATION_VERSION
                    ),
                    "streamlit_project_calculation_version": (
                        CALCULATOR.PROJECT_CALCULATION_VERSION
                    ),
                    "streamlit_multi_scope_project_enabled": True,
                    "streamlit_contingency_rate": str(
                        CALCULATOR.CONTINGENCY_RATE
                    ),
                    "streamlit_stale_result_blocking": True,
                    "lookup_cell_source_lineage_required": True,
                    "streamlit_default_serving_mode": (
                        CALCULATOR.GOVERNED_RECOMMENDATION
                    ),
                    "streamlit_available_serving_modes": [
                        CALCULATOR.GOVERNED_RECOMMENDATION,
                        CALCULATOR.INTERNAL_RESEARCH,
                    ],
                    "head_serving_policy_version": (
                        CALCULATOR.HEAD_SERVING_POLICY_VERSION
                    ),
                    "streamlit_product_head_roles": sorted(
                        CALCULATOR.PRODUCT_HEAD_ROLES
                    ),
                    "streamlit_release_hash_binding": (
                        "artifacts.model.sha256, artifacts.evaluation.sha256, "
                        "artifacts.canonical_evidence.sha256, "
                        "artifacts.dispositions.sha256, and state_adjustment.sha256"
                    ),
                    "component_breakdown_is_non_additive": True,
                    "component_breakdown_reconciles_to_all_in_base": True,
                },
                "state_adjustment": {
                    "version": CALCULATOR.STATE_MULTIPLIER_VERSION,
                    "sha256": CALCULATOR.sha256_file(state_path),
                    "row_count": 50,
                    "baseline_state": "FL",
                    "baseline_multiplier": "1.00000000",
                    "geography_level": "state",
                    "validation_status": "provisional_benchmark_adjustment",
                    "cost_role": "benchmark_prior",
                    "eligible_for_training_truth": False,
                    "applied_after_model_lookup": True,
                    "model_prediction_feature": False,
                },
                "population": {
                    "estimator_eligible_count": len(admitted),
                },
                "head_serving_policies": head_policies,
                "model": {
                    "head_results": {
                        partition: {
                            "promotion_decision": {
                                "compatibility_partition": partition,
                                "classification": policy["classification"],
                                "decision": policy["evaluation_decision"],
                                "reason_codes": policy["decision_reason_codes"],
                            }
                        }
                        for partition, policy in head_policies.items()
                    }
                },
                "artifacts": {
                    "model": {"sha256": current_hashes["model"]},
                    "evaluation": {"sha256": current_hashes["evaluation"]},
                    "canonical_evidence": {"sha256": evidence_sha},
                    "dispositions": {
                        "sha256": CALCULATOR.sha256_file(dispositions_path)
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    paths = CALCULATOR.CalculatorPaths(
        model=model_path,
        evidence=evidence_path,
        dispositions=dispositions_path,
        release=release_path,
        state_multipliers=state_path,
        expected_release_sha256=CALCULATOR.sha256_file(release_path),
    )
    return paths, evidence, artifact


def _presentation_rows() -> list[dict[str, object]]:
    return [
        _row(
            10,
            scope_id="electrical",
            source_scope_key=(
                "insurance_controlled_taxonomy:insurance-costbook-taxonomy.v1:electrical"
            ),
            category_normalized="install wiring",
            description_normalized="(#10 2 wire with ground Romex)",
            work_action="installation",
            normalized_unit="linear_foot",
            raw_unit="linear_foot",
            material_class="unspecified",
            finish_tier="unspecified",
            target_value=3.61,
        ),
        _row(
            11,
            scope_id="electrical",
            source_scope_key=(
                "insurance_controlled_taxonomy:insurance-costbook-taxonomy.v1:electrical"
            ),
            category_normalized="install wiring",
            description_normalized="(#12 2 wire with ground Romex)",
            work_action="installation",
            normalized_unit="linear_foot",
            raw_unit="linear_foot",
            material_class="unspecified",
            finish_tier="unspecified",
            target_value=2.75,
        ),
        _row(
            12,
            scope_id="roofing",
            source_scope_key=(
                "insurance_controlled_taxonomy:insurance-costbook-taxonomy.v1:roofing"
            ),
            category_normalized="asphalt shingles",
            description_normalized="architectural grade",
            work_action="replacement",
            normalized_unit="square_foot",
            raw_unit="square_foot",
            material_class="unspecified",
            finish_tier="unspecified",
            target_value=6.5,
        ),
    ]


def _component_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    values = {
        "labor_unit_cost": 4.0,
        "material_unit_cost": 5.0,
        "equipment_unit_cost": 1.0,
    }
    index = 20
    for partition, value in values.items():
        for _ in range(2):
            rows.append(
                _row(
                    index,
                    target_kind=partition,
                    compatibility_partition=partition,
                    target_value=value,
                )
            )
            index += 1
    return rows


def _configure_app(
    paths: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(CALCULATOR.MODEL_PATH_ENV, str(paths.model))
    monkeypatch.setenv(CALCULATOR.EVIDENCE_PATH_ENV, str(paths.evidence))
    monkeypatch.setenv(
        CALCULATOR.DISPOSITIONS_PATH_ENV,
        str(paths.dispositions),
    )
    monkeypatch.setenv(CALCULATOR.RELEASE_PATH_ENV, str(paths.release))
    monkeypatch.setenv(
        CALCULATOR.STATE_MULTIPLIERS_PATH_ENV,
        str(paths.state_multipliers),
    )
    monkeypatch.setenv(
        CALCULATOR.RELEASE_SHA256_ENV,
        CALCULATOR.sha256_file(paths.release),
    )


def _repin_model(paths: object) -> object:
    release = json.loads(paths.release.read_text(encoding="utf-8"))
    model_sha256 = CALCULATOR.sha256_file(paths.model)
    release["artifacts"]["model"]["sha256"] = model_sha256
    for policy in release["head_serving_policies"].values():
        policy["artifact_hash_bindings"]["model"]["sha256"] = model_sha256
        promotion = policy.get("production_promotion")
        if promotion is not None:
            promotion["artifact_hashes"]["model"] = model_sha256
    paths.release.write_text(json.dumps(release), encoding="utf-8")
    return CALCULATOR.CalculatorPaths(
        model=paths.model,
        evidence=paths.evidence,
        dispositions=paths.dispositions,
        release=paths.release,
        state_multipliers=paths.state_multipliers,
        expected_release_sha256=CALCULATOR.sha256_file(paths.release),
    )


def _load_rewritten_model(paths: object, payload: dict[str, object]) -> object:
    """Persist a synthetic model mutation and rebind the fixture release."""

    paths.model.write_text(json.dumps(payload), encoding="utf-8")
    return CALCULATOR.load_calculator_assets(_repin_model(paths))


def _publication_authorization(assets: object) -> tuple[dict[str, object], str]:
    release = assets.release_payload
    assert isinstance(release, dict)
    record: dict[str, object] = {
        "schema_version": CALCULATOR.PUBLICATION_AUTHORIZATION_VERSION,
        "authorization_id": "synthetic-publication-authorization-v1",
        "decision": "public_distribution_authorized",
        "reviewer_id": "synthetic_publication_reviewer",
        "reviewed_at": "2026-08-23T00:00:00+00:00",
        "bundle_schema_version": CALCULATOR.PUBLIC_BUNDLE_VERSION,
        "bundle_version": PUBLIC_BUILDER.PUBLIC_BUNDLE_RELEASE_VERSION,
        "source_release_version": release["release_version"],
        "source_release_manifest_sha256": assets.release_manifest_sha256,
        "artifact_hashes": {
            "model": assets.model_sha256,
            "evaluation": release["artifacts"]["evaluation"]["sha256"],
            "canonical_evidence": assets.evidence_sha256,
            "dispositions": assets.dispositions_sha256,
            "release_manifest": assets.release_manifest_sha256,
            "state_adjustment": assets.state_multipliers_sha256,
        },
    }
    return record, PUBLIC_BUILDER._sha256_bytes(
        PUBLIC_BUILDER._stable_json_bytes(record)
    )


def _authorized_public_payloads(
    assets: object,
) -> tuple[dict[str, object], dict[str, object]]:
    authorization, expected_sha256 = _publication_authorization(assets)
    return PUBLIC_BUILDER.build_payloads_from_assets(
        assets,
        publication_authorization=authorization,
        expected_authorization_sha256=expected_sha256,
    )


def test_configured_paths_use_explicit_overrides() -> None:
    paths = CALCULATOR.configured_paths(
        {
            CALCULATOR.MODEL_PATH_ENV: "/tmp/governed-model.json",
            CALCULATOR.EVIDENCE_PATH_ENV: "/tmp/governed-evidence.csv",
            CALCULATOR.DISPOSITIONS_PATH_ENV: "/tmp/governed-dispositions.csv",
            CALCULATOR.RELEASE_PATH_ENV: "/tmp/governed-release.json",
            CALCULATOR.STATE_MULTIPLIERS_PATH_ENV: "/tmp/governed-states.csv",
            CALCULATOR.RELEASE_SHA256_ENV: "d" * 64,
        }
    )
    assert paths.model == Path("/tmp/governed-model.json")
    assert paths.evidence == Path("/tmp/governed-evidence.csv")
    assert paths.dispositions == Path("/tmp/governed-dispositions.csv")
    assert paths.release == Path("/tmp/governed-release.json")
    assert paths.state_multipliers == Path("/tmp/governed-states.csv")
    assert paths.expected_release_sha256 == "d" * 64


def test_public_paths_use_explicit_overrides() -> None:
    paths = CALCULATOR.configured_public_paths(
        {
            CALCULATOR.PUBLIC_BUNDLE_PATH_ENV: "/tmp/public-bundle.json",
            CALCULATOR.PUBLIC_BUNDLE_MANIFEST_PATH_ENV: "/tmp/public-manifest.json",
            CALCULATOR.STATE_MULTIPLIERS_PATH_ENV: "/tmp/states.csv",
            CALCULATOR.PUBLIC_BUNDLE_MANIFEST_SHA256_ENV: "e" * 64,
        }
    )
    assert paths.bundle == Path("/tmp/public-bundle.json")
    assert paths.manifest == Path("/tmp/public-manifest.json")
    assert paths.state_multipliers == Path("/tmp/states.csv")
    assert paths.expected_manifest_sha256 == "e" * 64


def test_private_loader_parses_the_exact_state_bytes_it_hashes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    original_read = CALCULATOR._read_artifact_bytes
    original_state = pd.read_csv(private_paths.state_multipliers, dtype="string")
    original_al = float(
        original_state.loc[original_state["state"].eq("AL"), "multiplier"].iloc[0]
    )

    def swap_after_read(path: Path, *, label: str) -> bytes:
        exact_bytes = original_read(path, label=label)
        if path == private_paths.state_multipliers:
            replacement = original_state.copy()
            al = replacement["state"].eq("AL")
            replacement.loc[al, "multiplier"] = "10.00000000"
            replacement.loc[al, "source_index"] = (
                replacement.loc[al, "baseline_index"].astype(float) * 10
            ).map(lambda value: f"{value:.8f}")
            replacement.to_csv(path, index=False)
        return exact_bytes

    monkeypatch.setattr(CALCULATOR, "_read_artifact_bytes", swap_after_read)
    assets = CALCULATOR.load_calculator_assets(private_paths)

    assert float(assets.state_multipliers["AL"].multiplier) == pytest.approx(
        original_al
    )
    assert float(
        pd.read_csv(private_paths.state_multipliers)
        .loc[lambda frame: frame["state"].eq("AL"), "multiplier"]
        .iloc[0]
    ) == pytest.approx(10.0)


def test_public_bundle_builder_requires_independently_anchored_authorization(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)

    with pytest.raises(ValueError, match="publication is blocked"):
        PUBLIC_BUILDER.build_payloads_from_assets(private_assets)

    authorization, expected_sha256 = _publication_authorization(private_assets)
    authorization["reviewed_at"] = "2026-08-24T00:00:00+00:00"
    with pytest.raises(ValueError, match="independent trust anchor"):
        PUBLIC_BUILDER.build_payloads_from_assets(
            private_assets,
            publication_authorization=authorization,
            expected_authorization_sha256=expected_sha256,
        )

    authorization, _ = _publication_authorization(private_assets)
    authorization["artifact_hashes"]["model"] = "0" * 64
    tampered_sha256 = PUBLIC_BUILDER._sha256_bytes(
        PUBLIC_BUILDER._stable_json_bytes(authorization)
    )
    with pytest.raises(ValueError, match="artifact bindings are stale"):
        PUBLIC_BUILDER.build_payloads_from_assets(
            private_assets,
            publication_authorization=authorization,
            expected_authorization_sha256=tampered_sha256,
        )


def test_public_bundle_builder_uses_retained_validated_release_payload(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    retained_release = private_assets.release_payload
    assert isinstance(retained_release, dict)
    original_schema_version = retained_release["schema_version"]
    authorization, expected_sha256 = _publication_authorization(private_assets)

    replaced_release = deepcopy(retained_release)
    replaced_release["schema_version"] = "forged-release-schema.v9"
    private_paths.release.write_text(
        json.dumps(replaced_release),
        encoding="utf-8",
    )

    bundle, _ = PUBLIC_BUILDER.build_payloads_from_assets(
        private_assets,
        publication_authorization=authorization,
        expected_authorization_sha256=expected_sha256,
    )

    assert bundle["lineage"]["source_release_schema_version"] == (
        original_schema_version
    )
    assert json.loads(private_paths.release.read_text(encoding="utf-8"))[
        "schema_version"
    ] == "forged-release-schema.v9"


@pytest.mark.parametrize(
    "mutable_view",
    ["model_payload", "release_payload", "head_policies", "choices"],
)
def test_public_bundle_builder_ignores_mutated_parsed_asset_views(
    tmp_path: Path,
    mutable_view: str,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    authorization, expected_sha256 = _publication_authorization(private_assets)
    expected = PUBLIC_BUILDER.build_payloads_from_assets(
        private_assets,
        publication_authorization=authorization,
        expected_authorization_sha256=expected_sha256,
    )

    if mutable_view == "model_payload":
        head = next(iter(private_assets.model_payload["heads"].values()))
        cell = next(
            cell
            for level in head["lookup_levels"]
            for cell in level["cells"]
        )
        cell["weighted_median"] = 999_999.0
    elif mutable_view == "release_payload":
        assert isinstance(private_assets.release_payload, dict)
        private_assets.release_payload["schema_version"] = (
            "forged-release-schema.v9"
        )
    elif mutable_view == "head_policies":
        policy = next(iter(private_assets.head_policies.values()))
        policy["evaluation_version"] = "forged-evaluation.v9"
    else:
        private_assets.choices.loc[:, "controlled_scope_label"] = (
            "FORGED MUTABLE CHOICE"
        )

    actual = PUBLIC_BUILDER.build_payloads_from_assets(
        private_assets,
        publication_authorization=authorization,
        expected_authorization_sha256=expected_sha256,
    )

    assert actual == expected


def test_public_bundle_cli_cannot_write_without_authorization(tmp_path: Path) -> None:
    bundle_path = tmp_path / "blocked-bundle.json"
    manifest_path = tmp_path / "blocked-manifest.json"

    with pytest.raises(SystemExit, match="public bundle BLOCKED"):
        PUBLIC_BUILDER.main(
            [
                "--bundle",
                str(bundle_path),
                "--manifest",
                str(manifest_path),
            ]
        )

    assert not bundle_path.exists()
    assert not manifest_path.exists()


def test_public_bundle_loader_always_requires_deployment_trust_anchor(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(bundle))
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))

    with pytest.raises(CALCULATOR.CalculatorSetupError, match="every public bundle"):
        CALCULATOR.load_public_calculator_assets(
            CALCULATOR.PublicCalculatorPaths(
                bundle=bundle_path,
                manifest=manifest_path,
                state_multipliers=private_paths.state_multipliers,
            )
        )


def test_public_bundle_authorization_must_match_trusted_manifest(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    bundle["publication"]["authorization_id"] = "different-authorization-v1"
    bundle_bytes = PUBLIC_BUILDER._stable_json_bytes(bundle)
    manifest["bundle"]["sha256"] = PUBLIC_BUILDER._sha256_bytes(bundle_bytes)
    manifest["bundle"]["file_size"] = len(bundle_bytes)
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(bundle_bytes)
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="authorization does not match",
    ):
        CALCULATOR.load_public_calculator_assets(
            CALCULATOR.PublicCalculatorPaths(
                bundle=bundle_path,
                manifest=manifest_path,
                state_multipliers=private_paths.state_multipliers,
                expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
            )
        )


@pytest.mark.parametrize(
    ("bundle_path", "replacement", "message"),
    [
        (
            ("publication", "authorization_recorded_at"),
            "2031-01-01T00:00:00+00:00",
            "authorization does not match",
        ),
        (
            ("effective_at",),
            "2031-01-01",
            "effective date contradicts",
        ),
    ],
)
def test_public_bundle_duplicates_must_match_trusted_manifest(
    tmp_path: Path,
    bundle_path: tuple[str, ...],
    replacement: str,
    message: str,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    target = bundle
    for key in bundle_path[:-1]:
        nested = target[key]
        assert isinstance(nested, dict)
        target = nested
    target[bundle_path[-1]] = replacement
    bundle_bytes = PUBLIC_BUILDER._stable_json_bytes(bundle)
    manifest["bundle"]["sha256"] = PUBLIC_BUILDER._sha256_bytes(bundle_bytes)
    manifest["bundle"]["file_size"] = len(bundle_bytes)
    serialized_manifest = PUBLIC_BUILDER._stable_json_bytes(manifest)
    local_bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    local_bundle_path.write_bytes(bundle_bytes)
    manifest_path.write_bytes(serialized_manifest)

    with pytest.raises(CALCULATOR.CalculatorSetupError, match=message):
        CALCULATOR.load_public_calculator_assets(
            CALCULATOR.PublicCalculatorPaths(
                bundle=local_bundle_path,
                manifest=manifest_path,
                state_multipliers=private_paths.state_multipliers,
                expected_manifest_sha256=PUBLIC_BUILDER._sha256_bytes(
                    serialized_manifest
                ),
            )
        )


def test_public_bundle_loader_enforces_closed_schema_after_rebinding(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    bundle["model"]["private_customer_data"] = [
        {"customer_secret": "synthetic-sensitive-value"}
    ]
    bundle_bytes = PUBLIC_BUILDER._stable_json_bytes(bundle)
    manifest["bundle"]["sha256"] = PUBLIC_BUILDER._sha256_bytes(bundle_bytes)
    manifest["bundle"]["file_size"] = len(bundle_bytes)
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(bundle_bytes)
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="violates its closed schema",
    ):
        CALCULATOR.load_public_calculator_assets(
            CALCULATOR.PublicCalculatorPaths(
                bundle=bundle_path,
                manifest=manifest_path,
                state_multipliers=private_paths.state_multipliers,
                expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
            )
        )


def test_public_loader_parses_the_exact_bundle_bytes_it_hashes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    head = next(iter(bundle["model"]["heads"].values()))
    cell = next(
        cell
        for level in head["lookup_levels"]
        for cell in level["cells"]
    )
    original_median = float(cell["weighted_median"])
    replacement = deepcopy(bundle)
    replacement_head = next(iter(replacement["model"]["heads"].values()))
    replacement_cell = next(
        cell
        for level in replacement_head["lookup_levels"]
        for cell in level["cells"]
    )
    replacement_cell["weighted_median"] = 999_999.0
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(bundle))
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))
    original_read = CALCULATOR._read_artifact_bytes

    def swap_after_read(path: Path, *, label: str) -> bytes:
        exact_bytes = original_read(path, label=label)
        if path == bundle_path:
            path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(replacement))
        return exact_bytes

    monkeypatch.setattr(CALCULATOR, "_read_artifact_bytes", swap_after_read)
    assets = CALCULATOR.load_public_calculator_assets(
        CALCULATOR.PublicCalculatorPaths(
            bundle=bundle_path,
            manifest=manifest_path,
            state_multipliers=private_paths.state_multipliers,
            expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
        )
    )
    loaded_head = next(iter(assets.model_payload["heads"].values()))
    loaded_cell = next(
        cell
        for level in loaded_head["lookup_levels"]
        for cell in level["cells"]
    )

    assert float(loaded_cell["weighted_median"]) == pytest.approx(original_median)
    assert replacement_cell["weighted_median"] == 999_999.0


def test_public_bundle_loader_rejects_undeclared_manifest_fields(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    manifest["private_customer_data"] = "synthetic-sensitive-value"
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(bundle))
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="undeclared or missing fields",
    ):
        CALCULATOR.load_public_calculator_assets(
            CALCULATOR.PublicCalculatorPaths(
                bundle=bundle_path,
                manifest=manifest_path,
                state_multipliers=private_paths.state_multipliers,
                expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
            )
        )


@pytest.mark.parametrize(
    ("section", "field", "false_value"),
    [
        ("bundle", "file_size", 1),
        ("bundle", "choice_count", 999_999),
        ("bundle", "model_version", "false-model-version"),
        ("bundle", "source_model_sha256", "0" * 64),
        ("bundle", "source_release_manifest_sha256", "0" * 64),
        ("bundle", "contains_private_row_records", True),
        ("bundle", "contains_public_derived_values", False),
        ("state_adjustment", "cost_role", "observed_transaction_truth"),
        ("state_adjustment", "validation_status", "production_validated"),
    ],
)
def test_public_bundle_loader_cross_binds_every_manifest_control(
    tmp_path: Path,
    section: str,
    field: str,
    false_value: object,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    manifest[section][field] = false_value
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(bundle))
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="invalid|contradictory",
    ):
        CALCULATOR.load_public_calculator_assets(
            CALCULATOR.PublicCalculatorPaths(
                bundle=bundle_path,
                manifest=manifest_path,
                state_multipliers=private_paths.state_multipliers,
                expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
            )
        )


def test_public_bundle_schema_closes_model_policy_and_privacy_fields(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, _ = _authorized_public_payloads(private_assets)
    schema = json.loads(
        (
            REPO
            / "data/contracts/serving/public_pricing_calculator_bundle.v2.json"
        ).read_text(encoding="utf-8")
    )
    validator = Draft202012Validator(
        schema,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )

    assert not list(validator.iter_errors(bundle))

    private_model = deepcopy(bundle)
    private_model["model"]["private_row_records"] = [{"property_id": "private"}]
    assert list(validator.iter_errors(private_model))

    private_head = deepcopy(bundle)
    first_head = next(iter(private_head["model"]["heads"].values()))
    private_head["model"]["heads"]["private_customer_head"] = first_head
    assert list(validator.iter_errors(private_head))

    private_policy = deepcopy(bundle)
    first_policy = next(iter(private_policy["head_serving_policies"].values()))
    first_policy["reviewer_email"] = "private@example.com"
    assert list(validator.iter_errors(private_policy))

    malformed_promotion = deepcopy(bundle)
    first_policy = next(
        iter(malformed_promotion["head_serving_policies"].values())
    )
    first_policy["production_promotion"] = {
        "decision": "production_promoted",
        "reviewer_email": "private@example.com",
    }
    assert list(validator.iter_errors(malformed_promotion))


def test_public_bundle_serves_without_private_row_tables(tmp_path: Path) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    serialized_bundle = json.dumps(bundle, sort_keys=True)
    serialized_manifest = json.dumps(manifest, sort_keys=True)
    assert "evidence_table" not in bundle["model"]
    assert "file_name" not in serialized_bundle
    assert '"path"' not in serialized_bundle
    assert '"path"' not in serialized_manifest
    assert "insurance_2026_q2" not in serialized_bundle
    assert "faster_freedom" not in serialized_bundle
    assert all(
        row["source_system"] in CALCULATOR.PUBLIC_SOURCE_DISPLAY_NAMES.values()
        for row in bundle["choices"]
    )
    assert all(
        row["source_role"] in CALCULATOR.PUBLIC_SOURCE_ROLE_DISPLAY_NAMES
        for row in bundle["choices"]
    )
    assert all(
        str(row["canonical_scope_key"]).startswith("public_scope:")
        and row["source_scope_key"] is None
        for row in bundle["choices"]
    )
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(bundle))
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))
    public_paths = CALCULATOR.PublicCalculatorPaths(
        bundle=bundle_path,
        manifest=manifest_path,
        state_multipliers=private_paths.state_multipliers,
        expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
    )

    assets = CALCULATOR.load_public_calculator_assets(public_paths)

    assert len(assets.choices) == 1
    assert not CALCULATOR.FORBIDDEN_PUBLIC_CHOICE_COLUMNS.intersection(
        assets.choices.columns
    )
    assert set(assets.choices["source_system"]) == {"Insurance Q2 costbook"}
    response = CALCULATOR.estimate_choice(
        assets, assets.choices.iloc[0], quantity=3
    )
    assert response.status == "estimated"
    assert response.extended_estimate == pytest.approx(30)


def test_public_bundle_rejects_private_identity_column(tmp_path: Path) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    bundle["choices"][0]["evidence_record_id"] = "private-row"
    bundle_bytes = PUBLIC_BUILDER._stable_json_bytes(bundle)
    manifest["bundle"]["sha256"] = PUBLIC_BUILDER._sha256_bytes(bundle_bytes)
    manifest["bundle"]["file_size"] = len(bundle_bytes)
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(bundle_bytes)
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))

    with pytest.raises(CALCULATOR.CalculatorSetupError, match="closed schema"):
        CALCULATOR.load_public_calculator_assets(
            CALCULATOR.PublicCalculatorPaths(
                bundle=bundle_path,
                manifest=manifest_path,
                state_multipliers=private_paths.state_multipliers,
                expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
            )
        )


def test_v1_public_manifest_is_rejected_under_v2_trust_semantics() -> None:
    manifest_path = (
        REPO
        / "artifacts/public/unified_pricing_calculator_bundle.v1.manifest.json"
    )
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    with pytest.raises(CALCULATOR.CalculatorSetupError, match="unsupported"):
        CALCULATOR._validate_public_bundle_manifest(
            payload,
            bundle_sha256=payload["bundle"]["sha256"],
            bundle_file_size=payload["bundle"]["file_size"],
            state_multipliers_sha256=payload["state_adjustment"]["sha256"],
        )


def test_public_bundle_builder_rejects_private_path_like_lineage_values(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    model_payload = json.loads(private_paths.model.read_text(encoding="utf-8"))
    source_lineage = model_payload["heads"]["base_unit_cost"][
        "source_lineage"
    ]
    source_lineage["insurance_2026_q2"]["source_versions"].append(
        "/private/customer/export.csv"
    )
    private_assets = _load_rewritten_model(private_paths, model_payload)

    with pytest.raises(ValueError, match="non-public value"):
        _authorized_public_payloads(private_assets)


def test_public_bundle_builder_rejects_private_lineage_key(tmp_path: Path) -> None:
    private_paths, _, _ = _assets(tmp_path)
    model_payload = json.loads(private_paths.model.read_text(encoding="utf-8"))
    source_lineage = model_payload["heads"]["base_unit_cost"][
        "source_lineage"
    ]
    source_lineage["insurance_2026_q2"]["source_record_id"] = "private-row"
    private_assets = _load_rewritten_model(private_paths, model_payload)

    with pytest.raises(ValueError, match="private field"):
        _authorized_public_payloads(private_assets)


def test_public_bundle_builder_rejects_invalid_raw_hash_fallback(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    model_payload = json.loads(private_paths.model.read_text(encoding="utf-8"))
    hashes = model_payload["heads"]["base_unit_cost"][
        "source_artifact_sha256s"
    ]
    hashes["insurance_2026_q2"] = ["not-a-sha256"]
    private_assets = _load_rewritten_model(private_paths, model_payload)

    with pytest.raises(ValueError, match="invalid source artifact hash"):
        _authorized_public_payloads(private_assets)


def test_public_bundle_builder_rejects_noncanonical_uppercase_hash(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    model_payload = json.loads(private_paths.model.read_text(encoding="utf-8"))
    hashes = model_payload["heads"]["base_unit_cost"][
        "source_artifact_sha256s"
    ]
    hashes["insurance_2026_q2"] = ["A" * 64]
    private_assets = _load_rewritten_model(private_paths, model_payload)

    with pytest.raises(ValueError, match="invalid source artifact hash"):
        _authorized_public_payloads(private_assets)


def test_public_bundle_rejects_non_allowlisted_lineage_field(tmp_path: Path) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    bundle["lineage"]["property_id"] = "private-property"
    bundle_bytes = PUBLIC_BUILDER._stable_json_bytes(bundle)
    manifest["bundle"]["sha256"] = PUBLIC_BUILDER._sha256_bytes(bundle_bytes)
    manifest["bundle"]["file_size"] = len(bundle_bytes)
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(bundle_bytes)
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))

    with pytest.raises(CALCULATOR.CalculatorSetupError, match="closed schema"):
        CALCULATOR.load_public_calculator_assets(
            CALCULATOR.PublicCalculatorPaths(
                bundle=bundle_path,
                manifest=manifest_path,
                state_multipliers=private_paths.state_multipliers,
                expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
            )
        )


def test_public_bundle_rejects_policy_hash_inconsistent_with_lineage(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    bundle["lineage"]["model_sha256"] = "0" * 64
    bundle_bytes = PUBLIC_BUILDER._stable_json_bytes(bundle)
    manifest["bundle"]["sha256"] = PUBLIC_BUILDER._sha256_bytes(bundle_bytes)
    manifest["bundle"]["file_size"] = len(bundle_bytes)
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(bundle_bytes)
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="contradictory source_model_sha256|stale model hash",
    ):
        CALCULATOR.load_public_calculator_assets(
            CALCULATOR.PublicCalculatorPaths(
                bundle=bundle_path,
                manifest=manifest_path,
                state_multipliers=private_paths.state_multipliers,
                expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
            )
        )


def test_public_bundle_rejects_non_product_head_choice(tmp_path: Path) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    bundle["choices"][0]["compatibility_partition"] = "labor_unit_cost"
    bundle_bytes = PUBLIC_BUILDER._stable_json_bytes(bundle)
    manifest["bundle"]["sha256"] = PUBLIC_BUILDER._sha256_bytes(bundle_bytes)
    manifest["bundle"]["file_size"] = len(bundle_bytes)
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(bundle_bytes)
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))

    with pytest.raises(CALCULATOR.CalculatorSetupError, match="non-product"):
        CALCULATOR.load_public_calculator_assets(
            CALCULATOR.PublicCalculatorPaths(
                bundle=bundle_path,
                manifest=manifest_path,
                state_multipliers=private_paths.state_multipliers,
                expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
            )
        )


def test_assets_require_exact_evidence_hash_and_governed_choices(tmp_path: Path) -> None:
    paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(paths)

    assert len(assets.choices) == 1
    assert set(assets.choices["source_system"]) == {"insurance_2026_q2"}
    assert "faster_freedom" not in set(assets.choices["source_system"])
    assert not assets.choices["source_system"].str.contains("synthetic").any()
    assert set(assets.choices["compatibility_partition"]) == {"base_unit_cost"}
    assert set(assets.choices["normalized_unit"]) == {"square_foot"}
    assert CALCULATOR.load_calculator_assets(paths) is assets


def test_choice_estimate_extends_quantity_and_returns_lineage(tmp_path: Path) -> None:
    paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    signature = CALCULATOR.calculation_signature(
        assets,
        selected,
        quantity=3,
        state_multiplier=assets.state_multipliers["FL"],
        postal_code="33101",
    )
    response = CALCULATOR.estimate_choice(
        assets,
        selected,
        quantity=3,
        calculation_fingerprint=signature,
    )

    assert response.status == "estimated"
    assert response.unit_estimate == 10
    assert response.extended_estimate == 30
    assert response.quantity == 3
    assert response.fallback_level == "scope_action_unit_tier_material"
    assert response.support_count == 2
    assert response.source_count == 1
    assert response.evidence_sources_used == ("Insurance Q2 costbook",)
    assert response.lineage["evidence_sources_used"] == ["Insurance Q2 costbook"]
    assert response.lineage["model_artifact_schema"] == (
        "unified-pricing-estimator-artifact.v1"
    )
    amounts = CALCULATOR.calculate_allowance(
        response,
        assets.state_multipliers["FL"],
    )
    assert amounts.unit_price == 10
    assert amounts.extended_price == 30
    assert amounts.contingency == 3
    assert amounts.final_allowance == 33
    assert amounts.state_code == "FL"
    assert amounts.state_multiplier == 1
    assert amounts.breakdown_availability == "none"
    assert amounts.labor.availability == "unavailable"
    assert amounts.labor.extended_price == 0
    assert amounts.other.extended_price == 30
    assert amounts.component_extended_total == amounts.extended_price
    assert CALCULATOR._priced_unit_label("USD/square_foot") == "Square Foot"


def test_component_heads_are_reconciled_inside_the_all_in_price(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path, extra_rows=_component_rows())
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    signature = CALCULATOR.calculation_signature(
        assets,
        selected,
        quantity=3,
        state_multiplier=assets.state_multipliers["CA"],
        postal_code="90210",
    )
    response = CALCULATOR.estimate_choice(
        assets, selected, quantity=3, calculation_fingerprint=signature
    )
    breakdown = CALCULATOR.estimate_component_breakdown(
        assets,
        selected,
        quantity=3,
        base_response=response,
    )

    assert breakdown is not None
    assert breakdown.availability == "complete"
    assert breakdown.labor.extended_estimate == 12
    assert breakdown.material.extended_estimate == 15
    assert breakdown.equipment.extended_estimate == 3
    assert breakdown.component_extended_total == response.extended_estimate

    amounts = CALCULATOR.calculate_allowance(
        response,
        assets.state_multipliers["CA"],
        breakdown,
    )
    assert amounts.labor.availability == "available"
    assert amounts.labor.support_count == 2
    assert amounts.labor.evidence_sources_used == ("Insurance Q2 costbook",)
    assert amounts.component_unit_total == amounts.unit_price
    assert amounts.component_extended_total == amounts.extended_price
    assert amounts.final_allowance == amounts.extended_price + amounts.contingency
    assert amounts.final_allowance == Decimal("46.63")
    record = CALCULATOR._result_record(
        work_label="Replace interior paint",
        variant_label="Standard",
        quantity=3,
        unit="square_foot",
        state_code="CA",
        postal_code="90210",
        amounts=amounts,
        response=response,
    )
    assert record["labor_cost"] == "16.96"
    assert record["labor_support_count"] == "2"
    assert record["labor_evidence_sources_used"] == "Insurance Q2 costbook"
    assert record["component_breakdown_availability"] == "complete"


def test_governed_components_exclude_rejected_predictions_from_arithmetic(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(
        tmp_path,
        extra_rows=_component_rows(),
        promoted_heads=frozenset({"base_unit_cost"}),
    )
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    signature = CALCULATOR.calculation_signature(
        assets,
        selected,
        quantity=3,
        state_multiplier=assets.state_multipliers["FL"],
        postal_code="33101",
    )
    response = CALCULATOR.estimate_choice(
        assets, selected, quantity=3, calculation_fingerprint=signature
    )
    governed = CALCULATOR.estimate_component_breakdown(
        assets,
        selected,
        quantity=3,
        base_response=response,
    )

    assert governed is not None
    assert governed.availability == "none"
    assert all(
        component.availability == "unavailable"
        for component in (governed.labor, governed.material, governed.equipment)
    )
    assert governed.other.extended_estimate == response.extended_estimate
    assert governed.other.lineage["evidence_class"] == (
        "derived_residual_unallocated"
    )

    research_response = CALCULATOR.estimate_choice(
        assets,
        selected,
        quantity=3,
        serving_mode=CALCULATOR.INTERNAL_RESEARCH,
    )
    research = CALCULATOR.estimate_component_breakdown(
        assets,
        selected,
        quantity=3,
        base_response=research_response,
    )
    assert research is not None
    assert research.availability == "complete"
    assert research.labor.extended_estimate == 12
    assert research.labor.trust_label == "Candidate allocation"

    with pytest.raises(ValueError, match="serving mode"):
        CALCULATOR.estimate_component_breakdown(
            assets,
            selected,
            quantity=3,
            base_response=response,
            serving_mode=CALCULATOR.INTERNAL_RESEARCH,
        )
    with pytest.raises(ValueError, match="serving mode"):
        CALCULATOR.estimate_component_breakdown(
            assets,
            selected,
            quantity=3,
            base_response=research_response,
            serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
        )
    with pytest.raises(ValueError, match="serving mode"):
        CALCULATOR.calculate_allowance(
            response,
            assets.state_multipliers["FL"],
            research,
        )


def test_allowance_rejects_cross_context_component_breakdown(tmp_path: Path) -> None:
    paths, _, _ = _assets(tmp_path, extra_rows=_component_rows())
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    signature = CALCULATOR.calculation_signature(
        assets,
        selected,
        quantity=3,
        state_multiplier=assets.state_multipliers["FL"],
        postal_code="33101",
    )
    response = CALCULATOR.estimate_choice(
        assets, selected, quantity=3, calculation_fingerprint=signature
    )
    breakdown = CALCULATOR.estimate_component_breakdown(
        assets, selected, quantity=3, base_response=response
    )
    assert breakdown is not None
    from dataclasses import replace

    stale = replace(breakdown, release_version="stale-release.v1")
    with pytest.raises(ValueError, match="release version"):
        CALCULATOR.calculate_allowance(
            response,
            assets.state_multipliers["FL"],
            stale,
        )


def test_allowance_rejects_request_only_fingerprint(tmp_path: Path) -> None:
    paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(paths)
    response = CALCULATOR.estimate_choice(
        assets, assets.choices.iloc[0], quantity=3
    )
    with pytest.raises(ValueError, match="complete calculation fingerprint"):
        CALCULATOR.calculate_allowance(
            response,
            assets.state_multipliers["FL"],
        )


@pytest.mark.parametrize("quantity", [0, -1, float("nan"), float("inf")])
def test_request_helper_rejects_invalid_quantity(
    tmp_path: Path, quantity: float
) -> None:
    paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(paths)
    with pytest.raises(ValueError, match="finite positive"):
        CALCULATOR.request_from_choice(assets.choices.iloc[0], quantity=quantity)


def test_hash_mismatch_fails_closed_without_fallback(tmp_path: Path) -> None:
    paths, _, _ = _assets(tmp_path)
    paths.evidence.write_bytes(paths.evidence.read_bytes() + b"\n")

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="canonical_evidence artifact does not match the tracked release",
    ):
        CALCULATOR.load_calculator_assets(paths)


def test_head_policy_release_version_must_match_trusted_release(
    tmp_path: Path,
) -> None:
    from dataclasses import replace

    paths, _, _ = _assets(tmp_path)
    payload = json.loads(paths.release.read_text(encoding="utf-8"))
    policy = payload["head_serving_policies"]["base_unit_cost"]
    policy["release_version"] = "stale-release.v1"
    policy["production_promotion"]["release_version"] = "stale-release.v1"
    paths.release.write_text(json.dumps(payload), encoding="utf-8")
    paths = replace(
        paths,
        expected_release_sha256=CALCULATOR.sha256_file(paths.release),
    )
    with pytest.raises(CALCULATOR.CalculatorSetupError, match="stale for the trusted release"):
        CALCULATOR.load_calculator_assets(paths)


def test_head_policy_must_match_recorded_evaluation_decision(tmp_path: Path) -> None:
    from dataclasses import replace

    paths, _, _ = _assets(tmp_path, promoted_heads=frozenset())
    payload = json.loads(paths.release.read_text(encoding="utf-8"))
    payload["head_serving_policies"]["base_unit_cost"][
        "evaluation_decision"
    ] = "internal_candidate"
    paths.release.write_text(json.dumps(payload), encoding="utf-8")
    paths = replace(
        paths,
        expected_release_sha256=CALCULATOR.sha256_file(paths.release),
    )
    with pytest.raises(CALCULATOR.CalculatorSetupError, match="conflicts with its evaluation"):
        CALCULATOR.load_calculator_assets(paths)


def test_model_hash_must_match_tracked_release(tmp_path: Path) -> None:
    paths, _, artifact = _assets(tmp_path)
    artifact["model_version"] = "tampered-without-release"
    paths.model.write_text(json.dumps(artifact), encoding="utf-8")

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="model artifact does not match the tracked release",
    ):
        CALCULATOR.load_calculator_assets(paths)


def test_overridden_release_requires_independent_trust_anchor(tmp_path: Path) -> None:
    paths, _, _ = _assets(tmp_path)
    unanchored = CALCULATOR.CalculatorPaths(
        model=paths.model,
        evidence=paths.evidence,
        dispositions=paths.dispositions,
        release=paths.release,
        state_multipliers=paths.state_multipliers,
    )

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="independent expected SHA-256",
    ):
        CALCULATOR.load_calculator_assets(unanchored)


def test_dispositions_must_match_tracked_release(tmp_path: Path) -> None:
    paths, _, _ = _assets(tmp_path)
    paths.dispositions.write_bytes(paths.dispositions.read_bytes() + b"\n")

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="dispositions artifact does not match the tracked release",
    ):
        CALCULATOR.load_calculator_assets(paths)


def test_model_with_geographic_prediction_feature_is_rejected(tmp_path: Path) -> None:
    paths, _, artifact = _assets(tmp_path)
    artifact["prediction_features"] = [
        *artifact["prediction_features"],  # type: ignore[index]
        "zip_code",
    ]
    paths.model.write_text(json.dumps(artifact), encoding="utf-8")
    paths = _repin_model(paths)

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="unapproved geographic prediction features",
    ):
        CALCULATOR.load_calculator_assets(paths)


def test_missing_artifacts_render_explicit_streamlit_abstention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(
        CALCULATOR.MODEL_PATH_ENV, str(tmp_path / "missing-model.json")
    )
    monkeypatch.setenv(
        CALCULATOR.EVIDENCE_PATH_ENV, str(tmp_path / "missing-evidence.csv")
    )
    monkeypatch.setenv(
        CALCULATOR.DISPOSITIONS_PATH_ENV,
        str(tmp_path / "missing-dispositions.csv"),
    )
    monkeypatch.setenv(
        CALCULATOR.RELEASE_PATH_ENV, str(tmp_path / "missing-release.json")
    )
    monkeypatch.setenv(
        CALCULATOR.STATE_MULTIPLIERS_PATH_ENV,
        str(tmp_path / "missing-state-multipliers.csv"),
    )
    monkeypatch.setenv(CALCULATOR.RELEASE_SHA256_ENV, "d" * 64)
    app = AppTest.from_file(str(APP)).run(timeout=15)

    assert not app.exception
    assert app.error
    assert "Estimator abstained" in app.error[0].value
    assert any("never falls back" in item.value for item in app.caption)


def test_governed_ui_keeps_inputs_but_abstains_for_current_rejected_head(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path, promoted_heads=frozenset())
    _configure_app(paths, monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)

    assert not app.exception
    assert app.radio[0].label == "Pricing trust mode"
    assert app.radio[0].value == "Governed recommendation"
    assert app.selectbox[0].label == "Category"
    assert app.number_input[0].label == "Quantity"
    assert app.selectbox[-1].label == "State"
    app = app.text_input[-1].set_value("33101").run(timeout=15)
    app = app.button[0].click().run(timeout=15)

    assert not app.exception
    assert not app.metric
    assert any("Head Not Production Promoted" in item.value for item in app.warning)
    assert any("Production blockers:" in item.value for item in app.markdown)
    rendered = "\n".join(
        str(item.value)
        for collection in (app.markdown, app.warning, app.caption)
        for item in collection
    ).casefold()
    for banned in (
        "final allowance",
        "validated estimate",
        "promoted estimate",
        "authoritative all-in",
        "recommended allowance",
    ):
        assert banned not in rendered


def test_internal_research_ui_labels_rejected_head_candidate_estimate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path, promoted_heads=frozenset())
    _configure_app(paths, monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)
    app = app.radio[0].set_value("Internal research").run(timeout=15)
    app = app.text_input[-1].set_value("33101").run(timeout=15)
    app = app.button[0].click().run(timeout=15)

    assert not app.exception
    assert app.metric[0].label == "Candidate estimate"
    assert not any(
        "Recommended allowance" in item.value for item in app.markdown
    )


def test_streamlit_calculator_serves_fixture_with_default_florida_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, _, _ = _assets(tmp_path)
    _configure_app(paths, monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)

    assert not app.exception
    assert len(app.selectbox) == 3
    assert app.selectbox[0].label == "Category"
    assert app.selectbox[0].value == "Painting"
    assert app.selectbox[1].label == "Work"
    assert "unit cost" not in app.selectbox[1].options[0].casefold()
    assert "insurance" not in app.selectbox[1].options[0].casefold()
    assert app.selectbox[2].label == "State"
    assert app.selectbox[2].value == "FL"
    assert app.number_input[0].label == "Quantity"
    assert app.text_input[1].label == "Unit"
    assert app.text_input[1].value == "Square Foot"
    assert app.text_input[2].label == "ZIP code"
    app = app.text_input[2].set_value("33101").run(timeout=15)
    app = app.button[0].click().run(timeout=15)
    assert not app.exception
    assert len(app.metric) == 1
    assert app.metric[0].label == "Recommended allowance"
    assert app.metric[0].value == "$11.00"
    assert app.table
    assert app.table[0].value.iloc[0]["Unit price"] == "$10.00"
    assert app.table[0].value.iloc[0]["Extended cost"] == "$10.00"
    assert app.table[0].value.iloc[0]["Contingency"] == "$1.00"
    assert len(app.table) == 2
    breakdown_table = app.table[1].value.set_index("Component")
    assert breakdown_table.loc["Labor", "Availability"] == "Unavailable"
    assert breakdown_table.loc["Labor", "Extended allocation"] == "Unavailable"
    assert breakdown_table.loc[
        "Other / unallocated", "Extended allocation"
    ] == "$10.00"
    assert any("Includes a 10% contingency" in item.value for item in app.caption)
    assert any(
        "does not validate component accuracy" in item.value
        for item in app.caption
    )
    assert len(app.expander) == 1
    assert app.expander[0].label == "How this price was determined"
    assert len(app.button) == 1
    assert any(
        "Evidence actually used:" in item.value
        and "Insurance Q2 costbook" in item.value
        and "Cost To Renovate state-index prior" in item.value
        for item in app.markdown
    )
    assert not any("K5 historical billing" in item.value for item in app.markdown)
    assert not any("RealBooks system allowance" in item.value for item in app.markdown)

    app = app.number_input[0].set_value(2.0).run(timeout=15)
    assert not app.exception
    assert not app.metric
    assert not app.table
    assert any("previous result is stale" in item.value for item in app.warning)


def test_streamlit_component_breakdown_keeps_recommended_allowance_all_in(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path, extra_rows=_component_rows())
    _configure_app(paths, monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)
    app = app.text_input[2].set_value("33101").run(timeout=15)
    app = app.button[0].click().run(timeout=15)

    assert not app.exception
    assert app.metric[0].value == "$11.00"
    breakdown_table = app.table[1].value.set_index("Component")
    assert breakdown_table.loc["Labor", "Extended allocation"] == "$4.00"
    assert breakdown_table.loc["Material", "Extended allocation"] == "$5.00"
    assert breakdown_table.loc["Equipment", "Extended allocation"] == "$1.00"
    assert breakdown_table.loc[
        "Other / unallocated", "Extended allocation"
    ] == "$0.00"
    assert sum(
        Decimal(value.replace("$", "").replace(",", ""))
        for value in breakdown_table["Extended allocation"]
    ) == Decimal("10.00")
    assert any(
        "Labor:" in item.value
        and "2 evidence record(s)" in item.value
        and "Insurance Q2 costbook" in item.value
        for item in app.markdown
    )


def test_state_multiplier_is_post_model_and_state_change_blocks_stale_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path)
    _configure_app(paths, monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)
    ca_index = app.selectbox[2].options.index("California (CA)")
    app = app.selectbox[2].select_index(ca_index).run(timeout=15)
    app = app.text_input[2].set_value("90210").run(timeout=15)
    app = app.button[0].click().run(timeout=15)

    assert not app.exception
    assert app.metric[0].value == "$15.54"
    assert app.table[0].value.iloc[0]["Unit price"] == "$14.13"
    assert app.table[0].value.iloc[0]["Contingency"] == "$1.41"
    assert any("California state factor" in item.value for item in app.caption)

    fl_index = app.selectbox[2].options.index("Florida (FL)")
    app = app.selectbox[2].select_index(fl_index).run(timeout=15)
    assert not app.exception
    assert not app.metric
    assert any("previous result is stale" in item.value for item in app.warning)


def test_presentation_choices_group_variants_and_exclude_unpromoted_heads(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path, extra_rows=_presentation_rows())
    assets = CALCULATOR.load_calculator_assets(paths)
    presented = CALCULATOR.build_presentation_choices(assets.choices)

    assert set(presented["compatibility_partition"]) == {"base_unit_cost"}
    assert "synthetic_generator" not in set(presented["source_system"])
    assert set(presented["presentation_category"]) >= {
        "Painting",
        "Electrical",
        "Roofing",
    }
    wiring = presented.loc[presented["work_label"].eq("Install electrical wiring")]
    assert len(wiring) == 2
    assert set(wiring["variant_label"]) == {
        "(#10 2 wire with ground Romex) · Install wiring",
        "(#12 2 wire with ground Romex) · Install wiring",
    }
    assert not presented["work_label"].str.contains(
        r"unit cost|\[|insurance|faster freedom", case=False, regex=True
    ).any()


def test_category_search_variant_and_required_unit_flow(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path, extra_rows=_presentation_rows())
    _configure_app(paths, monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)

    electrical_index = app.selectbox[0].options.index("Electrical")
    app = app.selectbox[0].select_index(electrical_index).run(timeout=15)
    app = app.text_input[0].set_value("wiring").run(timeout=15)

    assert app.selectbox[1].options == ["Install electrical wiring"]
    assert app.selectbox[2].label == "Variant"
    assert len(app.selectbox[2].options) == 2
    assert all("Insurance" not in value for value in app.selectbox[2].options)
    assert app.text_input[1].label == "Unit"
    assert app.text_input[1].value == "Linear Foot"
    assert app.selectbox[3].label == "State"


def test_result_exports_are_explicit_in_memory_and_reconcile(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    signature = CALCULATOR.calculation_signature(
        assets,
        selected,
        quantity=3,
        state_multiplier=assets.state_multipliers["FL"],
        postal_code="33101",
    )
    response = CALCULATOR.estimate_choice(
        assets, selected, quantity=3, calculation_fingerprint=signature
    )
    amounts = CALCULATOR.calculate_allowance(
        response,
        assets.state_multipliers["FL"],
    )
    record = CALCULATOR._result_record(
        work_label="Replace interior paint",
        variant_label="Standard",
        quantity=3,
        unit="square_foot",
        state_code="FL",
        postal_code="33101",
        amounts=amounts,
        response=response,
    )

    assert record["extended_cost"] == "30.00"
    assert record["contingency"] == "3.00"
    assert record["total_with_contingency"] == "33.00"
    assert record["trust_label"] == "Recommended allowance"
    assert record["labor_availability"] == "unavailable"
    assert record["labor_cost"] == ""
    assert record["other_cost"] == "30.00"
    csv_bytes = CALCULATOR._result_csv_bytes(record)
    pdf_bytes = CALCULATOR._result_pdf_bytes(record)
    assert csv_bytes.startswith(b"record_contract_version,csv_contract_version")
    assert record["record_contract_version"] == (
        "unified-pricing-calculator-output.v2"
    )
    assert b"Insurance Q2 costbook" in csv_bytes
    assert b"labor_support_count" in csv_bytes
    assert b"Labor: Unavailable" in pdf_bytes
    assert b"Other/unallocated: $30.00" in pdf_bytes
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert pdf_bytes.endswith(b"%%EOF\n")


def test_project_estimate_reconciles_lines_and_has_reproducible_fingerprint(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    project = CALCULATOR.calculate_project_estimate(
        assets,
        [(selected, 2)],
        state_code="FL",
        postal_code="03101",
    )
    assert project.scope_subtotal == Decimal("20.00")
    assert project.contingency == Decimal("2.00")
    assert project.final_planning_total == Decimal("22.00")
    assert project.postal_code == "03101"
    records = CALCULATOR.project_estimate_records(project)
    assert records[0]["line_total"] == "20.00"
    assert sum(
        Decimal(records[0][field])
        for field in (
            "labor_allocation", "material_allocation", "equipment_allocation", "residual_allocation"
        )
    ) == Decimal("20.00")
    repeated = CALCULATOR.calculate_project_estimate(
        assets,
        [(selected, 2)],
        state_code="FL",
        postal_code="03101",
    )
    assert repeated.fingerprint == project.fingerprint
    assert CALCULATOR.project_calculation_fingerprint(
        assets,
        [(selected, 2)],
        state_code="FL",
        postal_code="03102",
        serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
    ) != project.fingerprint
    assert CALCULATOR.project_calculation_fingerprint(
        assets,
        [(selected, 3)],
        state_code="FL",
        postal_code="03101",
        serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
    ) != project.fingerprint
    assert CALCULATOR.project_calculation_fingerprint(
        assets,
        [(selected, 2)],
        state_code="CA",
        postal_code="03101",
        serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
    ) != project.fingerprint
    assert CALCULATOR.project_calculation_fingerprint(
        assets,
        [(selected, 2)],
        state_code="FL",
        postal_code="03101",
        serving_mode=CALCULATOR.INTERNAL_RESEARCH,
    ) != project.fingerprint
    from dataclasses import replace

    repinned = replace(assets, release_manifest_sha256="0" * 64)
    assert CALCULATOR.project_calculation_fingerprint(
        repinned,
        [(selected, 2)],
        state_code="FL",
        postal_code="03101",
        serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
    ) != project.fingerprint

    with pytest.raises(ValueError, match="unique"):
        CALCULATOR.calculate_project_estimate(
            assets,
            [(selected, 1), (selected, 2)],
            state_code="FL",
            postal_code="03101",
        )


def test_project_fingerprint_binds_policy_artifacts_versions_and_adjustments(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from copy import deepcopy
    from dataclasses import replace

    paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0].copy()

    def fingerprint(
        current_assets: object = assets,
        basket: object = None,
    ) -> str:
        requests = basket if basket is not None else [(selected, 2)]
        return CALCULATOR.project_calculation_fingerprint(
            current_assets,
            requests,
            state_code="FL",
            postal_code="03101",
            serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
        )

    baseline = fingerprint()

    policies = deepcopy(assets.head_policies)
    policies["base_unit_cost"]["production_promotion"][
        "decision_id"
    ] = "future-promotion-decision-002"
    assert fingerprint(replace(assets, head_policies=policies)) != baseline

    assert fingerprint(
        replace(assets, state_multipliers_sha256="0" * 64)
    ) != baseline

    multipliers = dict(assets.state_multipliers)
    multipliers["FL"] = multipliers["FL"].model_copy(
        update={"notes": f"{multipliers['FL'].notes} fingerprint change"}
    )
    assert fingerprint(replace(assets, state_multipliers=multipliers)) != baseline

    other_head = selected.copy()
    other_head["compatibility_partition"] = "scope_job_cost"
    assert fingerprint(assets, [(other_head, 2)]) != baseline

    second = selected.copy()
    second["controlled_scope_key"] = "second-controlled-scope"
    second["source_scope_key"] = "second-source-scope"
    forward = fingerprint(assets, [(selected, 2), (second, 3)])
    reverse = fingerprint(assets, [(second, 3), (selected, 2)])
    assert forward != reverse

    for version_name in (
        "CALCULATOR_VERSION",
        "SERVING_RESPONSE_VERSION",
        "COMPONENT_BREAKDOWN_VERSION",
        "CALCULATOR_OUTPUT_VERSION",
        "CALCULATOR_CSV_EXPORT_VERSION",
        "PROJECT_CALCULATION_VERSION",
        "PROJECT_EXPORT_VERSION",
        "ALLOWANCE_CALCULATION_VERSION",
    ):
        with monkeypatch.context() as version_patch:
            version_patch.setattr(
                CALCULATOR,
                version_name,
                f"{getattr(CALCULATOR, version_name)}-changed",
            )
            assert fingerprint() != baseline
    with monkeypatch.context() as adjustment_patch:
        adjustment_patch.setattr(
            CALCULATOR, "CONTINGENCY_RATE", Decimal("0.11")
        )
        assert fingerprint() != baseline


def test_planning_prior_warning_uses_structured_policy_after_display_conversion(
    tmp_path: Path,
) -> None:
    from dataclasses import replace

    paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    response = CALCULATOR.estimate_choice(
        assets,
        selected,
        quantity=1,
        serving_mode=CALCULATOR.INTERNAL_RESEARCH,
    )
    assert response.policy_eligibility is not None
    prior = replace(
        response,
        evidence_sources_used=("Planning benchmark",),
        policy_eligibility=replace(
            response.policy_eligibility,
            head_class="prior_only",
            selected_head="scope_job_cost",
        ),
    )

    warnings, warning_codes = CALCULATOR._project_line_warnings(prior)

    assert "prior_not_observed_outcome_truth" in warning_codes
    assert any("planning prior" in warning.casefold() for warning in warnings)
    assert "faster_freedom" not in str((warnings, warning_codes))


def test_demo_calculation_does_not_modify_training_or_dispositions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path)
    _configure_app(paths, monkeypatch)
    evidence_before = paths.evidence.read_bytes()
    dispositions_before = paths.dispositions.read_bytes()

    app = AppTest.from_file(str(APP)).run(timeout=15)
    app = app.text_input[2].set_value("33101").run(timeout=15)
    app = app.button[0].click().run(timeout=15)

    assert not app.exception
    assert app.metric[0].value == "$11.00"
    assert paths.evidence.read_bytes() == evidence_before
    assert paths.dispositions.read_bytes() == dispositions_before
    assert not list(tmp_path.glob("*.pdf"))
    assert not list(tmp_path.glob("*.download.csv"))


def test_state_multiplier_hash_must_match_release(tmp_path: Path) -> None:
    paths, _, _ = _assets(tmp_path)
    paths.state_multipliers.write_bytes(
        paths.state_multipliers.read_bytes() + b"\n"
    )

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="invalid state-adjustment sha256",
    ):
        CALCULATOR.load_calculator_assets(paths)
