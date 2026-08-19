"""Serving/UI tests for the governed unified pricing calculator."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from realbooks_cost_model.training.unified_pricing import (
    UnifiedPricingEstimator,
    artifact_json,
    govern_canonical_evidence,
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


def _assets(tmp_path: Path) -> tuple[object, pd.DataFrame, dict[str, object]]:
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
    release_path = tmp_path / "unified_pricing_release.v1.json"
    release_path.write_text(
        json.dumps(
            {
                "schema_version": "unified-pricing-release-manifest.v1",
                "generator_version": "unified-pricing-release-builder.v1",
                "architecture": {
                    "application_count": 1,
                    "estimator_artifact_count": 1,
                    "cross_partition_pooling": False,
                    "geography_is_prediction_feature": False,
                    "raw_source_metadata_unconstrained_prediction_allowed": False,
                    "accuracy_claim": False,
                    "production_database_writes_authorized": False,
                    "promotion_status": "internal_candidate_only_not_production_promoted",
                    "streamlit_calculator_version": CALCULATOR.CALCULATOR_VERSION,
                    "streamlit_allowance_calculation_version": (
                        CALCULATOR.ALLOWANCE_CALCULATION_VERSION
                    ),
                    "streamlit_contingency_rate": str(
                        CALCULATOR.CONTINGENCY_RATE
                    ),
                    "streamlit_stale_result_blocking": True,
                    "lookup_cell_source_lineage_required": True,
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
                "artifacts": {
                    "model": {"sha256": CALCULATOR.sha256_file(model_path)},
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


def _repin_model(paths: object) -> object:
    release = json.loads(paths.release.read_text(encoding="utf-8"))
    release["artifacts"]["model"]["sha256"] = CALCULATOR.sha256_file(paths.model)
    paths.release.write_text(json.dumps(release), encoding="utf-8")
    return CALCULATOR.CalculatorPaths(
        model=paths.model,
        evidence=paths.evidence,
        dispositions=paths.dispositions,
        release=paths.release,
        state_multipliers=paths.state_multipliers,
        expected_release_sha256=CALCULATOR.sha256_file(paths.release),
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


def test_public_bundle_serves_without_private_row_tables(tmp_path: Path) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = PUBLIC_BUILDER.build_payloads_from_assets(private_assets)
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
    response = CALCULATOR.estimate_choice(
        assets, assets.choices.iloc[0], quantity=3
    )
    assert response.status == "estimated"
    assert response.extended_estimate == pytest.approx(30)


def test_public_bundle_rejects_private_identity_column(tmp_path: Path) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = PUBLIC_BUILDER.build_payloads_from_assets(private_assets)
    bundle["choices"][0]["evidence_record_id"] = "private-row"
    bundle_bytes = PUBLIC_BUILDER._stable_json_bytes(bundle)
    manifest["bundle"]["sha256"] = PUBLIC_BUILDER._sha256_bytes(bundle_bytes)
    manifest["bundle"]["file_size"] = len(bundle_bytes)
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(bundle_bytes)
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))

    with pytest.raises(CALCULATOR.CalculatorSetupError, match="forbidden row fields"):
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
    response = CALCULATOR.estimate_choice(
        assets,
        assets.choices.iloc[0],
        quantity=3,
    )

    assert response.status == "estimated"
    assert response.unit_estimate == 10
    assert response.extended_estimate == 30
    assert response.quantity == 3
    assert response.fallback_level == "scope_action_unit_tier_material"
    assert response.support_count == 2
    assert response.source_count == 1
    assert response.evidence_sources_used == ("insurance_2026_q2",)
    assert response.lineage["evidence_sources_used"] == ["insurance_2026_q2"]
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
    assert CALCULATOR._priced_unit_label("USD/square_foot") == "Square Foot"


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


def test_streamlit_calculator_serves_fixture_with_default_florida_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, _, _ = _assets(tmp_path)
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
    app = AppTest.from_file(str(APP)).run(timeout=15)

    assert not app.exception
    assert len(app.selectbox) == 3
    assert app.selectbox[0].label == "1. Controlled scope"
    assert app.selectbox[1].label == "2. State"
    assert app.selectbox[1].value == "FL"
    assert app.selectbox[2].value == "square_foot"
    assert app.number_input[0].label == "3. Quantity"
    app = app.button[0].click().run(timeout=15)
    assert not app.exception
    assert len(app.metric) == 4
    assert app.metric[0].value == "$10.00"
    assert app.metric[1].value == "$10.00"
    assert app.metric[2].value == "$1.00"
    assert app.metric[3].value == "$11.00"
    assert any(
        "Insurance Q2 costbook, Cost To Renovate state-index prior" in item.value
        for item in app.markdown
    )
    assert len(app.expander) == 1

    app = app.number_input[0].set_value(2.0).run(timeout=15)
    assert not app.exception
    assert not app.metric
    assert any("previous result is stale" in item.value for item in app.warning)


def test_state_multiplier_is_post_model_and_state_change_blocks_stale_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, _, _ = _assets(tmp_path)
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
    app = AppTest.from_file(str(APP)).run(timeout=15)
    ca_index = app.selectbox[1].options.index("California (CA)")
    app = app.selectbox[1].select_index(ca_index).run(timeout=15)
    app = app.button[0].click().run(timeout=15)

    assert not app.exception
    assert app.metric[0].value == "$14.13"
    assert app.metric[1].value == "$14.13"
    assert app.metric[2].value == "$1.41"
    assert app.metric[3].value == "$15.54"
    assert any("California (CA) × 1.4130" in item.value for item in app.markdown)

    fl_index = app.selectbox[1].options.index("Florida (FL)")
    app = app.selectbox[1].select_index(fl_index).run(timeout=15)
    assert not app.exception
    assert not app.metric
    assert any("previous result is stale" in item.value for item in app.warning)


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
