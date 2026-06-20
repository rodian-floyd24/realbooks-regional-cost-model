"""Triage provenance vocabulary and the benchmark firewall.

This is the ingestion/audit layer's provenance contract. It is deliberately
**separate** from the model-side ``data.provenance`` schema: the triage dataset
is a reviewable audit artifact, explicitly **not model input**, so it uses the
exact field vocabulary the triage spec requires.

Relationship to the model schema (documented, not enforced as identity):
``cost_guide`` ≈ ``data.provenance.SourceType.PUBLIC_COST_GUIDE`` /
``CostRole.BENCHMARK_PRIOR``; ``expensify_receipt`` is observed evidence that a
human may later promote toward ``REALBOOKS_TRANSACTION``. Nothing here is loaded
into the model — promotion is a separate, human-gated step.

The **benchmark firewall** is the centerpiece and is enforced in code (with
tests), not by convention:

  1. A benchmark row can NEVER carry ``triage == usable_rehab_cost`` — that
     bucket is for observed receipt evidence only.
  2. A benchmark row can NEVER enter a ZIP-level validation path: benchmark
     geography is ``state`` precision (a single state multiplier), so it
     carries no sub-state / ZIP signal.

Both rules are checked by :func:`assert_benchmark_firewall` and the eligibility
helpers below, which downstream code MUST route through.
"""

from __future__ import annotations

from enum import Enum
from typing import Iterable

import pandas as pd


class SourceType(str, Enum):
    COST_GUIDE = "cost_guide"          # external benchmark guides (Cost To Renovate, Angi)
    EXPENSIFY_RECEIPT = "expensify_receipt"  # observed receipt evidence (contaminated → triage)


class CostRole(str, Enum):
    BENCHMARK = "benchmark"            # forced for every cost-guide row
    OBSERVED = "observed"             # receipt-derived observed cost evidence


class ObservedOrBenchmark(str, Enum):
    BENCHMARK = "benchmark"
    OBSERVED = "observed"


class ConfidenceLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class GeographyPrecision(str, Enum):
    STATE = "state"                  # benchmark guides: single state multiplier
    ZIP = "zip"                      # receipt store/shipping ZIP (observed)
    COUNTY = "county"
    UNKNOWN = "unknown"


class Triage(str, Enum):
    USABLE_REHAB_COST = "usable_rehab_cost"        # observed, clean rehab cost (human still reviews)
    USABLE_BENCHMARK_ONLY = "usable_benchmark_only"  # benchmark prior; cold-start / range bound only
    EXCLUDE = "exclude"                            # not rehab; drop
    NEEDS_MANUAL_REVIEW = "needs_manual_review"     # conservative default when not confident


#: The seven provenance fields stamped on EVERY triage row.
PROVENANCE_FIELDS: tuple[str, ...] = (
    "source_name",
    "source_type",
    "cost_role",
    "confidence_level",
    "geography_precision",
    "collection_date",
    "observed_or_benchmark",
)

#: Triage buckets that benchmark rows are structurally forbidden from entering.
_OBSERVED_ONLY_TRIAGE = frozenset({Triage.USABLE_REHAB_COST.value})


def is_benchmark(row: "pd.Series | dict") -> bool:
    """True if a row is benchmark evidence by any of its provenance markers."""
    return (
        str(row.get("source_type")) == SourceType.COST_GUIDE.value
        or str(row.get("cost_role")) == CostRole.BENCHMARK.value
        or str(row.get("observed_or_benchmark")) == ObservedOrBenchmark.BENCHMARK.value
    )


def benchmark_provenance(source_name: str, collection_date: str | None) -> dict[str, str]:
    """Force the full benchmark provenance stamp for a cost-guide row.

    Every cost-guide row is forced to this stamp regardless of its source
    content — the spec's hard rule. ``confidence_level`` is always ``low`` and
    ``geography_precision`` is always ``state``.
    """
    return {
        "source_name": source_name,
        "source_type": SourceType.COST_GUIDE.value,
        "cost_role": CostRole.BENCHMARK.value,
        "confidence_level": ConfidenceLevel.LOW.value,
        "geography_precision": GeographyPrecision.STATE.value,
        "collection_date": collection_date or "",
        "observed_or_benchmark": ObservedOrBenchmark.BENCHMARK.value,
    }


def assert_benchmark_firewall(rows: pd.DataFrame) -> None:
    """Raise if any benchmark row breaches the firewall. Call before any export.

    Breaches:
      * a benchmark row labelled ``usable_rehab_cost`` (observed-only bucket);
      * a benchmark row whose ``geography_precision`` is finer than ``state``
        (would imply a sub-state/ZIP signal benchmark guides do not have).
    """
    if rows.empty:
        return
    benchmark_mask = rows.apply(is_benchmark, axis=1)
    benchmark = rows[benchmark_mask]
    if benchmark.empty:
        return

    bad_bucket = benchmark[benchmark["triage"].isin(_OBSERVED_ONLY_TRIAGE)]
    if not bad_bucket.empty:
        raise ValueError(
            f"Benchmark firewall breach: {len(bad_bucket)} benchmark row(s) carry "
            f"triage in {sorted(_OBSERVED_ONLY_TRIAGE)}. Benchmark evidence may never "
            "be treated as observed rehab cost."
        )

    finer_than_state = benchmark[
        ~benchmark["geography_precision"].isin(
            {GeographyPrecision.STATE.value, GeographyPrecision.UNKNOWN.value}
        )
    ]
    if not finer_than_state.empty:
        raise ValueError(
            f"Benchmark firewall breach: {len(finer_than_state)} benchmark row(s) "
            "claim geography precision finer than 'state'. Cost guides apply a single "
            "state multiplier and carry no ZIP/sub-state signal."
        )


def zip_validation_eligible(rows: pd.DataFrame) -> pd.DataFrame:
    """Return only rows admissible as ZIP-level validation evidence.

    Structurally excludes ALL benchmark rows (firewall rule 2) and keeps only
    observed rows with ZIP-precision geography. This is the single gate any
    ZIP-level evaluation MUST pass its inputs through — benchmark data can never
    reach a ZIP-validation path because it never survives this filter.
    """
    if rows.empty:
        return rows
    observed = rows[~rows.apply(is_benchmark, axis=1)]
    return observed[
        observed["geography_precision"].astype(str) == GeographyPrecision.ZIP.value
    ].copy()


def observed_cost_pool(rows: pd.DataFrame) -> pd.DataFrame:
    """Return the observed cost pool — benchmark rows are never merged in.

    Enforces 'do not merge benchmark and observed rows into one cost pool':
    benchmark evidence is filtered out structurally, so no caller can
    accidentally weight a benchmark prior like an observed transaction.
    """
    if rows.empty:
        return rows
    return rows[~rows.apply(is_benchmark, axis=1)].copy()


def validate_triage_frame(rows: pd.DataFrame) -> list[str]:
    """Validate a complete triage frame: provenance present, firewall intact.

    Returns warnings; raises ValueError on a hard breach (missing provenance,
    invalid triage label, or a firewall violation).
    """
    warnings: list[str] = []
    missing = [c for c in (*PROVENANCE_FIELDS, "triage") if c not in rows.columns]
    if missing:
        raise ValueError(f"Triage frame missing required columns: {missing}")

    valid_triage = {t.value for t in Triage}
    bad = set(rows["triage"].dropna().astype(str)) - valid_triage
    if bad:
        raise ValueError(f"Invalid triage labels present: {sorted(bad)}")

    assert_benchmark_firewall(rows)

    null_provenance = [c for c in PROVENANCE_FIELDS if rows[c].isna().any()]
    if null_provenance:
        warnings.append(f"Null provenance values in columns: {null_provenance}")
    return warnings


def order_for_export(rows: pd.DataFrame, key_columns: Iterable[str]) -> pd.DataFrame:
    """Deterministic, idempotent row ordering for reproducible output."""
    keys = [c for c in key_columns if c in rows.columns]
    return rows.sort_values(keys, kind="mergesort").reset_index(drop=True)
