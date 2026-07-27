"""Deterministic synthetic rehab operations for data-contract preparation.

This module creates a relational population with project, job, line-item,
scope-revision, and document grains.  It is designed for schema development,
pipeline testing, and explicit synthetic-only modeling experiments.  It is not
observed RealBooks evidence and is never eligible for production training,
retrospective validation, or prospective pilot gates.

The central job-cost anchors come from the K5-free Florida v3 scenario priors.
Operational relationships such as quantities, actions, component shares,
change orders, dates, and payment states are documented simulation
assumptions.  They must be replaced by captured outcomes before any scientific
claim is made about those relationships.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

GENERATOR_VERSION = "relational-rehab-operations.v1.1"
DATA_DICTIONARY_VERSION = "rehab-operational-dictionary.v1.1"
GENERATION_METHOD = "external_prior_anchored_relational_simulation"
DEFAULT_SEED = 20260727
DEFAULT_PROJECTS = 5_000
MODEL_ROLE = "synthetic_operational_scenario"
SOURCE_TYPE = "synthetic"
COST_ROLE = "benchmark_prior"

ALLOWED_ACTIONS = {"repair", "replacement", "installation", "maintenance"}
ALLOWED_FINISH_TIERS = {"budget", "standard", "premium"}
ALLOWED_COMPONENTS = {"labor", "material", "equipment", "permit"}
ALLOWED_OUTCOMES = {"paid", "partially_paid", "invoice_open", "canceled", "mixed"}
ALLOWED_UNITS = {
    "each",
    "hour",
    "day",
    "job",
    "linear_ft",
    "sq_ft",
    "square",
    "ton",
}

PROJECT_COLUMNS = [
    "synthetic_property_id",
    "synthetic_project_id",
    "estimate_request_id",
    "zip_code",
    "metro_area",
    "finish_quality_tier",
    "property_complexity",
    "project_scope_tier",
    "quote_date",
    "planned_start_date",
    "actual_start_date",
    "completion_date",
    "final_invoice_date",
    "final_payment_date",
    "quote_status",
    "invoice_status",
    "project_outcome_status",
    "initial_quote_total",
    "approved_change_order_total",
    "final_invoice_total",
    "amount_paid_to_date",
    "final_paid_total",
    "actual_amount",
    "actual_amount_type",
    "job_count",
    "scope_revision_count",
    "sampling_frame_stratum",
    "sampling_selection_probability",
    "sampling_weight",
    "large_cost_sampling_flag",
    "synthetic",
    "observed_transaction",
    "eligible_as_training_observation",
    "eligible_for_production_training",
    "eligible_for_prospective_gate",
    "experimental_target_available",
    "model_role",
    "source_type",
    "cost_role",
    "verification_status",
    "synthetic_generator_version",
    "synthetic_generation_method",
    "synthetic_seed",
    "source_prior_version",
]

JOB_COLUMNS = [
    "synthetic_property_id",
    "synthetic_project_id",
    "synthetic_job_id",
    "service_category",
    "work_action",
    "room",
    "building_system",
    "physical_scope",
    "finish_quality_tier",
    "scope_quantity",
    "scope_unit",
    "planned_start_date",
    "actual_start_date",
    "completion_date",
    "quote_status",
    "invoice_status",
    "job_outcome_status",
    "initial_quote_total",
    "approved_change_order_total",
    "final_invoice_total",
    "amount_paid_to_date",
    "final_paid_total",
    "actual_amount",
    "actual_amount_type",
    "labor_total",
    "material_total",
    "equipment_total",
    "permit_total",
    "scope_revision_count",
    "synthetic",
    "observed_transaction",
    "eligible_as_training_observation",
    "eligible_for_production_training",
    "eligible_for_prospective_gate",
    "experimental_target_available",
    "model_role",
    "source_type",
    "cost_role",
    "verification_status",
    "synthetic_generator_version",
    "synthetic_generation_method",
    "synthetic_seed",
    "source_prior_version",
]

LINE_ITEM_COLUMNS = [
    "synthetic_property_id",
    "synthetic_project_id",
    "synthetic_job_id",
    "synthetic_line_item_id",
    "service_category",
    "work_action",
    "room",
    "building_system",
    "physical_scope",
    "finish_quality_tier",
    "cost_component",
    "line_item_description",
    "quantity_unit",
    "quoted_quantity",
    "final_quantity",
    "quoted_unit_price",
    "final_invoice_unit_price",
    "quoted_line_total",
    "approved_change_order_amount",
    "final_invoice_line_total",
    "amount_paid_to_date",
    "final_paid_line_total",
    "quote_status",
    "invoice_status",
    "line_outcome_status",
    "actual_start_date",
    "completion_date",
    "synthetic",
    "observed_transaction",
    "eligible_as_training_observation",
    "eligible_for_production_training",
    "eligible_for_prospective_gate",
    "experimental_target_available",
    "model_role",
    "source_type",
    "cost_role",
    "verification_status",
    "synthetic_generator_version",
    "synthetic_generation_method",
    "synthetic_seed",
    "source_prior_version",
]

REVISION_COLUMNS = [
    "synthetic_scope_revision_id",
    "synthetic_property_id",
    "synthetic_project_id",
    "synthetic_job_id",
    "revision_number",
    "revision_type",
    "revision_reason",
    "requested_date",
    "decision_date",
    "revision_status",
    "prior_physical_scope",
    "revised_physical_scope",
    "delta_quantity",
    "quantity_unit",
    "approved_labor_delta",
    "approved_material_delta",
    "approved_equipment_delta",
    "approved_permit_delta",
    "approved_total_delta",
    "synthetic",
    "eligible_for_production_training",
    "eligible_for_prospective_gate",
    "model_role",
    "source_type",
    "cost_role",
    "synthetic_generator_version",
    "synthetic_seed",
]

DOCUMENT_COLUMNS = [
    "synthetic_document_id",
    "document_family_id",
    "synthetic_property_id",
    "synthetic_project_id",
    "synthetic_job_id",
    "document_type",
    "document_status",
    "document_version",
    "issue_date",
    "due_date",
    "settled_date",
    "document_amount",
    "cumulative_paid_amount",
    "amount_type",
    "origin_quote_id",
    "references_document_id",
    "supersedes_document_id",
    "primary_accuracy_outcome",
    "synthetic",
    "eligible_for_production_training",
    "eligible_for_prospective_gate",
    "model_role",
    "source_type",
    "cost_role",
    "synthetic_generator_version",
    "synthetic_seed",
]


@dataclass(frozen=True)
class ScopeProfile:
    """Operational assumptions for one normalized rehab service category."""

    room: str
    building_system: str
    physical_scope: str
    quantity_unit: str
    minimum_quantity: float
    maximum_quantity: float
    labor_share: float
    actions: tuple[str, ...]
    action_probabilities: tuple[float, ...]
    material_description: str
    labor_description: str


SCOPE_PROFILES: dict[str, ScopeProfile] = {
    "appliances_fixtures": ScopeProfile(
        "kitchen",
        "appliances",
        "appliance and fixture package",
        "each",
        1,
        7,
        0.25,
        ("replacement", "installation", "repair", "maintenance"),
        (0.48, 0.30, 0.17, 0.05),
        "appliance or fixture package",
        "appliance installation labor",
    ),
    "bathroom": ScopeProfile(
        "bathroom",
        "plumbing_and_finishes",
        "bathroom renovation",
        "sq_ft",
        30,
        140,
        0.50,
        ("replacement", "installation", "repair", "maintenance"),
        (0.48, 0.34, 0.14, 0.04),
        "bathroom finish and fixture materials",
        "bathroom renovation labor",
    ),
    "cabinets_countertops": ScopeProfile(
        "kitchen",
        "casework_and_surfaces",
        "cabinet and countertop run",
        "linear_ft",
        6,
        45,
        0.40,
        ("replacement", "installation", "repair", "maintenance"),
        (0.46, 0.38, 0.12, 0.04),
        "cabinet and countertop materials",
        "cabinet and countertop labor",
    ),
    "drywall_plaster": ScopeProfile(
        "interior",
        "walls_and_ceilings",
        "drywall or plaster surface",
        "sq_ft",
        80,
        2_500,
        0.60,
        ("repair", "replacement", "installation", "maintenance"),
        (0.48, 0.24, 0.24, 0.04),
        "drywall and finishing materials",
        "drywall and plaster labor",
    ),
    "electrical": ScopeProfile(
        "whole_property",
        "electrical",
        "electrical device or circuit scope",
        "each",
        1,
        24,
        0.60,
        ("repair", "replacement", "installation", "maintenance"),
        (0.32, 0.28, 0.32, 0.08),
        "electrical devices and materials",
        "licensed electrical labor",
    ),
    "flooring": ScopeProfile(
        "interior",
        "floor_finishes",
        "flooring surface",
        "sq_ft",
        80,
        3_000,
        0.40,
        ("replacement", "installation", "repair", "maintenance"),
        (0.50, 0.30, 0.12, 0.08),
        "flooring and underlayment materials",
        "flooring installation labor",
    ),
    "hvac": ScopeProfile(
        "whole_property",
        "hvac",
        "heating and cooling system",
        "ton",
        1.5,
        6,
        0.45,
        ("replacement", "installation", "repair", "maintenance"),
        (0.34, 0.24, 0.25, 0.17),
        "HVAC equipment and materials",
        "licensed HVAC labor",
    ),
    "kitchen": ScopeProfile(
        "kitchen",
        "kitchen_systems",
        "kitchen renovation",
        "sq_ft",
        60,
        350,
        0.45,
        ("replacement", "installation", "repair", "maintenance"),
        (0.46, 0.38, 0.12, 0.04),
        "kitchen finish and fixture materials",
        "kitchen renovation labor",
    ),
    "painting": ScopeProfile(
        "interior",
        "coatings",
        "painted wall and ceiling surface",
        "sq_ft",
        300,
        8_000,
        0.65,
        ("maintenance", "repair", "replacement", "installation"),
        (0.42, 0.28, 0.18, 0.12),
        "paint and preparation materials",
        "painting and preparation labor",
    ),
    "plumbing": ScopeProfile(
        "whole_property",
        "plumbing",
        "plumbing fixture or branch line",
        "each",
        1,
        18,
        0.60,
        ("repair", "replacement", "installation", "maintenance"),
        (0.38, 0.30, 0.24, 0.08),
        "plumbing fixtures and materials",
        "licensed plumbing labor",
    ),
    "roofing": ScopeProfile(
        "exterior",
        "roofing",
        "roof surface",
        "square",
        2,
        45,
        0.50,
        ("replacement", "repair", "maintenance", "installation"),
        (0.52, 0.28, 0.12, 0.08),
        "roofing system materials",
        "roofing removal and installation labor",
    ),
    "septic_sewer": ScopeProfile(
        "site",
        "septic_and_sewer",
        "septic or sewer system",
        "job",
        1,
        2,
        0.55,
        ("repair", "replacement", "installation", "maintenance"),
        (0.35, 0.31, 0.25, 0.09),
        "septic or sewer materials",
        "septic or sewer labor",
    ),
    "water_heater": ScopeProfile(
        "utility",
        "domestic_hot_water",
        "water heater",
        "each",
        1,
        2,
        0.40,
        ("replacement", "installation", "repair", "maintenance"),
        (0.54, 0.24, 0.16, 0.06),
        "water heater and connection materials",
        "water heater installation labor",
    ),
    "windows_doors": ScopeProfile(
        "whole_property",
        "openings",
        "window or exterior door",
        "each",
        1,
        24,
        0.40,
        ("replacement", "installation", "repair", "maintenance"),
        (0.52, 0.27, 0.16, 0.05),
        "window and door materials",
        "window and door installation labor",
    ),
}

REVISION_REASONS = (
    "concealed_condition",
    "owner_scope_addition",
    "code_requirement",
    "material_substitution",
    "quantity_remeasurement",
    "schedule_acceleration",
)

COMMON_LABELS: dict[str, Any] = {
    "synthetic": True,
    "observed_transaction": False,
    "eligible_as_training_observation": False,
    "eligible_for_production_training": False,
    "eligible_for_prospective_gate": False,
    "model_role": MODEL_ROLE,
    "source_type": SOURCE_TYPE,
    "cost_role": COST_ROLE,
    "verification_status": "simulated_not_verified",
    "synthetic_generator_version": GENERATOR_VERSION,
    "synthetic_generation_method": GENERATION_METHOD,
    "source_prior_version": "florida_synthetic_rehab_v3",
}


@dataclass(frozen=True)
class OperationalSyntheticConfig:
    """Configuration for the relational operational simulator."""

    n_projects: int = DEFAULT_PROJECTS
    seed: int = DEFAULT_SEED
    routine_selection_probability: float = 0.20
    large_selection_probability: float = 0.70
    jumbo_selection_probability: float = 0.90
    large_quote_threshold: float = 50_000.0
    jumbo_quote_threshold: float = 125_000.0
    maximum_candidates_per_project: int = 100

    def validate(self) -> None:
        """Raise when configuration cannot produce a valid population."""
        if self.n_projects <= 0:
            raise ValueError("n_projects must be positive")
        probabilities = (
            self.routine_selection_probability,
            self.large_selection_probability,
            self.jumbo_selection_probability,
        )
        if any(not 0 < probability <= 1 for probability in probabilities):
            raise ValueError("selection probabilities must be in (0, 1]")
        if not (
            self.routine_selection_probability
            < self.large_selection_probability
            <= self.jumbo_selection_probability
        ):
            raise ValueError("large-cost strata must have higher selection probability")
        if not 0 < self.large_quote_threshold < self.jumbo_quote_threshold:
            raise ValueError("quote thresholds are invalid")
        if self.maximum_candidates_per_project <= 0:
            raise ValueError("maximum_candidates_per_project must be positive")


@dataclass(frozen=True)
class OperationalSyntheticData:
    """Relational tables and manifest emitted by the simulator."""

    projects: pd.DataFrame
    jobs: pd.DataFrame
    line_items: pd.DataFrame
    scope_revisions: pd.DataFrame
    documents: pd.DataFrame
    manifest: dict[str, Any]


def load_external_scenario_priors(path: str | Path) -> pd.DataFrame:
    """Load and validate the K5-free Florida v3 scenario-prior table."""
    frame = pd.read_csv(
        path,
        dtype={
            "zip_code": "string",
            "service_category": "string",
            "metro_area": "string",
            "finish_tier": "string",
            "property_complexity": "string",
        },
    )
    required = {
        "synthetic",
        "observed_transaction",
        "eligible_as_training_observation",
        "model_role",
        "amount",
        "service_category",
        "zip_code",
        "metro_area",
        "finish_tier",
        "property_complexity",
    }
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"scenario-prior input missing columns: {sorted(missing)}")
    if not frame["synthetic"].map(_as_bool).all():
        raise ValueError("operational simulator requires synthetic-only priors")
    if frame["observed_transaction"].map(_as_bool).any():
        raise ValueError("observed transactions are prohibited from this simulator")
    if frame["eligible_as_training_observation"].map(_as_bool).any():
        raise ValueError("scenario priors must not be training truth")
    if not frame["model_role"].eq("synthetic_scenario_prior").all():
        raise ValueError("unexpected scenario-prior model role")
    if (pd.to_numeric(frame["amount"], errors="coerce") <= 0).any():
        raise ValueError("scenario-prior amounts must be positive")
    unsupported = set(frame["service_category"].astype(str)) - set(SCOPE_PROFILES)
    if unsupported:
        raise ValueError(f"missing scope profiles: {sorted(unsupported)}")
    frame = frame.copy()
    frame["amount"] = pd.to_numeric(frame["amount"], errors="raise")
    frame["zip_code"] = frame["zip_code"].astype("string").str.zfill(5)
    return frame


def generate_operational_synthetic(
    priors: pd.DataFrame,
    *,
    config: OperationalSyntheticConfig | None = None,
) -> OperationalSyntheticData:
    """Generate deterministic relational synthetic rehab operations.

    Selection is an accept/reject design based on the initial quoted project
    total.  Large and jumbo quotes receive higher inclusion probabilities.
    The stored inverse-probability weight therefore corrects experiments back
    toward the candidate population and prevents the tail sample from being
    mistaken for a naturally representative mix.
    """
    cfg = config or OperationalSyntheticConfig()
    cfg.validate()
    clean_priors = _prepare_priors(priors)
    rng = np.random.default_rng(cfg.seed)

    projects: list[dict[str, Any]] = []
    jobs: list[dict[str, Any]] = []
    line_items: list[dict[str, Any]] = []
    revisions: list[dict[str, Any]] = []
    documents: list[dict[str, Any]] = []
    candidate_counts: Counter[str] = Counter()
    selected_counts: Counter[str] = Counter()

    candidate_limit = cfg.n_projects * cfg.maximum_candidates_per_project
    candidate_number = 0
    while len(projects) < cfg.n_projects:
        candidate_number += 1
        if candidate_number > candidate_limit:
            raise RuntimeError("candidate limit reached before filling requested sample")
        blueprint = _sample_project_blueprint(clean_priors, rng)
        stratum, probability = _sampling_design(blueprint["quote_total"], cfg)
        candidate_counts[stratum] += 1
        if rng.random() > probability:
            continue

        selected_counts[stratum] += 1
        project_number = len(projects) + 1
        generated = _materialize_project(
            project_number=project_number,
            blueprint=blueprint,
            sampling_stratum=stratum,
            selection_probability=probability,
            seed=cfg.seed,
            rng=rng,
        )
        projects.append(generated["project"])
        jobs.extend(generated["jobs"])
        line_items.extend(generated["line_items"])
        revisions.extend(generated["scope_revisions"])
        documents.extend(generated["documents"])

    project_frame = pd.DataFrame(projects, columns=PROJECT_COLUMNS)
    job_frame = pd.DataFrame(jobs, columns=JOB_COLUMNS)
    line_frame = pd.DataFrame(line_items, columns=LINE_ITEM_COLUMNS)
    revision_frame = pd.DataFrame(revisions, columns=REVISION_COLUMNS)
    document_frame = pd.DataFrame(documents, columns=DOCUMENT_COLUMNS)

    checks = validate_operational_synthetic(
        OperationalSyntheticData(
            projects=project_frame,
            jobs=job_frame,
            line_items=line_frame,
            scope_revisions=revision_frame,
            documents=document_frame,
            manifest={},
        )
    )
    manifest = _build_manifest(
        config=cfg,
        project_frame=project_frame,
        job_frame=job_frame,
        line_frame=line_frame,
        revision_frame=revision_frame,
        document_frame=document_frame,
        candidate_counts=candidate_counts,
        selected_counts=selected_counts,
        candidate_number=candidate_number,
        checks=checks,
    )
    return OperationalSyntheticData(
        projects=project_frame,
        jobs=job_frame,
        line_items=line_frame,
        scope_revisions=revision_frame,
        documents=document_frame,
        manifest=manifest,
    )


def validate_operational_synthetic(
    data: OperationalSyntheticData,
) -> dict[str, Any]:
    """Validate relational, monetary, temporal, and governance invariants."""
    projects = data.projects
    jobs = data.jobs
    lines = data.line_items
    revisions = data.scope_revisions
    documents = data.documents

    _require_columns(projects, PROJECT_COLUMNS, "projects")
    _require_columns(jobs, JOB_COLUMNS, "jobs")
    _require_columns(lines, LINE_ITEM_COLUMNS, "line_items")
    _require_columns(revisions, REVISION_COLUMNS, "scope_revisions")
    _require_columns(documents, DOCUMENT_COLUMNS, "documents")

    uniqueness = {
        "project_ids_unique": projects["synthetic_project_id"].is_unique,
        "job_ids_unique": jobs["synthetic_job_id"].is_unique,
        "line_item_ids_unique": lines["synthetic_line_item_id"].is_unique,
        "revision_ids_unique": revisions["synthetic_scope_revision_id"].is_unique,
        "document_ids_unique": documents["synthetic_document_id"].is_unique,
    }
    if not all(uniqueness.values()):
        raise ValueError(f"identifier uniqueness failed: {uniqueness}")

    project_ids = set(projects["synthetic_project_id"])
    job_ids = set(jobs["synthetic_job_id"])
    foreign_keys = {
        "jobs_to_projects": set(jobs["synthetic_project_id"]) <= project_ids,
        "lines_to_projects": set(lines["synthetic_project_id"]) <= project_ids,
        "lines_to_jobs": set(lines["synthetic_job_id"]) <= job_ids,
        "revisions_to_projects": set(revisions["synthetic_project_id"]) <= project_ids,
        "revisions_to_jobs": set(revisions["synthetic_job_id"]) <= job_ids,
        "documents_to_projects": set(documents["synthetic_project_id"]) <= project_ids,
        "documents_to_jobs": set(documents["synthetic_job_id"]) <= job_ids,
    }
    if not all(foreign_keys.values()):
        raise ValueError(f"foreign-key validation failed: {foreign_keys}")

    if not jobs["work_action"].isin(ALLOWED_ACTIONS).all():
        raise ValueError("unknown work action")
    if set(jobs["work_action"]) != ALLOWED_ACTIONS:
        raise ValueError("all governed work actions must be represented")
    if not jobs["finish_quality_tier"].isin(ALLOWED_FINISH_TIERS).all():
        raise ValueError("unknown finish tier")
    if not lines["cost_component"].isin(ALLOWED_COMPONENTS).all():
        raise ValueError("unknown cost component")
    if not lines["quantity_unit"].isin(ALLOWED_UNITS).all():
        raise ValueError("unknown quantity unit")
    if (pd.to_numeric(lines["quoted_quantity"]) <= 0).any():
        raise ValueError("quoted quantities must be positive")
    final_quantity = pd.to_numeric(lines["final_quantity"], errors="coerce")
    performed = ~lines["line_outcome_status"].eq("canceled")
    if final_quantity[performed].isna().any() or (final_quantity[performed] <= 0).any():
        raise ValueError("performed line items require positive final quantities")
    if not projects["project_outcome_status"].isin(ALLOWED_OUTCOMES).all():
        raise ValueError("unknown project outcome")

    for table_name, frame in {
        "projects": projects,
        "jobs": jobs,
        "line_items": lines,
    }.items():
        if not frame["synthetic"].map(_as_bool).all():
            raise ValueError(f"{table_name} contains non-synthetic rows")
        if frame["observed_transaction"].map(_as_bool).any():
            raise ValueError(f"{table_name} claims observed transactions")
        for eligibility in (
            "eligible_as_training_observation",
            "eligible_for_production_training",
            "eligible_for_prospective_gate",
        ):
            if frame[eligibility].map(_as_bool).any():
                raise ValueError(f"{table_name} violates {eligibility}")

    _assert_money_reconciles(
        child=jobs,
        parent=projects,
        group_key="synthetic_project_id",
        parent_key="synthetic_project_id",
        columns=("initial_quote_total", "final_invoice_total", "amount_paid_to_date"),
        label="job_to_project_reconciliation",
    )
    _assert_money_reconciles(
        child=lines.rename(
            columns={
                "quoted_line_total": "initial_quote_total",
                "final_invoice_line_total": "final_invoice_total",
            }
        ),
        parent=jobs,
        group_key="synthetic_job_id",
        parent_key="synthetic_job_id",
        columns=("initial_quote_total", "final_invoice_total", "amount_paid_to_date"),
        label="line_to_job_reconciliation",
    )

    quoted_product = (
        pd.to_numeric(lines["quoted_quantity"])
        * pd.to_numeric(lines["quoted_unit_price"])
    ).round(2)
    quoted_total = pd.to_numeric(lines["quoted_line_total"]).round(2)
    if not np.allclose(quoted_product, quoted_total, atol=0.01):
        raise ValueError("quoted quantity and unit price do not reconcile")
    performed_lines = lines["final_invoice_line_total"].notna()
    invoice_product = (
        pd.to_numeric(lines.loc[performed_lines, "final_quantity"])
        * pd.to_numeric(lines.loc[performed_lines, "final_invoice_unit_price"])
    ).round(2)
    invoice_line_total = pd.to_numeric(
        lines.loc[performed_lines, "final_invoice_line_total"]
    ).round(2)
    if not np.allclose(invoice_product, invoice_line_total, atol=0.01):
        raise ValueError("invoice quantity and unit price do not reconcile")

    revision_components = revisions[
        [
            "approved_labor_delta",
            "approved_material_delta",
            "approved_equipment_delta",
            "approved_permit_delta",
        ]
    ].apply(pd.to_numeric, errors="raise").sum(axis=1).round(2)
    revision_totals = pd.to_numeric(
        revisions["approved_total_delta"], errors="raise"
    ).round(2)
    if not np.allclose(revision_components, revision_totals, atol=0.001):
        raise ValueError("revision components do not reconcile row by row")

    approved = (
        revisions.loc[revisions["revision_status"].eq("approved")]
        .groupby("synthetic_job_id")["approved_total_delta"]
        .sum()
    )
    expected_change = jobs.set_index("synthetic_job_id")[
        "approved_change_order_total"
    ].fillna(0.0)
    approved = approved.reindex(expected_change.index, fill_value=0.0)
    if not np.allclose(approved.to_numpy(), expected_change.to_numpy(), atol=0.001):
        raise ValueError("approved change orders do not reconcile to jobs")

    component_presence = (
        lines.groupby(["synthetic_job_id", "cost_component"]).size().unstack(fill_value=0)
    )
    if "labor" not in component_presence or "material" not in component_presence:
        raise ValueError("labor and material components are required")
    if not component_presence[["labor", "material"]].gt(0).all(axis=None):
        raise ValueError("every job must include labor and material components")

    _validate_dates(projects, jobs, revisions, documents)
    _validate_documents(projects, jobs, documents)

    paid = projects["project_outcome_status"].eq("paid")
    if projects.loc[paid, "final_paid_total"].isna().any():
        raise ValueError("paid projects require final paid totals")
    if not np.allclose(
        projects.loc[paid, "final_paid_total"],
        projects.loc[paid, "final_invoice_total"],
        atol=0.02,
    ):
        raise ValueError("fully paid totals must equal final invoices")
    if projects.loc[~paid, "final_paid_total"].notna().any():
        raise ValueError("final_paid_total is reserved for fully paid outcomes")

    return {
        **uniqueness,
        **foreign_keys,
        "line_to_job_reconciliation": True,
        "job_to_project_reconciliation": True,
        "quantity_unit_price_reconciliation": True,
        "revision_component_reconciliation": True,
        "revision_to_job_change_reconciliation": True,
        "project_lifecycle_ordering": True,
        "revision_sequence_ordering": True,
        "change_approval_before_invoice": True,
        "document_lineage_consistency": True,
        "payment_to_job_reconciliation": True,
        "document_precedence": True,
        "labor_material_on_every_job": True,
        "governance_labels_complete": True,
        "all_work_actions_represented": True,
    }


def operational_data_dictionary() -> pd.DataFrame:
    """Return a compact field dictionary for the generated relational tables."""
    key_fields = {
        "synthetic_property_id",
        "synthetic_project_id",
        "synthetic_job_id",
        "synthetic_line_item_id",
        "synthetic_scope_revision_id",
        "synthetic_document_id",
        "document_family_id",
        "estimate_request_id",
        "origin_quote_id",
        "references_document_id",
        "supersedes_document_id",
    }
    amount_fields = {
        "initial_quote_total",
        "approved_change_order_total",
        "final_invoice_total",
        "amount_paid_to_date",
        "final_paid_total",
        "actual_amount",
        "labor_total",
        "material_total",
        "equipment_total",
        "permit_total",
        "quoted_unit_price",
        "final_invoice_unit_price",
        "quoted_line_total",
        "approved_change_order_amount",
        "final_invoice_line_total",
        "final_paid_line_total",
        "approved_labor_delta",
        "approved_material_delta",
        "approved_equipment_delta",
        "approved_permit_delta",
        "approved_total_delta",
        "document_amount",
        "cumulative_paid_amount",
    }
    quantity_fields = {
        "scope_quantity",
        "quoted_quantity",
        "final_quantity",
        "delta_quantity",
    }
    categorical_fields = {
        "actual_amount_type",
        "amount_type",
        "document_type",
        "document_status",
        "revision_type",
        "revision_status",
        "source_type",
        "cost_role",
        "model_role",
        "work_action",
        "service_category",
        "finish_quality_tier",
        "property_complexity",
        "project_scope_tier",
        "sampling_frame_stratum",
        "quote_status",
        "invoice_status",
        "project_outcome_status",
        "job_outcome_status",
        "line_outcome_status",
        "cost_component",
        "quantity_unit",
        "scope_unit",
        "verification_status",
        "synthetic_generation_method",
    }
    descriptions = {
        "actual_amount": "Outcome selected by governed precedence: final paid, then final invoice.",
        "actual_amount_type": "Evidence type supporting actual_amount.",
        "sampling_selection_probability": "Inclusion probability based only on quoted-cost stratum.",
        "sampling_weight": "Inverse of sampling_selection_probability.",
        "large_cost_sampling_flag": "True for intentionally oversampled large or jumbo quotes.",
        "experimental_target_available": "True only when a fully paid synthetic target exists.",
        "eligible_for_production_training": "Always false for this synthetic artifact.",
        "eligible_for_prospective_gate": "Always false for this synthetic artifact.",
        "approved_change_order_amount": "Line share of approved scope-revision dollars.",
        "approved_total_delta": "Approved monetary change for one scope revision.",
        "primary_accuracy_outcome": "True only for a final-payment document.",
        "cumulative_paid_amount": "Cumulative paid amount after one payment event.",
        "origin_quote_id": "Initial quote that anchors the document lineage.",
        "references_document_id": "Related document; not a version replacement.",
        "supersedes_document_id": "Prior version in the same type and document family.",
    }
    rows: list[dict[str, Any]] = []
    tables = {
        "projects": PROJECT_COLUMNS,
        "jobs": JOB_COLUMNS,
        "line_items": LINE_ITEM_COLUMNS,
        "scope_revisions": REVISION_COLUMNS,
        "documents": DOCUMENT_COLUMNS,
    }
    for table, columns in tables.items():
        for field in columns:
            if field in amount_fields:
                data_type = "decimal_currency"
            elif field == "sampling_selection_probability":
                data_type = "decimal_probability"
            elif field == "sampling_weight":
                data_type = "positive_decimal_weight"
            elif field in quantity_fields:
                data_type = "decimal_quantity"
            elif field == "zip_code":
                data_type = "string"
            elif field.endswith("_date") or field in {
                "quote_date",
                "requested_date",
                "decision_date",
                "issue_date",
                "due_date",
                "settled_date",
            }:
                data_type = "date"
            elif field in key_fields:
                data_type = "opaque_string_identifier"
            elif field in {
                "synthetic",
                "observed_transaction",
                "eligible_as_training_observation",
                "eligible_for_production_training",
                "eligible_for_prospective_gate",
                "experimental_target_available",
                "large_cost_sampling_flag",
                "primary_accuracy_outcome",
            }:
                data_type = "boolean"
            elif field in {
                "job_count",
                "scope_revision_count",
                "revision_number",
                "document_version",
                "synthetic_seed",
            }:
                data_type = "integer"
            elif field in categorical_fields or field.endswith("_type"):
                data_type = "categorical_string"
            else:
                data_type = "string"
            rows.append(
                {
                    "table_name": table,
                    "field_name": field,
                    "data_type": data_type,
                    "key_field": field in key_fields,
                    "description": descriptions.get(
                        field,
                        field.replace("_", " ").capitalize() + ".",
                    ),
                    "provenance": (
                        "simulated_assumption"
                        if field
                        not in {
                            "source_prior_version",
                            "synthetic_generator_version",
                            "synthetic_generation_method",
                        }
                        else "generator_lineage"
                    ),
                    "dictionary_version": DATA_DICTIONARY_VERSION,
                }
            )
    return pd.DataFrame(rows)


def _prepare_priors(priors: pd.DataFrame) -> pd.DataFrame:
    required = {
        "amount",
        "service_category",
        "zip_code",
        "metro_area",
        "finish_tier",
        "property_complexity",
    }
    missing = required - set(priors.columns)
    if missing:
        raise ValueError(f"priors missing columns: {sorted(missing)}")
    frame = priors.copy()
    frame["amount"] = pd.to_numeric(frame["amount"], errors="raise")
    frame["zip_code"] = frame["zip_code"].astype("string").str.zfill(5)
    if (frame["amount"] <= 0).any():
        raise ValueError("prior amounts must be positive")
    return frame.reset_index(drop=True)


def _sample_project_blueprint(
    priors: pd.DataFrame,
    rng: np.random.Generator,
) -> dict[str, Any]:
    finish = str(
        rng.choice(["budget", "standard", "premium"], p=[0.28, 0.55, 0.17])
    )
    complexity = str(
        rng.choice(["simple", "typical", "complex"], p=[0.25, 0.53, 0.22])
    )
    scope_tier = str(
        rng.choice(["single_trade", "multi_trade", "major_rehab"], p=[0.45, 0.43, 0.12])
    )
    job_options = {
        "single_trade": ([1, 2], [0.80, 0.20]),
        "multi_trade": ([3, 4, 5, 6], [0.26, 0.34, 0.25, 0.15]),
        "major_rehab": ([7, 8, 10, 12, 14], [0.20, 0.24, 0.24, 0.18, 0.14]),
    }
    choices, probabilities = job_options[scope_tier]
    n_jobs = int(rng.choice(choices, p=probabilities))
    scale = {
        "single_trade": float(rng.uniform(0.75, 1.35)),
        "multi_trade": float(rng.uniform(0.95, 1.85)),
        "major_rehab": float(rng.uniform(1.65, 3.75)),
    }[scope_tier]

    location_row = priors.iloc[int(rng.integers(0, len(priors)))]
    categories = sorted(SCOPE_PROFILES)
    observed_weights = (
        priors["service_category"].value_counts().reindex(categories, fill_value=0.0)
    )
    weights = (observed_weights + 8.0).to_numpy(dtype=float)
    weights /= weights.sum()
    selected_categories = list(
        rng.choice(categories, size=n_jobs, replace=False, p=weights)
    )

    job_blueprints: list[dict[str, Any]] = []
    for category in selected_categories:
        candidates = priors.loc[
            priors["service_category"].eq(category)
            & priors["finish_tier"].eq(finish)
            & priors["property_complexity"].eq(complexity)
        ]
        if candidates.empty:
            candidates = priors.loc[priors["service_category"].eq(category)]
        row = candidates.iloc[int(rng.integers(0, len(candidates)))]
        amount = float(row["amount"]) * scale * float(rng.lognormal(0.0, 0.12))
        profile = SCOPE_PROFILES[category]
        action = str(rng.choice(profile.actions, p=profile.action_probabilities))
        quantity = _sample_quantity(profile, scale, rng)
        job_blueprints.append(
            {
                "service_category": category,
                "profile": profile,
                "work_action": action,
                "scope_quantity": quantity,
                "initial_quote_total": round(max(150.0, amount), 2),
            }
        )

    return {
        "zip_code": str(location_row["zip_code"]).zfill(5),
        "metro_area": str(location_row["metro_area"]),
        "finish_quality_tier": finish,
        "property_complexity": complexity,
        "project_scope_tier": scope_tier,
        "jobs": job_blueprints,
        "quote_total": round(
            sum(job["initial_quote_total"] for job in job_blueprints),
            2,
        ),
    }


def _sampling_design(
    quote_total: float,
    config: OperationalSyntheticConfig,
) -> tuple[str, float]:
    if quote_total >= config.jumbo_quote_threshold:
        return "jumbo_quote", config.jumbo_selection_probability
    if quote_total >= config.large_quote_threshold:
        return "large_quote", config.large_selection_probability
    return "routine_quote", config.routine_selection_probability


def _materialize_project(
    *,
    project_number: int,
    blueprint: dict[str, Any],
    sampling_stratum: str,
    selection_probability: float,
    seed: int,
    rng: np.random.Generator,
) -> dict[str, Any]:
    # Reuse a stable property identifier for every seventh project so linkage
    # logic sees repeat renovations without collapsing project identity.
    property_number = project_number - 1 if project_number % 7 == 0 else project_number
    property_id = f"SYNPROP-{property_number:08d}"
    project_id = f"SYNPROJ-{project_number:08d}"
    request_id = f"SYNREQ-{project_number:08d}"
    base_outcome = str(
        rng.choice(
            ["paid", "partially_paid", "invoice_open", "canceled"],
            p=[0.82, 0.05, 0.08, 0.05],
        )
    )
    job_outcomes = _sample_job_outcomes(
        base_outcome=base_outcome,
        job_count=len(blueprint["jobs"]),
        rng=rng,
    )
    all_canceled = all(outcome == "canceled" for outcome in job_outcomes)
    quote_date = pd.Timestamp("2024-01-01") + pd.Timedelta(
        days=int(rng.integers(0, 760))
    )
    planned_start = quote_date + pd.Timedelta(days=int(rng.integers(7, 46)))
    actual_start = planned_start + pd.Timedelta(days=int(rng.integers(-5, 21)))
    duration = int(
        np.clip(
            5
            + 4 * len(blueprint["jobs"])
            + np.log1p(blueprint["quote_total"]) * 1.8
            + rng.normal(0, 6),
            4,
            150,
        )
    )
    completion = actual_start + pd.Timedelta(days=duration)
    if all_canceled:
        actual_start = pd.NaT
        completion = pd.NaT

    project_jobs: list[dict[str, Any]] = []
    project_lines: list[dict[str, Any]] = []
    project_revisions: list[dict[str, Any]] = []
    project_documents: list[dict[str, Any]] = []
    for job_index, (job_blueprint, job_outcome) in enumerate(
        zip(blueprint["jobs"], job_outcomes, strict=True),
        start=1,
    ):
        generated = _materialize_job(
            property_id=property_id,
            project_id=project_id,
            project_number=project_number,
            job_index=job_index,
            job_blueprint=job_blueprint,
            finish_quality_tier=blueprint["finish_quality_tier"],
            project_outcome=job_outcome,
            quote_date=quote_date,
            project_start=actual_start,
            project_completion=completion,
            seed=seed,
            rng=rng,
        )
        project_jobs.append(generated["job"])
        project_lines.extend(generated["line_items"])
        project_revisions.extend(generated["scope_revisions"])
        project_documents.extend(generated["documents"])

    quote_total = _rounded_sum(
        job["initial_quote_total"] for job in project_jobs
    )
    change_total = _rounded_sum(
        job["approved_change_order_total"] for job in project_jobs
    )
    invoice_values = [
        float(job["final_invoice_total"])
        for job in project_jobs
        if job["final_invoice_total"] is not None
    ]
    invoice_total = _rounded_sum(invoice_values) if invoice_values else None
    paid_to_date = _rounded_sum(
        job["amount_paid_to_date"] for job in project_jobs
    )
    distinct_job_outcomes = {job["job_outcome_status"] for job in project_jobs}
    outcome = (
        next(iter(distinct_job_outcomes))
        if len(distinct_job_outcomes) == 1
        else "mixed"
    )
    final_paid_total = invoice_total if outcome == "paid" else None
    actual_amount = (
        final_paid_total
        if outcome == "paid"
        else invoice_total
        if outcome in {"partially_paid", "invoice_open", "mixed"}
        else None
    )
    actual_amount_type = {
        "paid": "final_paid",
        "partially_paid": "invoice_supported",
        "invoice_open": "invoice_supported",
        "canceled": "no_actual",
        "mixed": "invoice_supported",
    }[outcome]
    performed_jobs = [
        job for job in project_jobs if job["job_outcome_status"] != "canceled"
    ]
    project_actual_start = _minimum_date(
        job["actual_start_date"] for job in performed_jobs
    )
    project_completion = _maximum_date(
        job["completion_date"] for job in performed_jobs
    )
    current_invoices = [
        document
        for document in project_documents
        if document["document_type"] == "final_invoice"
        and document["document_status"] != "superseded"
    ]
    invoice_date = _maximum_date(
        document["issue_date"] for document in current_invoices
    )
    final_payments = [
        document
        for document in project_documents
        if document["document_type"] == "final_payment"
    ]
    payment_date = (
        _maximum_date(document["settled_date"] for document in final_payments)
        if outcome == "paid"
        else pd.NaT
    )
    project = {
        "synthetic_property_id": property_id,
        "synthetic_project_id": project_id,
        "estimate_request_id": request_id,
        "zip_code": blueprint["zip_code"],
        "metro_area": blueprint["metro_area"],
        "finish_quality_tier": blueprint["finish_quality_tier"],
        "property_complexity": blueprint["property_complexity"],
        "project_scope_tier": blueprint["project_scope_tier"],
        "quote_date": _date_string(quote_date),
        "planned_start_date": _date_string(planned_start),
        "actual_start_date": _date_string(project_actual_start),
        "completion_date": _date_string(project_completion),
        "final_invoice_date": _date_string(invoice_date),
        "final_payment_date": _date_string(payment_date),
        "quote_status": "canceled" if outcome == "canceled" else "accepted",
        "invoice_status": {
            "paid": "paid",
            "partially_paid": "partially_paid",
            "invoice_open": "issued_open",
            "canceled": "not_issued",
            "mixed": "mixed",
        }[outcome],
        "project_outcome_status": outcome,
        "initial_quote_total": quote_total,
        "approved_change_order_total": change_total,
        "final_invoice_total": invoice_total,
        "amount_paid_to_date": paid_to_date,
        "final_paid_total": final_paid_total,
        "actual_amount": actual_amount,
        "actual_amount_type": actual_amount_type,
        "job_count": len(project_jobs),
        "scope_revision_count": len(project_revisions),
        "sampling_frame_stratum": sampling_stratum,
        "sampling_selection_probability": selection_probability,
        "sampling_weight": round(1.0 / selection_probability, 6),
        "large_cost_sampling_flag": sampling_stratum != "routine_quote",
        "experimental_target_available": outcome == "paid",
        "synthetic_seed": seed,
        **COMMON_LABELS,
    }
    return {
        "project": project,
        "jobs": project_jobs,
        "line_items": project_lines,
        "scope_revisions": project_revisions,
        "documents": project_documents,
    }


def _materialize_job(
    *,
    property_id: str,
    project_id: str,
    project_number: int,
    job_index: int,
    job_blueprint: dict[str, Any],
    finish_quality_tier: str,
    project_outcome: str,
    quote_date: pd.Timestamp,
    project_start: pd.Timestamp | pd.NaT,
    project_completion: pd.Timestamp | pd.NaT,
    seed: int,
    rng: np.random.Generator,
) -> dict[str, Any]:
    job_id = f"SYNJOB-{project_number:08d}-{job_index:02d}"
    profile: ScopeProfile = job_blueprint["profile"]
    quote_total = float(job_blueprint["initial_quote_total"])
    n_approved = 0
    if project_outcome != "canceled":
        revision_probability = min(0.64, 0.20 + quote_total / 160_000)
        if rng.random() < revision_probability:
            n_approved = int(rng.integers(1, 4))
    rejected_revision = project_outcome != "canceled" and rng.random() < 0.10

    if n_approved:
        total_change_fraction = float(np.clip(rng.normal(0.10, 0.12), -0.12, 0.48))
        total_change = round(quote_total * total_change_fraction, 2)
    else:
        total_change = 0.0
    invoice_total = (
        None
        if project_outcome == "canceled"
        else round(max(100.0, quote_total + total_change), 2)
    )
    total_change = (
        0.0 if invoice_total is None else round(invoice_total - quote_total, 2)
    )
    if project_outcome == "paid":
        amount_paid_to_date = float(invoice_total)
        final_paid_total = float(invoice_total)
    elif project_outcome == "partially_paid":
        amount_paid_to_date = round(float(invoice_total) * rng.uniform(0.55, 0.92), 2)
        final_paid_total = None
    elif project_outcome == "invoice_open" and rng.random() < 0.35:
        amount_paid_to_date = round(float(invoice_total) * rng.uniform(0.10, 0.35), 2)
        final_paid_total = None
    else:
        amount_paid_to_date = 0.0
        final_paid_total = None

    if project_outcome == "canceled" or pd.isna(project_start):
        job_start = pd.NaT
        job_completion = pd.NaT
    else:
        project_days = max(1, int((project_completion - project_start).days))
        start_offset = int(rng.integers(0, max(1, project_days // 2 + 1)))
        remaining = max(1, project_days - start_offset)
        job_duration = int(rng.integers(1, remaining + 1))
        job_start = project_start + pd.Timedelta(days=start_offset)
        job_completion = min(
            project_completion,
            job_start + pd.Timedelta(days=job_duration),
        )

    components = ["material", "labor"]
    if job_blueprint["service_category"] in {"hvac", "roofing", "septic_sewer"}:
        components.append("equipment")
    if (
        job_blueprint["work_action"] in {"replacement", "installation"}
        and rng.random() < 0.38
    ):
        components.append("permit")

    permit_share = 0.025 if "permit" in components else 0.0
    equipment_share = 0.06 if "equipment" in components else 0.0
    labor_share = float(
        np.clip(profile.labor_share + rng.normal(0, 0.035), 0.20, 0.78)
    )
    material_share = 1.0 - permit_share - equipment_share - labor_share
    if material_share < 0.12:
        material_share = 0.12
        labor_share = 1.0 - permit_share - equipment_share - material_share
    component_shares = {
        "material": material_share,
        "labor": labor_share,
        "equipment": equipment_share,
        "permit": permit_share,
    }
    shares = [component_shares[component] for component in components]
    quote_allocations = _allocate_currency(quote_total, shares)
    invoice_allocations = (
        [None] * len(components)
        if invoice_total is None
        else _allocate_currency(float(invoice_total), shares)
    )
    paid_allocations = _allocate_payment_to_lines(
        invoice_allocations=invoice_allocations,
        amount_paid=amount_paid_to_date,
        rng=rng,
    )

    line_rows: list[dict[str, Any]] = []
    for line_index, component in enumerate(components, start=1):
        quoted_line = quote_allocations[line_index - 1]
        invoice_line = invoice_allocations[line_index - 1]
        paid_line = paid_allocations[line_index - 1]
        quoted_quantity, unit, description = _component_quantity(
            component=component,
            scope_quantity=float(job_blueprint["scope_quantity"]),
            profile=profile,
            quoted_line_total=quoted_line,
            rng=rng,
        )
        final_quantity = (
            None
            if invoice_line is None
            else round(
                max(
                    0.01,
                    quoted_quantity
                    * (invoice_line / quoted_line if quoted_line else 1.0),
                ),
                3,
            )
        )
        quoted_unit_price = round(quoted_line / quoted_quantity, 8)
        final_unit_price = (
            None
            if invoice_line is None or final_quantity is None
            else round(invoice_line / final_quantity, 8)
        )
        line_outcome = _line_outcome_status(
            job_outcome=project_outcome,
            invoice_amount=invoice_line,
            paid_amount=paid_line,
        )
        line_rows.append(
            {
                "synthetic_property_id": property_id,
                "synthetic_project_id": project_id,
                "synthetic_job_id": job_id,
                "synthetic_line_item_id": (
                    f"SYNLINE-{project_number:08d}-{job_index:02d}-{line_index:02d}"
                ),
                "service_category": job_blueprint["service_category"],
                "work_action": job_blueprint["work_action"],
                "room": profile.room,
                "building_system": profile.building_system,
                "physical_scope": profile.physical_scope,
                "finish_quality_tier": finish_quality_tier,
                "cost_component": component,
                "line_item_description": description,
                "quantity_unit": unit,
                "quoted_quantity": quoted_quantity,
                "final_quantity": final_quantity,
                "quoted_unit_price": quoted_unit_price,
                "final_invoice_unit_price": final_unit_price,
                "quoted_line_total": quoted_line,
                "approved_change_order_amount": (
                    0.0
                    if invoice_line is None
                    else round(invoice_line - quoted_line, 2)
                ),
                "final_invoice_line_total": invoice_line,
                "amount_paid_to_date": paid_line,
                "final_paid_line_total": (
                    invoice_line if project_outcome == "paid" else None
                ),
                "quote_status": (
                    "canceled" if project_outcome == "canceled" else "accepted"
                ),
                "invoice_status": {
                    "paid": "paid",
                    "partially_paid": "partially_paid",
                    "invoice_open": "issued_open",
                    "canceled": "not_issued",
                }[project_outcome],
                "line_outcome_status": line_outcome,
                "actual_start_date": _date_string(job_start),
                "completion_date": _date_string(job_completion),
                "experimental_target_available": project_outcome == "paid",
                "synthetic_seed": seed,
                **COMMON_LABELS,
            }
        )

    revision_rows = _materialize_revisions(
        property_id=property_id,
        project_id=project_id,
        job_id=job_id,
        project_number=project_number,
        job_index=job_index,
        n_approved=n_approved,
        rejected_revision=rejected_revision,
        total_change=total_change,
        line_rows=line_rows,
        profile=profile,
        job_start=job_start,
        job_completion=job_completion,
        seed=seed,
        rng=rng,
    )
    document_rows = _materialize_documents(
        property_id=property_id,
        project_id=project_id,
        job_id=job_id,
        project_number=project_number,
        job_index=job_index,
        project_outcome=project_outcome,
        quote_date=quote_date,
        job_completion=job_completion,
        quote_total=quote_total,
        invoice_total=invoice_total,
        amount_paid_to_date=amount_paid_to_date,
        revision_rows=revision_rows,
        seed=seed,
        rng=rng,
    )

    component_totals = {
        component: _rounded_sum(
            (line["final_invoice_line_total"] or 0.0)
            for line in line_rows
            if line["cost_component"] == component
        )
        for component in ALLOWED_COMPONENTS
    }
    actual_amount = (
        final_paid_total
        if project_outcome == "paid"
        else invoice_total
        if project_outcome in {"partially_paid", "invoice_open"}
        else None
    )
    job = {
        "synthetic_property_id": property_id,
        "synthetic_project_id": project_id,
        "synthetic_job_id": job_id,
        "service_category": job_blueprint["service_category"],
        "work_action": job_blueprint["work_action"],
        "room": profile.room,
        "building_system": profile.building_system,
        "physical_scope": profile.physical_scope,
        "finish_quality_tier": finish_quality_tier,
        "scope_quantity": job_blueprint["scope_quantity"],
        "scope_unit": profile.quantity_unit,
        "planned_start_date": _date_string(
            quote_date + pd.Timedelta(days=int(rng.integers(7, 46)))
        ),
        "actual_start_date": _date_string(job_start),
        "completion_date": _date_string(job_completion),
        "quote_status": "canceled" if project_outcome == "canceled" else "accepted",
        "invoice_status": {
            "paid": "paid",
            "partially_paid": "partially_paid",
            "invoice_open": "issued_open",
            "canceled": "not_issued",
        }[project_outcome],
        "job_outcome_status": project_outcome,
        "initial_quote_total": quote_total,
        "approved_change_order_total": total_change,
        "final_invoice_total": invoice_total,
        "amount_paid_to_date": amount_paid_to_date,
        "final_paid_total": final_paid_total,
        "actual_amount": actual_amount,
        "actual_amount_type": {
            "paid": "final_paid",
            "partially_paid": "invoice_supported",
            "invoice_open": "invoice_supported",
            "canceled": "no_actual",
        }[project_outcome],
        "labor_total": component_totals["labor"],
        "material_total": component_totals["material"],
        "equipment_total": component_totals["equipment"],
        "permit_total": component_totals["permit"],
        "scope_revision_count": len(revision_rows),
        "experimental_target_available": project_outcome == "paid",
        "synthetic_seed": seed,
        **COMMON_LABELS,
    }
    return {
        "job": job,
        "line_items": line_rows,
        "scope_revisions": revision_rows,
        "documents": document_rows,
    }


def _materialize_revisions(
    *,
    property_id: str,
    project_id: str,
    job_id: str,
    project_number: int,
    job_index: int,
    n_approved: int,
    rejected_revision: bool,
    total_change: float,
    line_rows: list[dict[str, Any]],
    profile: ScopeProfile,
    job_start: pd.Timestamp | pd.NaT,
    job_completion: pd.Timestamp | pd.NaT,
    seed: int,
    rng: np.random.Generator,
) -> list[dict[str, Any]]:
    if n_approved == 0 and not rejected_revision:
        return []
    approved_deltas = (
        _allocate_signed_currency(total_change, n_approved, rng)
        if n_approved
        else []
    )
    line_change = {
        row["cost_component"]: float(row["approved_change_order_amount"])
        for row in line_rows
    }
    component_order = ["labor", "material", "equipment", "permit"]
    component_matrix = _allocate_revision_components(
        revision_totals=approved_deltas,
        component_totals=[
            line_change.get(component, 0.0) for component in component_order
        ],
        rng=rng,
    )
    statuses = ["approved"] * n_approved
    if rejected_revision:
        statuses.append("rejected")
    rng.shuffle(statuses)
    date_pairs = _sequential_revision_dates(
        start=job_start,
        end=job_completion,
        count=len(statuses),
        rng=rng,
    )
    rows: list[dict[str, Any]] = []
    approved_index = 0
    prior_scope = profile.physical_scope
    for index, (status, date_pair) in enumerate(
        zip(statuses, date_pairs, strict=True),
        start=1,
    ):
        request_date, decision_date = date_pair
        if status == "approved":
            delta = approved_deltas[approved_index]
            components = component_matrix[approved_index]
            approved_index += 1
            delta_quantity = round(
                np.sign(delta)
                * max(
                    0.0,
                    abs(delta) / max(1.0, sum(abs(value) for value in approved_deltas)),
                )
                * profile.maximum_quantity
                * rng.uniform(0.02, 0.18),
                3,
            )
            revised_scope = f"{profile.physical_scope}; revision {index}"
        else:
            delta = 0.0
            components = [0.0, 0.0, 0.0, 0.0]
            delta_quantity = 0.0
            revised_scope = prior_scope
        rows.append(
            {
                "synthetic_scope_revision_id": (
                    f"SYNCO-{project_number:08d}-{job_index:02d}-{index:02d}"
                ),
                "synthetic_property_id": property_id,
                "synthetic_project_id": project_id,
                "synthetic_job_id": job_id,
                "revision_number": index,
                "revision_type": str(
                    rng.choice(["change_order", "scope_revision"], p=[0.58, 0.42])
                ),
                "revision_reason": str(rng.choice(REVISION_REASONS)),
                "requested_date": _date_string(request_date),
                "decision_date": _date_string(decision_date),
                "revision_status": status,
                "prior_physical_scope": prior_scope,
                "revised_physical_scope": revised_scope,
                "delta_quantity": delta_quantity,
                "quantity_unit": profile.quantity_unit,
                "approved_labor_delta": components[0],
                "approved_material_delta": components[1],
                "approved_equipment_delta": components[2],
                "approved_permit_delta": components[3],
                "approved_total_delta": delta,
                "synthetic": True,
                "eligible_for_production_training": False,
                "eligible_for_prospective_gate": False,
                "model_role": MODEL_ROLE,
                "source_type": SOURCE_TYPE,
                "cost_role": COST_ROLE,
                "synthetic_generator_version": GENERATOR_VERSION,
                "synthetic_seed": seed,
            }
        )
        if status == "approved":
            prior_scope = revised_scope
    return rows


def _materialize_documents(
    *,
    property_id: str,
    project_id: str,
    job_id: str,
    project_number: int,
    job_index: int,
    project_outcome: str,
    quote_date: pd.Timestamp,
    job_completion: pd.Timestamp | pd.NaT,
    quote_total: float,
    invoice_total: float | None,
    amount_paid_to_date: float,
    revision_rows: list[dict[str, Any]],
    seed: int,
    rng: np.random.Generator,
) -> list[dict[str, Any]]:
    base_id = f"{project_number:08d}-{job_index:02d}"
    quote_id = f"SYNDOC-{base_id}-Q01"
    quote_family_id = f"SYNDOCFAM-{base_id}-Q"
    common = {
        "synthetic_property_id": property_id,
        "synthetic_project_id": project_id,
        "synthetic_job_id": job_id,
        "synthetic": True,
        "eligible_for_production_training": False,
        "eligible_for_prospective_gate": False,
        "model_role": MODEL_ROLE,
        "source_type": SOURCE_TYPE,
        "cost_role": COST_ROLE,
        "synthetic_generator_version": GENERATOR_VERSION,
        "synthetic_seed": seed,
    }
    approved_revisions = [
        row for row in revision_rows if row["revision_status"] == "approved"
    ]
    has_revised_quote = (
        project_outcome != "canceled"
        and bool(approved_revisions)
        and rng.random() < 0.70
    )
    rows = [
        {
            "synthetic_document_id": quote_id,
            "document_family_id": quote_family_id,
            "document_type": "quote",
            "document_status": (
                "canceled"
                if project_outcome == "canceled"
                else "superseded"
                if has_revised_quote
                else "accepted"
            ),
            "document_version": 1,
            "issue_date": _date_string(quote_date),
            "due_date": None,
            "settled_date": None,
            "document_amount": quote_total,
            "cumulative_paid_amount": None,
            "amount_type": "quoted_estimate",
            "origin_quote_id": quote_id,
            "references_document_id": None,
            "supersedes_document_id": None,
            "primary_accuracy_outcome": False,
            **common,
        }
    ]
    current_quote_id = quote_id
    if has_revised_quote:
        latest_decision = max(
            pd.Timestamp(row["decision_date"]) for row in approved_revisions
        )
        current_quote_id = f"SYNDOC-{base_id}-Q02"
        rows.append(
            {
                "synthetic_document_id": current_quote_id,
                "document_family_id": quote_family_id,
                "document_type": "quote",
                "document_status": "accepted",
                "document_version": 2,
                "issue_date": _date_string(latest_decision),
                "due_date": None,
                "settled_date": None,
                "document_amount": invoice_total,
                "cumulative_paid_amount": None,
                "amount_type": "revised_quoted_estimate",
                "origin_quote_id": quote_id,
                "references_document_id": quote_id,
                "supersedes_document_id": quote_id,
                "primary_accuracy_outcome": False,
                **common,
            }
        )
    if invoice_total is None:
        return rows
    invoice_issue = job_completion + pd.Timedelta(days=int(rng.integers(1, 8)))
    invoice_id = f"SYNDOC-{base_id}-I01"
    invoice_family_id = f"SYNDOCFAM-{base_id}-I"
    has_invoice_correction = rng.random() < 0.12
    rows.append(
        {
            "synthetic_document_id": invoice_id,
            "document_family_id": invoice_family_id,
            "document_type": "final_invoice",
            "document_status": (
                "superseded"
                if has_invoice_correction
                else {
                    "paid": "paid",
                    "partially_paid": "partially_paid",
                    "invoice_open": "issued_open",
                }[project_outcome]
            ),
            "document_version": 1,
            "issue_date": _date_string(invoice_issue),
            "due_date": _date_string(invoice_issue + pd.Timedelta(days=30)),
            "settled_date": None,
            "document_amount": (
                round(
                    max(1.0, invoice_total * float(rng.normal(1.0, 0.025))),
                    2,
                )
                if has_invoice_correction
                else invoice_total
            ),
            "cumulative_paid_amount": None,
            "amount_type": "invoice_supported",
            "origin_quote_id": quote_id,
            "references_document_id": current_quote_id,
            "supersedes_document_id": None,
            "primary_accuracy_outcome": False,
            **common,
        }
    )
    current_invoice_id = invoice_id
    if has_invoice_correction:
        current_invoice_id = f"SYNDOC-{base_id}-I02"
        invoice_issue = invoice_issue + pd.Timedelta(days=int(rng.integers(0, 3)))
        rows.append(
            {
                "synthetic_document_id": current_invoice_id,
                "document_family_id": invoice_family_id,
                "document_type": "final_invoice",
                "document_status": {
                    "paid": "paid",
                    "partially_paid": "partially_paid",
                    "invoice_open": "issued_open",
                }[project_outcome],
                "document_version": 2,
                "issue_date": _date_string(invoice_issue),
                "due_date": _date_string(invoice_issue + pd.Timedelta(days=30)),
                "settled_date": None,
                "document_amount": invoice_total,
                "cumulative_paid_amount": None,
                "amount_type": "invoice_supported",
                "origin_quote_id": quote_id,
                "references_document_id": current_quote_id,
                "supersedes_document_id": invoice_id,
                "primary_accuracy_outcome": False,
                **common,
            }
        )
    if amount_paid_to_date <= 0:
        return rows

    if project_outcome == "paid":
        payment_count = int(rng.choice([1, 2, 3], p=[0.20, 0.55, 0.25]))
    else:
        payment_count = int(rng.choice([1, 2], p=[0.65, 0.35]))
    payment_amounts = _allocate_signed_currency(
        amount_paid_to_date,
        payment_count,
        rng,
    )
    settlement_offsets = sorted(
        int(value)
        for value in rng.integers(3, 31, size=payment_count)
    )
    cumulative_paid = 0.0
    final_settlement_date: pd.Timestamp | None = None
    for payment_index, (payment_amount, day_offset) in enumerate(
        zip(payment_amounts, settlement_offsets, strict=True),
        start=1,
    ):
        is_final_payment = (
            project_outcome == "paid" and payment_index == payment_count
        )
        settlement_date = invoice_issue + pd.Timedelta(days=day_offset)
        cumulative_paid = round(cumulative_paid + payment_amount, 2)
        if is_final_payment:
            final_settlement_date = settlement_date
        rows.append(
            {
                "synthetic_document_id": (
                    f"SYNDOC-{base_id}-P{payment_index:02d}"
                ),
                "document_family_id": (
                    f"SYNDOCFAM-{base_id}-P{payment_index:02d}"
                ),
                "document_type": (
                    "final_payment" if is_final_payment else "progress_payment"
                ),
                "document_status": (
                    "settled_final" if is_final_payment else "posted"
                ),
                "document_version": 1,
                "issue_date": _date_string(settlement_date),
                "due_date": None,
                "settled_date": _date_string(settlement_date),
                "document_amount": payment_amount,
                "cumulative_paid_amount": cumulative_paid,
                "amount_type": "payment_event",
                "origin_quote_id": quote_id,
                "references_document_id": current_invoice_id,
                "supersedes_document_id": None,
                "primary_accuracy_outcome": is_final_payment,
                **common,
            }
        )
    if final_settlement_date is not None:
        for row in rows:
            if row["synthetic_document_id"] == current_invoice_id:
                row["settled_date"] = _date_string(final_settlement_date)
                break
    return rows


def _component_quantity(
    *,
    component: str,
    scope_quantity: float,
    profile: ScopeProfile,
    quoted_line_total: float,
    rng: np.random.Generator,
) -> tuple[float, str, str]:
    if component == "material":
        return (
            round(max(0.01, scope_quantity), 3),
            profile.quantity_unit,
            profile.material_description,
        )
    if component == "labor":
        hourly_rate = float(rng.uniform(42.0, 96.0))
        return (
            round(max(1.0, quoted_line_total / hourly_rate), 3),
            "hour",
            profile.labor_description,
        )
    if component == "equipment":
        return (
            round(max(1.0, quoted_line_total / rng.uniform(250.0, 900.0)), 3),
            "day",
            "specialty equipment allowance",
        )
    return (1.0, "each", "permit and inspection allowance")


def _sample_quantity(
    profile: ScopeProfile,
    scale: float,
    rng: np.random.Generator,
) -> float:
    low = np.log(max(0.01, profile.minimum_quantity))
    high = np.log(max(profile.minimum_quantity + 0.01, profile.maximum_quantity))
    quantity = np.exp(rng.uniform(low, high)) * np.sqrt(scale)
    if profile.quantity_unit in {"each", "job", "square"}:
        return float(max(1, round(quantity)))
    return round(float(quantity), 2)


def _allocate_currency(total: float, shares: list[float]) -> list[float]:
    if not shares:
        return []
    normalized = np.asarray(shares, dtype=float)
    normalized = normalized / normalized.sum()
    allocations: list[float] = []
    remaining = round(float(total), 2)
    for index, share in enumerate(normalized):
        if index == len(normalized) - 1:
            value = remaining
        else:
            value = round(float(total) * float(share), 2)
            remaining = round(remaining - value, 2)
        allocations.append(value)
    return allocations


def _allocate_signed_currency(
    total: float,
    count: int,
    rng: np.random.Generator,
) -> list[float]:
    if count <= 0:
        return []
    shares = rng.dirichlet(np.ones(count))
    sign = -1.0 if total < 0 else 1.0
    allocations = _allocate_currency(abs(total), list(shares))
    return [round(sign * value, 2) for value in allocations]


def _allocate_payment_to_lines(
    *,
    invoice_allocations: list[float | None],
    amount_paid: float,
    rng: np.random.Generator,
) -> list[float]:
    """Allocate paid cents across lines without creating rounding drift."""
    result = [0.0] * len(invoice_allocations)
    remaining = int(round(float(amount_paid) * 100))
    if remaining <= 0:
        return result
    order = list(range(len(invoice_allocations)))
    rng.shuffle(order)
    for index in order:
        invoice_cents = int(round(float(invoice_allocations[index] or 0.0) * 100))
        paid_cents = min(remaining, invoice_cents)
        result[index] = paid_cents / 100.0
        remaining -= paid_cents
        if remaining == 0:
            break
    if remaining:
        raise ValueError("paid amount exceeds invoiced line total")
    return result


def _line_outcome_status(
    *,
    job_outcome: str,
    invoice_amount: float | None,
    paid_amount: float,
) -> str:
    """Derive line status from its own invoice and payment evidence."""
    if job_outcome == "canceled" or invoice_amount is None:
        return "canceled"
    if paid_amount >= float(invoice_amount) - 0.01:
        return "paid"
    if paid_amount > 0:
        return "partially_paid"
    return "invoice_open"


def _allocate_revision_components(
    *,
    revision_totals: list[float],
    component_totals: list[float],
    rng: np.random.Generator,
) -> list[list[float]]:
    """Build an exact-cent matrix with revision and component margins."""
    if not revision_totals:
        return []
    row_cents = [int(round(value * 100)) for value in revision_totals]
    column_cents = [int(round(value * 100)) for value in component_totals]
    if sum(row_cents) != sum(column_cents):
        raise ValueError("revision and component totals do not share an exact margin")
    total_cents = sum(row_cents)
    if total_cents == 0:
        return [[0.0] * len(component_totals) for _ in revision_totals]
    sign = 1 if total_cents > 0 else -1
    if any(value * sign < 0 for value in row_cents + column_cents):
        raise ValueError("mixed-sign revision margins require an explicit allocator")

    row_remaining = [abs(value) for value in row_cents]
    column_remaining = [abs(value) for value in column_cents]
    matrix = [[0] * len(column_cents) for _ in row_cents]
    component_order = list(range(len(column_cents)))
    rng.shuffle(component_order)
    for row_index in range(len(row_cents)):
        for column_index in component_order:
            cents = min(row_remaining[row_index], column_remaining[column_index])
            matrix[row_index][column_index] += cents
            row_remaining[row_index] -= cents
            column_remaining[column_index] -= cents
            if row_remaining[row_index] == 0:
                break
    if any(row_remaining) or any(column_remaining):
        raise ValueError("revision component allocation failed to exhaust margins")
    return [
        [sign * cents / 100.0 for cents in row]
        for row in matrix
    ]


def _sequential_revision_dates(
    *,
    start: pd.Timestamp | pd.NaT,
    end: pd.Timestamp | pd.NaT,
    count: int,
    rng: np.random.Generator,
) -> list[tuple[pd.Timestamp | pd.NaT, pd.Timestamp | pd.NaT]]:
    """Return request/decision pairs ordered within one job lifecycle."""
    if count <= 0:
        return []
    if pd.isna(start) or pd.isna(end):
        return [(pd.NaT, pd.NaT)] * count
    day_count = max(0, int((end - start).days))
    offsets = sorted(
        int(value) for value in rng.integers(0, day_count + 1, size=2 * count)
    )
    return [
        (
            start + pd.Timedelta(days=offsets[index * 2]),
            start + pd.Timedelta(days=offsets[index * 2 + 1]),
        )
        for index in range(count)
    ]


def _sample_job_outcomes(
    *,
    base_outcome: str,
    job_count: int,
    rng: np.random.Generator,
) -> list[str]:
    """Create realistic mixed-state projects while preserving a dominant state."""
    outcomes = [base_outcome] * job_count
    if job_count < 2 or rng.random() >= 0.30:
        return outcomes
    alternatives = {
        "paid": ["partially_paid", "invoice_open", "canceled"],
        "partially_paid": ["paid", "invoice_open", "canceled"],
        "invoice_open": ["paid", "partially_paid", "canceled"],
        "canceled": ["paid", "invoice_open"],
    }[base_outcome]
    outcomes[int(rng.integers(0, job_count))] = str(rng.choice(alternatives))
    return outcomes


def _minimum_date(values: Any) -> pd.Timestamp | pd.NaT:
    parsed = [
        pd.Timestamp(value)
        for value in values
        if value is not None and not pd.isna(value)
    ]
    return min(parsed) if parsed else pd.NaT


def _maximum_date(values: Any) -> pd.Timestamp | pd.NaT:
    parsed = [
        pd.Timestamp(value)
        for value in values
        if value is not None and not pd.isna(value)
    ]
    return max(parsed) if parsed else pd.NaT


def _weighted_quantile(
    *,
    values: np.ndarray,
    weights: np.ndarray,
    quantile: float,
) -> float:
    """Return a deterministic weighted empirical quantile."""
    if len(values) == 0 or len(values) != len(weights):
        raise ValueError("weighted quantile requires equal non-empty arrays")
    if not 0 <= quantile <= 1 or (weights <= 0).any():
        raise ValueError("weighted quantile inputs are invalid")
    order = np.argsort(values, kind="mergesort")
    ordered_values = values[order]
    cumulative = np.cumsum(weights[order])
    cutoff = quantile * cumulative[-1]
    index = min(int(np.searchsorted(cumulative, cutoff, side="left")), len(values) - 1)
    return float(ordered_values[index])


def _random_date_between(
    start: pd.Timestamp | pd.NaT,
    end: pd.Timestamp | pd.NaT,
    rng: np.random.Generator,
) -> pd.Timestamp | pd.NaT:
    if pd.isna(start) or pd.isna(end):
        return pd.NaT
    days = max(0, int((end - start).days))
    return start + pd.Timedelta(days=int(rng.integers(0, days + 1)))


def _date_string(value: pd.Timestamp | pd.NaT | None) -> str | None:
    if value is None or pd.isna(value):
        return None
    return pd.Timestamp(value).date().isoformat()


def _rounded_sum(values: Any) -> float:
    return round(float(sum(float(value or 0.0) for value in values)), 2)


def _as_bool(value: Any) -> bool:
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    return str(value).strip().lower() in {"true", "1", "yes"}


def _require_columns(frame: pd.DataFrame, columns: list[str], name: str) -> None:
    missing = set(columns) - set(frame.columns)
    if missing:
        raise ValueError(f"{name} missing columns: {sorted(missing)}")


def _assert_money_reconciles(
    *,
    child: pd.DataFrame,
    parent: pd.DataFrame,
    group_key: str,
    parent_key: str,
    columns: tuple[str, ...],
    label: str,
) -> None:
    for column in columns:
        child_values = pd.to_numeric(child[column], errors="coerce").fillna(0.0)
        grouped = child.assign(_value=child_values).groupby(group_key)["_value"].sum()
        expected = (
            parent.set_index(parent_key)[column]
            .pipe(pd.to_numeric, errors="coerce")
            .fillna(0.0)
        )
        grouped = grouped.reindex(expected.index, fill_value=0.0)
        if not np.allclose(grouped.to_numpy(), expected.to_numpy(), atol=0.02):
            raise ValueError(f"{label} failed for {column}")


def _validate_dates(
    projects: pd.DataFrame,
    jobs: pd.DataFrame,
    revisions: pd.DataFrame,
    documents: pd.DataFrame,
) -> None:
    project_dates = projects.copy()
    for column in (
        "quote_date",
        "planned_start_date",
        "actual_start_date",
        "completion_date",
        "final_invoice_date",
        "final_payment_date",
    ):
        project_dates[column] = pd.to_datetime(project_dates[column], errors="coerce")
    performed = ~project_dates["project_outcome_status"].eq("canceled")
    if not (
        project_dates.loc[performed, "quote_date"]
        <= project_dates.loc[performed, "actual_start_date"]
    ).all():
        raise ValueError("quote date must not follow actual start")
    if not (
        project_dates.loc[performed, "actual_start_date"]
        <= project_dates.loc[performed, "completion_date"]
    ).all():
        raise ValueError("actual start must not follow completion")
    if not (
        project_dates.loc[performed, "completion_date"]
        <= project_dates.loc[performed, "final_invoice_date"]
    ).all():
        raise ValueError("completion must not follow invoice")
    has_payment = project_dates["final_payment_date"].notna()
    if not (
        project_dates.loc[has_payment, "final_invoice_date"]
        <= project_dates.loc[has_payment, "final_payment_date"]
    ).all():
        raise ValueError("project invoice must not follow final payment")

    job_dates = jobs.copy()
    for column in ("actual_start_date", "completion_date"):
        job_dates[column] = pd.to_datetime(job_dates[column], errors="coerce")
    performed_jobs = ~job_dates["job_outcome_status"].eq("canceled")
    if not (
        job_dates.loc[performed_jobs, "actual_start_date"]
        <= job_dates.loc[performed_jobs, "completion_date"]
    ).all():
        raise ValueError("job dates are out of order")

    if not revisions.empty:
        ordered = revisions.sort_values(
            ["synthetic_job_id", "revision_number"]
        ).copy()
        ordered["requested_date"] = pd.to_datetime(
            ordered["requested_date"], errors="coerce"
        )
        ordered["decision_date"] = pd.to_datetime(
            ordered["decision_date"], errors="coerce"
        )
        lifecycle = job_dates.set_index("synthetic_job_id")[
            ["actual_start_date", "completion_date"]
        ]
        ordered = ordered.join(lifecycle, on="synthetic_job_id")
        if ordered[["requested_date", "decision_date"]].isna().any(axis=None):
            raise ValueError("revisions require request and decision dates")
        if not (ordered["requested_date"] <= ordered["decision_date"]).all():
            raise ValueError("revision request date must not follow decision")
        if not (
            ordered["actual_start_date"] <= ordered["requested_date"]
        ).all():
            raise ValueError("revision request must not precede job start")
        if not (
            ordered["decision_date"] <= ordered["completion_date"]
        ).all():
            raise ValueError("revision decision must not follow job completion")
        previous_decision = ordered.groupby("synthetic_job_id")[
            "decision_date"
        ].shift()
        if not (
            ordered.loc[previous_decision.notna(), "requested_date"]
            >= previous_decision.dropna()
        ).all():
            raise ValueError("revision sequence is not chronological")
        expected_numbers = ordered.groupby("synthetic_job_id").cumcount() + 1
        if not ordered["revision_number"].reset_index(drop=True).eq(
            expected_numbers.reset_index(drop=True)
        ).all():
            raise ValueError("revision numbers must be consecutive")

    current_invoice_docs = documents[
        documents["document_type"].eq("final_invoice")
        & ~documents["document_status"].eq("superseded")
    ].copy()
    if not current_invoice_docs.empty:
        issue = pd.to_datetime(current_invoice_docs["issue_date"], errors="coerce")
        if issue.isna().any():
            raise ValueError("final invoices require issue dates")
        current_invoice_docs["issue_date"] = issue
        completion_by_job = job_dates.set_index("synthetic_job_id")["completion_date"]
        current_invoice_docs = current_invoice_docs.join(
            completion_by_job,
            on="synthetic_job_id",
        )
        if not (
            current_invoice_docs["completion_date"]
            <= current_invoice_docs["issue_date"]
        ).all():
            raise ValueError("job completion must not follow final invoice")
        if not revisions.empty:
            approved = revisions.loc[
                revisions["revision_status"].eq("approved"),
                ["synthetic_job_id", "decision_date"],
            ].copy()
            approved["decision_date"] = pd.to_datetime(
                approved["decision_date"], errors="coerce"
            )
            invoice_by_job = current_invoice_docs.set_index("synthetic_job_id")[
                "issue_date"
            ]
            approved = approved.join(invoice_by_job, on="synthetic_job_id")
            if approved["issue_date"].isna().any() or not (
                approved["decision_date"] <= approved["issue_date"]
            ).all():
                raise ValueError("approved change must precede final invoice")


def _validate_documents(
    projects: pd.DataFrame,
    jobs: pd.DataFrame,
    documents: pd.DataFrame,
) -> None:
    quote_docs = documents.loc[documents["document_type"].eq("quote")]
    if quote_docs["synthetic_job_id"].nunique() != len(jobs):
        raise ValueError("every job requires quote lineage")
    current_quotes = quote_docs.loc[~quote_docs["document_status"].eq("superseded")]
    if not current_quotes.groupby("synthetic_job_id").size().eq(1).all():
        raise ValueError("every job requires one current quote")

    invoice_docs = documents.loc[documents["document_type"].eq("final_invoice")]
    current_invoices = invoice_docs.loc[
        ~invoice_docs["document_status"].eq("superseded")
    ]
    expected_invoice_jobs = set(
        jobs.loc[~jobs["job_outcome_status"].eq("canceled"), "synthetic_job_id"]
    )
    if set(current_invoices["synthetic_job_id"]) != expected_invoice_jobs:
        raise ValueError("final-invoice documents do not match performed jobs")
    if not current_invoices.groupby("synthetic_job_id").size().eq(1).all():
        raise ValueError("performed jobs require one current final invoice")

    payments = documents.loc[documents["document_type"].eq("final_payment")]
    expected_paid_jobs = set(
        jobs.loc[jobs["job_outcome_status"].eq("paid"), "synthetic_job_id"]
    )
    if set(payments["synthetic_job_id"]) != expected_paid_jobs:
        raise ValueError("final-payment documents do not match paid jobs")
    if not payments["primary_accuracy_outcome"].map(_as_bool).all():
        raise ValueError("final payments must be primary accuracy outcomes")
    nonpayments = ~documents["document_type"].eq("final_payment")
    if documents.loc[nonpayments, "primary_accuracy_outcome"].map(_as_bool).any():
        raise ValueError("only final payments may be primary accuracy outcomes")

    invoice_amounts = current_invoices.set_index("synthetic_job_id")["document_amount"]
    expected = jobs.set_index("synthetic_job_id")["final_invoice_total"].dropna()
    if not np.allclose(
        pd.to_numeric(invoice_amounts.reindex(expected.index)),
        pd.to_numeric(expected),
        atol=0.02,
    ):
        raise ValueError("invoice documents do not reconcile to job invoices")

    payment_events = documents.loc[
        documents["document_type"].isin({"progress_payment", "final_payment"})
    ]
    event_amounts = (
        payment_events.assign(
            _amount=pd.to_numeric(payment_events["document_amount"], errors="raise")
        )
        .groupby("synthetic_job_id")["_amount"]
        .sum()
    )
    expected_paid = jobs.set_index("synthetic_job_id")["amount_paid_to_date"].fillna(0.0)
    event_amounts = event_amounts.reindex(expected_paid.index, fill_value=0.0)
    if not np.allclose(event_amounts, expected_paid, atol=0.001):
        raise ValueError("payment events do not reconcile to jobs")

    document_ids = set(documents["synthetic_document_id"])
    quote_ids = set(quote_docs["synthetic_document_id"])
    for field in (
        "origin_quote_id",
        "references_document_id",
        "supersedes_document_id",
    ):
        populated = set(documents[field].dropna())
        if field == "origin_quote_id":
            if not populated <= quote_ids:
                raise ValueError("origin_quote_id must reference a quote")
        elif not populated <= document_ids:
            raise ValueError(f"{field} contains an unknown document")

    indexed = documents.set_index("synthetic_document_id")
    superseding = documents.loc[documents["supersedes_document_id"].notna()]
    for row in superseding.itertuples(index=False):
        prior = indexed.loc[row.supersedes_document_id]
        if (
            prior["document_type"] != row.document_type
            or prior["document_family_id"] != row.document_family_id
            or int(prior["document_version"]) >= int(row.document_version)
        ):
            raise ValueError("supersedes must remain in one versioned document family")
    if documents.groupby(
        ["synthetic_job_id", "document_family_id", "document_version"]
    ).size().gt(1).any():
        raise ValueError("document versions must be unique within a family")


def _build_manifest(
    *,
    config: OperationalSyntheticConfig,
    project_frame: pd.DataFrame,
    job_frame: pd.DataFrame,
    line_frame: pd.DataFrame,
    revision_frame: pd.DataFrame,
    document_frame: pd.DataFrame,
    candidate_counts: Counter[str],
    selected_counts: Counter[str],
    candidate_number: int,
    checks: dict[str, Any],
) -> dict[str, Any]:
    candidate_total = sum(candidate_counts.values())
    selected_total = sum(selected_counts.values())
    candidate_large = (
        candidate_counts["large_quote"] + candidate_counts["jumbo_quote"]
    )
    selected_large = (
        selected_counts["large_quote"] + selected_counts["jumbo_quote"]
    )
    invoice_mask = project_frame["final_invoice_total"].notna()
    selected_invoice_p95 = float(
        pd.to_numeric(
            project_frame.loc[invoice_mask, "final_invoice_total"]
        ).quantile(0.95)
    )
    weighted_invoice_p95 = _weighted_quantile(
        values=pd.to_numeric(
            project_frame.loc[invoice_mask, "final_invoice_total"]
        ).to_numpy(dtype=float),
        weights=pd.to_numeric(
            project_frame.loc[invoice_mask, "sampling_weight"]
        ).to_numpy(dtype=float),
        quantile=0.95,
    )
    return {
        "generator_version": GENERATOR_VERSION,
        "data_dictionary_version": DATA_DICTIONARY_VERSION,
        "generation_method": GENERATION_METHOD,
        "generated_on": "2026-07-27",
        "configuration": asdict(config),
        "model_role": MODEL_ROLE,
        "source_type": SOURCE_TYPE,
        "cost_role": COST_ROLE,
        "source_prior_version": "florida_synthetic_rehab_v3",
        "observed_transaction": False,
        "eligible_as_training_observation": False,
        "eligible_for_production_training": False,
        "eligible_for_prospective_gate": False,
        "scientific_boundary": (
            "Operational fields are simulation assumptions. Use for schema, "
            "pipeline, and explicitly synthetic training-arm research only."
        ),
        "outcome_precedence": ["final_paid", "invoice_supported", "no_actual"],
        "sampling_design": (
            "Accept/reject sample by initial quoted project total; inverse "
            "probability weights are supplied. No paid outcome enters selection."
        ),
        "cost_distribution_summary": {
            "selected_sample_final_invoice_p95": round(selected_invoice_p95, 2),
            "inverse_probability_weighted_candidate_final_invoice_p95": round(
                weighted_invoice_p95,
                2,
            ),
            "selected_sample_label": (
                "Enriched selected sample; intentionally oversamples large quotes."
            ),
            "weighted_candidate_label": (
                "Approximate candidate-population P95 using inverse selection weights."
            ),
        },
        "candidate_projects_evaluated": candidate_number,
        "candidate_stratum_counts": dict(sorted(candidate_counts.items())),
        "selected_stratum_counts": dict(sorted(selected_counts.items())),
        "candidate_large_quote_share": (
            candidate_large / candidate_total if candidate_total else 0.0
        ),
        "selected_large_quote_share": (
            selected_large / selected_total if selected_total else 0.0
        ),
        "table_rows": {
            "projects": len(project_frame),
            "jobs": len(job_frame),
            "line_items": len(line_frame),
            "scope_revisions": len(revision_frame),
            "documents": len(document_frame),
        },
        "schema_versions": {
            "projects": GENERATOR_VERSION,
            "jobs": GENERATOR_VERSION,
            "line_items": GENERATOR_VERSION,
            "scope_revisions": GENERATOR_VERSION,
            "documents": GENERATOR_VERSION,
            "data_dictionary": DATA_DICTIONARY_VERSION,
        },
        "unique_property_count": int(
            project_frame["synthetic_property_id"].nunique()
        ),
        "mixed_project_count": int(
            project_frame["project_outcome_status"].eq("mixed").sum()
        ),
        "mixed_line_status_job_count": int(
            line_frame.groupby("synthetic_job_id")["line_outcome_status"]
            .nunique()
            .gt(1)
            .sum()
        ),
        "jobs_with_multiple_payment_events": int(
            document_frame.loc[
                document_frame["document_type"].isin(
                    {"progress_payment", "final_payment"}
                )
            ]
            .groupby("synthetic_job_id")
            .size()
            .gt(1)
            .sum()
        ),
        "versioned_document_family_count": int(
            document_frame.groupby("document_family_id")["document_version"]
            .max()
            .gt(1)
            .sum()
        ),
        "outcome_counts": project_frame["project_outcome_status"]
        .value_counts()
        .sort_index()
        .to_dict(),
        "action_counts": job_frame["work_action"]
        .value_counts()
        .sort_index()
        .to_dict(),
        "component_counts": line_frame["cost_component"]
        .value_counts()
        .sort_index()
        .to_dict(),
        "fully_paid_project_count": int(
            project_frame["project_outcome_status"].eq("paid").sum()
        ),
        "fully_paid_project_rate": float(
            project_frame["project_outcome_status"].eq("paid").mean()
        ),
        "validation": checks,
    }
