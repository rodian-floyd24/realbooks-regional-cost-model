"""Leakage-controlled feature views over the operational simulation."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Literal

import pandas as pd

from realbooks_cost_model.synthetic.artifact_manifest import (
    verify_table_artifact_manifest,
)

RESEARCH_MODEL_ROLE = "RESEARCH_SYNTHETIC_ONLY"
FEATURE_CONTRACT_VERSION = "operational-synthetic-request-features.v1"

TaskType = Literal["regression", "binary_classification", "multiclass_classification"]
TargetTransform = Literal["log1p", "signed_log1p", "identity", "dynamic_high_cost"]


@dataclass(frozen=True)
class OperationalTables:
    """Serialized operational tables plus their governed manifest."""

    projects: pd.DataFrame
    jobs: pd.DataFrame
    line_items: pd.DataFrame
    scope_revisions: pd.DataFrame
    documents: pd.DataFrame
    manifest: dict[str, object]


@dataclass(frozen=True)
class ModelDataset:
    """One model-ready grain with shared property/project split keys."""

    name: str
    grain: str
    task: TaskType
    target_name: str
    target_transform: TargetTransform
    categorical_features: tuple[str, ...]
    numeric_features: tuple[str, ...]
    condition_feature: str
    frame: pd.DataFrame

    @property
    def feature_columns(self) -> tuple[str, ...]:
        return self.categorical_features + self.numeric_features


def load_operational_tables(
    artifact_dir: str | Path,
    *,
    verify_integrity: bool = True,
) -> OperationalTables:
    """Load the frozen operational simulation after optional hash verification."""
    root = Path(artifact_dir)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    table_manifest = manifest["artifacts"]["tables"]
    if verify_integrity:
        verify_table_artifact_manifest(
            artifact_root=root,
            table_manifest=table_manifest,
        )

    def read(name: str, **kwargs: object) -> pd.DataFrame:
        relative = table_manifest[name]["relative_path"]
        return pd.read_csv(root / relative, **kwargs)

    tables = OperationalTables(
        projects=read("projects", dtype={"zip_code": "string"}),
        jobs=read("jobs"),
        line_items=read("line_items"),
        scope_revisions=read("scope_revisions"),
        documents=read("documents"),
        manifest=manifest,
    )
    _assert_synthetic_research_source(tables)
    return tables


def prepare_research_datasets(
    tables: OperationalTables,
) -> dict[str, ModelDataset]:
    """Build every future-state research target from one relational snapshot."""
    _assert_synthetic_research_source(tables)
    projects = _project_features(tables)
    project_weights = tables.projects[
        [
            "synthetic_project_id",
            "synthetic_property_id",
            "sampling_weight",
        ]
    ].copy()
    project_weights["sampling_weight"] = pd.to_numeric(
        project_weights["sampling_weight"], errors="raise"
    )

    line = tables.line_items.merge(
        project_weights,
        on=["synthetic_project_id", "synthetic_property_id"],
        how="left",
        validate="many_to_one",
    )
    line = line.loc[line["final_invoice_line_total"].notna()].copy()
    line["_target"] = pd.to_numeric(
        line["final_invoice_line_total"], errors="raise"
    )
    line = _standardize_keys_and_weight(line)

    jobs = tables.jobs.merge(
        project_weights,
        on=["synthetic_project_id", "synthetic_property_id"],
        how="left",
        validate="many_to_one",
    )
    jobs = _standardize_keys_and_weight(jobs)
    performed_jobs = jobs.loc[jobs["final_invoice_total"].notna()].copy()
    performed_jobs["_target"] = pd.to_numeric(
        performed_jobs["final_invoice_total"], errors="raise"
    )

    performed_projects = projects.loc[
        projects["final_invoice_total"].notna()
    ].copy()
    performed_projects["_target"] = pd.to_numeric(
        performed_projects["final_invoice_total"], errors="raise"
    )

    job_categorical = (
        "service_category",
        "work_action",
        "room",
        "building_system",
        "physical_scope",
        "finish_quality_tier",
        "scope_unit",
    )
    job_numeric = ("scope_quantity",)
    project_categorical = (
        "finish_quality_tier",
        "property_complexity",
        "project_scope_tier",
    )
    project_numeric = (
        "job_count",
        "category_count",
        "room_count",
        "building_system_count",
        "repair_job_count",
        "replacement_job_count",
        "installation_job_count",
        "maintenance_job_count",
        "labor_line_count",
        "material_line_count",
        "equipment_line_count",
        "permit_line_count",
        "labor_material_line_ratio",
    )

    line_spec = ModelDataset(
        name="line_item_cost",
        grain="line_item",
        task="regression",
        target_name="final_invoice_line_total",
        target_transform="log1p",
        categorical_features=(
            "service_category",
            "work_action",
            "room",
            "building_system",
            "physical_scope",
            "finish_quality_tier",
            "cost_component",
            "quantity_unit",
        ),
        numeric_features=("quoted_quantity",),
        condition_feature="service_category",
        frame=line,
    )
    job_spec = ModelDataset(
        name="job_total_cost",
        grain="job",
        task="regression",
        target_name="final_invoice_total",
        target_transform="log1p",
        categorical_features=job_categorical,
        numeric_features=job_numeric,
        condition_feature="service_category",
        frame=performed_jobs,
    )
    project_spec = ModelDataset(
        name="project_total_cost",
        grain="project",
        task="regression",
        target_name="final_invoice_total",
        target_transform="log1p",
        categorical_features=project_categorical,
        numeric_features=project_numeric,
        condition_feature="project_scope_tier",
        frame=performed_projects,
    )

    quote_frame = performed_projects.copy()
    quote_features = project_numeric + ("initial_quote_total",)
    quote_spec = ModelDataset(
        name="quote_to_final_adjustment",
        grain="project",
        task="regression",
        target_name="final_invoice_total",
        target_transform="log1p",
        categorical_features=project_categorical,
        numeric_features=quote_features,
        condition_feature="project_scope_tier",
        frame=quote_frame,
    )

    change_base = jobs.loc[jobs["job_outcome_status"].ne("canceled")].copy()
    change_base["_target"] = (
        pd.to_numeric(change_base["approved_change_order_total"], errors="raise")
        .abs()
        .gt(0.005)
        .astype(int)
    )
    change_features = job_numeric + ("initial_quote_total",)
    change_probability = ModelDataset(
        name="change_order_probability",
        grain="job",
        task="binary_classification",
        target_name="has_approved_change_order",
        target_transform="identity",
        categorical_features=job_categorical,
        numeric_features=change_features,
        condition_feature="service_category",
        frame=change_base,
    )
    magnitude = change_base.loc[change_base["_target"].eq(1)].copy()
    magnitude["_target"] = pd.to_numeric(
        magnitude["approved_change_order_total"], errors="raise"
    )
    change_magnitude = ModelDataset(
        name="change_order_magnitude",
        grain="job",
        task="regression",
        target_name="approved_change_order_total",
        target_transform="signed_log1p",
        categorical_features=job_categorical,
        numeric_features=change_features,
        condition_feature="service_category",
        frame=magnitude,
    )

    state = jobs.copy()
    state["_target"] = state["job_outcome_status"].astype(str)
    state_model = ModelDataset(
        name="invoice_payment_state",
        grain="job",
        task="multiclass_classification",
        target_name="job_outcome_status",
        target_transform="identity",
        categorical_features=job_categorical,
        numeric_features=change_features,
        condition_feature="service_category",
        frame=state,
    )

    high_cost = performed_projects.copy()
    high_cost["_target"] = pd.to_numeric(
        high_cost["final_invoice_total"], errors="raise"
    )
    high_cost_model = ModelDataset(
        name="high_cost_risk",
        grain="project",
        task="binary_classification",
        target_name="weighted_training_p90_or_higher",
        target_transform="dynamic_high_cost",
        categorical_features=project_categorical,
        numeric_features=quote_features,
        condition_feature="project_scope_tier",
        frame=high_cost,
    )

    datasets = {
        dataset.name: dataset
        for dataset in (
            line_spec,
            job_spec,
            project_spec,
            quote_spec,
            change_probability,
            change_magnitude,
            state_model,
            high_cost_model,
        )
    }
    for dataset in datasets.values():
        _validate_model_dataset(dataset)
    return datasets


def _project_features(tables: OperationalTables) -> pd.DataFrame:
    jobs = tables.jobs.copy()
    action_counts = (
        pd.crosstab(jobs["synthetic_project_id"], jobs["work_action"])
        .reindex(
            columns=["repair", "replacement", "installation", "maintenance"],
            fill_value=0,
        )
        .rename(
            columns={
                "repair": "repair_job_count",
                "replacement": "replacement_job_count",
                "installation": "installation_job_count",
                "maintenance": "maintenance_job_count",
            }
        )
    )
    job_summary = jobs.groupby("synthetic_project_id").agg(
        category_count=("service_category", "nunique"),
        room_count=("room", "nunique"),
        building_system_count=("building_system", "nunique"),
    )
    component_counts = (
        pd.crosstab(
            tables.line_items["synthetic_project_id"],
            tables.line_items["cost_component"],
        )
        .reindex(
            columns=["labor", "material", "equipment", "permit"],
            fill_value=0,
        )
        .rename(
            columns={
                "labor": "labor_line_count",
                "material": "material_line_count",
                "equipment": "equipment_line_count",
                "permit": "permit_line_count",
            }
        )
    )
    aggregate = job_summary.join(action_counts, how="left").join(
        component_counts,
        how="left",
    )
    aggregate["labor_material_line_ratio"] = (
        aggregate["labor_line_count"]
        / aggregate["material_line_count"].clip(lower=1)
    )
    projects = tables.projects.merge(
        aggregate.reset_index(),
        on="synthetic_project_id",
        how="left",
        validate="one_to_one",
    )
    return _standardize_keys_and_weight(projects)


def _standardize_keys_and_weight(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    result["property_id"] = result["synthetic_property_id"].astype(str)
    result["project_id"] = result["synthetic_project_id"].astype(str)
    result["sample_weight"] = pd.to_numeric(
        result["sampling_weight"], errors="raise"
    )
    return result


def _assert_synthetic_research_source(tables: OperationalTables) -> None:
    for name in ("projects", "jobs", "line_items"):
        frame = getattr(tables, name)
        if not frame["synthetic"].map(_as_bool).all():
            raise ValueError(f"{name} contains a non-synthetic row")
        if frame["observed_transaction"].map(_as_bool).any():
            raise ValueError(f"{name} contains observed transaction truth")
        if frame["eligible_for_production_training"].map(_as_bool).any():
            raise ValueError(f"{name} is incorrectly production eligible")


def _validate_model_dataset(dataset: ModelDataset) -> None:
    required = {
        "property_id",
        "project_id",
        "sample_weight",
        "_target",
        *dataset.feature_columns,
    }
    missing = required - set(dataset.frame.columns)
    if missing:
        raise ValueError(f"{dataset.name} missing fields: {sorted(missing)}")
    if dataset.frame.empty:
        raise ValueError(f"{dataset.name} has no training rows")
    if (dataset.frame["sample_weight"] <= 0).any():
        raise ValueError(f"{dataset.name} has invalid sampling weights")
    forbidden = {
        "final_invoice_total",
        "final_invoice_line_total",
        "amount_paid_to_date",
        "final_paid_total",
        "approved_change_order_total",
        "actual_amount",
        "completion_date",
        "final_invoice_date",
        "final_payment_date",
    }
    leakage = forbidden.intersection(dataset.feature_columns)
    if leakage:
        raise ValueError(f"{dataset.name} contains outcome leakage: {sorted(leakage)}")


def _as_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes"}
