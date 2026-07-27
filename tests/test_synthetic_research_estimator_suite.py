"""Future-state research suite over the frozen operational simulation contract."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.governance.pilot_baseline import PILOT_BASELINE_ID
from realbooks_cost_model.research.operational_features import (
    RESEARCH_MODEL_ROLE,
    OperationalTables,
    prepare_research_datasets,
)
from realbooks_cost_model.research.operational_store import (
    assemble_job_outcomes,
    assemble_project_outcomes,
    lifecycle_events,
    load_operational_simulation_sqlite,
)
from realbooks_cost_model.research.service import (
    ResearchEstimateRequest,
    record_research_prediction,
    serve_research_estimate,
    summarize_research_predictions,
)
from realbooks_cost_model.research.synthetic_estimator_suite import (
    ResearchTrainingConfig,
    evaluate_research_suite,
    load_research_suite,
    property_project_split,
    save_research_suite,
    train_research_suite,
)
from realbooks_cost_model.synthetic.operational_generator import (
    OperationalSyntheticConfig,
    generate_operational_synthetic,
    load_external_scenario_priors,
)

REPO = Path(__file__).resolve().parents[1]
PRIORS = REPO / "data/synthetic/florida_synthetic_rehab_v3.csv"
EXPECTED_MODELS = {
    "line_item_cost",
    "job_total_cost",
    "project_total_cost",
    "quote_to_final_adjustment",
    "change_order_probability",
    "change_order_magnitude",
    "invoice_payment_state",
    "high_cost_risk",
}


@pytest.fixture(scope="module")
def research_tables() -> OperationalTables:
    generated = generate_operational_synthetic(
        load_external_scenario_priors(PRIORS),
        config=OperationalSyntheticConfig(n_projects=140, seed=2026),
    )
    manifest = dict(generated.manifest)
    manifest["artifacts"] = {
        "tables": {
            "projects": {"sha256": "a" * 64},
            "jobs": {"sha256": "b" * 64},
        }
    }
    return OperationalTables(
        projects=generated.projects,
        jobs=generated.jobs,
        line_items=generated.line_items,
        scope_revisions=generated.scope_revisions,
        documents=generated.documents,
        manifest=manifest,
    )


@pytest.fixture(scope="module")
def trained_suite(research_tables):
    return train_research_suite(
        research_tables,
        config=ResearchTrainingConfig(
            n_splits=1,
            max_iter=6,
            minimum_conditional_calibration_rows=10,
            seed=811,
        ),
    )


def test_all_future_state_datasets_exist_without_outcome_leakage(research_tables):
    datasets = prepare_research_datasets(research_tables)
    assert set(datasets) == EXPECTED_MODELS
    forbidden = {
        "final_invoice_total",
        "amount_paid_to_date",
        "final_paid_total",
        "approved_change_order_total",
        "completion_date",
    }
    for dataset in datasets.values():
        assert not forbidden.intersection(dataset.feature_columns)
        assert dataset.frame["sample_weight"].gt(0).all()
        assert dataset.frame[["property_id", "project_id"]].notna().all(axis=None)


def test_property_and_project_splits_are_disjoint(research_tables):
    split = property_project_split(
        research_tables.projects,
        seed=44,
        test_fraction=0.2,
        calibration_fraction=0.2,
    )
    split.validate()
    assert not split.fit_property_ids & split.test_property_ids
    assert not split.calibration_project_ids & split.test_project_ids


def test_every_research_model_predicts_and_retains_boundary(
    research_tables,
    trained_suite,
):
    datasets = prepare_research_datasets(research_tables)
    assert set(trained_suite.models) == EXPECTED_MODELS
    assert trained_suite.governed_pilot_baseline == PILOT_BASELINE_ID
    for name, artifact in trained_suite.models.items():
        assert artifact.model_role == RESEARCH_MODEL_ROLE
        prediction = artifact.predict_frame(datasets[name].frame.iloc[:5])
        assert len(prediction) == 5
        if artifact.task == "regression":
            assert np.isfinite(prediction["point_estimate"]).all()
            assert (prediction["interval_high"] >= prediction["interval_low"]).all()
        else:
            probability_columns = [
                column
                for column in prediction
                if column.startswith("probability_")
            ]
            assert np.allclose(prediction[probability_columns].sum(axis=1), 1.0)


def test_registry_round_trip_hashes_and_labels(tmp_path, trained_suite):
    registry_path = save_research_suite(trained_suite, tmp_path)
    registry = json.loads(registry_path.read_text())
    assert registry["model_role"] == RESEARCH_MODEL_ROLE
    assert registry["pilot_baseline_unchanged"] is True
    assert registry["governed_pilot_baseline"] == PILOT_BASELINE_ID
    assert "conditional_interval" in registry["models"]
    loaded = load_research_suite(tmp_path)
    assert set(loaded.models) == EXPECTED_MODELS


def test_research_service_and_monitor_are_separate_from_pilot(
    tmp_path,
    research_tables,
    trained_suite,
):
    datasets = prepare_research_datasets(research_tables)
    name = "job_total_cost"
    artifact = trained_suite.models[name]
    example = datasets[name].frame.iloc[0]
    request = ResearchEstimateRequest(
        model_name=name,
        features={
            feature: example[feature]
            for feature in artifact.feature_columns
        },
        synthetic_context=True,
    )
    response = serve_research_estimate(request, suite=trained_suite)
    assert response.model_role == RESEARCH_MODEL_ROLE
    assert response.pilot_baseline_used_for_prediction is False
    assert response.governed_pilot_baseline == PILOT_BASELINE_ID
    assert response.point_estimate is not None
    log = record_research_prediction(
        tmp_path / "research.jsonl",
        request=request,
        response=response,
    )
    summary = summarize_research_predictions(log)
    assert summary["requests"] == 1
    assert summary["model_role"] == RESEARCH_MODEL_ROLE
    with pytest.raises(ValueError, match="synthetic-context"):
        ResearchEstimateRequest(
            model_name=name,
            features={},
            synthetic_context=False,
        )


def test_simulated_database_ingestion_and_outcome_assembly(research_tables):
    connection = load_operational_simulation_sqlite(research_tables)
    jobs = assemble_job_outcomes(connection)
    projects = assemble_project_outcomes(connection)
    events = lifecycle_events(connection)
    assert len(jobs) == len(research_tables.jobs)
    assert len(projects) == len(research_tables.projects)
    assert len(events) == (
        len(research_tables.documents) + len(research_tables.scope_revisions)
    )
    assert np.allclose(
        jobs["current_invoice_amount"].fillna(0),
        jobs["final_invoice_total"].fillna(0),
        atol=0.001,
    )
    assert np.allclose(
        jobs["assembled_paid_to_date"],
        jobs["amount_paid_to_date"],
        atol=0.001,
    )
    assert np.allclose(
        jobs["assembled_approved_change_total"],
        jobs["approved_change_order_total"],
        atol=0.001,
    )
    connection.close()


def test_repeated_evaluation_reports_tail_calibration_and_stress(research_tables):
    results = evaluate_research_suite(
        research_tables,
        config=ResearchTrainingConfig(
            n_splits=2,
            max_iter=5,
            minimum_conditional_calibration_rows=10,
            seed=901,
        ),
    )
    assert set(results.metrics["model_name"]) == EXPECTED_MODELS
    assert results.split_audit["property_overlap"].eq(0).all()
    assert results.split_audit["project_overlap"].eq(0).all()
    regression = results.metrics.loc[results.metrics["task"].eq("regression")]
    assert regression[
        [
            "weighted_mae",
            "weighted_median_absolute_error",
            "weighted_wape",
            "p90_tail_mae",
            "p95_tail_mae",
            "interval_coverage",
            "mean_interval_width",
        ]
    ].notna().all(axis=None)
    assert not results.stress_results.empty
    assert results.stress_results["finite_prediction_rate"].eq(1.0).all()
