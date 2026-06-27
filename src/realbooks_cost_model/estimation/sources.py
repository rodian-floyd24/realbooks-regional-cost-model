"""Source-type vocabulary: which transaction sources count as observed truth.

The estimator is fit only on *observed internal transactions*. Benchmark/prior
sources (Cost To Renovate, ZHVI, BLS) are external context and never enter the
estimator as truth — see docs/external_data_integration.md.

Both ``live_transaction`` (the cleaned K5 historical ledger) and
``internal_realbooks`` (transactions sourced from expense reports) are observed
internal truth; earlier code only recognized the latter, which mislabeled the
1,169 real K5 rows as benchmark.
"""
from __future__ import annotations

OBSERVED_INTERNAL_SOURCE_TYPES = frozenset({"live_transaction", "internal_realbooks"})
EXTERNAL_BENCHMARK_SOURCE_TYPES = frozenset(
    {"cost_to_renovate", "external_benchmark", "zhvi", "bls_oews"}
)


def is_observed_internal(source_type) -> bool:
    """True for an observed internal transaction source (None counts as internal)."""
    if source_type is None:
        return True
    return str(source_type).strip().lower() in OBSERVED_INTERNAL_SOURCE_TYPES
