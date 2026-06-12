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
]
