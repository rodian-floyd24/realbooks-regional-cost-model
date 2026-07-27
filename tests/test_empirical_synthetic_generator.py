"""Tests for the governed empirical synthetic research lane."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.synthetic.empirical_generator import (
    EmpiricalGeneratorConfig,
    fidelity_metrics,
    fit_empirical_distribution,
    generate_empirical_synthetic,
    validate_empirical_synthetic,
)


def _source() -> pd.DataFrame:
    rng = np.random.default_rng(11)
    rows = []
    transaction_number = 1
    specification = [
        ("repairs", "materials", 90.0, 70),
        ("repairs", "general", 350.0, 20),
        ("labor", "contractor", 1800.0, 35),
        ("labor", "handyman", 450.0, 12),
        ("rare", "special", 5000.0, 3),
    ]
    for category, subcategory, median, count in specification:
        for index in range(count):
            amount = float(
                np.round(
                    np.exp(np.log(median) + rng.normal(0.0, 0.35)),
                    2,
                )
            )
            rows.append(
                {
                    "canonical_transaction_id": f"REAL-{transaction_number}",
                    "observation_id": f"OBS-{transaction_number}",
                    "property_id": f"PROPERTY-{index % 9}",
                    "vendor_id": f"VENDOR-{index % 13}",
                    "service_category": category,
                    "sub_category": subcategory,
                    "realized_cost": amount,
                    "zip_code": "02108" if index % 2 else "34236",
                    "county": "Example County",
                    "metro_area": "Example Metro",
                    "canonical_event_date": (
                        pd.Timestamp("2023-01-01")
                        + pd.Timedelta(days=transaction_number % 300)
                    ).strftime("%Y-%m-%d"),
                    "source_type": "live_transaction",
                    "notes": "must never be copied",
                }
            )
            transaction_number += 1
    return pd.DataFrame(rows)


@pytest.fixture()
def generated() -> tuple[pd.DataFrame, pd.DataFrame]:
    source = _source()
    config = EmpiricalGeneratorConfig(n_rows=2_000, seed=42)
    fit = fit_empirical_distribution(
        source,
        source_snapshot_sha256="a" * 64,
        config=config,
    )
    return source, generate_empirical_synthetic(fit, config=config)


def test_generation_is_deterministic():
    source = _source()
    config = EmpiricalGeneratorConfig(n_rows=500, seed=123)
    fit = fit_empirical_distribution(
        source,
        source_snapshot_sha256="b" * 64,
        config=config,
    )
    first = generate_empirical_synthetic(fit, config=config)
    second = generate_empirical_synthetic(fit, config=config)
    pd.testing.assert_frame_equal(first, second)


def test_labels_and_real_separation_are_enforced(generated):
    source, synthetic = generated
    checks = validate_empirical_synthetic(synthetic, source=source)
    assert checks["exact_source_amount_matches"] == 0
    assert checks["source_identifier_columns_copied"] == 0
    assert checks["synthetic_labels_complete"] is True
    assert synthetic["source_type"].eq("synthetic").all()
    assert synthetic["cost_role"].eq("benchmark_prior").all()
    assert synthetic["model_role"].eq("synthetic_empirical_research").all()
    assert synthetic["eligible_for_production_training"].eq(False).all()  # noqa: E712
    assert synthetic["eligible_for_prospective_gate"].eq(False).all()  # noqa: E712
    assert not {
        "canonical_transaction_id",
        "observation_id",
        "property_id",
        "vendor_id",
        "notes",
    }.intersection(synthetic.columns)


def test_zip_strings_and_group_splits_are_stable(generated):
    _, synthetic = generated
    assert synthetic["zip_code"].astype(str).str.fullmatch(r"\d{5}").all()
    assert "02108" in set(synthetic["zip_code"])
    assert (
        synthetic.groupby("synthetic_property_id")["research_split"]
        .nunique()
        .eq(1)
        .all()
    )
    assert (
        synthetic.groupby("synthetic_project_id")["synthetic_property_id"]
        .nunique()
        .eq(1)
        .all()
    )


def test_sparse_scope_is_more_strongly_pooled():
    source = _source()
    config = EmpiricalGeneratorConfig(n_rows=100)
    fit = fit_empirical_distribution(
        source,
        source_snapshot_sha256="c" * 64,
        config=config,
    )
    parameters = fit.scope_parameters.set_index(
        ["service_category", "sub_category"]
    )
    rare_weight = parameters.loc[("rare", "special"), "pooling_weight"]
    supported_weight = parameters.loc[("repairs", "materials"), "pooling_weight"]
    assert rare_weight < supported_weight
    assert 0 < rare_weight < 1


def test_geography_and_unidentified_scope_effects_are_not_in_cost_equation(generated):
    _, synthetic = generated
    assert synthetic["geography_cost_effect"].eq(0.0).all()
    assert synthetic["quantity"].isna().all()
    assert synthetic["quantity_unit"].eq("unknown").all()
    assert synthetic["work_action"].eq("unknown").all()
    assert synthetic["scope_field_status"].eq(
        "not_simulated_insufficient_real_support"
    ).all()


def test_fidelity_metrics_are_finite_and_named(generated):
    source, synthetic = generated
    metrics = fidelity_metrics(source, synthetic)
    assert 0 <= metrics["scope_distribution_total_variation"] <= 1
    assert set(metrics["cost_quantiles"]) == {
        "p05",
        "p25",
        "p50",
        "p75",
        "p95",
        "p99",
    }
    assert np.isfinite(
        metrics["maximum_supported_category_median_relative_difference"]
    )


def test_source_rejects_synthetic_rows():
    source = _source()
    source.loc[0, "source_type"] = "synthetic"
    with pytest.raises(ValueError, match="contains synthetic rows"):
        fit_empirical_distribution(
            source,
            source_snapshot_sha256="d" * 64,
        )


def test_training_guard_catches_empirical_role_if_source_type_is_dropped():
    from realbooks_cost_model.pipelines.build_training_dataset import (
        _guard_synthetic_rows,
    )

    disguised = pd.DataFrame(
        [{"model_role": "synthetic_empirical_research", "amount": 100.0}]
    )
    with pytest.raises(ValueError, match="synthetic scenario-prior rows"):
        _guard_synthetic_rows(disguised, allow_synthetic_experiment_arm=False)


def test_invalid_configuration_is_rejected():
    with pytest.raises(ValueError, match="n_rows"):
        EmpiricalGeneratorConfig(n_rows=0).validate()
