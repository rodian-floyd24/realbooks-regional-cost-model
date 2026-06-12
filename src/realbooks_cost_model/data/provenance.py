"""Data provenance: source typing and honest cost-role labeling.

Every cost-bearing or context row is self-describing via ``DataProvenance``.
Two rules are enforced here (the repo's ``data/validation`` layer — see
``data/validators.py`` for field-level validation):

1. Only ``realbooks_transaction`` may carry ``cost_role=ground_truth_label``.
2. Any ``*_context`` source must be ``cost_role=context_feature`` and may
   never populate the cost target variable.

Practical fact this module encodes: **no broad free Sarasota-area residential
line-item rehab-invoice database exists.** Free public data is weak cost
evidence (permits, procurement awards, cost guides, manual quotes) or pure
context (parcel, census, flood, supplier, macro) — never ground truth.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

import pandas as pd
from pydantic import BaseModel, Field, model_validator


class SourceType(str, Enum):
    # Cost-bearing sources (may carry a dollar figure)
    REALBOOKS_TRANSACTION = "realbooks_transaction"
    PERMIT_VALUATION = "permit_valuation"
    PUBLIC_PROCUREMENT_AWARD = "public_procurement_award"
    PUBLIC_COST_GUIDE = "public_cost_guide"
    MANUAL_QUOTE_RANGE = "manual_quote_range"
    # Context-only sources (never carry the cost target)
    PARCEL_CONTEXT = "parcel_context"
    CENSUS_CONTEXT = "census_context"
    FLOOD_CONTEXT = "flood_context"
    SUPPLIER_CONTEXT = "supplier_context"
    MACRO_CONTEXT = "macro_context"


class CostRole(str, Enum):
    GROUND_TRUTH_LABEL = "ground_truth_label"
    WEAK_COST_LABEL = "weak_cost_label"
    BENCHMARK_PRIOR = "benchmark_prior"
    CONTEXT_FEATURE = "context_feature"


CONTEXT_SOURCE_TYPES = frozenset(
    {
        SourceType.PARCEL_CONTEXT,
        SourceType.CENSUS_CONTEXT,
        SourceType.FLOOD_CONTEXT,
        SourceType.SUPPLIER_CONTEXT,
        SourceType.MACRO_CONTEXT,
    }
)

# Trust ranking for cost-bearing sources, highest first. Public-sector awards
# rank above housing/program datasets (e.g. HUD) because they contain actual
# renovation-style awarded costs — but government scope, prevailing wage, and
# bid dynamics mean they are sanity/range benchmarks, not investor cost labels.
COST_SOURCE_TRUST_ORDER: tuple[SourceType, ...] = (
    SourceType.REALBOOKS_TRANSACTION,
    SourceType.PERMIT_VALUATION,
    SourceType.PUBLIC_PROCUREMENT_AWARD,
    SourceType.MANUAL_QUOTE_RANGE,
    SourceType.PUBLIC_COST_GUIDE,
)

# RealBooks transactions are strictly the highest-credibility cost source.
# Weak labels/priors must stay strictly below this ceiling.
MAX_NON_REALBOOKS_CREDIBILITY_WEIGHT = 0.5

VALID_GEOGRAPHY_PRECISION = frozenset(
    {"parcel", "block_group", "tract", "zip", "county", "cbsa", "state"}
)


class DataProvenance(BaseModel):
    """Self-describing provenance stamp for any ingested row or table."""

    source_type: SourceType
    cost_role: CostRole
    source_name: Optional[str] = None  # e.g. "Sarasota County permits"
    collection_date: Optional[str] = None
    geography_precision: Optional[str] = None
    credibility_weight: float = Field(ge=0.0, le=1.0)
    scope_notes: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _enforce_cost_role_rules(self) -> "DataProvenance":
        validate_provenance_rules(
            source_type=self.source_type,
            cost_role=self.cost_role,
            credibility_weight=self.credibility_weight,
        )
        if (
            self.geography_precision is not None
            and self.geography_precision not in VALID_GEOGRAPHY_PRECISION
        ):
            raise ValueError(
                f"geography_precision must be one of {sorted(VALID_GEOGRAPHY_PRECISION)}, "
                f"got {self.geography_precision!r}"
            )
        return self


def validate_provenance_rules(
    *,
    source_type: SourceType | str,
    cost_role: CostRole | str,
    credibility_weight: float | None = None,
) -> None:
    """Enforce the two non-negotiable provenance rules. Raises ValueError."""
    stype = SourceType(source_type)
    role = CostRole(cost_role)

    if role is CostRole.GROUND_TRUTH_LABEL and stype is not SourceType.REALBOOKS_TRANSACTION:
        raise ValueError(
            f"Only realbooks_transaction may carry cost_role=ground_truth_label; "
            f"got source_type={stype.value!r}. Permit valuations, procurement "
            "awards, cost guides, and manual quotes are weak_cost_label or "
            "benchmark_prior at most."
        )
    if stype in CONTEXT_SOURCE_TYPES and role is not CostRole.CONTEXT_FEATURE:
        raise ValueError(
            f"Context source {stype.value!r} must carry cost_role=context_feature "
            "and may never populate the cost target variable."
        )
    if (
        credibility_weight is not None
        and stype is not SourceType.REALBOOKS_TRANSACTION
        and role in (CostRole.WEAK_COST_LABEL, CostRole.BENCHMARK_PRIOR)
        and credibility_weight > MAX_NON_REALBOOKS_CREDIBILITY_WEIGHT
    ):
        raise ValueError(
            f"Non-RealBooks cost sources are capped at credibility_weight "
            f"{MAX_NON_REALBOOKS_CREDIBILITY_WEIGHT}; got {credibility_weight}. "
            "Raising a source's weight requires demonstrated out-of-sample lift "
            "vs the service-category baseline (see docs/EVALUATION_PROTOCOL.md)."
        )


def validate_cost_frame_provenance(
    df: pd.DataFrame,
    *,
    target_column: str = "amount",
    source_type_column: str = "source_type",
    cost_role_column: str = "cost_role",
) -> list[str]:
    """Validate a stamped table; return warnings, raise on rule violations.

    Rows whose source is a ``*_context`` type must not carry a value in the
    cost target column — context never enters the target variable.
    """
    warnings: list[str] = []
    if source_type_column not in df.columns or cost_role_column not in df.columns:
        raise ValueError(
            f"Frame is missing provenance columns {source_type_column!r}/"
            f"{cost_role_column!r}; every ingested row must be stamped."
        )
    for stype_value, role_value in (
        df[[source_type_column, cost_role_column]].drop_duplicates().itertuples(index=False)
    ):
        validate_provenance_rules(source_type=stype_value, cost_role=role_value)

    if target_column in df.columns:
        context_mask = df[source_type_column].astype(str).isin(
            {s.value for s in CONTEXT_SOURCE_TYPES}
        )
        target_present = pd.to_numeric(df[target_column], errors="coerce").notna()
        offenders = df[context_mask & target_present]
        if not offenders.empty:
            raise ValueError(
                f"{len(offenders)} context-source row(s) carry a value in the cost "
                f"target column {target_column!r}. Context features may never "
                "populate the target variable."
            )
    else:
        warnings.append(
            f"Target column {target_column!r} not present; context-vs-target "
            "rule could not be checked."
        )
    return warnings


def stamp_frame(
    df: pd.DataFrame,
    provenance: DataProvenance,
    *,
    overwrite: bool = False,
) -> pd.DataFrame:
    """Thin ingestion helper: stamp every row of a table with provenance.

    This is the Stage-0 free-source ingestion hook: any future permit /
    procurement / cost-guide loader must pass its frame through here so rows
    arrive self-describing, then through ``validate_cost_frame_provenance``.
    """
    out = df.copy()
    columns = {
        "source_type": provenance.source_type.value,
        "cost_role": provenance.cost_role.value,
        "source_name": provenance.source_name,
        "collection_date": provenance.collection_date,
        "geography_precision": provenance.geography_precision,
        "credibility_weight": provenance.credibility_weight,
    }
    for column, value in columns.items():
        if column in out.columns and not overwrite:
            continue
        out[column] = value
    return out
