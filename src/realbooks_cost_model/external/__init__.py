"""Approved external benchmark data helpers.

Scope guard: Angi/HomeAdvisor-style values collected here are retail/homeowner
or public cost-guide context. They may inform state-level variance context and
upper-bound sanity checks, but they are never pricing truth — they must not
overwrite investor seed prices from the seed-pricing layer, must not be treated
as observed transactions, and must never feed geographic support counts. See
docs/methodology/seed_pricing_assumptions.md.
"""

from realbooks_cost_model.external.angies_list_schema import (
    ANGIES_LIST_MANUAL_COLLECTION_COLUMNS,
    TEXT_PRESERVE_COLUMNS,
    AngiesListManualCollectionRecord,
)
from realbooks_cost_model.external.manual_collection_template import (
    ANGIES_LIST_LOCAL_WORKLIST_COLUMNS,
    DEFAULT_LOCAL_MARKET_WORKLIST_PATH,
    DEFAULT_TEMPLATE_PATH,
    default_local_market_worklist_path,
    default_template_path,
    generate_angies_list_local_market_worklist,
    generate_angies_list_manual_collection_template,
    generate_angies_list_manual_template,
)
from realbooks_cost_model.external.state_variance import (
    StateBenchmarkVariance,
    central_benchmark_price,
    summarize_state_benchmark_variance,
)
from realbooks_cost_model.external.source_provenance import (
    CostRole,
    IngestionWave,
    SourceType,
    TrainingEligibility,
    assert_no_ineligible_training_targets,
    infer_training_eligibility,
    is_observed_cost_role,
    may_enter_feature_matrix,
    may_enter_training_targets,
    requires_bias_adjustment,
)
from realbooks_cost_model.external.source_catalog import (
    CandidateSource,
    assert_promotion_recorded,
    assert_records_respect_catalog,
    catalog_source_eligibility,
    get_candidate_sources,
    get_sources_by_cost_role,
    get_sources_by_wave,
    get_training_eligible_sources,
    promoted_source_ids,
    validate_source_catalog,
)
from realbooks_cost_model.external.temporal_normalization import (
    GENERIC_MATERIAL_GROUP,
    MATERIAL_GROUPS,
    compute_ppi_adjustment_factor,
    infer_material_group_from_category_or_description,
    normalize_cost_to_reference_period,
)

__all__ = [
    "ANGIES_LIST_MANUAL_COLLECTION_COLUMNS",
    "ANGIES_LIST_LOCAL_WORKLIST_COLUMNS",
    "TEXT_PRESERVE_COLUMNS",
    "AngiesListManualCollectionRecord",
    "DEFAULT_LOCAL_MARKET_WORKLIST_PATH",
    "DEFAULT_TEMPLATE_PATH",
    "default_local_market_worklist_path",
    "default_template_path",
    "generate_angies_list_local_market_worklist",
    "generate_angies_list_manual_collection_template",
    "generate_angies_list_manual_template",
    "StateBenchmarkVariance",
    "central_benchmark_price",
    "summarize_state_benchmark_variance",
    # Scope-first external data-source strategy layer.
    "CostRole",
    "IngestionWave",
    "SourceType",
    "TrainingEligibility",
    "assert_no_ineligible_training_targets",
    "infer_training_eligibility",
    "is_observed_cost_role",
    "may_enter_feature_matrix",
    "may_enter_training_targets",
    "requires_bias_adjustment",
    "CandidateSource",
    "assert_promotion_recorded",
    "assert_records_respect_catalog",
    "catalog_source_eligibility",
    "get_candidate_sources",
    "get_sources_by_cost_role",
    "get_sources_by_wave",
    "get_training_eligible_sources",
    "promoted_source_ids",
    "validate_source_catalog",
    "GENERIC_MATERIAL_GROUP",
    "MATERIAL_GROUPS",
    "compute_ppi_adjustment_factor",
    "infer_material_group_from_category_or_description",
    "normalize_cost_to_reference_period",
]
