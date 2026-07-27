"""Tests for the relational synthetic rehab-operations population."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.synthetic.operational_generator import (
    ALLOWED_ACTIONS,
    OperationalSyntheticConfig,
    generate_operational_synthetic,
    load_external_scenario_priors,
    operational_data_dictionary,
    validate_operational_synthetic,
)
from realbooks_cost_model.synthetic.artifact_manifest import (
    build_table_artifact_manifest,
    verify_table_artifact_manifest,
)

REPO = Path(__file__).resolve().parents[1]
PRIORS = REPO / "data/synthetic/florida_synthetic_rehab_v3.csv"


@pytest.fixture(scope="module")
def generated():
    priors = load_external_scenario_priors(PRIORS)
    return generate_operational_synthetic(
        priors,
        config=OperationalSyntheticConfig(n_projects=180, seed=41),
    )


def test_generation_is_deterministic():
    priors = load_external_scenario_priors(PRIORS)
    config = OperationalSyntheticConfig(n_projects=40, seed=99)
    first = generate_operational_synthetic(priors, config=config)
    second = generate_operational_synthetic(priors, config=config)
    for table in (
        "projects",
        "jobs",
        "line_items",
        "scope_revisions",
        "documents",
    ):
        pd.testing.assert_frame_equal(getattr(first, table), getattr(second, table))
    assert first.manifest == second.manifest


def test_relational_and_governance_validation_passes(generated):
    checks = validate_operational_synthetic(generated)
    for check in (
        "line_to_job_reconciliation",
        "job_to_project_reconciliation",
        "quantity_unit_price_reconciliation",
        "revision_component_reconciliation",
        "revision_to_job_change_reconciliation",
        "project_lifecycle_ordering",
        "revision_sequence_ordering",
        "change_approval_before_invoice",
    ):
        assert checks[check] is True
    assert checks["document_precedence"] is True
    assert checks["governance_labels_complete"] is True
    assert checks["labor_material_on_every_job"] is True


def test_stable_identifier_lineage(generated):
    projects = generated.projects
    jobs = generated.jobs
    lines = generated.line_items
    assert projects["synthetic_project_id"].is_unique
    assert projects["synthetic_property_id"].nunique() < len(projects)
    assert jobs["synthetic_job_id"].is_unique
    assert lines["synthetic_line_item_id"].is_unique
    assert set(jobs["synthetic_project_id"]) <= set(projects["synthetic_project_id"])
    assert set(lines["synthetic_job_id"]) <= set(jobs["synthetic_job_id"])
    assert (
        jobs.groupby("synthetic_project_id")["synthetic_property_id"]
        .nunique()
        .eq(1)
        .all()
    )


def test_paid_outcome_precedence_is_explicit(generated):
    projects = generated.projects
    paid = projects["project_outcome_status"].eq("paid")
    invoice_only = projects["project_outcome_status"].isin(
        {"partially_paid", "invoice_open", "mixed"}
    )
    canceled = projects["project_outcome_status"].eq("canceled")
    assert paid.any()
    assert projects.loc[paid, "actual_amount_type"].eq("final_paid").all()
    assert projects.loc[paid, "actual_amount"].equals(
        projects.loc[paid, "final_paid_total"]
    )
    assert projects.loc[invoice_only, "actual_amount_type"].eq(
        "invoice_supported"
    ).all()
    assert projects.loc[invoice_only, "actual_amount"].equals(
        projects.loc[invoice_only, "final_invoice_total"]
    )
    assert projects.loc[canceled, "actual_amount"].isna().all()
    assert projects.loc[canceled, "final_invoice_total"].isna().all()


def test_scope_fields_components_and_actions_are_populated(generated):
    jobs = generated.jobs
    lines = generated.line_items
    assert set(jobs["work_action"]) == ALLOWED_ACTIONS
    assert jobs[
        [
            "service_category",
            "room",
            "building_system",
            "physical_scope",
            "finish_quality_tier",
            "scope_quantity",
            "scope_unit",
        ]
    ].notna().all(axis=None)
    assert (jobs["scope_quantity"] > 0).all()
    assert (lines["quoted_quantity"] > 0).all()
    presence = (
        lines.groupby(["synthetic_job_id", "cost_component"]).size().unstack(fill_value=0)
    )
    assert presence[["labor", "material"]].gt(0).all(axis=None)


def test_change_orders_reconcile_to_final_invoice(generated):
    jobs = generated.jobs.set_index("synthetic_job_id")
    approved = (
        generated.scope_revisions.loc[
            generated.scope_revisions["revision_status"].eq("approved")
        ]
        .groupby("synthetic_job_id")["approved_total_delta"]
        .sum()
        .reindex(jobs.index, fill_value=0.0)
    )
    pd.testing.assert_series_equal(
        approved.round(2),
        jobs["approved_change_order_total"].round(2),
        check_names=False,
    )
    revisions = generated.scope_revisions
    component_total = revisions[
        [
            "approved_labor_delta",
            "approved_material_delta",
            "approved_equipment_delta",
            "approved_permit_delta",
        ]
    ].sum(axis=1)
    assert np.allclose(
        component_total,
        revisions["approved_total_delta"],
        atol=0.001,
    )
    performed = jobs["job_outcome_status"].ne("canceled")
    expected = (
        jobs.loc[performed, "initial_quote_total"]
        + jobs.loc[performed, "approved_change_order_total"]
    )
    pd.testing.assert_series_equal(
        expected.round(2),
        jobs.loc[performed, "final_invoice_total"].round(2),
        check_names=False,
    )


def test_large_cost_sampling_is_intentional_and_weighted(generated):
    manifest = generated.manifest
    assert (
        manifest["selected_large_quote_share"]
        > manifest["candidate_large_quote_share"]
    )
    projects = generated.projects
    large = projects["large_cost_sampling_flag"]
    assert large.any()
    assert (
        projects.loc[large, "sampling_selection_probability"].min()
        > projects.loc[~large, "sampling_selection_probability"].max()
    )
    assert projects.loc[large, "sampling_weight"].max() < projects.loc[
        ~large, "sampling_weight"
    ].min()


def test_dates_are_ordered_and_zip_codes_remain_strings(generated):
    projects = generated.projects.copy()
    performed = projects["project_outcome_status"].ne("canceled")
    for column in (
        "quote_date",
        "actual_start_date",
        "completion_date",
        "final_invoice_date",
    ):
        projects[column] = pd.to_datetime(projects[column], errors="coerce")
    assert (
        projects.loc[performed, "quote_date"]
        <= projects.loc[performed, "actual_start_date"]
    ).all()
    assert (
        projects.loc[performed, "actual_start_date"]
        <= projects.loc[performed, "completion_date"]
    ).all()
    assert projects["zip_code"].astype(str).str.fullmatch(r"\d{5}").all()
    revisions = generated.scope_revisions.sort_values(
        ["synthetic_job_id", "revision_number"]
    ).copy()
    revisions["requested_date"] = pd.to_datetime(revisions["requested_date"])
    revisions["decision_date"] = pd.to_datetime(revisions["decision_date"])
    previous_decision = revisions.groupby("synthetic_job_id")[
        "decision_date"
    ].shift()
    comparable = previous_decision.notna()
    assert (
        revisions.loc[comparable, "requested_date"]
        >= previous_decision.loc[comparable]
    ).all()


def test_quantities_and_stored_unit_prices_reconcile_to_cents(generated):
    lines = generated.line_items
    quoted = (lines["quoted_quantity"] * lines["quoted_unit_price"]).round(2)
    assert np.allclose(quoted, lines["quoted_line_total"], atol=0.01)
    invoiced = lines["final_invoice_line_total"].notna()
    final = (
        lines.loc[invoiced, "final_quantity"]
        * lines.loc[invoiced, "final_invoice_unit_price"]
    ).round(2)
    assert np.allclose(
        final,
        lines.loc[invoiced, "final_invoice_line_total"],
        atol=0.01,
    )


def test_operational_states_payments_and_versions_are_not_degenerate(generated):
    projects = generated.projects
    jobs = generated.jobs
    lines = generated.line_items
    documents = generated.documents
    assert projects["project_outcome_status"].eq("mixed").any()
    assert jobs.groupby("synthetic_project_id")["job_outcome_status"].nunique().gt(1).any()
    assert lines.groupby("synthetic_job_id")["line_outcome_status"].nunique().gt(1).any()
    payment_counts = (
        documents.loc[
            documents["document_type"].isin(
                {"progress_payment", "final_payment"}
            )
        ]
        .groupby("synthetic_job_id")
        .size()
    )
    assert payment_counts.gt(1).any()
    assert documents["document_version"].gt(1).any()
    revision_cross_tab = pd.crosstab(
        generated.scope_revisions["revision_type"],
        generated.scope_revisions["revision_status"],
    )
    assert revision_cross_tab.gt(0).all(axis=None)


def test_document_lineage_uses_references_and_same_type_supersession(generated):
    documents = generated.documents
    indexed = documents.set_index("synthetic_document_id")
    superseding = documents.loc[documents["supersedes_document_id"].notna()]
    assert not superseding.empty
    for row in superseding.itertuples(index=False):
        prior = indexed.loc[row.supersedes_document_id]
        assert prior["document_type"] == row.document_type
        assert prior["document_family_id"] == row.document_family_id
    invoices = documents.loc[documents["document_type"].eq("final_invoice")]
    assert invoices["origin_quote_id"].notna().all()
    assert invoices["references_document_id"].notna().all()
    assert not invoices["supersedes_document_id"].isin(
        documents.loc[documents["document_type"].eq("quote"), "synthetic_document_id"]
    ).any()


def test_synthetic_rows_cannot_satisfy_real_training_or_pilot_gates(generated):
    for frame in (generated.projects, generated.jobs, generated.line_items):
        assert frame["synthetic"].eq(True).all()  # noqa: E712
        assert frame["observed_transaction"].eq(False).all()  # noqa: E712
        assert frame["eligible_as_training_observation"].eq(False).all()  # noqa: E712
        assert frame["eligible_for_production_training"].eq(False).all()  # noqa: E712
        assert frame["eligible_for_prospective_gate"].eq(False).all()  # noqa: E712


def test_data_dictionary_covers_every_emitted_table(generated):
    dictionary = operational_data_dictionary()
    assert set(dictionary["table_name"]) == {
        "projects",
        "jobs",
        "line_items",
        "scope_revisions",
        "documents",
    }
    for table in dictionary["table_name"].unique():
        assert set(dictionary.loc[dictionary["table_name"].eq(table), "field_name"]) == set(
            getattr(generated, table).columns
        )
    zip_type = dictionary.loc[
        dictionary["field_name"].eq("zip_code"), "data_type"
    ].iloc[0]
    assert zip_type == "string"
    expected_types = {
        "actual_amount_type": "categorical_string",
        "amount_type": "categorical_string",
        "sampling_selection_probability": "decimal_probability",
        "sampling_weight": "positive_decimal_weight",
        "document_type": "categorical_string",
        "revision_type": "categorical_string",
        "source_type": "categorical_string",
    }
    for field, expected_type in expected_types.items():
        assert set(
            dictionary.loc[dictionary["field_name"].eq(field), "data_type"]
        ) == {expected_type}


def test_real_or_mislabeled_priors_are_rejected():
    priors = load_external_scenario_priors(PRIORS)
    priors.loc[0, "observed_transaction"] = True
    temporary = REPO / "outputs/synthetic/test_bad_operational_prior.csv"
    temporary.parent.mkdir(parents=True, exist_ok=True)
    priors.to_csv(temporary, index=False)
    try:
        with pytest.raises(ValueError, match="observed transactions"):
            load_external_scenario_priors(temporary)
    finally:
        temporary.unlink(missing_ok=True)


def test_table_artifact_manifest_freezes_hash_bytes_and_shape(tmp_path):
    frames = {
        "projects": pd.DataFrame(
            {"synthetic_project_id": ["SYNPROJ-1"], "value": [10.0]}
        ),
        "data_dictionary": pd.DataFrame(
            {"field_name": ["value"], "data_type": ["decimal_currency"]}
        ),
    }
    paths = {}
    for name, frame in frames.items():
        path = tmp_path / f"{name}.csv"
        frame.to_csv(path, index=False)
        paths[name] = path
    manifest = build_table_artifact_manifest(
        artifact_root=tmp_path,
        table_paths=paths,
        tables=frames,
        schema_versions={"projects": "schema.v1", "data_dictionary": "dict.v1"},
        dictionary_version="dict.v1",
    )
    checks = verify_table_artifact_manifest(
        artifact_root=tmp_path,
        table_manifest=manifest,
    )
    assert all(checks.values())
    assert manifest["projects"]["row_count"] == 1
    assert manifest["projects"]["column_count"] == 2
    assert len(manifest["projects"]["sha256"]) == 64
