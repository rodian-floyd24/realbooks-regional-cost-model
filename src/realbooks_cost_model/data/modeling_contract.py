"""Stage-0 data-trust contract for the canonical modeling frame.

This is the frame-level half of the validation strategy confirmed in
``docs/archive/reliability_loop/STAGE0_GROUNDING.md`` (decision A): **Pandera** enforces the cross-row /
DataFrame invariants here, while **Pydantic** (``data/transaction_schema.py``,
``data/provenance.py``) keeps owning per-row field schemas. The two layers do
not overlap; this module never re-validates a single field Pydantic already
guards.

Canonical modeling frame (decision B): ``data/processed/k5_canonical_transactions.csv``.

What this contract enforces — the cross-cutting invariants from the reliability
prompt §3 that are *frame-level* (a single row cannot self-attest to them):

- §3.1  One canonical cost per row, or the row is excluded with a logged reason.
- §3.2  One canonical date per row, OR an explicit ``date_quality_flag``.
        Expensify batch-sentinel timestamps are detected and flagged, never
        trusted as event time.
- §3.3  One canonical asset link per row, OR an ``unresolved_provenance`` flag.
        (Repo reality: the asset key is ``property_id``; ``project_id`` is empty
        in the K5 export — see docs/archive/reliability_loop/STAGE0_GROUNDING.md REVIEW flags.)
- §3.4  Geography is derived from asset location. Each asset resolves to a single
        ZIP/county; rows that resolve only to state get ``unresolved_geography``.
- §3.5  No benchmark-labeled row enters the observed-transaction training frame.
- §3.6  The grouped-split keys exist and are populated (``property_id``,
        ``vendor_id``, a temporal key). The split *mechanics* (disjointness) live
        in ``evaluation/grouped_validation.py`` and are reused, not rebuilt.
- §3.7  ``job_size`` is a pre-prediction, non-cost feature. It is derived here
        from line-item count per asset (decision C) and is provably independent
        of the cost column.

Conservative-default invariant (§2.5): every ambiguous resolution here widens
uncertainty / flags for review rather than asserting false precision, and is
tagged ``# REVIEW:``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import pandera.pandas as pa
from pandera.pandas import Check, Column, DataFrameSchema

# Column names on the canonical frame (decision B).
COST_COLUMN = "amount"
DATE_COLUMN = "canonical_event_date"
DATE_BASIS_COLUMN = "canonical_date_basis"
ASSET_COLUMN = "property_id"          # the populated asset key (project_id is empty)
VENDOR_COLUMN = "vendor_id"
SCOPE_TIER_COLUMN = "service_category"  # decision D
SOURCE_TYPE_COLUMN = "source_type"
ZIP_COLUMN = "zip_code"
COUNTY_COLUMN = "county"
GEO_METHOD_COLUMN = "geo_assignment_method"

# Flag columns this contract derives and then enforces.
JOB_SIZE_COLUMN = "job_size"
DATE_QUALITY_COLUMN = "date_quality_flag"
UNRESOLVED_PROVENANCE_COLUMN = "unresolved_provenance"
UNRESOLVED_GEOGRAPHY_COLUMN = "unresolved_geography"

# §3.5 — the observed-transaction training frame may only contain RealBooks-internal
# rows. The K5 canonical export uses this vocabulary (NOT the provenance enum's
# ``realbooks_transaction`` — see docs/archive/reliability_loop/STAGE0_GROUNDING.md). Any ``benchmark`` /
# ``*_context`` / public-source value is forbidden in the training frame.
REALBOOKS_INTERNAL_SOURCE_TYPES = frozenset({"live_transaction", "internal_realbooks"})

# §3.7 — controlled job_size vocabulary (non-cost size bucket).
VALID_JOB_SIZES = ("small", "medium", "large")

# Phase 3 purchase-channel vocabularies (kept as literals to avoid importing
# the pydantic layer here; pinned to the enums by tests).
VALID_PURCHASE_CHANNELS = frozenset({"retail_materials", "contracted_service", "unknown"})
VALID_PURCHASE_CHANNEL_SOURCES = frozenset({"operator_entered", "vendor_class_backfill"})

# §3.2 — date_quality_flag vocabulary.
DATE_QUALITY_OK = "ok"
DATE_QUALITY_SENTINEL = "batch_sentinel"
DATE_QUALITY_MISSING = "missing"
VALID_DATE_QUALITY = (DATE_QUALITY_OK, DATE_QUALITY_SENTINEL, DATE_QUALITY_MISSING)

# §3.2 — batch-sentinel detection knobs. A sentinel is a timestamp that was
# stamped on a *batch* of receipts at submit/export time rather than the receipt
# event time. We flag (a) known epoch/placeholder literals, and (b) any single
# calendar date that carries an implausible concentration of rows spanning many
# distinct vendors — the fingerprint of a batch dump. Both are conservative
# (over-flagging widens uncertainty, per §2.5).
SENTINEL_DATE_LITERALS = frozenset({"1970-01-01", "1900-01-01", "2000-01-01", "9999-12-31"})
# REVIEW: thresholds are deliberately loose placeholders; Stage-0 step 5 measures
# the real per-date concentration before any of these is treated as frozen.
SENTINEL_MIN_ROWS_ON_DATE = 60
SENTINEL_MIN_DISTINCT_VENDORS = 20

LIVE_TESTS_ENV_VAR = "REALBOOKS_LIVE_TESTS"


# ---------------------------------------------------------------------------
# §3.7 — job_size from a NON-COST signal (line-item count per asset)
# ---------------------------------------------------------------------------
def derive_job_size(
    df: pd.DataFrame, *, group_col: str = ASSET_COLUMN
) -> pd.Series:
    """Return a ``job_size`` bucket per row, derived only from line-item counts.

    Decision C: no gross-floor-area / sqft signal exists, so size is proxied by
    the number of line items recorded against the asset (``property_id`` —
    ``project_id`` is empty in the K5 export). Buckets are the global tertiles of
    the per-asset line count. This function **never reads the cost column**, which
    is what makes §3.7 (job_size is not a function of cost) provable by inspection.

    Assets with too few distinct counts to form tertiles fall back to ``medium``
    (# REVIEW: conservative — refuses to over-claim a small/large signal).
    """
    if group_col not in df.columns:
        raise KeyError(f"job_size derivation needs {group_col!r}; not in frame.")
    counts = df.groupby(group_col)[group_col].transform("size").astype(float)
    # Tertile edges on the *distribution of per-asset counts* (non-cost).
    try:
        labelled = pd.qcut(counts, q=3, labels=list(VALID_JOB_SIZES), duplicates="drop")
    except ValueError:
        labelled = pd.Series(["medium"] * len(df), index=df.index, dtype="object")
    out = labelled.astype("object")
    if out.nunique(dropna=True) < len(VALID_JOB_SIZES):
        # Not enough spread for three buckets; map whatever qcut produced onto a
        # rank-based split so the column is still a usable, non-cost size proxy.
        ranks = counts.rank(method="dense")
        edges = np.quantile(ranks, [1 / 3, 2 / 3])
        out = pd.Series(
            np.select(
                [ranks <= edges[0], ranks <= edges[1]],
                ["small", "medium"],
                default="large",
            ),
            index=df.index,
            dtype="object",
        )
    return out.fillna("medium").astype("object")


# ---------------------------------------------------------------------------
# §3.2 — Expensify batch-sentinel detection
# ---------------------------------------------------------------------------
def detect_batch_sentinel(df: pd.DataFrame) -> pd.Series:
    """Return a ``date_quality_flag`` Series: ok | batch_sentinel | missing.

    Conservative detector (§2.5): a date is a batch sentinel if it is a known
    placeholder literal, or if a single calendar date carries an implausible
    concentration of rows across many distinct vendors (a batch-export
    fingerprint rather than genuine same-day receipts).
    """
    dates = pd.to_datetime(df.get(DATE_COLUMN), errors="coerce")
    flag = pd.Series(DATE_QUALITY_OK, index=df.index, dtype="object")
    flag[dates.isna()] = DATE_QUALITY_MISSING

    iso = dates.dt.strftime("%Y-%m-%d")
    flag[iso.isin(SENTINEL_DATE_LITERALS)] = DATE_QUALITY_SENTINEL

    if VENDOR_COLUMN in df.columns:
        by_date = df.assign(_d=iso).groupby("_d")
        rows_on_date = by_date[VENDOR_COLUMN].transform("size")
        vendors_on_date = by_date[VENDOR_COLUMN].transform("nunique")
        sentinel_mask = (
            dates.notna()
            & (rows_on_date >= SENTINEL_MIN_ROWS_ON_DATE)
            & (vendors_on_date >= SENTINEL_MIN_DISTINCT_VENDORS)
        )
        flag[sentinel_mask.to_numpy()] = DATE_QUALITY_SENTINEL
    return flag


# ---------------------------------------------------------------------------
# §3.4 — asset-derived geography cross-check (live-gated)
# ---------------------------------------------------------------------------
@dataclass
class GeographyCrosscheck:
    unresolved: pd.Series                 # bool per row
    inconsistent_assets: list[str]        # assets mapping to >1 ZIP or county
    live_checked: bool = False
    warnings: list[str] = field(default_factory=list)


def crosscheck_asset_geography(
    df: pd.DataFrame, *, live: bool | None = None
) -> GeographyCrosscheck:
    """Confirm geography is asset-derived and internally consistent (§3.4).

    Offline (default): assert each asset maps to a single ZIP and county, and
    flag rows that resolve only to state-level (``geo_assignment_method`` ==
    ``state_fallback``) or have no ZIP as ``unresolved_geography``.

    Live (``REALBOOKS_LIVE_TESTS=1`` or ``live=True``): additionally geocode each
    asset's address via the keyless Census Geocoder and confirm the recorded ZIP.
    Offline fixtures keep the unit suite hermetic (invariant §3.9).
    """
    if live is None:
        live = os.environ.get(LIVE_TESTS_ENV_VAR) == "1"

    warnings: list[str] = []
    unresolved = pd.Series(False, index=df.index, dtype=bool)
    if ZIP_COLUMN in df.columns:
        unresolved |= df[ZIP_COLUMN].isna()
    if GEO_METHOD_COLUMN in df.columns:
        unresolved |= df[GEO_METHOD_COLUMN].astype("string").str.contains(
            "state_fallback", case=False, na=False
        )

    inconsistent: list[str] = []
    if ASSET_COLUMN in df.columns:
        for asset, grp in df.dropna(subset=[ASSET_COLUMN]).groupby(ASSET_COLUMN):
            zips = grp[ZIP_COLUMN].dropna().nunique() if ZIP_COLUMN in grp else 0
            counties = grp[COUNTY_COLUMN].dropna().nunique() if COUNTY_COLUMN in grp else 0
            if zips > 1 or counties > 1:
                inconsistent.append(str(asset))

    live_checked = False
    if live:
        live_checked = _live_geo_confirm(df, warnings)

    return GeographyCrosscheck(
        unresolved=unresolved,
        inconsistent_assets=inconsistent,
        live_checked=live_checked,
        warnings=warnings,
    )


def _live_geo_confirm(df: pd.DataFrame, warnings: list[str]) -> bool:
    """Geocode one representative address per asset via Census; warn on mismatch.

    Network is reached only when ``REALBOOKS_LIVE_TESTS=1``; failures degrade to
    warnings (never raise), matching the rest of the geo layer.
    """
    try:
        from realbooks_cost_model.geo.providers.census_geocoder import (
            CensusGeocoderProvider,
        )
        from realbooks_cost_model.geo.schemas import LocationQuery
    except Exception as exc:  # pragma: no cover - import guard
        warnings.append(f"live geo cross-check unavailable: {exc}")
        return False
    provider = CensusGeocoderProvider()
    addr_col = next(
        (c for c in ("property_address", "address") if c in df.columns), None
    )
    if addr_col is None:
        warnings.append("live geo cross-check: no address column to geocode")
        return False
    for _, row in df.dropna(subset=[addr_col]).drop_duplicates(addr_col).iterrows():
        result = provider.enrich(LocationQuery(address=str(row[addr_col])))
        loc = result.canonical_location
        if loc is None:
            continue
        recorded = str(row.get(ZIP_COLUMN) or "")
        if loc.zip_code and recorded and str(loc.zip_code)[:5] != recorded[:5]:
            warnings.append(
                f"asset geography mismatch: recorded ZIP {recorded} vs Census "
                f"{loc.zip_code} for {row[addr_col]!r}"
            )
    return True


# ---------------------------------------------------------------------------
# Flag enrichment — add the §3 contract columns to a raw modeling frame
# ---------------------------------------------------------------------------
def add_contract_flags(df: pd.DataFrame, *, live_geo: bool | None = None) -> pd.DataFrame:
    """Return a copy of ``df`` with the Stage-0 contract flag columns populated.

    Adds: ``job_size`` (§3.7), ``date_quality_flag`` (§3.2),
    ``unresolved_provenance`` (§3.3), ``unresolved_geography`` (§3.4).
    Idempotent and non-mutating.
    """
    out = df.copy()
    out[JOB_SIZE_COLUMN] = derive_job_size(out)
    out[DATE_QUALITY_COLUMN] = detect_batch_sentinel(out)

    # §3.3 — asset link resolved, else flagged.
    if ASSET_COLUMN in out.columns:
        out[UNRESOLVED_PROVENANCE_COLUMN] = out[ASSET_COLUMN].isna()
    else:
        out[UNRESOLVED_PROVENANCE_COLUMN] = True

    # §3.4 — geography resolved to the asset, else flagged.
    geo = crosscheck_asset_geography(out, live=live_geo)
    out[UNRESOLVED_GEOGRAPHY_COLUMN] = geo.unresolved.to_numpy()
    return out


# ---------------------------------------------------------------------------
# §3.1 — canonical cost or excluded-with-reason
# ---------------------------------------------------------------------------
@dataclass
class ExclusionLog:
    kept: pd.DataFrame
    excluded: pd.DataFrame   # columns: original + ``exclusion_reason``

    @property
    def n_excluded(self) -> int:
        return len(self.excluded)


def enforce_canonical_cost(df: pd.DataFrame) -> ExclusionLog:
    """Split the frame into kept rows and rows excluded with a logged reason (§3.1).

    A modeling row must carry exactly one positive, numeric canonical cost.
    Rows without one are *excluded with a reason*, never silently dropped and
    never coerced to a fake value.
    """
    cost = pd.to_numeric(df.get(COST_COLUMN), errors="coerce")
    reason = pd.Series(pd.NA, index=df.index, dtype="object")
    reason[cost.isna()] = "missing_or_nonnumeric_cost"
    reason[cost.notna() & (cost <= 0)] = "nonpositive_cost"
    keep = reason.isna()
    excluded = df[~keep].copy()
    excluded["exclusion_reason"] = reason[~keep].to_numpy()
    return ExclusionLog(kept=df[keep].copy(), excluded=excluded)


# ---------------------------------------------------------------------------
# The Pandera frame schema (§3.1–§3.7)
# ---------------------------------------------------------------------------
def _asset_geography_consistent(df: pd.DataFrame) -> bool:
    """§3.4 wide check: no asset maps to more than one ZIP or county."""
    return not crosscheck_asset_geography(df, live=False).inconsistent_assets


def _job_size_is_noncost(df: pd.DataFrame) -> bool:
    """§3.7 wide check: job_size reproduces exactly from the non-cost derivation.

    If anyone overwrote job_size with a cost-derived value, re-deriving from the
    line-item count would disagree and this check fails.
    """
    if JOB_SIZE_COLUMN not in df.columns:
        return False
    return derive_job_size(df).to_numpy().tolist() == df[JOB_SIZE_COLUMN].astype("object").to_numpy().tolist()


def _canonical_date_or_flag(df: pd.DataFrame) -> bool:
    """§3.2 wide check: every row has a usable date OR a non-ok date_quality_flag."""
    dates = pd.to_datetime(df.get(DATE_COLUMN), errors="coerce")
    flagged = df.get(DATE_QUALITY_COLUMN, pd.Series(DATE_QUALITY_OK, index=df.index)) != DATE_QUALITY_OK
    return bool((dates.notna() | flagged).all())


def _asset_link_or_flag(df: pd.DataFrame) -> bool:
    """§3.3 wide check: every row has an asset link OR unresolved_provenance=True."""
    has_asset = df[ASSET_COLUMN].notna() if ASSET_COLUMN in df.columns else pd.Series(False, index=df.index)
    flagged = df.get(UNRESOLVED_PROVENANCE_COLUMN, pd.Series(False, index=df.index)).astype(bool)
    return bool((has_asset | flagged).all())


def modeling_frame_schema() -> DataFrameSchema:
    """Pandera contract for the canonical modeling frame (post-``add_contract_flags``).

    Run it on the kept side of :func:`enforce_canonical_cost` after
    :func:`add_contract_flags`. Frame-level (§3.2/§3.3/§3.4/§3.7) invariants are
    DataFrameSchema-wide checks; column-level invariants guard presence/vocabulary.
    """
    return DataFrameSchema(
        columns={
            # §3.1 canonical cost: positive, numeric, required.
            COST_COLUMN: Column(float, Check.gt(0), nullable=False, coerce=True),
            # §3.6 grouped-split keys present & populated.
            ASSET_COLUMN: Column(str, nullable=False),
            VENDOR_COLUMN: Column(str, nullable=False),
            DATE_COLUMN: Column(nullable=True),  # nullability handled by §3.2 wide check
            # §3.5 only RealBooks-internal source types in the training frame.
            SOURCE_TYPE_COLUMN: Column(
                str, Check.isin(sorted(REALBOOKS_INTERNAL_SOURCE_TYPES))
            ),
            # decision D scope tier.
            SCOPE_TIER_COLUMN: Column(str, nullable=False),
            # §3.7 job_size controlled vocabulary.
            JOB_SIZE_COLUMN: Column(str, Check.isin(list(VALID_JOB_SIZES))),
            # §3.2 date-quality vocabulary.
            DATE_QUALITY_COLUMN: Column(str, Check.isin(list(VALID_DATE_QUALITY))),
            # §3.3 / §3.4 flags exist and are boolean.
            UNRESOLVED_PROVENANCE_COLUMN: Column(bool),
            UNRESOLVED_GEOGRAPHY_COLUMN: Column(bool),
            # Phase 3 (promotion & provenance loop): purchase channel is
            # optional at frame level (historical frames lack it) but when
            # present it must use the controlled coarse-class vocabulary and
            # carry first-class provenance. Nothing may write
            # 'vendor_class_backfill' while the Phase-4 human gate is closed;
            # the value stays in the vocabulary so provenance is expressible.
            "purchase_channel": Column(
                str,
                Check.isin(sorted(VALID_PURCHASE_CHANNELS)),
                required=False,
                nullable=False,
            ),
            "purchase_channel_source": Column(
                str,
                Check.isin(sorted(VALID_PURCHASE_CHANNEL_SOURCES)),
                required=False,
                nullable=False,
            ),
        },
        checks=[
            Check(_canonical_date_or_flag, error="§3.2 row lacks canonical date and date_quality_flag"),
            Check(_asset_link_or_flag, error="§3.3 row lacks asset link and unresolved_provenance flag"),
            Check(_asset_geography_consistent, error="§3.4 asset maps to >1 ZIP/county (geography not asset-derived)"),
            Check(_job_size_is_noncost, error="§3.7 job_size is not the non-cost line-count derivation"),
        ],
        strict=False,
        coerce=True,
        name="canonical_modeling_frame_stage0",
    )


@dataclass
class ContractResult:
    validated: pd.DataFrame
    exclusions: ExclusionLog
    geography: GeographyCrosscheck


def validate_modeling_frame(
    df: pd.DataFrame, *, live_geo: bool | None = None
) -> ContractResult:
    """End-to-end Stage-0 contract: exclude bad-cost rows, flag, then Pandera-validate.

    Raises ``pandera.errors.SchemaError`` on any §3.1–§3.7 violation in the kept
    rows. Returns the validated frame plus the exclusion log and geography report
    so callers can report the real numbers (acceptance criteria want measured %, not
    assumed).
    """
    exclusions = enforce_canonical_cost(df)
    flagged = add_contract_flags(exclusions.kept, live_geo=live_geo)
    geography = crosscheck_asset_geography(flagged, live=live_geo)
    validated = modeling_frame_schema().validate(flagged, lazy=False)
    return ContractResult(validated=validated, exclusions=exclusions, geography=geography)
