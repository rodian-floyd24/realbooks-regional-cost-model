"""Serving/UI tests for the governed unified pricing calculator."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, replace
from datetime import datetime
from decimal import Decimal
import io
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pandas as pd
import pytest
from jsonschema import Draft202012Validator
from pypdf import PdfReader
from streamlit.testing.v1 import AppTest

from realbooks_cost_model.training.unified_pricing import (
    artifact_json,
    govern_canonical_evidence,
    train_and_evaluate_unified_estimator,
)
from realbooks_cost_model.pricing.unified_serving import (
    HEAD_ARTIFACT_DEPENDENCIES,
    production_promotion_summary,
)
from realbooks_cost_model.personalization.account_spending import (
    personalization_off_response_bytes,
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
STAGING_SCRIPT = REPO / "scripts/stage_public_pricing_deployment.py"
STAGING_SPEC = importlib.util.spec_from_file_location(
    "stage_public_pricing_deployment", STAGING_SCRIPT
)
assert STAGING_SPEC is not None and STAGING_SPEC.loader is not None
STAGING = importlib.util.module_from_spec(STAGING_SPEC)
sys.modules[STAGING_SPEC.name] = STAGING
STAGING_SPEC.loader.exec_module(STAGING)
_ATTESTATION_HANDLES: list[object] = []


def _attest_app(monkeypatch: pytest.MonkeyPatch) -> None:
    """Emulate the launcher's inherited descriptor after a successful smoke."""

    token = "a" * 64
    handle = tempfile.TemporaryFile()
    handle.write(CALCULATOR.launcher_preflight_attestation_bytes(token))
    handle.flush()
    handle.seek(0)
    monkeypatch.setenv(CALCULATOR.LAUNCHER_PREFLIGHT_TOKEN_ENV, token)
    monkeypatch.setenv(CALCULATOR.LAUNCHER_PREFLIGHT_FD_ENV, str(handle.fileno()))
    _ATTESTATION_HANDLES.append(handle)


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
    rows = [_row(0), _row(1), _row(4, target_value=10)]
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

    result = train_and_evaluate_unified_estimator(
        evidence,
        evidence_frame_sha256=evidence_sha,
    )
    admitted = result.admitted
    dispositions = result.dispositions
    artifact = result.model_artifact
    artifact["evidence_table"] = {
        "file_name": evidence_path.name,
        "sha256": evidence_sha,
        "row_count": len(evidence),
    }
    model_path = tmp_path / "unified_pricing_estimator.v1.json"
    model_path.write_text(artifact_json(artifact), encoding="utf-8")
    evaluation = {
        **result.evaluation_artifact,
        "evidence_table": {
            "file_name": evidence_path.name,
            "sha256": evidence_sha,
            "row_count": len(evidence),
        },
    }
    evaluation_path = tmp_path / "unified_pricing_evaluation.v1.json"
    evaluation_path.write_text(artifact_json(evaluation), encoding="utf-8")
    dispositions_path = tmp_path / "unified_pricing_dispositions.v1.csv"
    dispositions.to_csv(dispositions_path, index=False, lineterminator="\n")
    state_path = tmp_path / "florida_rebased_state_multipliers.v1.csv"
    state_path.write_bytes(CALCULATOR.DEFAULT_STATE_MULTIPLIERS_PATH.read_bytes())
    governance_policy_sha256 = CALCULATOR.sha256_file(
        CALCULATOR.DEFAULT_GOVERNANCE_POLICY_PATH
    )
    current_hashes = {
        "model": CALCULATOR.sha256_file(model_path),
        "evaluation": CALCULATOR.sha256_file(evaluation_path),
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
                "governance_policy": {
                    "path": CALCULATOR.GOVERNANCE_POLICY_RELATIVE_PATH,
                    "schema_version": CALCULATOR.GOVERNANCE_POLICY_SCHEMA_VERSION,
                    "version": CALCULATOR.GOVERNANCE_POLICY_VERSION,
                    "sha256": governance_policy_sha256,
                    "authority": (
                        "procedural_rules_only_current_release_facts_remain_in_this_manifest"
                    ),
                },
                "input_fingerprint": [
                    {
                        "path": CALCULATOR.DEFAULT_STATE_MULTIPLIERS_RELEASE_PATH,
                        "sha256": CALCULATOR.sha256_file(state_path),
                        "version": CALCULATOR.STATE_MULTIPLIER_VERSION,
                    },
                    {
                        "path": CALCULATOR.CALCULATOR_RELEASE_PATH,
                        "sha256": CALCULATOR.sha256_file(APP),
                        "version": CALCULATOR.CALCULATOR_VERSION,
                    },
                ],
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
                    "streamlit_project_note_version": (
                        CALCULATOR.PROJECT_NOTE_VERSION
                    ),
                    "streamlit_project_output_fingerprint_version": (
                        CALCULATOR.PROJECT_OUTPUT_FINGERPRINT_VERSION
                    ),
                    "streamlit_default_workflow": "Project",
                    "streamlit_available_workflows": [
                        "Project",
                        "Quick estimator",
                    ],
                    "streamlit_multi_scope_project_enabled": True,
                    "geography_identity_contract_path": (
                        "data/reference/property_pricing_contract.v1.json"
                    ),
                    "geography_identity_contract_sha256": CALCULATOR.sha256_file(
                        CALCULATOR.DEFAULT_PROPERTY_PRICING_CONTRACT_PATH
                    ),
                    "geography_identity_contract_version": (
                        CALCULATOR.PROPERTY_PRICING_CONTRACT_VERSION
                    ),
                    "geography_identity_crosswalk_path": (
                        "data/reference/k5_zip_county_cbsa_crosswalk.csv"
                    ),
                    "geography_identity_crosswalk_sha256": CALCULATOR.sha256_file(
                        CALCULATOR.DEFAULT_IDENTITY_CROSSWALK_PATH
                    ),
                    "geography_identity_crosswalk_version": (
                        CALCULATOR.IDENTITY_CROSSWALK_VERSION
                    ),
                    "geography_identity_has_price_effect": False,
                    "geography_market_contract_path": (
                        "data/contracts/governance/geography_market_challenger.v1.json"
                    ),
                    "geography_market_contract_sha256": CALCULATOR.sha256_file(
                        REPO
                        / "data/contracts/governance/geography_market_challenger.v1.json"
                    ),
                    "geography_market_contract_version": (
                        "geography-market-governance.v1"
                    ),
                    "geography_market_evaluation_path": (
                        "reports/geography_market_challenger.v1.json"
                    ),
                    "geography_market_evaluation_sha256": CALCULATOR.sha256_file(
                        REPO / "reports/geography_market_challenger.v1.json"
                    ),
                    "geography_market_evaluation_version": (
                        "geography-market-challenger-report.v1"
                    ),
                    "geography_identity_layer_version": (
                        "calculator-geography-identity.v2"
                    ),
                    "provisional_benchmark_overlay_version": (
                        CALCULATOR.PROVISIONAL_BENCHMARK_OVERLAY_VERSION
                    ),
                    "learned_market_effect_version": (
                        CALCULATOR.LEARNED_MARKET_EFFECT_VERSION
                    ),
                    "learned_market_effect_status": "NOT_READY",
                    "learned_market_effect_weight": 0.0,
                    "learned_market_effect_production_promoted": False,
                    "account_personalization_contract_path": (
                        "data/contracts/governance/account_personalization_research.v1.json"
                    ),
                    "account_personalization_contract_sha256": (
                        CALCULATOR.sha256_file(
                            CALCULATOR.DEFAULT_ACCOUNT_PERSONALIZATION_CONTRACT_PATH
                        )
                    ),
                    "account_personalization_contract_version": (
                        CALCULATOR.ACCOUNT_PERSONALIZATION_CONTRACT_VERSION
                    ),
                    "account_personalization_report_path": (
                        "reports/account_personalization_research.v1.json"
                    ),
                    "account_personalization_report_sha256": (
                        CALCULATOR.sha256_file(
                            CALCULATOR.DEFAULT_ACCOUNT_PERSONALIZATION_REPORT_PATH
                        )
                    ),
                    "account_personalization_report_version": (
                        CALCULATOR.ACCOUNT_PERSONALIZATION_REPORT_VERSION
                    ),
                    "account_personalization_status": "NOT_READY",
                    "account_personalization_enabled_by_default": False,
                    "account_personalization_production_enabled": False,
                    "account_personalization_current_eligible_outcomes": 0,
                    "account_personalization_applied_factor": 1.0,
                    "account_personalization_preserves_baseline_bytes": True,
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
                    "release_governance_policy_version": (
                        CALCULATOR.GOVERNANCE_POLICY_VERSION
                    ),
                    "streamlit_asset_mode_environment_variable": (
                        CALCULATOR.SERVING_ASSET_MODE_ENV
                    ),
                    "streamlit_default_asset_mode": (
                        CALCULATOR.PUBLIC_DEPLOYMENT_ASSET_MODE
                    ),
                    "streamlit_private_local_mode_requires_explicit_selection": True,
                    "streamlit_deployment_entrypoint": (
                        "scripts/run_unified_pricing_app.py"
                    ),
                    "streamlit_direct_launch_supported": False,
                    "streamlit_launcher_preflight_attestation_version": (
                        CALCULATOR.LAUNCHER_PREFLIGHT_ATTESTATION_VERSION
                    ),
                    "streamlit_default_evaluation_path": (
                        "data/processed/pricing/unified_pricing_evaluation.v1.json"
                    ),
                    "streamlit_evaluation_path_environment_variable": (
                        CALCULATOR.EVALUATION_PATH_ENV
                    ),
                    "public_lookup_disclosure_policy_version": (
                        CALCULATOR.PUBLIC_LOOKUP_DISCLOSURE_POLICY_VERSION
                    ),
                    "public_lookup_minimum_row_count": (
                        CALCULATOR.PUBLIC_LOOKUP_MINIMUM_ROW_COUNT
                    ),
                    "public_lookup_minimum_family_count": (
                        CALCULATOR.PUBLIC_LOOKUP_MINIMUM_FAMILY_COUNT
                    ),
                    "public_lookup_singleton_cells_allowed": False,
                    "public_lookup_published_levels": list(
                        CALCULATOR.PUBLIC_LOOKUP_PUBLISHED_LEVELS
                    ),
                    "public_lookup_complementary_suppression_policy": (
                        CALCULATOR.PUBLIC_LOOKUP_COMPLEMENTARY_SUPPRESSION_POLICY
                    ),
                    "public_choice_disclosure_policy_version": (
                        CALCULATOR.PUBLIC_CHOICE_DISCLOSURE_POLICY_VERSION
                    ),
                    "public_choice_minimum_row_count": (
                        CALCULATOR.PUBLIC_CHOICE_MINIMUM_ROW_COUNT
                    ),
                    "public_choice_minimum_family_count": (
                        CALCULATOR.PUBLIC_CHOICE_MINIMUM_FAMILY_COUNT
                    ),
                    "public_choice_singleton_projections_allowed": False,
                    "public_choice_description_policy": (
                        CALCULATOR.PUBLIC_CHOICE_DESCRIPTION_POLICY
                    ),
                    "public_choice_identifier_policy": (
                        CALCULATOR.PUBLIC_CHOICE_IDENTIFIER_POLICY
                    ),
                    "public_lookup_value_policy_version": (
                        CALCULATOR.PUBLIC_LOOKUP_VALUE_POLICY_VERSION
                    ),
                    "public_lookup_monetary_bucket_width": str(
                        CALCULATOR.PUBLIC_LOOKUP_MONETARY_BUCKET_WIDTH
                    ),
                    "public_lookup_productivity_bucket_width": str(
                        CALCULATOR.PUBLIC_LOOKUP_PRODUCTIVITY_BUCKET_WIDTH
                    ),
                    "public_lookup_private_target_value_reproduction_allowed": False,
                    "streamlit_product_head_roles": sorted(
                        CALCULATOR.PRODUCT_HEAD_ROLES
                    ),
                    "streamlit_release_hash_binding": (
                        "full manifest and state-adjustment hashes validate loading "
                        "only; governed response and export lineage uses the "
                        "display-filtered governed release fingerprint"
                    ),
                    "streamlit_governed_release_fingerprint_version": (
                        CALCULATOR.GOVERNED_RELEASE_FINGERPRINT_VERSION
                    ),
                    "component_breakdown_is_non_additive": True,
                    "component_breakdown_reconciles_to_all_in_base": True,
                },
                "state_adjustment": {
                    "path": CALCULATOR.DEFAULT_STATE_MULTIPLIERS_RELEASE_PATH,
                    "version": CALCULATOR.STATE_MULTIPLIER_VERSION,
                    "sha256": CALCULATOR.sha256_file(state_path),
                    "row_count": 50,
                    "baseline_state": "FL",
                    "baseline_multiplier": "1.00000000",
                    "geography_level": "state",
                    "validation_status": "provisional_benchmark_adjustment",
                    "cost_role": "benchmark_prior",
                    "eligible_for_training_truth": False,
                    "applied_after_model_lookup": False,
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
        evaluation=evaluation_path,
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


def _public_bucket_collision_rows() -> list[dict[str, object]]:
    """Return admitted targets covering every public candidate in the 10-15 bucket."""

    candidates = (12.5, 11.25, 13.75, 10.625, 11.875, 13.125, 14.375)
    return [
        _row(
            60 + offset,
            source_system="k5",
            source_role="first_party_historical_billing_record",
            authority="RealBooks",
            financial_stage="historical_billing_line_item",
            target_kind="line_item_total",
            compatibility_partition="historical_line_item_total",
            target_value=value,
            scope_id="historical_line_item",
            scope_namespace="k5",
            scope_catalog_version="k5-billing.v1",
            source_scope_key="k5:k5-billing.v1:historical_line_item",
            category_normalized="historical billing",
            description_normalized="Historical line item",
            normalized_unit="line_item",
            raw_unit="line_item",
        )
        for offset, value in enumerate(candidates)
    ]


def _configure_app(
    paths: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _attest_app(monkeypatch)
    monkeypatch.setenv(
        CALCULATOR.SERVING_ASSET_MODE_ENV,
        CALCULATOR.PRIVATE_LOCAL_ASSET_MODE,
    )
    monkeypatch.setenv(CALCULATOR.MODEL_PATH_ENV, str(paths.model))
    monkeypatch.setenv(CALCULATOR.EVIDENCE_PATH_ENV, str(paths.evidence))
    monkeypatch.setenv(
        CALCULATOR.DISPOSITIONS_PATH_ENV,
        str(paths.dispositions),
    )
    monkeypatch.setenv(CALCULATOR.EVALUATION_PATH_ENV, str(paths.evaluation))
    monkeypatch.setenv(CALCULATOR.RELEASE_PATH_ENV, str(paths.release))
    monkeypatch.setenv(
        CALCULATOR.STATE_MULTIPLIERS_PATH_ENV,
        str(paths.state_multipliers),
    )
    monkeypatch.setenv(
        CALCULATOR.GEOGRAPHY_CONTRACT_PATH_ENV,
        str(paths.geography_contract),
    )
    monkeypatch.setenv(
        CALCULATOR.GEOGRAPHY_CROSSWALK_PATH_ENV,
        str(paths.geography_crosswalk),
    )
    monkeypatch.setenv(
        CALCULATOR.RELEASE_SHA256_ENV,
        CALCULATOR.sha256_file(paths.release),
    )


def _quick_workflow(app: AppTest) -> AppTest:
    assert app.radio[1].label == "Workflow"
    assert app.radio[1].value == "Project"
    return app.radio[1].set_value("Quick estimator").run(timeout=15)


def _button_index(app: AppTest, label: str) -> int:
    return next(index for index, button in enumerate(app.button) if button.label == label)


def _add_first_homeowner_scope(app: AppTest) -> AppTest:
    """Select and add the first explicitly offered homeowner-project scope."""

    assert app.multiselect[0].label == "Work to include"
    first_option = app.multiselect[0].options[0]
    app = app.multiselect[0].select(first_option).run(timeout=15)
    return app.button[_button_index(app, "Add selected work")].click().run(
        timeout=15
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
        evaluation=paths.evaluation,
        release=paths.release,
        state_multipliers=paths.state_multipliers,
        expected_release_sha256=CALCULATOR.sha256_file(paths.release),
    )


def _load_rewritten_model(paths: object, payload: dict[str, object]) -> object:
    """Persist a synthetic model mutation and rebind the fixture release."""

    paths.model.write_text(json.dumps(payload), encoding="utf-8")
    return CALCULATOR.load_calculator_assets(_repin_model(paths))


def _repin_dispositions(paths: object) -> object:
    """Rebind a synthetic disposition mutation without changing its row count."""

    release = json.loads(paths.release.read_text(encoding="utf-8"))
    digest = CALCULATOR.sha256_file(paths.dispositions)
    release["artifacts"]["dispositions"]["sha256"] = digest
    for policy in release["head_serving_policies"].values():
        binding = policy["artifact_hash_bindings"]["dispositions"]
        if binding["requirement"] != "not_applicable":
            binding["sha256"] = digest
        promotion = policy.get("production_promotion")
        if promotion is not None and "dispositions" in promotion["artifact_hashes"]:
            promotion["artifact_hashes"]["dispositions"] = digest
    paths.release.write_text(json.dumps(release), encoding="utf-8")
    return CALCULATOR.CalculatorPaths(
        model=paths.model,
        evidence=paths.evidence,
        dispositions=paths.dispositions,
        evaluation=paths.evaluation,
        release=paths.release,
        state_multipliers=paths.state_multipliers,
        expected_release_sha256=CALCULATOR.sha256_file(paths.release),
    )


def _repin_evaluation(paths: object) -> object:
    """Rebind a synthetic evaluation mutation for reconstruction tests."""

    release = json.loads(paths.release.read_text(encoding="utf-8"))
    digest = CALCULATOR.sha256_file(paths.evaluation)
    release["artifacts"]["evaluation"]["sha256"] = digest
    for policy in release["head_serving_policies"].values():
        binding = policy["artifact_hash_bindings"]["evaluation"]
        if binding["requirement"] != "not_applicable":
            binding["sha256"] = digest
        promotion = policy.get("production_promotion")
        if promotion is not None and "evaluation" in promotion["artifact_hashes"]:
            promotion["artifact_hashes"]["evaluation"] = digest
    paths.release.write_text(json.dumps(release), encoding="utf-8")
    return CALCULATOR.CalculatorPaths(
        model=paths.model,
        evidence=paths.evidence,
        dispositions=paths.dispositions,
        evaluation=paths.evaluation,
        release=paths.release,
        state_multipliers=paths.state_multipliers,
        expected_release_sha256=CALCULATOR.sha256_file(paths.release),
    )


def _publication_authorization(
    assets: object,
) -> tuple[dict[str, object], bytes, str]:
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
            "governed_release": assets.governed_release_sha256,
            "geography_release": assets.release_manifest_sha256,
            "geography_contract": (
                assets.geography_identity_binding.contract_sha256
            ),
            "geography_crosswalk": (
                assets.geography_identity_binding.crosswalk_sha256
            ),
            "state_adjustment": assets.state_multipliers_sha256,
        },
    }
    record_bytes = PUBLIC_BUILDER._stable_json_bytes(record)
    return record, record_bytes, PUBLIC_BUILDER._sha256_bytes(record_bytes)


def _authorized_public_payloads(
    assets: object,
) -> tuple[dict[str, object], dict[str, object]]:
    _, authorization_bytes, expected_sha256 = _publication_authorization(assets)
    return PUBLIC_BUILDER.build_payloads_from_assets(
        assets,
        publication_authorization_bytes=authorization_bytes,
        expected_authorization_sha256=expected_sha256,
    )


def test_configured_paths_use_explicit_overrides() -> None:
    paths = CALCULATOR.configured_paths(
        {
            CALCULATOR.MODEL_PATH_ENV: "/tmp/governed-model.json",
            CALCULATOR.EVIDENCE_PATH_ENV: "/tmp/governed-evidence.csv",
            CALCULATOR.DISPOSITIONS_PATH_ENV: "/tmp/governed-dispositions.csv",
            CALCULATOR.EVALUATION_PATH_ENV: "/tmp/governed-evaluation.json",
            CALCULATOR.RELEASE_PATH_ENV: "/tmp/governed-release.json",
            CALCULATOR.STATE_MULTIPLIERS_PATH_ENV: "/tmp/governed-states.csv",
            CALCULATOR.RELEASE_SHA256_ENV: "d" * 64,
        }
    )
    assert paths.model == Path("/tmp/governed-model.json")
    assert paths.evidence == Path("/tmp/governed-evidence.csv")
    assert paths.dispositions == Path("/tmp/governed-dispositions.csv")
    assert paths.evaluation == Path("/tmp/governed-evaluation.json")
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


def test_deployment_asset_selection_never_falls_back_to_private_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A deployment with no public bundle must abstain before private loading."""

    monkeypatch.delenv(CALCULATOR.MODEL_PATH_ENV, raising=False)
    monkeypatch.delenv(CALCULATOR.EVIDENCE_PATH_ENV, raising=False)
    monkeypatch.delenv(CALCULATOR.DISPOSITIONS_PATH_ENV, raising=False)
    monkeypatch.delenv(CALCULATOR.EVALUATION_PATH_ENV, raising=False)
    monkeypatch.delenv(CALCULATOR.RELEASE_PATH_ENV, raising=False)
    monkeypatch.delenv(CALCULATOR.PUBLIC_BUNDLE_PATH_ENV, raising=False)
    monkeypatch.delenv(
        CALCULATOR.PUBLIC_BUNDLE_MANIFEST_PATH_ENV,
        raising=False,
    )
    monkeypatch.setattr(
        CALCULATOR,
        "configured_public_paths",
        lambda: CALCULATOR.PublicCalculatorPaths(
            bundle=Path("missing-public-bundle.json"),
            manifest=Path("missing-public-manifest.json"),
            state_multipliers=CALCULATOR.DEFAULT_STATE_MULTIPLIERS_PATH,
        ),
    )
    private_loader_called = False

    def unexpected_private_load(*args: object, **kwargs: object) -> object:
        nonlocal private_loader_called
        private_loader_called = True
        raise AssertionError("deployment attempted a private fallback")

    monkeypatch.setattr(CALCULATOR, "load_calculator_assets", unexpected_private_load)

    with pytest.raises(CALCULATOR.CalculatorSetupError, match="public"):
        CALCULATOR.load_serving_assets()
    assert private_loader_called is False


def test_public_mode_rejects_private_evaluation_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        CALCULATOR.SERVING_ASSET_MODE_ENV,
        CALCULATOR.PUBLIC_DEPLOYMENT_ASSET_MODE,
    )
    monkeypatch.setenv(
        CALCULATOR.EVALUATION_PATH_ENV,
        "/tmp/private-evaluation.json",
    )

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="rejects private serving overrides",
    ):
        CALCULATOR.load_serving_assets()


def test_public_loader_does_not_disclose_configured_missing_path(
    tmp_path: Path,
) -> None:
    private_path = tmp_path / "customer-secret" / "missing-public-bundle.json"
    paths = CALCULATOR.PublicCalculatorPaths(
        bundle=private_path,
        manifest=tmp_path / "manifest.json",
        state_multipliers=CALCULATOR.DEFAULT_STATE_MULTIPLIERS_PATH,
    )

    with pytest.raises(CALCULATOR.CalculatorSetupError) as caught:
        CALCULATOR.load_public_calculator_assets(paths)

    assert str(private_path) not in str(caught.value)


def test_ui_neutral_smoke_proves_research_label_governed_abstention_and_staleness(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path, promoted_heads=frozenset())
    assets = CALCULATOR.load_calculator_assets(paths)
    script = REPO / "scripts/preflight_unified_pricing_deployment.py"
    spec = importlib.util.spec_from_file_location("pricing_deployment_preflight", script)
    assert spec is not None and spec.loader is not None
    preflight = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = preflight
    spec.loader.exec_module(preflight)

    result = preflight.smoke_calculator_assets(assets)

    assert result["research"]["status"] == "estimated"
    assert result["research"]["trust_label"] == "Candidate estimate"
    assert result["governed"]["status"] == "abstained"
    assert result["governed"]["monetary_result_exposed"] is False
    assert result["governed"]["production_blockers"]
    assert result["stale_result_invalidation"] is True


def test_public_deployment_smoke_and_headless_app_use_staged_exact_bundle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    private_paths, _, _ = _assets(tmp_path, promoted_heads=frozenset())
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    store = tmp_path / "authorized-store"
    store.mkdir()
    source_bundle = store / STAGING.BUNDLE_NAME
    source_manifest = store / STAGING.MANIFEST_NAME
    source_bundle.write_bytes(PUBLIC_BUILDER._stable_json_bytes(bundle))
    source_manifest.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))
    manifest_sha256 = CALCULATOR.sha256_file(source_manifest)
    deployment = tmp_path / "deployment-assets"

    staged = STAGING.stage_public_assets(
        source_bundle=source_bundle,
        source_manifest=source_manifest,
        expected_manifest_sha256=manifest_sha256,
        destination_dir=deployment,
        state_multipliers=private_paths.state_multipliers,
        geography_release=private_paths.release,
    )

    environment = dict(os.environ)
    for name in (
        CALCULATOR.MODEL_PATH_ENV,
        CALCULATOR.EVIDENCE_PATH_ENV,
        CALCULATOR.DISPOSITIONS_PATH_ENV,
        CALCULATOR.EVALUATION_PATH_ENV,
        CALCULATOR.RELEASE_PATH_ENV,
        CALCULATOR.RELEASE_SHA256_ENV,
    ):
        environment.pop(name, None)
    environment.update(
        {
            CALCULATOR.SERVING_ASSET_MODE_ENV: (
                CALCULATOR.PUBLIC_DEPLOYMENT_ASSET_MODE
            ),
            CALCULATOR.PUBLIC_BUNDLE_PATH_ENV: staged["bundle"],
            CALCULATOR.PUBLIC_BUNDLE_MANIFEST_PATH_ENV: staged["manifest"],
            CALCULATOR.PUBLIC_BUNDLE_MANIFEST_SHA256_ENV: manifest_sha256,
            CALCULATOR.STATE_MULTIPLIERS_PATH_ENV: str(
                private_paths.state_multipliers
            ),
            CALCULATOR.GEOGRAPHY_RELEASE_PATH_ENV: str(private_paths.release),
        }
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/preflight_unified_pricing_deployment.py",
            "--smoke",
        ],
        cwd=REPO,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["asset_mode"] == CALCULATOR.PUBLIC_DEPLOYMENT_ASSET_MODE
    assert payload["smoke"]["research"]["status"] == "estimated"
    assert payload["smoke"]["governed"]["status"] == "abstained"
    assert payload["smoke"]["governed"]["monetary_result_exposed"] is False

    for name in (
        CALCULATOR.MODEL_PATH_ENV,
        CALCULATOR.EVIDENCE_PATH_ENV,
        CALCULATOR.DISPOSITIONS_PATH_ENV,
        CALCULATOR.EVALUATION_PATH_ENV,
        CALCULATOR.RELEASE_PATH_ENV,
        CALCULATOR.RELEASE_SHA256_ENV,
    ):
        monkeypatch.delenv(name, raising=False)
    for name, value in environment.items():
        if name.startswith("REALBOOKS_"):
            monkeypatch.setenv(name, value)
    _attest_app(monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)
    assert not app.exception

    launcher_path = REPO / "scripts/run_unified_pricing_app.py"
    spec = importlib.util.spec_from_file_location(
        "run_unified_pricing_app_success", launcher_path
    )
    assert spec is not None and spec.loader is not None
    launcher = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = launcher
    spec.loader.exec_module(launcher)
    launched: list[str] = []

    class StreamlitLaunched(RuntimeError):
        pass

    def capture_exec(
        executable: str,
        command: list[str],
        environment: dict[str, str],
    ) -> None:
        del executable
        CALCULATOR.validate_launcher_preflight_attestation(environment)
        launched.extend(command)
        raise StreamlitLaunched

    monkeypatch.setattr(launcher.os, "execvpe", capture_exec)
    with pytest.raises(StreamlitLaunched):
        launcher.main(["--", "--server.headless", "true"])
    assert launched[1:4] == ["-m", "streamlit", "run"]
    assert str(APP) in launched


def test_public_staging_restores_pair_when_manifest_install_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first_dir.mkdir()
    second_dir.mkdir()
    first_paths, _, _ = _assets(first_dir)
    second_rows = [
        _row(
            200 + index,
            scope_id="floor__safe_each",
            source_scope_key=(
                "insurance_controlled_taxonomy:insurance-costbook-taxonomy.v1:"
                "floor__safe_each"
            ),
            category_normalized="floor",
            description_normalized="Safe floor scope",
            normalized_unit="each",
            raw_unit="each",
            target_value=100 + index * 5,
        )
        for index in range(3)
    ]
    second_paths, _, _ = _assets(second_dir, extra_rows=second_rows)

    def source_pair(
        directory: Path,
        paths: object,
    ) -> tuple[Path, Path, str]:
        bundle, manifest = _authorized_public_payloads(
            CALCULATOR.load_calculator_assets(paths)
        )
        bundle_path = directory / STAGING.BUNDLE_NAME
        manifest_path = directory / STAGING.MANIFEST_NAME
        bundle_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(bundle))
        manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))
        return bundle_path, manifest_path, CALCULATOR.sha256_file(manifest_path)

    first_bundle, first_manifest, first_manifest_hash = source_pair(
        first_dir, first_paths
    )
    second_bundle, second_manifest, second_manifest_hash = source_pair(
        second_dir, second_paths
    )
    destination = tmp_path / "deployment"
    STAGING.stage_public_assets(
        source_bundle=first_bundle,
        source_manifest=first_manifest,
        expected_manifest_sha256=first_manifest_hash,
        destination_dir=destination,
        state_multipliers=first_paths.state_multipliers,
        geography_release=first_paths.release,
    )
    installed_bundle = destination / STAGING.BUNDLE_NAME
    installed_manifest = destination / STAGING.MANIFEST_NAME
    first_bundle_bytes = installed_bundle.read_bytes()
    first_manifest_bytes = installed_manifest.read_bytes()
    real_replace = STAGING.os.replace
    injected = False

    def fail_manifest_install(source: object, target: object) -> None:
        nonlocal injected
        if not injected and Path(target) == installed_manifest:
            injected = True
            raise OSError("injected second replacement failure")
        real_replace(source, target)

    monkeypatch.setattr(STAGING.os, "replace", fail_manifest_install)
    with pytest.raises(
        STAGING.DeploymentStagingError,
        match="previous assets restored",
    ):
        STAGING.stage_public_assets(
            source_bundle=second_bundle,
            source_manifest=second_manifest,
            expected_manifest_sha256=second_manifest_hash,
            destination_dir=destination,
            state_multipliers=second_paths.state_multipliers,
            geography_release=second_paths.release,
            overwrite=True,
        )

    assert injected is True
    assert installed_bundle.read_bytes() == first_bundle_bytes
    assert installed_manifest.read_bytes() == first_manifest_bytes
    loaded = CALCULATOR.load_public_calculator_assets(
        CALCULATOR.PublicCalculatorPaths(
            bundle=installed_bundle,
            manifest=installed_manifest,
            state_multipliers=first_paths.state_multipliers,
            geography_release=first_paths.release,
            expected_manifest_sha256=first_manifest_hash,
        )
    )
    assert loaded.choices.shape[0] == 1


def test_fail_closed_app_entrypoint_does_not_exec_streamlit_when_bundle_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    launcher_path = REPO / "scripts/run_unified_pricing_app.py"
    spec = importlib.util.spec_from_file_location("run_unified_pricing_app", launcher_path)
    assert spec is not None and spec.loader is not None
    launcher = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = launcher
    spec.loader.exec_module(launcher)
    monkeypatch.setenv(
        CALCULATOR.SERVING_ASSET_MODE_ENV,
        CALCULATOR.PUBLIC_DEPLOYMENT_ASSET_MODE,
    )
    monkeypatch.setenv(
        CALCULATOR.PUBLIC_BUNDLE_PATH_ENV,
        str(tmp_path / "private-location" / "missing-bundle.json"),
    )
    monkeypatch.setenv(
        CALCULATOR.PUBLIC_BUNDLE_MANIFEST_PATH_ENV,
        str(tmp_path / "private-location" / "missing-manifest.json"),
    )
    executed = False

    def unexpected_exec(*args: object, **kwargs: object) -> None:
        nonlocal executed
        executed = True

    monkeypatch.setattr(launcher.os, "execvpe", unexpected_exec)
    assert launcher.main([]) == 2
    assert executed is False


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

    authorization, _, expected_sha256 = _publication_authorization(private_assets)
    authorization["reviewed_at"] = "2026-08-24T00:00:00+00:00"
    authorization_bytes = PUBLIC_BUILDER._stable_json_bytes(authorization)
    with pytest.raises(ValueError, match="independent trust anchor"):
        PUBLIC_BUILDER.build_payloads_from_assets(
            private_assets,
            publication_authorization_bytes=authorization_bytes,
            expected_authorization_sha256=expected_sha256,
        )

    authorization, _, _ = _publication_authorization(private_assets)
    authorization["artifact_hashes"]["model"] = "0" * 64
    tampered_bytes = PUBLIC_BUILDER._stable_json_bytes(authorization)
    tampered_sha256 = PUBLIC_BUILDER._sha256_bytes(tampered_bytes)
    with pytest.raises(ValueError, match="artifact bindings are stale"):
        PUBLIC_BUILDER.build_payloads_from_assets(
            private_assets,
            publication_authorization_bytes=tampered_bytes,
            expected_authorization_sha256=tampered_sha256,
        )


def test_publication_authorization_hash_binds_exact_json_file_bytes(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(private_paths)
    authorization, compact_bytes, _ = _publication_authorization(assets)
    pretty_bytes = (json.dumps(authorization, indent=2) + "\n").encode("utf-8")
    assert compact_bytes != pretty_bytes

    for record_bytes in (compact_bytes, pretty_bytes):
        expected_sha256 = PUBLIC_BUILDER._sha256_bytes(record_bytes)
        validated = PUBLIC_BUILDER._validated_publication_authorization(
            assets,
            assets.release_payload,
            record_bytes,
            expected_sha256,
        )
        assert validated["authorization_record_sha256"] == expected_sha256

    with pytest.raises(ValueError, match="independent trust anchor"):
        PUBLIC_BUILDER._validated_publication_authorization(
            assets,
            assets.release_payload,
            pretty_bytes,
            PUBLIC_BUILDER._sha256_bytes(compact_bytes),
        )


def test_public_bundle_builder_uses_retained_validated_release_payload(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    retained_release = private_assets.release_payload
    assert isinstance(retained_release, dict)
    original_schema_version = retained_release["schema_version"]
    _, authorization_bytes, expected_sha256 = _publication_authorization(
        private_assets
    )

    replaced_release = deepcopy(retained_release)
    replaced_release["schema_version"] = "forged-release-schema.v9"
    private_paths.release.write_text(
        json.dumps(replaced_release),
        encoding="utf-8",
    )

    bundle, _ = PUBLIC_BUILDER.build_payloads_from_assets(
        private_assets,
        publication_authorization_bytes=authorization_bytes,
        expected_authorization_sha256=expected_sha256,
    )

    assert bundle["lineage"]["source_release_schema_version"] == (
        original_schema_version
    )
    assert json.loads(private_paths.release.read_text(encoding="utf-8"))[
        "schema_version"
    ] == "forged-release-schema.v9"


def test_private_assets_require_exact_evaluation_artifact(tmp_path: Path) -> None:
    paths, _, _ = _assets(tmp_path)
    paths.evaluation.unlink()

    with pytest.raises(CALCULATOR.CalculatorSetupError, match="evaluation artifact"):
        CALCULATOR.load_calculator_assets(paths)


def test_private_assets_reject_tampered_evaluation_hash(tmp_path: Path) -> None:
    paths, _, _ = _assets(tmp_path)
    paths.evaluation.write_bytes(paths.evaluation.read_bytes() + b"\n")

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="evaluation artifact does not match the tracked release",
    ):
        CALCULATOR.load_calculator_assets(paths)


def test_public_bundle_rejects_rebound_evaluation_not_reconstructed_from_evidence(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path)
    evaluation = json.loads(paths.evaluation.read_text(encoding="utf-8"))
    evaluation["input_row_count"] = int(evaluation["input_row_count"]) + 1
    paths.evaluation.write_text(json.dumps(evaluation), encoding="utf-8")
    assets = CALCULATOR.load_calculator_assets(_repin_evaluation(paths))

    with pytest.raises(ValueError, match="evaluation artifact.*reconstruction"):
        _authorized_public_payloads(assets)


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
    _, authorization_bytes, expected_sha256 = _publication_authorization(
        private_assets
    )
    expected = PUBLIC_BUILDER.build_payloads_from_assets(
        private_assets,
        publication_authorization_bytes=authorization_bytes,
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
        publication_authorization_bytes=authorization_bytes,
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


def test_authorization_only_verifier_is_portable_and_needs_no_private_assets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    record = tmp_path / "publication-authorization.json"
    record.write_bytes(b'{"exact":"bytes"}\n')
    expected_sha256 = PUBLIC_BUILDER._sha256_bytes(record.read_bytes())
    monkeypatch.setattr(
        PUBLIC_BUILDER,
        "load_calculator_assets",
        lambda: pytest.fail("verification-only mode loaded private assets"),
    )

    result = PUBLIC_BUILDER.main(
        [
            "--verify-authorization-only",
            "--authorization-record",
            str(record),
            "--authorization-record-sha256",
            expected_sha256,
        ]
    )

    assert result == 0
    assert "exact-byte SHA-256 verified" in capsys.readouterr().out
    with pytest.raises(
        SystemExit,
        match="authorization verification BLOCKED:.*independent trust anchor",
    ):
        PUBLIC_BUILDER.main(
            [
                "--verify-authorization-only",
                "--authorization-record",
                str(record),
                "--authorization-record-sha256",
                "0" * 64,
            ]
        )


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
                geography_release=private_paths.release,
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
                geography_release=private_paths.release,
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
                geography_release=private_paths.release,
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
                geography_release=private_paths.release,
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
    original_read = CALCULATOR._read_public_artifact_bytes
    swapped = False

    def swap_after_read(path: Path, *, label: str) -> bytes:
        nonlocal swapped
        exact_bytes = original_read(path, label=label)
        if path == bundle_path:
            path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(replacement))
            swapped = True
        return exact_bytes

    monkeypatch.setattr(CALCULATOR, "_read_public_artifact_bytes", swap_after_read)
    assets = CALCULATOR.load_public_calculator_assets(
        CALCULATOR.PublicCalculatorPaths(
            bundle=bundle_path,
            manifest=manifest_path,
            state_multipliers=private_paths.state_multipliers,
            geography_release=private_paths.release,
            expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
        )
    )
    loaded_head = next(iter(assets.model_payload["heads"].values()))
    loaded_cell = next(
        cell
        for level in loaded_head["lookup_levels"]
        for cell in level["cells"]
    )

    assert swapped is True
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
                geography_release=private_paths.release,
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
        ("bundle", "source_evaluation_sha256", "0" * 64),
        ("bundle", "source_release_manifest_sha256", "0" * 64),
        ("bundle", "governance_policy_sha256", "0" * 64),
        ("bundle", "public_bundle_contract_sha256", "0" * 64),
        ("bundle", "disclosure_policy_version", "false-disclosure-policy"),
        ("bundle", "value_policy_version", "false-value-policy"),
        ("bundle", "fit_support_policy_version", "false-fit-policy"),
        (
            "bundle",
            "training_governance_policy_version",
            "false-governance-policy",
        ),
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
                geography_release=private_paths.release,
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
    assert bundle["model"]["fit_support_policy"] == {
        "version": "unified-pricing-fit-support.v1",
        "minimum_rows": 2,
        "minimum_independent_leakage_groups": 2,
    }
    assert bundle["model"]["training_governance_controls"][
        "governance_policy_version"
    ] == CALCULATOR.GOVERNANCE_POLICY_VERSION

    drifted_training = deepcopy(bundle)
    drifted_training["model"]["training_governance_controls"][
        "evaluation_fraction"
    ] = 0.30
    assert list(validator.iter_errors(drifted_training))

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
    assert all(row["description_normalized"] is None for row in bundle["choices"])
    private_scope = (
        "insurance_controlled_taxonomy:insurance-costbook-taxonomy.v1:"
        "paint__interior"
    )
    directly_guessable_alias = "public_scope:" + hashlib.sha256(
        f"scope|{private_scope}".encode("utf-8")
    ).hexdigest()
    assert all(
        row["canonical_scope_key"] != directly_guessable_alias
        for row in bundle["choices"]
    )
    assert all(
        row["controlled_scope_key"]
        == CALCULATOR._public_choice_projection_sha256(pd.Series(row))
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
        geography_release=private_paths.release,
        expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
    )

    assets = CALCULATOR.load_public_calculator_assets(public_paths)

    assert assets.governed_release_sha256 == private_assets.governed_release_sha256
    assert assets.geography_identity_binding.release_sha256 == (
        private_assets.governed_release_sha256
    )
    assert bundle["lineage"]["governed_release_sha256"] == (
        private_assets.governed_release_sha256
    )
    assert manifest["bundle"]["geography_release_sha256"] == (
        private_assets.release_manifest_sha256
    )
    assert len(assets.choices) == 1
    assert not CALCULATOR.FORBIDDEN_PUBLIC_CHOICE_COLUMNS.intersection(
        assets.choices.columns
    )
    assert set(assets.choices["source_system"]) == {"Insurance Q2 costbook"}
    response = CALCULATOR.estimate_choice(
        assets, assets.choices.iloc[0], quantity=3
    )
    assert response.status == "estimated"
    assert response.extended_estimate == pytest.approx(37.5)


def test_public_bundle_rejects_every_unbound_geography_input_override(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(bundle))
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))
    manifest_sha256 = CALCULATOR.sha256_file(manifest_path)

    tampered_release = tmp_path / "tampered-release.json"
    release_payload = json.loads(private_paths.release.read_text(encoding="utf-8"))
    release_payload["unbound_marker"] = "must-not-create-another-release"
    tampered_release.write_text(json.dumps(release_payload), encoding="utf-8")
    assert CALCULATOR.governed_release_fingerprint(release_payload) == (
        private_assets.governed_release_sha256
    )
    tampered_contract = tmp_path / "tampered-contract.json"
    tampered_contract.write_bytes(
        private_paths.geography_contract.read_bytes() + b"\n"
    )
    tampered_crosswalk = tmp_path / "tampered-crosswalk.csv"
    tampered_crosswalk.write_bytes(
        private_paths.geography_crosswalk.read_bytes() + b"\n"
    )

    cases = (
        (
            "release",
            tampered_release,
            private_paths.geography_contract,
            private_paths.geography_crosswalk,
        ),
        (
            "contract",
            private_paths.release,
            tampered_contract,
            private_paths.geography_crosswalk,
        ),
        (
            "crosswalk",
            private_paths.release,
            private_paths.geography_contract,
            tampered_crosswalk,
        ),
    )
    for label, release_path, contract_path, crosswalk_path in cases:
        with pytest.raises(
            CALCULATOR.CalculatorSetupError,
            match=rf"invalid geography_{label}_sha256 control",
        ):
            CALCULATOR.load_public_calculator_assets(
                CALCULATOR.PublicCalculatorPaths(
                    bundle=bundle_path,
                    manifest=manifest_path,
                    state_multipliers=private_paths.state_multipliers,
                    geography_release=release_path,
                    geography_contract=contract_path,
                    geography_crosswalk=crosswalk_path,
                    expected_manifest_sha256=manifest_sha256,
                )
            )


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
                geography_release=private_paths.release,
                expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
            )
        )


def test_public_bundle_suppresses_every_low_support_lookup_cell(
    tmp_path: Path,
) -> None:
    singleton = _row(
        50,
        scope_id="paint__exterior",
        source_scope_key=(
            "insurance_controlled_taxonomy:insurance-costbook-taxonomy.v1:"
            "paint__exterior"
        ),
        category_normalized="exterior paint",
        description_normalized="Exterior paint",
        target_value=40,
    )
    private_paths, _, _ = _assets(tmp_path, extra_rows=[singleton])
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    source_cells = [
        cell
        for head in private_assets.model_payload["heads"].values()
        for level in head["lookup_levels"]
        for cell in level["cells"]
    ]
    assert any(
        cell["row_count"] < CALCULATOR.PUBLIC_LOOKUP_MINIMUM_ROW_COUNT
        or cell["family_count"] < CALCULATOR.PUBLIC_LOOKUP_MINIMUM_FAMILY_COUNT
        for cell in source_cells
    )

    bundle, _ = _authorized_public_payloads(private_assets)
    public_cells = [
        cell
        for head in bundle["model"]["heads"].values()
        for level in head["lookup_levels"]
        for cell in level["cells"]
    ]

    assert public_cells
    assert len(public_cells) < len(source_cells)
    assert all(
        cell["row_count"] >= CALCULATOR.PUBLIC_LOOKUP_MINIMUM_ROW_COUNT
        and cell["family_count"] >= CALCULATOR.PUBLIC_LOOKUP_MINIMUM_FAMILY_COUNT
        for cell in public_cells
    )
    assert {choice["category_normalized"] for choice in bundle["choices"]} == {
        "paint"
    }
    assert all(
        choice["description_normalized"] is None for choice in bundle["choices"]
    )
    assert bundle["disclosure_policy"] == {
        "schema_version": "public-pricing-lookup-disclosure-policy.v1",
        "policy_version": CALCULATOR.PUBLIC_LOOKUP_DISCLOSURE_POLICY_VERSION,
        "minimum_row_count": CALCULATOR.PUBLIC_LOOKUP_MINIMUM_ROW_COUNT,
        "minimum_family_count": CALCULATOR.PUBLIC_LOOKUP_MINIMUM_FAMILY_COUNT,
        "singleton_cells_allowed": False,
        "suppression_method": "omit_cell_before_bundle_serialization",
        "published_lookup_levels": list(
            CALCULATOR.PUBLIC_LOOKUP_PUBLISHED_LEVELS
        ),
        "complementary_suppression_policy": (
            CALCULATOR.PUBLIC_LOOKUP_COMPLEMENTARY_SUPPRESSION_POLICY
        ),
        "aggregate_head_support_counts": "redacted_to_zero",
        "choice_policy_version": (
            CALCULATOR.PUBLIC_CHOICE_DISCLOSURE_POLICY_VERSION
        ),
        "choice_minimum_row_count": CALCULATOR.PUBLIC_CHOICE_MINIMUM_ROW_COUNT,
        "choice_minimum_family_count": (
            CALCULATOR.PUBLIC_CHOICE_MINIMUM_FAMILY_COUNT
        ),
        "singleton_choice_projections_allowed": False,
        "choice_suppression_method": (
            "omit_projection_before_bundle_serialization"
        ),
        "choice_description_policy": (
            CALCULATOR.PUBLIC_CHOICE_DESCRIPTION_POLICY
        ),
        "choice_identifier_policy": (
            CALCULATOR.PUBLIC_CHOICE_IDENTIFIER_POLICY
        ),
        "choice_projection_fields": list(
            CALCULATOR.PUBLIC_CHOICE_PROJECTION_FIELDS
        ),
        "choices_without_disclosed_fallback": "omit",
        "value_policy_version": CALCULATOR.PUBLIC_LOOKUP_VALUE_POLICY_VERSION,
        "monetary_bucket_width": str(
            CALCULATOR.PUBLIC_LOOKUP_MONETARY_BUCKET_WIDTH
        ),
        "labor_productivity_bucket_width": str(
            CALCULATOR.PUBLIC_LOOKUP_PRODUCTIVITY_BUCKET_WIDTH
        ),
        "candidate_offsets": [
            "0.5",
            "0.25",
            "0.75",
            "0.125",
            "0.375",
            "0.625",
            "0.875",
        ],
        "collision_policy": "omit_cell_if_all_bucket_candidates_collide",
        "private_target_value_reproduction_allowed": False,
    }


def test_public_choice_builder_blocks_all_singleton_public_projections(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    _, _, choices = PUBLIC_BUILDER._reconstructed_private_model(private_assets)
    assert len(choices) == 3
    choices = choices.copy()
    for offset, index in enumerate(choices.index):
        choices.at[index, "category_normalized"] = f"singleton category {offset}"
        choices.at[index, "canonical_scope_key"] = ""
        choices.at[index, "source_scope_key"] = f"private-singleton-scope-{offset}"
    with pytest.raises(ValueError, match="exact-projection disclosure threshold"):
        PUBLIC_BUILDER._public_choice_records(choices)


def test_suppressed_singleton_does_not_shift_public_identifiers(
    tmp_path: Path,
) -> None:
    baseline_dir = tmp_path / "baseline"
    singleton_dir = tmp_path / "with-singleton"
    baseline_dir.mkdir()
    singleton_dir.mkdir()
    baseline_paths, _, _ = _assets(baseline_dir)
    singleton = _row(
        90,
        scope_id="private_singleton_scope",
        source_scope_key="private-namespace:private-singleton-scope",
        category_normalized="private singleton category",
        description_normalized="Private singleton description",
        target_value=40,
    )
    singleton_paths, _, _ = _assets(singleton_dir, extra_rows=[singleton])
    baseline_bundle, _ = _authorized_public_payloads(
        CALCULATOR.load_calculator_assets(baseline_paths)
    )
    singleton_bundle, _ = _authorized_public_payloads(
        CALCULATOR.load_calculator_assets(singleton_paths)
    )

    identity_fields = {
        "canonical_scope_key",
        "controlled_scope_key",
        "scope_namespace",
    }
    assert [
        {field: row[field] for field in identity_fields}
        for row in singleton_bundle["choices"]
    ] == [
        {field: row[field] for field in identity_fields}
        for row in baseline_bundle["choices"]
    ]
    assert {
        cell["key"]["governed_namespace_key"]
        for head in singleton_bundle["model"]["heads"].values()
        for level in head["lookup_levels"]
        for cell in level["cells"]
    } == {
        cell["key"]["governed_namespace_key"]
        for head in baseline_bundle["model"]["heads"].values()
        for level in head["lookup_levels"]
        for cell in level["cells"]
    }


def test_public_model_uses_one_non_overlapping_level_for_12_11_1_support(
    tmp_path: Path,
) -> None:
    same_scope_rows = [_row(100 + index) for index in range(8)]
    singleton_child = _row(
        120,
        scope_id="paint__singleton_child",
        source_scope_key=(
            "insurance_controlled_taxonomy:insurance-costbook-taxonomy.v1:"
            "paint__singleton_child"
        ),
    )
    private_paths, _, _ = _assets(
        tmp_path,
        extra_rows=[*same_scope_rows, singleton_child],
    )
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    private_base = private_assets.model_payload["heads"]["base_unit_cost"]
    private_counts = {
        (level["name"], cell["row_count"])
        for level in private_base["lookup_levels"]
        for cell in level["cells"]
    }
    assert ("scope_action_unit", 11) in private_counts
    assert ("scope_action_unit", 1) in private_counts
    assert ("namespace_action_unit", 12) in private_counts

    bundle, _ = _authorized_public_payloads(private_assets)
    for head in bundle["model"]["heads"].values():
        assert [level["name"] for level in head["lookup_levels"]] == list(
            CALCULATOR.PUBLIC_LOOKUP_PUBLISHED_LEVELS
        )
        assert head["fit_row_count"] == 0
        assert head["fit_family_count"] == 0
    public_base = bundle["model"]["heads"]["base_unit_cost"]
    public_counts = {
        cell["row_count"]
        for level in public_base["lookup_levels"]
        for cell in level["cells"]
    }
    assert 12 in public_counts
    assert 11 not in public_counts
    assert 1 not in public_counts


def test_public_bundle_reconstructs_cells_and_never_reproduces_private_targets(
    tmp_path: Path,
) -> None:
    private_paths, evidence, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)

    bundle, _ = _authorized_public_payloads(private_assets)
    private_targets = {
        Decimal(str(value))
        for value in govern_canonical_evidence(evidence).admitted["target_value"]
    }
    public_values = {
        Decimal(str(cell["weighted_median"]))
        for head in bundle["model"]["heads"].values()
        for level in head["lookup_levels"]
        for cell in level["cells"]
    }

    assert public_values
    assert public_values.isdisjoint(private_targets)


def test_public_bundle_omits_colliding_cells_and_their_unsafe_choices(
    tmp_path: Path,
) -> None:
    safe_rows = [
        _row(
            80 + offset,
            scope_id="paint__safe_each",
            source_scope_key=(
                "insurance_controlled_taxonomy:insurance-costbook-taxonomy.v1:"
                "paint__safe_each"
            ),
            description_normalized="Safe each-priced scope",
            normalized_unit="each",
            raw_unit="each",
            target_value=100,
        )
        for offset in range(3)
    ]
    private_paths, _, _ = _assets(
        tmp_path,
        extra_rows=_public_bucket_collision_rows() + safe_rows,
    )
    private_assets = CALCULATOR.load_calculator_assets(private_paths)

    bundle, _ = _authorized_public_payloads(private_assets)
    base_cells = [
        cell
        for level in bundle["model"]["heads"]["base_unit_cost"]["lookup_levels"]
        for cell in level["cells"]
    ]

    assert base_cells
    assert all(cell["key"].get("normalized_unit") != "square_foot" for cell in base_cells)
    assert bundle["choices"]
    assert {choice["normalized_unit"] for choice in bundle["choices"]} == {"each"}


def test_public_bundle_blocks_when_every_bucket_candidate_collides(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(
        tmp_path,
        extra_rows=_public_bucket_collision_rows(),
    )
    private_assets = CALCULATOR.load_calculator_assets(private_paths)

    assert PUBLIC_BUILDER._coarsened_public_value(
        10,
        partition="base_unit_cost",
        private_target_values=frozenset(
            Decimal(str(row["target_value"]))
            for row in _public_bucket_collision_rows()
        ),
    ) is None
    with pytest.raises(ValueError, match="no lookup cell"):
        _authorized_public_payloads(private_assets)


def test_public_bundle_rejects_fabricated_rebound_cell_support_and_value(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    model_payload = json.loads(private_paths.model.read_text(encoding="utf-8"))
    cell = next(
        cell
        for head in model_payload["heads"].values()
        for level in head["lookup_levels"]
        for cell in level["cells"]
    )
    cell["row_count"] = 999
    cell["family_count"] = 999
    cell["weighted_median"] = 987654.0
    private_assets = _load_rewritten_model(private_paths, model_payload)

    with pytest.raises(ValueError, match="deterministic reconstruction"):
        _authorized_public_payloads(private_assets)


def test_public_bundle_rejects_same_count_admitted_disposition_swap(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    ledger = pd.read_csv(
        private_paths.dispositions,
        dtype="string",
        keep_default_na=False,
    )
    admitted_index = ledger.index[ledger["governed_disposition"].eq("admitted")][0]
    excluded_index = ledger.index[ledger["governed_disposition"].eq("excluded")][0]
    ledger.loc[admitted_index, "governed_disposition"] = "excluded"
    ledger.loc[excluded_index, "governed_disposition"] = "admitted"
    ledger.to_csv(private_paths.dispositions, index=False, lineterminator="\n")
    private_assets = CALCULATOR.load_calculator_assets(
        _repin_dispositions(private_paths)
    )

    with pytest.raises(ValueError, match="disposition ledger.*reconstruction"):
        _authorized_public_payloads(private_assets)


def test_public_loader_rejects_reintroduced_singleton_lookup_cell(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    cell = next(
        cell
        for head in bundle["model"]["heads"].values()
        for level in head["lookup_levels"]
        for cell in level["cells"]
    )
    cell["row_count"] = 1
    cell["family_count"] = 1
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
                geography_release=private_paths.release,
                expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
            )
        )


def test_public_loader_rejects_rehashed_uncoarsened_lookup_value(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    cell = next(
        cell
        for head in bundle["model"]["heads"].values()
        for level in head["lookup_levels"]
        for cell in level["cells"]
    )
    cell["weighted_median"] = 3.44
    bundle_bytes = PUBLIC_BUILDER._stable_json_bytes(bundle)
    manifest["bundle"]["sha256"] = PUBLIC_BUILDER._sha256_bytes(bundle_bytes)
    manifest["bundle"]["file_size"] = len(bundle_bytes)
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(bundle_bytes)
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))

    with pytest.raises(CALCULATOR.CalculatorSetupError, match="uncoarsened"):
        CALCULATOR.load_public_calculator_assets(
            CALCULATOR.PublicCalculatorPaths(
                bundle=bundle_path,
                manifest=manifest_path,
                state_multipliers=private_paths.state_multipliers,
                geography_release=private_paths.release,
                expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
            )
        )


def test_public_loader_rejects_choice_without_disclosed_fallback(
    tmp_path: Path,
) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = _authorized_public_payloads(private_assets)
    bundle["choices"][0]["normalized_unit"] = "unsupported_disclosed_unit"
    bundle["choices"][0]["controlled_scope_key"] = (
        CALCULATOR._public_choice_projection_sha256(
            pd.Series(bundle["choices"][0])
        )
    )
    bundle_bytes = PUBLIC_BUILDER._stable_json_bytes(bundle)
    manifest["bundle"]["sha256"] = PUBLIC_BUILDER._sha256_bytes(bundle_bytes)
    manifest["bundle"]["file_size"] = len(bundle_bytes)
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(bundle_bytes)
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))

    with pytest.raises(CALCULATOR.CalculatorSetupError, match="disclosure-safe"):
        CALCULATOR.load_public_calculator_assets(
            CALCULATOR.PublicCalculatorPaths(
                bundle=bundle_path,
                manifest=manifest_path,
                state_multipliers=private_paths.state_multipliers,
                geography_release=private_paths.release,
                expected_manifest_sha256=CALCULATOR.sha256_file(manifest_path),
            )
        )


def test_v1_public_manifest_is_rejected_under_v2_trust_semantics() -> None:
    payload = {
        "schema_version": "public-pricing-calculator-bundle-manifest.v1",
    }
    with pytest.raises(CALCULATOR.CalculatorSetupError, match="unsupported"):
        CALCULATOR._validate_public_bundle_manifest(
            payload,
            bundle_sha256="a" * 64,
            bundle_file_size=1,
            state_multipliers_sha256="b" * 64,
            governance_policy_sha256=CALCULATOR.sha256_file(
                CALCULATOR.DEFAULT_GOVERNANCE_POLICY_PATH
            ),
            public_bundle_contract_sha256=CALCULATOR.sha256_file(
                CALCULATOR.DEFAULT_PUBLIC_BUNDLE_CONTRACT_PATH
            ),
            geography_release_sha256="c" * 64,
            geography_contract_sha256="d" * 64,
            geography_crosswalk_sha256="e" * 64,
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
                geography_release=private_paths.release,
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
                geography_release=private_paths.release,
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
                geography_release=private_paths.release,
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
    assert response.support_count == 3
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
    assert amounts.final_allowance == Decimal("33.00")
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
    assert record["labor_cost"] == "12.00"
    assert record["labor_support_count"] == "2"
    assert record["labor_evidence_sources_used"] == "Insurance Q2 costbook"
    assert record["labor_family_count"] == "2"
    assert record["component_breakdown_availability"] == "complete"


def test_provisional_state_benchmark_never_changes_governed_amounts_or_exports(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path, extra_rows=_component_rows())
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    signature = CALCULATOR.calculation_signature(
        assets,
        selected,
        quantity=3,
        postal_code="90210",
    )
    response = CALCULATOR.estimate_choice(
        assets,
        selected,
        quantity=3,
        calculation_fingerprint=signature,
    )
    breakdown = CALCULATOR.estimate_component_breakdown(
        assets,
        selected,
        quantity=3,
        base_response=response,
    )
    assert breakdown is not None
    assert assets.state_multipliers["CA"].multiplier != 1

    amounts = CALCULATOR.calculate_allowance(
        response,
        assets.state_multipliers["CA"],
        breakdown,
    )

    assert amounts.unit_price == Decimal(str(response.unit_estimate))
    assert amounts.extended_price == Decimal(str(response.extended_estimate))
    assert amounts.component_extended_total == amounts.extended_price
    assert amounts.labor.extended_price == breakdown.labor.extended_estimate
    assert amounts.material.extended_price == breakdown.material.extended_estimate
    assert amounts.equipment.extended_price == breakdown.equipment.extended_estimate
    assert amounts.provisional_benchmark_overlay.factor != Decimal("1")
    assert amounts.component_state_adjustment_method == (
        "provisional_benchmark_not_applied"
    )

    project = CALCULATOR.calculate_project_estimate(
        assets,
        [(selected, 3)],
        state_code="CA",
        postal_code="90210",
    )
    assert project.scope_subtotal == Decimal(str(response.extended_estimate))
    assert project.final_planning_total == (
        project.scope_subtotal + project.contingency
    )
    record = CALCULATOR.project_estimate_records(project)[0]
    assert record["immutable_model_amount"] == f"{response.extended_estimate:.2f}"
    response_payload = json.loads(CALCULATOR.project_response_bytes(project))
    assert response_payload["totals"]["scope_subtotal"] == (
        f"{response.extended_estimate:.2f}"
    )
    assert "provisional_benchmark_overlay" not in json.dumps(response_payload)
    assert "state_adjustment" not in json.dumps(response_payload)
    assert not any("benchmark" in key for key in record)
    project_csv = CALCULATOR._project_csv_bytes(project)
    assert b"benchmark" not in project_csv.lower()
    assert b"state_adjustment" not in project_csv
    assert b"benchmark" not in CALCULATOR._project_note_bytes(project).lower()
    assert b"benchmark" not in CALCULATOR._project_pdf_bytes(project).lower()


def test_governed_responses_and_exports_are_byte_independent_of_state_benchmark(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path, extra_rows=_component_rows())
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    state_frame = pd.read_csv(
        paths.state_multipliers,
        dtype="string",
        keep_default_na=False,
    )
    state_frame.loc[state_frame["state"].eq("CA"), "source_index"] = "1.4"
    state_frame.loc[state_frame["state"].eq("CA"), "multiplier"] = "1.52173913"
    state_frame.loc[state_frame["state"].eq("CA"), "notes"] = (
        "Distinct valid display-only benchmark fixture."
    )
    state_frame.to_csv(paths.state_multipliers, index=False, lineterminator="\n")
    changed_state_sha256 = CALCULATOR.sha256_file(paths.state_multipliers)
    changed_release = json.loads(paths.release.read_text(encoding="utf-8"))
    changed_release["state_adjustment"]["sha256"] = changed_state_sha256
    for item in changed_release.get("input_fingerprint", []):
        if item.get("path") == changed_release["state_adjustment"].get("path"):
            item["sha256"] = changed_state_sha256
    paths.release.write_text(json.dumps(changed_release), encoding="utf-8")
    changed_assets = CALCULATOR.load_calculator_assets(
        replace(
            paths,
            expected_release_sha256=CALCULATOR.sha256_file(paths.release),
        )
    )
    assert changed_assets.release_manifest_sha256 != assets.release_manifest_sha256
    assert changed_assets.governed_release_sha256 == assets.governed_release_sha256

    original_signature = CALCULATOR.calculation_signature(
        assets,
        selected,
        quantity=3,
        postal_code="90210",
    )
    changed_signature = CALCULATOR.calculation_signature(
        changed_assets,
        selected,
        quantity=3,
        postal_code="90210",
    )
    assert changed_signature == original_signature
    assert CALCULATOR.state_benchmark_display_signature(
        changed_assets, state_code="CA"
    ) != CALCULATOR.state_benchmark_display_signature(
        assets, state_code="CA"
    )

    def quick_outputs(current_assets: object) -> tuple[bytes, bytes, bytes]:
        response = CALCULATOR.estimate_choice(
            current_assets,
            selected,
            quantity=3,
            calculation_fingerprint=original_signature,
        )
        assert response.policy_eligibility is not None
        assert response.policy_eligibility.release_manifest_sha256 == (
            current_assets.governed_release_sha256
        )
        artifact_hashes = response.lineage["artifact_hashes"]
        assert artifact_hashes["governed_release"] == (
            current_assets.governed_release_sha256
        )
        assert "release_manifest" not in artifact_hashes
        breakdown = CALCULATOR.estimate_component_breakdown(
            current_assets,
            selected,
            quantity=3,
            base_response=response,
        )
        amounts = CALCULATOR.calculate_allowance(
            response,
            current_assets.state_multipliers["CA"],
            breakdown,
        )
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
        response_bytes = json.dumps(
            asdict(response),
            default=str,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return (
            response_bytes,
            CALCULATOR._result_csv_bytes(record),
            CALCULATOR._result_pdf_bytes(record),
        )

    assert quick_outputs(changed_assets) == quick_outputs(assets)

    original_project = CALCULATOR.calculate_project_estimate(
        assets,
        [(selected, 3)],
        state_code="CA",
        postal_code="90210",
    )
    changed_project = CALCULATOR.calculate_project_estimate(
        changed_assets,
        [(selected, 3)],
        state_code="CA",
        postal_code="90210",
    )
    assert changed_project.fingerprint == original_project.fingerprint
    assert changed_project.output_fingerprint == original_project.output_fingerprint
    assert (
        CALCULATOR.project_response_bytes(changed_project)
        == CALCULATOR.project_response_bytes(original_project)
    )
    assert (
        CALCULATOR._project_csv_bytes(changed_project)
        == CALCULATOR._project_csv_bytes(original_project)
    )
    assert (
        CALCULATOR._project_note_bytes(changed_project)
        == CALCULATOR._project_note_bytes(original_project)
    )
    assert (
        CALCULATOR._project_pdf_bytes(changed_project)
        == CALCULATOR._project_pdf_bytes(original_project)
    )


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
        evaluation=paths.evaluation,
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
    _attest_app(monkeypatch)
    monkeypatch.setenv(
        CALCULATOR.SERVING_ASSET_MODE_ENV,
        CALCULATOR.PRIVATE_LOCAL_ASSET_MODE,
    )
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


@pytest.mark.parametrize("token_only", [False, True])
def test_direct_streamlit_entrypoint_stops_without_launcher_descriptor(
    monkeypatch: pytest.MonkeyPatch,
    token_only: bool,
) -> None:
    if token_only:
        monkeypatch.setenv(CALCULATOR.LAUNCHER_PREFLIGHT_TOKEN_ENV, "a" * 64)
    else:
        monkeypatch.delenv(CALCULATOR.LAUNCHER_PREFLIGHT_TOKEN_ENV, raising=False)
    monkeypatch.delenv(CALCULATOR.LAUNCHER_PREFLIGHT_FD_ENV, raising=False)

    app = AppTest.from_file(str(APP)).run(timeout=15)

    assert app.exception
    assert not app.title
    assert any(
        "successful fail-closed launcher preflight attestation" in item.value
        for item in app.exception
    )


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
    app = _quick_workflow(app)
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
    app = _quick_workflow(app)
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
    app = _quick_workflow(app)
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
        "Derived residual / unallocated", "Extended allocation"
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
        and "Cost To Renovate provisional state benchmark" not in item.value
        for item in app.markdown
    )
    assert any(
        "Provisional benchmark overlay:" in item.value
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
    app = _quick_workflow(app)
    app = app.text_input[2].set_value("33101").run(timeout=15)
    app = app.button[0].click().run(timeout=15)

    assert not app.exception
    assert app.metric[0].value == "$11.00"
    breakdown_table = app.table[1].value.set_index("Component")
    assert breakdown_table.loc["Labor", "Extended allocation"] == "$4.00"
    assert breakdown_table.loc["Material", "Extended allocation"] == "$5.00"
    assert breakdown_table.loc["Equipment", "Extended allocation"] == "$1.00"
    assert breakdown_table.loc[
        "Derived residual / unallocated", "Extended allocation"
    ] == "$0.00"
    assert sum(
        Decimal(value.replace("$", "").replace(",", ""))
        for value in breakdown_table["Extended allocation"]
    ) == Decimal("10.00")
    assert any(
        "Labor:" in item.value
        and "2 raw record(s)" in item.value
        and "2 independent family/families" in item.value
        and "Insurance Q2 costbook" in item.value
        for item in app.markdown
    )


def test_state_benchmark_is_unapplied_and_state_change_blocks_stale_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path)
    _configure_app(paths, monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)
    app = _quick_workflow(app)
    ca_index = app.selectbox[2].options.index("California (CA)")
    app = app.selectbox[2].select_index(ca_index).run(timeout=15)
    app = app.text_input[2].set_value("90210").run(timeout=15)
    app = app.button[0].click().run(timeout=15)

    assert not app.exception
    assert app.metric[0].value == "$11.00"
    assert app.table[0].value.iloc[0]["Unit price"] == "$10.00"
    assert app.table[0].value.iloc[0]["Contingency"] == "$1.00"
    assert any(
        "California benchmark overlay" in item.value
        and "not applied" in item.value
        for item in app.caption
    )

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


def test_common_presentation_choices_hide_long_tail_without_deleting_it() -> None:
    full = pd.DataFrame(
        [
            {
                "scope_id": "paint__ceilings_walls",
                "work_key": "common-paint",
                "controlled_scope_key": "common-variant",
                "work_label": "Maintain paint",
                "base_work_label": "Maintain paint",
                "normalized_unit": "square_foot",
                "variant_label": "Ceilings & walls · Paint",
            },
            {
                "scope_id": "long_tail_fixture_scope",
                "work_key": "long-tail",
                "controlled_scope_key": "long-tail-variant",
                "work_label": "Long-tail fixture",
                "base_work_label": "Long-tail fixture",
                "normalized_unit": "each",
                "variant_label": "Long-tail fixture",
            },
        ]
    )

    common = CALCULATOR.common_presentation_choices(full)

    assert common["scope_id"].tolist() == ["paint__ceilings_walls"]
    assert common["work_label"].tolist() == ["Ceilings & Walls"]
    assert common["base_work_label"].tolist() == ["Ceilings & Walls"]
    assert common["work_key"].tolist() != ["common-paint"]
    assert full["work_key"].tolist() == ["common-paint", "long-tail"]
    fallback = CALCULATOR.common_presentation_choices(full.iloc[[1]])
    assert fallback["work_key"].tolist() == ["long-tail"]


def test_common_priority_scopes_use_plain_searchable_business_labels() -> None:
    scope_rows = [
        ("exterior__roof_tear_off", "Replace exterior", "square_foot"),
        ("flooring__luxury_vinyl_plank", "Install flooring", "square_foot"),
        ("paint__ceilings_walls", "Maintain paint", "square_foot"),
        ("bathroom__full_replacement", "Replace bathroom", "job"),
        ("mechanical__water_heater", "Install mechanical", "job"),
    ]
    full = pd.DataFrame(
        [
            {
                "scope_id": scope_id,
                "work_key": f"generic-{index}",
                "controlled_scope_key": f"controlled-{index}",
                "work_label": generic_label,
                "base_work_label": generic_label,
                "normalized_unit": unit,
                "variant_label": generic_label,
            }
            for index, (scope_id, generic_label, unit) in enumerate(scope_rows)
        ]
    )

    common = CALCULATOR.common_presentation_choices(full)

    assert common["work_label"].tolist() == [
        "Roof (tear off)",
        "Luxury Vinyl Plank",
        "Ceilings & Walls",
        "Full Bathroom Replacement",
        "Water Heater",
    ]
    assert common["work_key"].nunique() == len(scope_rows)
    assert common["controlled_scope_key"].tolist() == [
        f"controlled-{index}" for index in range(len(scope_rows))
    ]


def test_homeowner_projects_are_small_real_world_baskets_not_catalog_mirrors() -> None:
    registry = pd.read_csv(CALCULATOR.DEFAULT_PRIORITY_REGISTRY_PATH)
    registered_scope_ids = set(registry["scope_id"].astype(str))
    projects = CALCULATOR.HOMEOWNER_PROJECTS

    assert len(projects) >= 12
    assert len({project.project_id for project in projects}) == len(projects)
    assert len({project.label for project in projects}) == len(projects)
    assert all(1 <= len(project.scope_ids) <= 12 for project in projects)
    assert all(
        len(set(project.scope_ids)) == len(project.scope_ids)
        for project in projects
    )
    assert all(
        set(project.scope_ids).issubset(registered_scope_ids)
        for project in projects
    )
    assert "miscellaneous__pro_pictures" not in {
        scope_id for project in projects for scope_id in project.scope_ids
    }
    assert {
        "Full kitchen remodel",
        "Kitchen refresh",
        "Full bathroom remodel",
        "Bathroom refresh",
        "Interior painting",
        "Flooring replacement or refinishing",
        "Roof replacement",
        "Heating, cooling, and water heater",
        "Electrical updates",
        "Plumbing stack replacement",
        "Windows and doors",
        "Exterior and curb appeal",
        "Garage door replacement",
        "Basement and foundation",
        "Cleanout and move-in preparation",
        "Whole-home rehab starter",
    }.issubset({project.label for project in projects})


def test_homeowner_project_choices_keep_project_order_and_hide_long_tail() -> None:
    choices = pd.DataFrame(
        [
            {
                "scope_id": "technical_long_tail",
                "work_key": "technical",
                "work_label": "Technical component",
                "variant_label": "Standard",
                "controlled_scope_key": "technical-key",
            },
            {
                "scope_id": "kitchen__appliance_package",
                "work_key": "appliances",
                "work_label": "Appliance Package",
                "variant_label": "Standard",
                "controlled_scope_key": "appliance-key",
            },
            {
                "scope_id": "kitchen__paint_cabinets",
                "work_key": "cabinets",
                "work_label": "Paint Cabinets",
                "variant_label": "Standard",
                "controlled_scope_key": "cabinet-key",
            },
        ]
    )
    project = next(
        item
        for item in CALCULATOR.HOMEOWNER_PROJECTS
        if item.project_id == "kitchen_refresh"
    )

    presented = CALCULATOR.homeowner_project_choices(choices, project)

    assert presented["scope_id"].tolist() == [
        "kitchen__paint_cabinets",
        "kitchen__appliance_package",
    ]
    assert "technical_long_tail" not in set(presented["scope_id"])


def test_project_basket_blocks_duplicates_and_every_governed_overlap_pair() -> None:
    scope_ids = sorted(
        {
            scope_id
            for pair in CALCULATOR._HOMEOWNER_SCOPE_CONFLICT_PAIRS
            for scope_id in pair
        }
    )
    by_key = {
        scope_id: pd.Series(
            {
                "scope_id": scope_id,
                "controlled_scope_key": scope_id,
            }
        )
        for scope_id in scope_ids
    }

    duplicate = CALCULATOR.project_basket_addition_error(
        [{"controlled_scope_key": scope_ids[0]}],
        [{"controlled_scope_key": scope_ids[0]}],
        by_key,
    )
    assert duplicate is not None and "already in the basket" in duplicate

    for pair in CALCULATOR._HOMEOWNER_SCOPE_CONFLICT_PAIRS:
        left, right = sorted(pair)
        conflict = CALCULATOR.project_basket_addition_error(
            [{"controlled_scope_key": left}],
            [{"controlled_scope_key": right}],
            by_key,
        )
        assert conflict is not None and "double-count" in conflict

    assert (
        CALCULATOR.project_basket_addition_error(
            [{"controlled_scope_key": "kitchen__paint_cabinets"}],
            [{"controlled_scope_key": "kitchen__appliance_package"}],
            by_key,
        )
        is None
    )


def test_project_calculation_boundary_blocks_every_governed_overlap_pair(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]

    assert len(CALCULATOR._HOMEOWNER_SCOPE_CONFLICT_PAIRS) == 19
    for pair in CALCULATOR._HOMEOWNER_SCOPE_CONFLICT_PAIRS:
        left_scope_id, right_scope_id = sorted(pair)
        left = selected.copy()
        left["scope_id"] = left_scope_id
        left["controlled_scope_key"] = f"controlled:{left_scope_id}"
        right = selected.copy()
        right["scope_id"] = right_scope_id
        right["controlled_scope_key"] = f"controlled:{right_scope_id}"

        with pytest.raises(ValueError, match="known overlapping.*double-count"):
            CALCULATOR.calculate_project_estimate(
                assets,
                [(left, 1), (right, 1)],
                state_code="FL",
                postal_code="03101",
            )


def test_category_search_variant_and_required_unit_flow(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path, extra_rows=_presentation_rows())
    _configure_app(paths, monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)
    app = _quick_workflow(app)

    electrical_index = app.selectbox[0].options.index("Electrical")
    app = app.selectbox[0].select_index(electrical_index).run(timeout=15)
    app = app.text_input[0].set_value("wiring").run(timeout=15)

    assert app.selectbox[1].options == ["Install electrical wiring"]
    assert app.selectbox[2].label == "Scope detail"
    assert len(app.selectbox[2].options) == 2
    assert all("Insurance" not in value for value in app.selectbox[2].options)
    assert app.text_input[1].label == "Unit"
    assert app.text_input[1].value == "Linear Foot"
    assert app.selectbox[3].label == "State"


def test_project_is_default_and_uses_accessible_configuration_driven_add_flow(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path, extra_rows=_presentation_rows())
    _configure_app(paths, monkeypatch)

    app = AppTest.from_file(str(APP)).run(timeout=15)

    assert not app.exception
    assert app.radio[0].value == "Governed recommendation"
    assert app.radio[1].label == "Workflow"
    assert app.radio[1].value == "Project"
    assert app.radio[1].options == ["Project", "Quick estimator"]
    assert app.multiselect[0].label == "Work to include"
    assert app.multiselect[0].value == []
    assert app.selectbox[0].label == "Project state"
    assert app.selectbox[1].label == "What project are you planning?"
    assert app.text_input[0].label == "Project ZIP code"
    assert any(
        item.label == "Enable full technical catalog" and item.value is False
        for item in app.checkbox
    )
    assert any(
        expander.label == "Advanced: add a technical costbook scope"
        for expander in app.expander
    )
    assert not app.number_input
    assert any(button.label == "Add selected work" for button in app.button)

    app = _add_first_homeowner_scope(app)
    assert not app.exception
    assert any(
        item.label == "Quantity for line 1" for item in app.number_input
    )
    assert any(button.label == "Remove line 1" for button in app.button)
    assert any(
        button.label == "Calculate project estimate" for button in app.button
    )

    quantity = next(
        item for item in app.number_input if item.label == "Quantity for line 1"
    )
    app = quantity.set_value(2.0).run(timeout=15)
    app = app.button[_button_index(app, "Remove line 1")].click().run(timeout=15)
    assert not app.exception
    assert not any(
        item.label.startswith("Quantity for line") for item in app.number_input
    )
    assert any(
        "Add at least one project scope" in item.value for item in app.info
    )


def test_project_mode_adds_multiple_explicit_scopes_with_governed_units(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_rows = [
        _row(
            20,
            scope_id="kitchen__paint_cabinets",
            source_scope_key=(
                "insurance_controlled_taxonomy:insurance-costbook-taxonomy.v1:"
                "kitchen__paint_cabinets"
            ),
            category_normalized="paint cabinets",
            description_normalized="Paint cabinets",
            work_action="painting",
            normalized_unit="job",
            raw_unit="job",
            target_value=1200,
        ),
        _row(
            21,
            scope_id="kitchen__appliance_package",
            source_scope_key=(
                "insurance_controlled_taxonomy:insurance-costbook-taxonomy.v1:"
                "kitchen__appliance_package"
            ),
            category_normalized="appliance package",
            description_normalized="Appliance package",
            work_action="replacement",
            normalized_unit="job",
            raw_unit="job",
            target_value=2400,
        ),
    ]
    paths, _, _ = _assets(tmp_path, extra_rows=project_rows)
    _configure_app(paths, monkeypatch)

    app = AppTest.from_file(str(APP)).run(timeout=15)

    assert app.selectbox[1].label == "What project are you planning?"
    assert app.multiselect[0].value == []
    options = app.multiselect[0].options
    assert len(options) == 2
    app = app.multiselect[0].select(options[0]).select(options[1]).run(timeout=15)

    add_quantities = [
        item for item in app.number_input if item.label.startswith("Quantity — ")
    ]
    add_units = [
        item for item in app.text_input if item.label.startswith("Unit — ")
    ]
    assert len(add_quantities) == 2
    assert all(float(item.value) > 0 for item in add_quantities)
    assert len(add_units) == 2
    assert {item.value for item in add_units} == {"Job"}

    app = app.button[_button_index(app, "Add selected work")].click().run(
        timeout=15
    )

    assert not app.exception
    assert len(
        [
            item
            for item in app.number_input
            if item.label.startswith("Quantity for line ")
        ]
    ) == 2
    assert {button.label for button in app.button} >= {
        "Remove line 1",
        "Remove line 2",
        "Calculate project estimate",
    }


def test_homeowner_display_wording_cannot_change_equivalent_pricing_request(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = CALCULATOR.build_presentation_choices(assets.choices).iloc[0]
    homeowner_wording = selected.copy()
    homeowner_wording["work_label"] = "Plain homeowner label"
    homeowner_wording["base_work_label"] = "Plain homeowner label"

    baseline = CALCULATOR.calculate_project_estimate(
        assets,
        [(selected, 2.0)],
        state_code="FL",
        postal_code="33101",
        serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
    )
    relabeled = CALCULATOR.calculate_project_estimate(
        assets,
        [(homeowner_wording, 2.0)],
        state_code="FL",
        postal_code="33101",
        serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
    )

    assert relabeled.scope_subtotal == baseline.scope_subtotal
    assert relabeled.contingency == baseline.contingency
    assert relabeled.final_planning_total == baseline.final_planning_total
    assert relabeled.fingerprint == baseline.fingerprint
    assert relabeled.output_fingerprint == baseline.output_fingerprint


def test_project_edit_invalidates_note_total_and_exports(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path)
    _configure_app(paths, monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)
    app = app.text_input[0].set_value("33101").run(timeout=15)
    app = _add_first_homeowner_scope(app)
    app = app.button[
        _button_index(app, "Calculate project estimate")
    ].click().run(timeout=15)

    assert not app.exception
    assert app.metric[0].label == "Recommended allowance"
    assert any(expander.label == "Immutable project note" for expander in app.expander)
    line_quantity = next(
        item for item in app.number_input if item.label == "Quantity for line 1"
    )
    app = line_quantity.set_value(2.0).run(timeout=15)

    assert not app.exception
    assert not app.metric
    assert not any(
        expander.label == "Immutable project note" for expander in app.expander
    )
    assert any("project result is stale" in item.value for item in app.warning)


def test_project_result_survives_rerun_and_presentation_only_search(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path)
    _configure_app(paths, monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)
    app = app.text_input[0].set_value("33101").run(timeout=15)
    app = _add_first_homeowner_scope(app)
    app = app.button[
        _button_index(app, "Calculate project estimate")
    ].click().run(timeout=15)

    assert not app.exception
    assert app.metric[0].label == "Recommended allowance"
    assert any(expander.label == "Immutable project note" for expander in app.expander)

    app = app.run(timeout=15)
    assert not app.exception
    assert app.metric[0].label == "Recommended allowance"
    assert any(expander.label == "Immutable project note" for expander in app.expander)

    technical_catalog = next(
        item
        for item in app.checkbox
        if item.label == "Enable full technical catalog"
    )
    app = technical_catalog.check().run(timeout=15)
    search = next(
        item for item in app.text_input if item.label == "Search technical scopes"
    )
    app = search.set_value("no matching presentation label").run(timeout=15)
    assert not app.exception
    assert app.metric[0].label == "Recommended allowance"
    assert any(expander.label == "Immutable project note" for expander in app.expander)


def test_quick_geography_identity_survives_unchanged_rerun(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path)
    _configure_app(paths, monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)
    app = _quick_workflow(app)
    app = app.text_input[-1].set_value("34224").run(timeout=15)
    app = app.button[_button_index(app, "Calculate estimate")].click().run(
        timeout=15
    )

    def assert_identity_visible(rendered: AppTest) -> None:
        visible = "\n".join(
            str(item.value)
            for collection in (rendered.caption, rendered.warning)
            for item in collection
        )
        assert "Geography identity: weighted_crosswalk" in visible
        assert "Geography warning:" in visible

    assert not app.exception
    assert app.metric
    assert_identity_visible(app)

    app = app.run(timeout=15)
    assert not app.exception
    assert app.metric
    assert_identity_visible(app)


def test_recorded_mobile_and_zoom_browser_smoke_is_current() -> None:
    report = json.loads(
        (
            REPO / "reports/calculator_responsive_smoke.v1.json"
        ).read_text(encoding="utf-8")
    )

    assert report["report_version"] == (
        "unified-pricing-calculator-responsive-smoke.v1"
    )
    assert report["app_sha256"] == hashlib.sha256(APP.read_bytes()).hexdigest()
    assert "scenario_provenance" not in report
    scenarios = {item["name"]: item for item in report["scenarios"]}
    assert scenarios.keys() == {
        "mobile_project_with_override_and_exports",
        "two_hundred_percent_zoom_equivalent_reflow",
    }
    for scenario in scenarios.values():
        assert scenario["app_sha256"] == report["app_sha256"]
        tested_at = datetime.fromisoformat(
            scenario["tested_at"].replace("Z", "+00:00")
        )
        assert tested_at.utcoffset() is not None
        assert scenario["page_scroll_width"] <= scenario["viewport"]["width"]
        assert scenario["main_scroll_width"] <= scenario["viewport"]["width"]
        assert scenario["text_overflow_offender_count"] == 0
        assert scenario["accessibility_app_sha256"] == report["app_sha256"]
        accessibility_tested_at = datetime.fromisoformat(
            scenario["accessibility_tested_at"].replace("Z", "+00:00")
        )
        assert accessibility_tested_at.utcoffset() is not None
        assert scenario["accessible_names_verified"]
        assert "Remove line 1" in scenario["accessible_names_verified"]
        assert all(scenario["keyboard_reachable_actions"].values())
        assert scenario["focusable_control_count"] > 0
        focus_order = scenario["critical_focus_order"]
        assert focus_order
        assert [item["dom_index"] for item in focus_order] == sorted(
            item["dom_index"] for item in focus_order
        )
        assert all(item["tab_index"] == 0 for item in focus_order)
        assert scenario["rendered_visible_error_summaries"]
        assert scenario["accessibility_measurement_method"]
    mobile = scenarios["mobile_project_with_override_and_exports"]
    assert mobile["viewport"] == {"height": 844, "width": 390}
    assert mobile["page_scroll_width"] <= mobile["viewport"]["width"]
    assert all(mobile["assertions"].values())
    zoom = scenarios["two_hundred_percent_zoom_equivalent_reflow"]
    assert zoom["viewport"] == {"height": 720, "width": 640}
    assert zoom["page_scroll_width"] <= zoom["viewport"]["width"]
    assert all(zoom["assertions"].values())
    assert "accessible_names_verified" not in report["workflow"]
    assert "keyboard_reachable_actions" not in report["workflow"]
    assert "rendered_visible_error_summaries" not in report["workflow"]

def test_project_mode_switch_and_zip_state_conflict_preserve_basket(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path)
    _configure_app(paths, monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)
    california = app.selectbox[0].options.index("California (CA)")
    app = app.selectbox[0].select_index(california).run(timeout=15)
    app = app.text_input[0].set_value("34224").run(timeout=15)
    app = _add_first_homeowner_scope(app)
    app = app.button[
        _button_index(app, "Calculate project estimate")
    ].click().run(timeout=15)

    assert not app.exception
    assert any("ZIP-state allocations" in item.value for item in app.error)
    assert any(
        item.label == "Quantity for line 1" for item in app.number_input
    )
    florida = app.selectbox[0].options.index("Florida (FL)")
    app = app.selectbox[0].select_index(florida).run(timeout=15)
    app = app.button[
        _button_index(app, "Calculate project estimate")
    ].click().run(timeout=15)
    assert app.metric[0].label == "Recommended allowance"

    app = app.radio[0].set_value("Internal research").run(timeout=15)
    assert not app.metric
    assert any("project result is stale" in item.value for item in app.warning)
    assert any(
        item.label == "Quantity for line 1" for item in app.number_input
    )


def test_project_override_preserves_model_and_reconciles_note_csv_pdf(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    key = str(selected["controlled_scope_key"])
    baseline = CALCULATOR.calculate_project_estimate(
        assets,
        [(selected, 1)],
        state_code="FL",
        postal_code="03101",
    )
    overridden = CALCULATOR.calculate_project_estimate(
        assets,
        [(selected, 1)],
        state_code="FL",
        postal_code="03101",
        overrides={
            key: CALCULATOR.ProjectLineOverride(
                amount=Decimal("15.00"), reason="Confirmed user budget"
            )
        },
    )

    assert overridden.fingerprint == baseline.fingerprint
    assert overridden.output_fingerprint != baseline.output_fingerprint
    assert overridden.lines[0].model_amount == baseline.lines[0].model_amount
    assert overridden.lines[0].model_amount == Decimal("10.00")
    assert overridden.lines[0].user_override_amount == Decimal("15.00")
    assert overridden.lines[0].override_delta == Decimal("5.00")
    assert overridden.final_planning_total == Decimal("11.00")
    assert overridden.effective_project_total == Decimal("16.50")
    assert CALCULATOR.sha256_bytes(
        CALCULATOR.project_response_bytes(overridden)
    ) == overridden.output_fingerprint

    note = CALCULATOR.project_note_payload(overridden)
    records = CALCULATOR.project_estimate_records(overridden)
    assert note["lines"] == records
    assert note["response_sha256"] == overridden.output_fingerprint
    assert "Immutable model amount $10.00" in note["plain_language_note"]
    assert "User override $15.00" in note["plain_language_note"]
    csv_frame = pd.read_csv(io.BytesIO(CALCULATOR._project_csv_bytes(overridden)))
    assert csv_frame.loc[0, "immutable_model_amount"] == 10.0
    assert csv_frame.loc[0, "user_override_amount"] == 15.0
    assert csv_frame.loc[0, "override_delta"] == 5.0
    pdf_bytes = CALCULATOR._project_pdf_bytes(overridden)
    assert b"model 10.00 | override 15.00" in pdf_bytes
    assert pdf_bytes.startswith(b"%PDF-1.4")

    tampered = replace(
        overridden,
        scope_subtotal=Decimal("999.00"),
        final_planning_total=Decimal("1098.90"),
    )
    assert CALCULATOR.project_response_bytes(tampered) != (
        CALCULATOR.project_response_bytes(overridden)
    )
    for renderer in (
        CALCULATOR.project_estimate_records,
        CALCULATOR.project_note_payload,
        CALCULATOR._project_csv_bytes,
        CALCULATOR._project_pdf_bytes,
    ):
        with pytest.raises(ValueError, match="fingerprint"):
            renderer(tampered)


def test_project_abstention_exports_remain_nonmonetary(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path, promoted_heads=frozenset())
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    project = CALCULATOR.calculate_project_estimate(
        assets,
        [(selected, 1)],
        state_code="FL",
        postal_code="03101",
    )

    assert project.lines[0].response.status == "abstained"
    assert project.scope_subtotal is None
    assert project.final_planning_total is None
    record = CALCULATOR.project_estimate_records(project)[0]
    assert record["immutable_model_amount"] is None
    assert record["total_with_contingency"] is None
    assert record["predictive_interval"] == "Predictive interval unavailable"
    note = CALCULATOR.project_note_payload(project)["plain_language_note"]
    assert "no recommended monetary project total" in note
    csv_bytes = CALCULATOR._project_csv_bytes(project)
    assert b"head_not_production_promoted" in csv_bytes
    csv_frame = pd.read_csv(io.BytesIO(csv_bytes))
    assert pd.isna(csv_frame.loc[0, "immutable_model_amount"])
    assert pd.isna(csv_frame.loc[0, "total_with_contingency"])
    assert pd.isna(csv_frame.loc[0, "user_adjusted_project_total"])
    assert b"Model total: Unavailable" in CALCULATOR._project_pdf_bytes(project)


def test_calculator_geography_blocks_conflicts_preserves_zip_and_has_no_price_effect(
    tmp_path: Path,
) -> None:
    ambiguous = CALCULATOR.resolve_calculator_geography("FL", "34224")
    leading_zero = CALCULATOR.resolve_calculator_geography("NH", "03101")

    assert ambiguous.normalized_zip == "34224"
    assert ambiguous.resolution_status == "weighted_crosswalk"
    assert ambiguous.crosswalk_vintage == "prototype_static_subset"
    assert ambiguous.crosswalk_version == "prototype_static_subset"
    assert ambiguous.crosswalk_sha256 == (
        "fbce998f76bc67ab1bb113534d8e2869c52b05b4030fded7f5511e3d674fc510"
    )
    assert ambiguous.identity_price_factor == Decimal("1.0")
    assert ambiguous.allocation_total == Decimal("1.0")
    assert ambiguous.allocation_method == "residential_address_ratio"
    assert len(ambiguous.memberships) == 2
    assert sum(
        (item.allocation_ratio for item in ambiguous.memberships), Decimal("0")
    ) == Decimal("1.0")
    assert {item.county_fips for item in ambiguous.memberships} == {
        "12015",
        "12115",
    }
    assert any("multiple counties" in warning for warning in ambiguous.ambiguity_warnings)
    assert leading_zero.normalized_zip == "03101"
    assert leading_zero.resolution_status == "unresolved"
    with pytest.raises(ValueError, match="conflicts"):
        CALCULATOR.resolve_calculator_geography("CA", "34224")

    paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    known = CALCULATOR.calculate_project_estimate(
        assets, [(selected, 1)], state_code="FL", postal_code="34224"
    )
    unresolved = CALCULATOR.calculate_project_estimate(
        assets, [(selected, 1)], state_code="FL", postal_code="33101"
    )
    assert known.scope_subtotal == unresolved.scope_subtotal
    assert known.final_planning_total == unresolved.final_planning_total
    assert known.fingerprint != unresolved.fingerprint
    response_payload = json.loads(CALCULATOR.project_response_bytes(known))
    assert response_payload["geography_identity"]["identity_price_factor"] == "1.0"
    assert len(response_payload["geography_identity"]["memberships"]) == 2
    amounts_payload = response_payload["lines"][0]["amounts"]
    assert "provisional_benchmark_overlay" not in amounts_payload
    assert amounts_payload["learned_market_effect"] == {
        "layer": "learned_market_effect",
        "version": "learned-market-effect.v1",
        "status": "NOT_READY",
        "learned_weight": 0.0,
        "applied_factor_by_component": {"labor": 1.0, "nonlabor": 1.0},
        "production_promoted": False,
        "reason_codes": [
            "no_qualifying_reviewed_final_paid_outcomes",
            "no_reviewer_approved_market_effect_decision",
        ],
    }


def test_calculator_geography_rejects_stale_crosswalk_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tampered = tmp_path / "k5_zip_county_cbsa_crosswalk.csv"
    tampered.write_bytes(
        CALCULATOR.DEFAULT_IDENTITY_CROSSWALK_PATH.read_bytes() + b"\n"
    )
    monkeypatch.setattr(CALCULATOR, "DEFAULT_IDENTITY_CROSSWALK_PATH", tampered)

    with pytest.raises(ValueError, match="inputs are unavailable"):
        CALCULATOR.resolve_calculator_geography("FL", "34224")


def test_calculator_geography_fails_closed_for_unavailable_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing = tmp_path / "missing-property-pricing-contract.json"
    monkeypatch.setattr(
        CALCULATOR, "DEFAULT_PROPERTY_PRICING_CONTRACT_PATH", missing
    )

    with pytest.raises(ValueError, match="identity inputs are unavailable"):
        CALCULATOR.resolve_calculator_geography("FL", "34224")


def test_calculator_geography_rejects_paired_unreviewed_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    crosswalk = pd.read_csv(
        CALCULATOR.DEFAULT_IDENTITY_CROSSWALK_PATH, dtype="string"
    )
    crosswalk["source_vintage"] = "unreviewed_replacement"
    crosswalk_path = tmp_path / "replacement-crosswalk.csv"
    crosswalk.to_csv(crosswalk_path, index=False)
    contract = json.loads(
        CALCULATOR.DEFAULT_PROPERTY_PRICING_CONTRACT_PATH.read_text(
            encoding="utf-8"
        )
    )
    contract["geography"]["zip_crosswalk_sha256"] = CALCULATOR.sha256_file(
        crosswalk_path
    )
    contract["geography"]["zip_crosswalk_version"] = "unreviewed_replacement"
    contract_path = tmp_path / "replacement-contract.json"
    contract_path.write_text(json.dumps(contract), encoding="utf-8")
    monkeypatch.setattr(
        CALCULATOR, "DEFAULT_PROPERTY_PRICING_CONTRACT_PATH", contract_path
    )
    monkeypatch.setattr(
        CALCULATOR, "DEFAULT_IDENTITY_CROSSWALK_PATH", crosswalk_path
    )

    with pytest.raises(ValueError, match="identity inputs are unavailable"):
        CALCULATOR.resolve_calculator_geography("FL", "34224")


@pytest.mark.parametrize("workflow", ["Project", "Quick estimator"])
def test_missing_identity_crosswalk_clears_ui_output_without_path_disclosure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    workflow: str,
) -> None:
    paths, _, _ = _assets(tmp_path)
    private_crosswalk = tmp_path / "customer-secret-crosswalk.csv"
    private_crosswalk.write_bytes(
        CALCULATOR.DEFAULT_IDENTITY_CROSSWALK_PATH.read_bytes()
    )
    paths = replace(paths, geography_crosswalk=private_crosswalk)
    _configure_app(paths, monkeypatch)
    app = AppTest.from_file(str(APP)).run(timeout=15)
    if workflow == "Quick estimator":
        app = _quick_workflow(app)
        app = app.text_input[-1].set_value("33101").run(timeout=15)
        app = app.button[_button_index(app, "Calculate estimate")].click().run(
            timeout=15
        )
    else:
        app = app.text_input[0].set_value("33101").run(timeout=15)
        app = _add_first_homeowner_scope(app)
        app = app.button[
            _button_index(app, "Calculate project estimate")
        ].click().run(timeout=15)
    assert app.metric

    private_crosswalk.unlink()
    app = app.run(timeout=15)

    assert not app.exception
    assert not app.metric
    visible_errors = " ".join(str(item.value) for item in app.error)
    assert "governed serving inputs are not ready" in visible_errors
    assert str(private_crosswalk) not in visible_errors


def test_project_output_signature_binds_overrides_but_display_labels_do_not(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path)
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = CALCULATOR.build_presentation_choices(assets.choices).iloc[0]
    baseline_model = CALCULATOR.project_calculation_fingerprint(
        assets,
        [(selected, 1)],
        state_code="FL",
        postal_code="03101",
        serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
    )
    relabeled = selected.copy()
    relabeled["work_label"] = "A new display label"
    relabeled["variant_label"] = "A new variant label"
    assert CALCULATOR.project_calculation_fingerprint(
        assets,
        [(relabeled, 1)],
        state_code="FL",
        postal_code="03101",
        serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
    ) == baseline_model

    key = str(selected["controlled_scope_key"])
    without_override = CALCULATOR.project_output_request_signature(
        assets,
        [(selected, 1)],
        state_code="FL",
        postal_code="03101",
        serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
    )
    with_override = CALCULATOR.project_output_request_signature(
        assets,
        [(selected, 1)],
        state_code="FL",
        postal_code="03101",
        serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
        overrides={
            key: CALCULATOR.ProjectLineOverride(
                amount=Decimal("12.00"), reason="User budget"
            )
        },
    )
    assert with_override != without_override
    rebound_assets = replace(
        assets,
        geography_identity_binding=replace(
            assets.geography_identity_binding,
            fingerprint="b" * 64,
        ),
    )
    assert CALCULATOR.project_output_request_signature(
        rebound_assets,
        [(selected, 1)],
        state_code="FL",
        postal_code="03101",
        serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
    ) != without_override
    assert CALCULATOR.calculation_signature(
        rebound_assets,
        selected,
        quantity=1,
        postal_code="03101",
    ) != CALCULATOR.calculation_signature(
        assets,
        selected,
        quantity=1,
        postal_code="03101",
    )


def test_project_basket_order_is_deterministic_and_order_sensitive(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path, extra_rows=_presentation_rows())
    assets = CALCULATOR.load_calculator_assets(paths)
    choices = CALCULATOR.build_presentation_choices(assets.choices)
    first = choices.iloc[0]
    second = choices.loc[
        choices["controlled_scope_key"].ne(first["controlled_scope_key"])
    ].iloc[0]

    forward = CALCULATOR.calculate_project_estimate(
        assets,
        [(first, 2), (second, 3)],
        state_code="FL",
        postal_code="33101",
    )
    reverse = CALCULATOR.calculate_project_estimate(
        assets,
        [(second, 3), (first, 2)],
        state_code="FL",
        postal_code="33101",
    )

    assert forward.fingerprint != reverse.fingerprint
    assert [record["scope_id"] for record in CALCULATOR.project_estimate_records(forward)] == [
        str(first["scope_id"]),
        str(second["scope_id"]),
    ]


def test_research_component_exports_use_candidate_allocation_label(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(
        tmp_path,
        extra_rows=_component_rows(),
        promoted_heads=frozenset(),
    )
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    signature = CALCULATOR.calculation_signature(
        assets,
        selected,
        quantity=1,
        postal_code="33101",
        serving_mode=CALCULATOR.INTERNAL_RESEARCH,
    )
    response = CALCULATOR.estimate_choice(
        assets,
        selected,
        quantity=1,
        serving_mode=CALCULATOR.INTERNAL_RESEARCH,
        calculation_fingerprint=signature,
    )
    breakdown = CALCULATOR.estimate_component_breakdown(
        assets,
        selected,
        quantity=1,
        base_response=response,
        serving_mode=CALCULATOR.INTERNAL_RESEARCH,
        calculation_fingerprint=signature,
    )
    amounts = CALCULATOR.calculate_allowance(
        response, assets.state_multipliers["FL"], breakdown
    )
    record = CALCULATOR._result_record(
        work_label="Replace interior paint",
        variant_label="Standard",
        quantity=1,
        unit="square_foot",
        state_code="FL",
        postal_code="33101",
        amounts=amounts,
        response=response,
    )
    assert record["labor_trust_label"] == "Candidate allocation"
    assert record["material_trust_label"] == "Candidate allocation"
    assert record["equipment_trust_label"] == "Candidate allocation"


def test_project_component_exports_preserve_unavailable_candidate_and_residual(
    tmp_path: Path,
) -> None:
    governed_root = tmp_path / "governed"
    governed_root.mkdir()
    governed_paths, _, _ = _assets(
        governed_root,
        extra_rows=_component_rows(),
        promoted_heads=frozenset({"base_unit_cost"}),
    )
    governed_assets = CALCULATOR.load_calculator_assets(governed_paths)
    governed_choice = governed_assets.choices.loc[
        governed_assets.choices["compatibility_partition"].eq("base_unit_cost")
    ].iloc[0]
    governed = CALCULATOR.calculate_project_estimate(
        governed_assets,
        [(governed_choice, 1)],
        state_code="FL",
        postal_code="33101",
    )
    governed_record = CALCULATOR.project_estimate_records(governed)[0]
    assert governed_record["labor_availability"] == "unavailable"
    assert governed_record["labor_allocation"] is None
    assert governed_record["material_allocation"] is None
    assert governed_record["equipment_allocation"] is None
    assert governed_record["residual_availability"] == "derived"
    assert governed_record["residual_allocation"] == "10.00"
    assert governed_record["residual_trust_label"] == (
        "Derived residual / unallocated"
    )

    research_root = tmp_path / "research"
    research_root.mkdir()
    research_paths, _, _ = _assets(
        research_root,
        extra_rows=_component_rows(),
        promoted_heads=frozenset(),
    )
    research_assets = CALCULATOR.load_calculator_assets(research_paths)
    research_choice = research_assets.choices.loc[
        research_assets.choices["compatibility_partition"].eq("base_unit_cost")
    ].iloc[0]
    research = CALCULATOR.calculate_project_estimate(
        research_assets,
        [(research_choice, 1)],
        state_code="FL",
        postal_code="33101",
        serving_mode=CALCULATOR.INTERNAL_RESEARCH,
    )
    research_record = CALCULATOR.project_estimate_records(research)[0]
    for name in ("labor", "material", "equipment"):
        assert research_record[f"{name}_availability"] == "available"
        assert research_record[f"{name}_allocation"] is not None
        assert research_record[f"{name}_trust_label"] == "Candidate allocation"
        assert research_record[
            f"{name}_independent_evidence_families"
        ] == 2
    note = CALCULATOR.project_note_payload(research)["plain_language_note"]
    assert "Candidate allocation" in note
    assert b"Candidate allocation" in CALCULATOR._project_csv_bytes(research)
    assert b"Candidate allocation" in CALCULATOR._project_pdf_bytes(research)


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
    assert record["predictive_interval"] == "Predictive interval unavailable"
    assert record["descriptive_range"] == "Descriptive range unavailable"
    assert record["raw_eligible_records"] == "3"
    assert record["contributing_source_families"] == "1"
    assert record["independent_evidence_families"] == "3"
    assert record["independent_projects"] == "unavailable"
    assert record["geographic_identity_factor"] == "1.00"
    assert not any("benchmark" in key for key in record)
    assert "state_adjustment" not in json.loads(record["artifact_hashes"])
    assert record["learned_market_effect_status"] == "NOT_READY"
    assert record["learned_market_effect_weight"] == "0.0"
    assert record["learned_market_effect_labor_factor"] == "1.00"
    assert record["learned_market_effect_nonlabor_factor"] == "1.00"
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
    assert b"Predictive interval unavailable" in pdf_bytes
    assert b"Raw eligible records: 3" in pdf_bytes
    assert b"benchmark" not in csv_bytes.lower()
    assert b"state_adjustment" not in csv_bytes
    assert b"benchmark" not in pdf_bytes.lower()
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert pdf_bytes.endswith(b"%%EOF\n")


def test_pdf_renderer_wraps_long_lines_and_paginates_without_content_loss() -> None:
    marker = "FINAL-PAGINATED-MARKER"
    lines = [
        f"Line {index}: " + ("controlled scope description " * 8)
        for index in range(70)
    ] + [marker]

    payload = CALCULATOR._plain_lines_pdf_bytes(lines)
    reader = PdfReader(io.BytesIO(payload))
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)

    assert len(reader.pages) >= 3
    assert marker in extracted
    assert "Line 69" in extracted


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
        if records[0][field] is not None
    ) == Decimal("20.00")
    assert records[0]["labor_availability"] == "unavailable"
    repeated = CALCULATOR.calculate_project_estimate(
        assets,
        [(selected, 2)],
        state_code="FL",
        postal_code="03101",
    )
    assert repeated.fingerprint == project.fingerprint
    accepted_response = CALCULATOR.project_response_bytes(project)
    personalization_off = personalization_off_response_bytes(accepted_response)
    assert personalization_off is accepted_response
    assert CALCULATOR.sha256_bytes(personalization_off) == project.output_fingerprint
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

    container_rehashed = replace(assets, release_manifest_sha256="0" * 64)
    assert CALCULATOR.project_calculation_fingerprint(
        container_rehashed,
        [(selected, 2)],
        state_code="FL",
        postal_code="03101",
        serving_mode=CALCULATOR.GOVERNED_RECOMMENDATION,
    ) == project.fingerprint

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

    benchmark_rehashed = replace(assets, state_multipliers_sha256="0" * 64)
    assert fingerprint(benchmark_rehashed) == baseline
    assert CALCULATOR.state_benchmark_display_signature(
        benchmark_rehashed, state_code="FL"
    ) != CALCULATOR.state_benchmark_display_signature(
        assets, state_code="FL"
    )

    multipliers = dict(assets.state_multipliers)
    multipliers["FL"] = multipliers["FL"].model_copy(
        update={"notes": f"{multipliers['FL'].notes} fingerprint change"}
    )
    changed_benchmark = replace(assets, state_multipliers=multipliers)
    assert fingerprint(changed_benchmark) == baseline
    assert CALCULATOR.state_benchmark_display_signature(
        changed_benchmark, state_code="FL"
    ) != CALCULATOR.state_benchmark_display_signature(
        assets, state_code="FL"
    )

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


def test_project_outputs_relabel_faster_freedom_only_candidate_as_planning_prior(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dataclasses import replace

    paths, _, _ = _assets(tmp_path, promoted_heads=frozenset())
    assets = CALCULATOR.load_calculator_assets(paths)
    selected = assets.choices.iloc[0]
    estimate_choice = CALCULATOR.estimate_choice

    def faster_freedom_only(*args: object, **kwargs: object) -> object:
        response = estimate_choice(*args, **kwargs)
        assert response.trust_label == "Candidate estimate"
        return replace(
            response,
            evidence_sources_used=("Faster Freedom CPI prior",),
        )

    monkeypatch.setattr(CALCULATOR, "estimate_choice", faster_freedom_only)
    project = CALCULATOR.calculate_project_estimate(
        assets,
        [(selected, 1)],
        state_code="FL",
        postal_code="03101",
        serving_mode=CALCULATOR.INTERNAL_RESEARCH,
    )

    line = project.lines[0]
    assert line.response.trust_label == "Candidate estimate"
    assert line.evidence_status == "planning_prior"
    assert CALCULATOR.FASTER_FREEDOM_PRIOR_WARNING in line.warnings
    assert (
        "faster_freedom_prior_not_observed_contractor_outcome"
        in line.warning_codes
    )
    assert CALCULATOR.project_estimate_records(project)[0]["trust_label"] == (
        "Planning prior"
    )
    project_warning = CALCULATOR._project_faster_freedom_prior_warning(
        project.lines
    )
    assert project_warning is not None
    assert "1 line" in project_warning
    assert "not observed contractor outcomes" in project_warning
    response_payload = json.loads(CALCULATOR.project_response_bytes(project))
    assert response_payload["lines"][0]["trust_label"] == "Planning prior"
    assert b"status Planning prior" in CALCULATOR._project_note_bytes(project)


def test_demo_calculation_does_not_modify_training_or_dispositions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path)
    _configure_app(paths, monkeypatch)
    evidence_before = paths.evidence.read_bytes()
    dispositions_before = paths.dispositions.read_bytes()

    app = AppTest.from_file(str(APP)).run(timeout=15)
    app = _quick_workflow(app)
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


def test_state_multiplier_release_path_is_canonical_and_cannot_hide_app_lineage(
    tmp_path: Path,
) -> None:
    paths, _, _ = _assets(tmp_path)
    release = json.loads(paths.release.read_text(encoding="utf-8"))
    application_path = "app/unified_pricing_calculator.py"
    release["state_adjustment"]["path"] = application_path
    paths.release.write_text(json.dumps(release), encoding="utf-8")
    tampered_paths = replace(
        paths,
        expected_release_sha256=CALCULATOR.sha256_file(paths.release),
    )

    with pytest.raises(
        CALCULATOR.CalculatorSetupError,
        match="invalid state-adjustment path",
    ):
        CALCULATOR.load_calculator_assets(tampered_paths)

    real_release = json.loads(
        CALCULATOR.DEFAULT_RELEASE_PATH.read_text(encoding="utf-8")
    )
    tampered_release = deepcopy(real_release)
    tampered_release["state_adjustment"]["path"] = application_path
    before = CALCULATOR.governed_release_fingerprint(tampered_release)
    application_record = next(
        item
        for item in tampered_release["input_fingerprint"]
        if item.get("path") == application_path
    )
    application_record["sha256"] = "0" * 64

    assert CALCULATOR.governed_release_fingerprint(tampered_release) != before


@pytest.mark.parametrize("tamper", ["duplicate_state_path", "stale_app_hash"])
def test_release_input_fingerprint_cross_binds_executing_calculator(
    tmp_path: Path,
    tamper: str,
) -> None:
    paths, _, _ = _assets(tmp_path)
    release = json.loads(paths.release.read_text(encoding="utf-8"))
    application_record = next(
        item
        for item in release["input_fingerprint"]
        if item.get("path") == CALCULATOR.CALCULATOR_RELEASE_PATH
    )
    if tamper == "duplicate_state_path":
        application_record["path"] = (
            CALCULATOR.DEFAULT_STATE_MULTIPLIERS_RELEASE_PATH
        )
        expected_error = "must contain exactly one tracked input fingerprint"
    else:
        application_record["sha256"] = "0" * 64
        expected_error = "invalid tracked input sha256"
    paths.release.write_text(json.dumps(release), encoding="utf-8")
    tampered_paths = replace(
        paths,
        expected_release_sha256=CALCULATOR.sha256_file(paths.release),
    )

    with pytest.raises(CALCULATOR.CalculatorSetupError, match=expected_error):
        CALCULATOR.load_calculator_assets(tampered_paths)
