"""Controlled provenance vocabulary for external data sources.

Central modeling principle (do not weaken):

    Scope is the primary pricing signal. Property context is the secondary
    signal. Geography is a trim-level adjustment, not the pricing foundation.

This module encodes the ``source_type x cost_role`` provenance model as
controlled enums and exposes conservative guardrails. Its single most important
job is to make it *structurally impossible* to accidentally treat benchmark,
index, parcel, taxonomy, or market-context data as observed cost truth. No
free-text cost-role strings should be used in source-catalog code — use these
enums.

See ``docs/external_data_source_strategy.md`` and
``docs/adr/0008-scope-first-external-source-strategy.md``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import Any


class SourceType(StrEnum):
    """What *kind* of artifact a source is (its production process)."""

    RECEIPT_TRANSACTION = "receipt_transaction"
    ADMINISTRATIVE_PERMIT_RECORD = "administrative_permit_record"
    PROCUREMENT_PROGRAM_RECORD = "procurement_program_record"
    ADMINISTRATIVE_ASSESSMENT_RECORD = "administrative_assessment_record"
    STATISTICAL_BENCHMARK = "statistical_benchmark"
    STATISTICAL_INDEX = "statistical_index"
    STATISTICAL_METHODOLOGY_REFERENCE = "statistical_methodology_reference"
    TAXONOMY_SCHEMA_REFERENCE = "taxonomy_schema_reference"
    BENCHMARK_COST_GUIDE = "benchmark_cost_guide"
    MARKET_CONTEXT_SERIES = "market_context_series"
    THIRD_PARTY_AGGREGATOR = "third_party_aggregator"
    MANUAL_RESEARCH_RECORD = "manual_research_record"


class CostRole(StrEnum):
    """The *statistical role* a source may play in the cost model.

    This is the load-bearing field: training eligibility and every guardrail key
    off ``CostRole``, never off ``SourceType``.
    """

    OBSERVED_LINE_ITEM_COST = "observed_line_item_cost"
    OBSERVED_PROJECT_COST = "observed_project_cost"
    DECLARED_PROJECT_COST = "declared_project_cost"
    WEAK_OBSERVED_PROJECT_COST = "weak_observed_project_cost"
    PROPERTY_CONTEXT_FEATURE = "property_context_feature"
    LABOR_INPUT_PRICE = "labor_input_price"
    MATERIAL_INPUT_PRICE = "material_input_price"
    TEMPORAL_PRICE_ADJUSTMENT_FACTOR = "temporal_price_adjustment_factor"
    DECOMPOSITION_TEMPLATE = "decomposition_template"
    TAXONOMY_REFERENCE = "taxonomy_reference"
    BENCHMARK_PRIOR = "benchmark_prior"
    MARKET_CONTEXT_COVARIATE_TRIM = "market_context_covariate_trim"
    CROSS_CHECK_ONLY = "cross_check_only"
    NOT_COST_DATA = "not_cost_data"


class IngestionWave(StrEnum):
    """When a source is scheduled for integration."""

    WAVE_1 = "wave_1"
    WAVE_2 = "wave_2"
    WAVE_3 = "wave_3"
    DEFERRED = "deferred"
    REJECTED = "rejected"
    ALREADY_INTEGRATED = "already_integrated"


class TrainingEligibility(StrEnum):
    """How (if at all) a source may participate in model training."""

    ELIGIBLE_OBSERVATION = "eligible_observation"
    ELIGIBLE_AFTER_DEBIASING = "eligible_after_debiasing"
    ELIGIBLE_FEATURE_ONLY = "eligible_feature_only"
    ELIGIBLE_BENCHMARK_ONLY = "eligible_benchmark_only"
    ELIGIBLE_TRIM_ONLY = "eligible_trim_only"
    NOT_TRAINING_ELIGIBLE = "not_training_eligible"


# -- role groupings (single source of truth for the guardrails) ------------

#: Roles that are direct, observed cost truth and may be training targets.
OBSERVED_COST_ROLES: frozenset[CostRole] = frozenset(
    {CostRole.OBSERVED_LINE_ITEM_COST, CostRole.OBSERVED_PROJECT_COST}
)

#: Observed-but-biased roles that may only become targets after debiasing.
DEBIASABLE_TARGET_ROLES: frozenset[CostRole] = frozenset(
    {CostRole.DECLARED_PROJECT_COST, CostRole.WEAK_OBSERVED_PROJECT_COST}
)

#: Roles that may enter the feature matrix ``X`` (never the target ``y``).
FEATURE_MATRIX_ROLES: frozenset[CostRole] = frozenset(
    {
        CostRole.PROPERTY_CONTEXT_FEATURE,
        CostRole.LABOR_INPUT_PRICE,
        CostRole.MATERIAL_INPUT_PRICE,
        CostRole.TEMPORAL_PRICE_ADJUSTMENT_FACTOR,
        CostRole.MARKET_CONTEXT_COVARIATE_TRIM,
    }
)

#: Roles that must never be used as observed training targets, under any flag.
NON_TARGET_ROLES: frozenset[CostRole] = frozenset(
    {
        CostRole.PROPERTY_CONTEXT_FEATURE,
        CostRole.LABOR_INPUT_PRICE,
        CostRole.MATERIAL_INPUT_PRICE,
        CostRole.TEMPORAL_PRICE_ADJUSTMENT_FACTOR,
        CostRole.DECOMPOSITION_TEMPLATE,
        CostRole.TAXONOMY_REFERENCE,
        CostRole.BENCHMARK_PRIOR,
        CostRole.MARKET_CONTEXT_COVARIATE_TRIM,
        CostRole.CROSS_CHECK_ONLY,
        CostRole.NOT_COST_DATA,
    }
)


# -- eligibility inference --------------------------------------------------
_BASE_ELIGIBILITY: dict[CostRole, TrainingEligibility] = {
    CostRole.OBSERVED_LINE_ITEM_COST: TrainingEligibility.ELIGIBLE_OBSERVATION,
    CostRole.OBSERVED_PROJECT_COST: TrainingEligibility.ELIGIBLE_OBSERVATION,
    CostRole.DECLARED_PROJECT_COST: TrainingEligibility.ELIGIBLE_AFTER_DEBIASING,
    CostRole.WEAK_OBSERVED_PROJECT_COST: TrainingEligibility.ELIGIBLE_AFTER_DEBIASING,
    CostRole.PROPERTY_CONTEXT_FEATURE: TrainingEligibility.ELIGIBLE_FEATURE_ONLY,
    CostRole.LABOR_INPUT_PRICE: TrainingEligibility.ELIGIBLE_FEATURE_ONLY,
    CostRole.MATERIAL_INPUT_PRICE: TrainingEligibility.ELIGIBLE_FEATURE_ONLY,
    CostRole.TEMPORAL_PRICE_ADJUSTMENT_FACTOR: TrainingEligibility.ELIGIBLE_FEATURE_ONLY,
    CostRole.DECOMPOSITION_TEMPLATE: TrainingEligibility.NOT_TRAINING_ELIGIBLE,
    CostRole.TAXONOMY_REFERENCE: TrainingEligibility.NOT_TRAINING_ELIGIBLE,
    CostRole.BENCHMARK_PRIOR: TrainingEligibility.ELIGIBLE_BENCHMARK_ONLY,
    CostRole.MARKET_CONTEXT_COVARIATE_TRIM: TrainingEligibility.ELIGIBLE_TRIM_ONLY,
    CostRole.CROSS_CHECK_ONLY: TrainingEligibility.NOT_TRAINING_ELIGIBLE,
    CostRole.NOT_COST_DATA: TrainingEligibility.NOT_TRAINING_ELIGIBLE,
}


def infer_training_eligibility(cost_role: CostRole) -> TrainingEligibility:
    """Return the conservative default training eligibility for a cost role.

    ``observed_project_cost`` maps to ``eligible_observation`` *only* in the
    abstract; a source known to be systematically biased must override its
    catalog ``training_eligibility`` down to ``eligible_after_debiasing`` (see
    ``source_catalog.validate_source_catalog``).
    """
    cost_role = CostRole(cost_role)
    return _BASE_ELIGIBILITY[cost_role]


# -- guardrail helpers ------------------------------------------------------
def is_observed_cost_role(cost_role: CostRole) -> bool:
    """True only for direct observed cost truth (line-item or project)."""
    return CostRole(cost_role) in OBSERVED_COST_ROLES


def may_enter_training_targets(cost_role: CostRole, *, bias_adjusted: bool = False) -> bool:
    """Whether a role may be used as a training target ``y``.

    Observed costs may. Declared/weak observed costs may only once
    ``bias_adjusted`` (a bias-control adapter has run). Every other role —
    features, benchmarks, indices, taxonomy, trim, cross-check — may never
    become a target.

    ``bias_adjusted`` deliberately does *not* claim the data is unbiased; it
    asserts only that a documented bias-control step (median correction,
    post-stratification reweighting) has been applied. Residual bias may remain.
    """
    cost_role = CostRole(cost_role)
    if cost_role in OBSERVED_COST_ROLES:
        return True
    if cost_role in DEBIASABLE_TARGET_ROLES:
        return bool(bias_adjusted)
    return False


def may_enter_feature_matrix(cost_role: CostRole) -> bool:
    """Whether a role may enter the feature matrix ``X`` (never the target)."""
    return CostRole(cost_role) in FEATURE_MATRIX_ROLES


def requires_bias_adjustment(cost_role: CostRole) -> bool:
    """Whether a role must be debiased before it can be a training target."""
    return CostRole(cost_role) in DEBIASABLE_TARGET_ROLES


def assert_no_ineligible_training_targets(
    records: Iterable[Mapping[str, Any]],
    *,
    source_eligibility: Mapping[str, "TrainingEligibility"] | None = None,
) -> None:
    """Raise if any record used as a training target is ineligible.

    Each record must carry a ``cost_role`` (a :class:`CostRole` or its string
    value). Feature/benchmark/index/taxonomy/trim/cross-check roles can never be
    targets. ``declared_project_cost`` and ``weak_observed_project_cost`` require
    a truthy ``bias_adjusted`` field before they qualify.

    ``source_eligibility`` optionally maps ``source_id`` -> catalog
    :class:`TrainingEligibility`. When a record's ``source_id`` is present, the
    source-level eligibility is enforced *in addition to* the role rule. This is
    what blocks a source the catalog conservatively downgraded (e.g. HUD CDBG,
    whose ``observed_project_cost`` role would otherwise pass) until its records
    are explicitly ``bias_adjusted`` (a bias-control adapter has run). Pass
    ``source_catalog.catalog_source_eligibility()`` to use the live catalog.

    Receipt/transaction observations (``observed_line_item_cost``) pass
    unchanged.
    """
    for index, record in enumerate(records):
        if "cost_role" not in record:
            raise ValueError(
                f"Training-target record at position {index} is missing a "
                "'cost_role'; provenance is mandatory for target rows."
            )
        try:
            cost_role = CostRole(record["cost_role"])
        except ValueError as exc:
            raise ValueError(
                f"Training-target record at position {index} has an unknown "
                f"cost_role {record['cost_role']!r}."
            ) from exc

        bias_adjusted = bool(record.get("bias_adjusted", False))

        if not may_enter_training_targets(cost_role, bias_adjusted=bias_adjusted):
            if cost_role in DEBIASABLE_TARGET_ROLES:
                raise ValueError(
                    f"Training-target record at position {index} has role "
                    f"'{cost_role.value}', which requires bias_adjusted=True before "
                    "it can be used as a target."
                )
            raise ValueError(
                f"Training-target record at position {index} has role "
                f"'{cost_role.value}', which may never be an observed training "
                "target (scope/observed costs only)."
            )

        if source_eligibility is not None:
            source_id = record.get("source_id")
            if source_id in source_eligibility:
                eligibility = source_eligibility[source_id]
                if eligibility == TrainingEligibility.NOT_TRAINING_ELIGIBLE or (
                    eligibility
                    in {
                        TrainingEligibility.ELIGIBLE_FEATURE_ONLY,
                        TrainingEligibility.ELIGIBLE_BENCHMARK_ONLY,
                        TrainingEligibility.ELIGIBLE_TRIM_ONLY,
                    }
                ):
                    raise ValueError(
                        f"Training-target record at position {index} comes from "
                        f"source '{source_id}' whose catalog eligibility "
                        f"'{eligibility.value}' bars it from training targets."
                    )
                if (
                    eligibility == TrainingEligibility.ELIGIBLE_AFTER_DEBIASING
                    and not bias_adjusted
                ):
                    raise ValueError(
                        f"Training-target record at position {index} comes from "
                        f"source '{source_id}', which the catalog admits only "
                        "after bias control (set bias_adjusted=True once the "
                        "adapter has run)."
                    )
