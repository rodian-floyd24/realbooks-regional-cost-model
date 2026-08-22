"""Serving/UI tests for the governed unified pricing calculator."""

from __future__ import annotations

from decimal import Decimal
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


def _assets(
    tmp_path: Path,
    *,
    extra_rows: list[dict[str, object]] | None = None,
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
                    "streamlit_project_calculation_version": (
                        CALCULATOR.PROJECT_CALCULATION_VERSION
                    ),
                    "streamlit_multi_scope_project_enabled": True,
                    "streamlit_contingency_rate": str(
                        CALCULATOR.CONTINGENCY_RATE
                    ),
                    "streamlit_stale_result_blocking": True,
                    "lookup_cell_source_lineage_required": True,
                    "streamlit_served_partitions": list(
                        CALCULATOR.SERVABLE_PARTITIONS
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


def test_public_bundle_rejects_unpromoted_serving_head(tmp_path: Path) -> None:
    private_paths, _, _ = _assets(tmp_path)
    private_assets = CALCULATOR.load_calculator_assets(private_paths)
    bundle, manifest = PUBLIC_BUILDER.build_payloads_from_assets(private_assets)
    bundle["choices"][0]["compatibility_partition"] = "labor_unit_cost"
    bundle_bytes = PUBLIC_BUILDER._stable_json_bytes(bundle)
    manifest["bundle"]["sha256"] = PUBLIC_BUILDER._sha256_bytes(bundle_bytes)
    manifest["bundle"]["file_size"] = len(bundle_bytes)
    bundle_path = tmp_path / "public-bundle.json"
    manifest_path = tmp_path / "public-bundle.manifest.json"
    bundle_path.write_bytes(bundle_bytes)
    manifest_path.write_bytes(PUBLIC_BUILDER._stable_json_bytes(manifest))

    with pytest.raises(CALCULATOR.CalculatorSetupError, match="unpromoted"):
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
    response = CALCULATOR.estimate_choice(assets, selected, quantity=3)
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
    assert amounts.labor.evidence_sources_used == ("insurance_2026_q2",)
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
    assert any("never added on top" in item.value for item in app.caption)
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
    response = CALCULATOR.estimate_choice(assets, selected, quantity=3)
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
    assert record["final_allowance"] == "33.00"
    assert record["labor_availability"] == "unavailable"
    assert record["labor_cost"] == ""
    assert record["other_cost"] == "30.00"
    csv_bytes = CALCULATOR._result_csv_bytes(record)
    pdf_bytes = CALCULATOR._result_pdf_bytes(record)
    assert csv_bytes.startswith(b"scope,variant,quantity")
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

    with pytest.raises(ValueError, match="unique"):
        CALCULATOR.calculate_project_estimate(
            assets,
            [(selected, 1), (selected, 2)],
            state_code="FL",
            postal_code="03101",
        )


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
