"""Governed, zero-weight geography market-effect challenger.

The challenger consumes only already-authorized private operational outcomes.
It never acquires geography data, changes geographic identity, mutates the
baseline, or creates a production decision.  A passing research fixture can
produce a reviewer packet, but the applied factors remain exactly 1.0 and the
learned weight remains zero until a separate trusted promotion exists.
"""

from __future__ import annotations

from datetime import date
from hashlib import sha256
import json
import math
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


MARKET_CHALLENGER_VERSION = "geography-market-challenger.v1"
MARKET_EVALUATION_VERSION = "geography-market-evaluation.v1"
MARKET_SPLIT_VERSION = "geography-connected-identities-future-market.v1"
MARKET_ELIGIBILITY_VERSION = "reviewed-final-paid-market-residual.v1"
MARKET_COMPONENTS = ("labor", "nonlabor")
ELIGIBLE_SOURCE_ROLE = "reviewed_operational_outcome"
NORMALIZATION_ORDER = "time_then_scope_baseline_then_market"


class MarketChallengerPolicy(BaseModel):
    """Machine-readable support, shrinkage, cap, and promotion criteria."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["geography-market-challenger-policy.v1"] = (
        "geography-market-challenger-policy.v1"
    )
    minimum_independent_projects: int = Field(default=30, ge=1)
    minimum_independent_properties: int = Field(default=30, ge=1)
    minimum_independent_vendors: int = Field(default=5, ge=1)
    minimum_independent_markets: int = Field(default=3, ge=2)
    minimum_date_coverage_days: int = Field(default=180, ge=1)
    prior_equivalent_projects: float = Field(default=10.0, gt=0)
    factor_floor: float = Field(default=0.75, gt=0)
    factor_cap: float = Field(default=1.25, gt=0)
    maximum_market_concentration: float = Field(default=0.6, gt=0, le=1)
    require_central_error_improvement: bool = True
    require_p95_non_degradation: bool = True

    @model_validator(mode="after")
    def validate_caps(self) -> "MarketChallengerPolicy":
        if self.factor_floor >= 1 or self.factor_cap <= 1:
            raise ValueError("market factor caps must contain the identity factor 1.0")
        return self


DEFAULT_MARKET_POLICY = MarketChallengerPolicy()


class MarketCompatibilityContext(BaseModel):
    """Exact baseline and interpretation versions one outcome must match."""

    model_config = ConfigDict(str_strip_whitespace=True, frozen=True, extra="forbid")

    mapping_version: str = Field(min_length=1)
    mapping_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    normalization_version: str = Field(min_length=1)
    normalization_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    geography_identity_version: str = Field(min_length=1)
    geography_identity_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    geography_snapshot_vintage: str = Field(min_length=1)
    geography_snapshot_effective_date: date
    baseline_version: str = Field(min_length=1)
    baseline_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    evaluation_as_of: date
    maximum_geography_snapshot_age_days: int = Field(default=550, ge=1)
    currency: str = Field(min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        normalized = value.upper()
        if not normalized.isalpha():
            raise ValueError("currency must be a three-letter alphabetic code")
        return normalized


class MarketChallengerResult(BaseModel):
    """Research candidate whose production-applied values stay at identity."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["geography-market-challenger.v1"] = MARKET_CHALLENGER_VERSION
    status: Literal["NOT_READY", "REVIEW_REQUIRED"]
    learned_weight: Literal[0.0] = 0.0
    candidate_factor_by_component: dict[str, float]
    applied_factor_by_component: dict[str, Literal[1.0]] = Field(
        default_factory=lambda: {"labor": 1.0, "nonlabor": 1.0}
    )
    raw_factor_by_component: dict[str, float]
    uncertainty_mad_by_component: dict[str, float]
    support: dict[str, int]
    support_by_component: dict[str, dict[str, int]]
    date_coverage: dict[str, object]
    date_coverage_by_component: dict[str, dict[str, object]]
    direction_stability_by_component: dict[str, float | None]
    reason_codes: tuple[str, ...]
    policy: MarketChallengerPolicy
    compatibility: MarketCompatibilityContext
    normalization_order: Literal["time_then_scope_baseline_then_market"] = (
        NORMALIZATION_ORDER
    )
    production_promoted: Literal[False] = False
    provisional_benchmark_can_promote: Literal[False] = False
    privacy_safe: Literal[True] = True
    training_membership_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_zero_weight(self) -> "MarketChallengerResult":
        if set(self.candidate_factor_by_component) != set(MARKET_COMPONENTS):
            raise ValueError("candidate factors must keep labor and nonlabor separate")
        for values in (
            self.raw_factor_by_component,
            self.uncertainty_mad_by_component,
            self.support_by_component,
            self.date_coverage_by_component,
            self.direction_stability_by_component,
        ):
            if set(values) != set(MARKET_COMPONENTS):
                raise ValueError("component challenger fields must remain separate")
        if self.applied_factor_by_component != {"labor": 1.0, "nonlabor": 1.0}:
            raise ValueError("unpromoted market effects must apply identity factors")
        if self.status == "NOT_READY" and not self.reason_codes:
            raise ValueError("NOT_READY market effects require reason codes")
        return self


_REQUIRED_COLUMNS = {
    "record_id",
    "property_id",
    "tenant_id",
    "project_id",
    "document_id",
    "family_id",
    "vendor_id",
    "market_id",
    "zip_code",
    "scope_id",
    "variant",
    "action",
    "unit",
    "grain",
    "component",
    "currency",
    "amount_basis",
    "outcome_amount",
    "baseline_amount",
    "time_index_factor",
    "normalization_already_applied",
    "effective_date",
    "truth_stage",
    "outcome_status",
    "review_disposition",
    "anomaly_decision",
    "is_synthetic",
    "is_censored",
    "scope_growth_amount",
    "quantity_growth_amount",
    "source_role",
    "mapping_version",
    "mapping_sha256",
    "normalization_version",
    "normalization_sha256",
    "geography_identity_version",
    "geography_identity_sha256",
    "geography_snapshot_vintage",
    "geography_snapshot_effective_date",
    "baseline_version",
    "baseline_sha256",
}
_IDENTITY_COLUMNS = (
    "tenant_id",
    "property_id",
    "project_id",
    "document_id",
    "family_id",
    "vendor_id",
    "market_id",
    "zip_code",
)
_INDEPENDENT_OUTCOME_KEY = (
    "tenant_id",
    "property_id",
    "project_id",
    "family_id",
    "component",
)
_GOVERNED_OUTCOME_KEY = (
    "tenant_id",
    "property_id",
    "project_id",
    "family_id",
    "scope_id",
    "variant",
    "action",
    "unit",
    "component",
    "effective_date",
)
_MEMBERSHIP_BINDING_COLUMNS = tuple(
    sorted(
        _REQUIRED_COLUMNS.union(
            {
                "eligible",
                "normalization_order",
                "residual_ratio",
                "time_normalized_outcome_amount",
            }
        )
    )
)
_REASON_ORDER = (
    "not_final_paid",
    "not_completed",
    "not_verified",
    "anomaly_not_cleared",
    "synthetic_outcome",
    "censored_outcome",
    "scope_or_quantity_growth",
    "incompatible_grain",
    "missing_scope_compatibility",
    "incompatible_amount_basis",
    "incompatible_component_basis",
    "ineligible_source_role",
    "incompatible_currency",
    "incompatible_mapping_version",
    "incompatible_mapping_sha256",
    "incompatible_normalization_version",
    "incompatible_normalization_sha256",
    "incompatible_geography_identity_version",
    "incompatible_geography_identity_sha256",
    "incompatible_geography_snapshot_vintage",
    "incompatible_geography_snapshot_effective_date",
    "stale_geography_source",
    "incompatible_baseline_version",
    "incompatible_baseline_sha256",
    "double_time_normalization",
    "invalid_time_index",
    "invalid_amount",
    "invalid_effective_date",
    "invalid_zip",
    "missing_identity",
    "duplicate_document",
    "duplicate_outcome_key",
)


def _strict_boolean_series(series: pd.Series) -> pd.Series:
    """Parse explicit boolean representations while preserving invalid values."""

    def parse(value: object) -> bool | None:
        if isinstance(value, (bool, np.bool_)):
            return bool(value)
        if isinstance(value, (int, np.integer)) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().casefold()
            if normalized in {"true", "1", "yes"}:
                return True
            if normalized in {"false", "0", "no"}:
                return False
        return None

    return pd.Series((parse(value) for value in series), index=series.index, dtype=object)


def _require_boolean_eligibility(
    frame: pd.DataFrame,
    *,
    require_all: bool,
) -> pd.Series:
    """Require the qualifier's actual boolean output; never coerce truthiness."""

    if "eligible" not in frame:
        raise ValueError("qualified market outcomes require an eligible column")
    values = frame["eligible"]
    if values.isna().any() or not values.map(
        lambda value: isinstance(value, (bool, np.bool_))
    ).all():
        raise ValueError("market eligibility must contain actual boolean values")
    normalized = values.astype("bool")
    if require_all and not normalized.all():
        raise ValueError("market input must contain only eligible outcomes")
    return normalized


def qualify_market_outcomes(
    frame: pd.DataFrame,
    context: MarketCompatibilityContext,
) -> pd.DataFrame:
    """Apply final-paid eligibility and time-normalize before residuals.

    The returned frame retains private identifiers for in-memory research only.
    Public reports must aggregate it through :func:`fit_market_challenger` or
    :func:`evaluate_market_challenger`.
    """

    missing = _REQUIRED_COLUMNS.difference(frame.columns)
    if missing:
        raise ValueError(f"market outcomes are missing columns: {sorted(missing)}")
    result = frame.copy().reset_index(drop=True)
    if result["record_id"].astype(str).duplicated().any():
        raise ValueError("market outcome record_id values must be unique")
    reason_sets: list[set[str]] = [set() for _ in range(len(result))]

    def mark(mask: pd.Series, reason: str) -> None:
        for index in result.index[mask.fillna(False)]:
            reason_sets[int(index)].add(reason)

    def text(column: str) -> pd.Series:
        return result[column].fillna("").astype(str).str.strip()

    mark(~text("truth_stage").eq("final_paid"), "not_final_paid")
    mark(~text("outcome_status").eq("completed"), "not_completed")
    mark(~text("review_disposition").eq("verified"), "not_verified")
    mark(~text("anomaly_decision").eq("verify"), "anomaly_not_cleared")
    synthetic = _strict_boolean_series(result["is_synthetic"])
    censored = _strict_boolean_series(result["is_censored"])
    already_normalized = _strict_boolean_series(
        result["normalization_already_applied"]
    )
    mark(synthetic.isna() | synthetic.eq(True), "synthetic_outcome")
    mark(censored.isna() | censored.eq(True), "censored_outcome")
    growth = (
        pd.to_numeric(result["scope_growth_amount"], errors="coerce").fillna(math.inf)
        != 0
    ) | (
        pd.to_numeric(result["quantity_growth_amount"], errors="coerce").fillna(
            math.inf
        )
        != 0
    )
    mark(growth, "scope_or_quantity_growth")
    mark(~text("grain").eq("scope_line"), "incompatible_grain")
    missing_scope_compatibility = pd.Series(False, index=result.index)
    for column in ("scope_id", "variant", "action", "unit"):
        missing_scope_compatibility |= text(column).eq("")
    mark(missing_scope_compatibility, "missing_scope_compatibility")
    mark(
        ~text("amount_basis").eq("original_scope_line"),
        "incompatible_amount_basis",
    )
    mark(~text("component").isin(MARKET_COMPONENTS), "incompatible_component_basis")
    mark(~text("source_role").eq(ELIGIBLE_SOURCE_ROLE), "ineligible_source_role")
    mark(~text("currency").str.upper().eq(context.currency), "incompatible_currency")
    version_fields = {
        "mapping_version": context.mapping_version,
        "mapping_sha256": context.mapping_sha256,
        "normalization_version": context.normalization_version,
        "normalization_sha256": context.normalization_sha256,
        "geography_identity_version": context.geography_identity_version,
        "geography_identity_sha256": context.geography_identity_sha256,
        "geography_snapshot_vintage": context.geography_snapshot_vintage,
        "geography_snapshot_effective_date": (
            context.geography_snapshot_effective_date.isoformat()
        ),
        "baseline_version": context.baseline_version,
        "baseline_sha256": context.baseline_sha256,
    }
    for field, expected in version_fields.items():
        mark(~text(field).eq(expected), f"incompatible_{field}")
    geography_age = (
        context.evaluation_as_of - context.geography_snapshot_effective_date
    ).days
    if geography_age < 0 or geography_age > context.maximum_geography_snapshot_age_days:
        mark(pd.Series(True, index=result.index), "stale_geography_source")
    mark(
        already_normalized.isna() | already_normalized.eq(True),
        "double_time_normalization",
    )
    time_index = pd.to_numeric(result["time_index_factor"], errors="coerce")
    invalid_time = ~np.isfinite(time_index) | time_index.le(0)
    mark(invalid_time, "invalid_time_index")
    outcome = pd.to_numeric(result["outcome_amount"], errors="coerce")
    baseline = pd.to_numeric(result["baseline_amount"], errors="coerce")
    invalid_amount = (
        ~np.isfinite(outcome)
        | ~np.isfinite(baseline)
        | outcome.le(0)
        | baseline.le(0)
    )
    mark(invalid_amount, "invalid_amount")
    valid_zip = result["zip_code"].map(
        lambda value: isinstance(value, str)
        and len(value) == 5
        and value.isdigit()
    )
    mark(~valid_zip, "invalid_zip")
    missing_identity = pd.Series(False, index=result.index)
    for column in _IDENTITY_COLUMNS:
        missing_identity |= text(column).eq("")
    mark(missing_identity, "missing_identity")
    duplicate_documents = text("document_id").duplicated(keep="first")
    mark(duplicate_documents, "duplicate_document")

    dates = pd.to_datetime(result["effective_date"], errors="coerce").dt.date
    mark(dates.isna(), "invalid_effective_date")
    result["effective_date"] = dates
    duplicate_outcomes = result.duplicated(
        subset=list(_GOVERNED_OUTCOME_KEY), keep="first"
    )
    mark(duplicate_outcomes, "duplicate_outcome_key")
    result["reason_codes"] = [
        tuple(reason for reason in _REASON_ORDER if reason in reasons)
        for reasons in reason_sets
    ]
    result["eligible"] = result["reason_codes"].map(lambda reasons: not reasons)
    result["time_normalized_outcome_amount"] = np.where(
        result["eligible"], outcome / time_index, np.nan
    )
    result["residual_ratio"] = np.where(
        result["eligible"],
        result["time_normalized_outcome_amount"] / baseline,
        np.nan,
    )
    result["normalization_order"] = NORMALIZATION_ORDER
    result.attrs["market_eligibility_version"] = MARKET_ELIGIBILITY_VERSION
    result.attrs["compatibility"] = context.model_dump(mode="json")
    return result


def assign_market_challenger_splits(
    eligible: pd.DataFrame,
    *,
    future_cutoff: date,
    holdout_fraction: float = 0.2,
) -> pd.DataFrame:
    """Assign identity-closed geography holdout and future-time roles."""

    if not 0 < holdout_fraction < 1:
        raise ValueError("holdout_fraction must be between zero and one")
    if "eligible" in eligible:
        _require_boolean_eligibility(eligible, require_all=True)
    missing = set(_IDENTITY_COLUMNS).union({"record_id", "effective_date"}).difference(
        eligible.columns
    )
    if missing:
        raise ValueError(f"market split input is missing columns: {sorted(missing)}")
    result = eligible.copy().reset_index(drop=True)
    parent = list(range(len(result)))

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[max(left_root, right_root)] = min(left_root, right_root)

    for column in _IDENTITY_COLUMNS:
        first_by_value: dict[str, int] = {}
        for index, value in enumerate(result[column].astype(str)):
            if not value.strip():
                raise ValueError(f"market split identity {column} cannot be blank")
            if value in first_by_value:
                union(index, first_by_value[value])
            else:
                first_by_value[value] = index
    groups: dict[int, list[int]] = {}
    for index in range(len(result)):
        groups.setdefault(find(index), []).append(index)
    stable_ids = {
        root: sha256(
            "|".join(sorted(result.loc[index, "record_id"] for index in indexes)).encode(
                "utf-8"
            )
        ).hexdigest()
        for root, indexes in groups.items()
    }
    result["connected_group_id"] = [stable_ids[find(index)] for index in range(len(result))]
    result["group_role"] = result["connected_group_id"].map(
        lambda value: "test"
        if int(value[:12], 16) / float(16**12) < holdout_fraction
        else "train"
    )
    dates = pd.to_datetime(result["effective_date"], errors="raise").dt.date
    result["future_role"] = np.where(dates < future_cutoff, "train", "test")
    for group_id, group in result.groupby("connected_group_id", sort=False):
        roles = set(result.loc[group.index, "future_role"])
        if roles == {"train", "test"}:
            result.loc[group.index, "future_role"] = (
                "excluded_connected_identity_leakage"
            )
    _assert_identity_closed(result, "group_role")
    _assert_identity_closed(
        result.loc[
            result["future_role"].isin({"train", "test"})
        ],
        "future_role",
    )
    result.attrs["split_policy_version"] = MARKET_SPLIT_VERSION
    result.attrs["future_cutoff"] = future_cutoff.isoformat()
    return result


def _independent_outcome_units(eligible: pd.DataFrame) -> pd.DataFrame:
    """Collapse repeated line/document evidence to equal-weight outcome units."""

    columns = set(_INDEPENDENT_OUTCOME_KEY).union(
        {"market_id", "zip_code", "effective_date", "residual_ratio"}
    )
    missing = columns.difference(eligible.columns)
    if missing:
        raise ValueError(
            f"independent market outcomes are missing columns: {sorted(missing)}"
        )
    records: list[dict[str, object]] = []
    for key, group in eligible.groupby(
        list(_INDEPENDENT_OUTCOME_KEY), sort=True, dropna=False
    ):
        market_values = tuple(sorted(group["market_id"].astype(str).unique()))
        zip_values = tuple(sorted(group["zip_code"].astype(str).unique()))
        if len(market_values) != 1 or len(zip_values) != 1:
            raise ValueError(
                "one independent outcome unit cannot span markets or ZIP codes"
            )
        ratios = pd.to_numeric(group["residual_ratio"], errors="coerce").dropna()
        dates = pd.to_datetime(group["effective_date"], errors="raise").dt.date
        record = dict(zip(_INDEPENDENT_OUTCOME_KEY, key))
        record.update(
            {
                "market_id": market_values[0],
                "zip_code": zip_values[0],
                "effective_date": max(dates),
                "residual_ratio": float(ratios.median()) if not ratios.empty else math.nan,
            }
        )
        records.append(record)
    return pd.DataFrame(
        records,
        columns=[
            *_INDEPENDENT_OUTCOME_KEY,
            "market_id",
            "zip_code",
            "effective_date",
            "residual_ratio",
        ],
    )


def fit_market_challenger(
    qualified: pd.DataFrame,
    *,
    policy: MarketChallengerPolicy = DEFAULT_MARKET_POLICY,
    context: MarketCompatibilityContext | None = None,
) -> MarketChallengerResult:
    """Fit separately shrunk labor/nonlabor candidates; never apply them."""

    eligibility = _require_boolean_eligibility(qualified, require_all=False)
    eligible = qualified.loc[eligibility].copy()
    independent = _independent_outcome_units(eligible)
    bound_context = context or MarketCompatibilityContext.model_validate(
        qualified.attrs.get("compatibility", {})
    )
    support = {
        "eligible_rows": int(len(eligible)),
        "independent_outcome_units": int(len(independent)),
        "independent_projects": int(eligible["project_id"].nunique()),
        "independent_tenants": int(eligible["tenant_id"].nunique()),
        "independent_properties": int(eligible["property_id"].nunique()),
        "independent_vendors": int(eligible["vendor_id"].nunique()),
        "independent_markets": int(independent["market_id"].nunique()),
        "independent_zips": int(independent["zip_code"].nunique()),
        "independent_scopes": int(eligible["scope_id"].nunique()),
    }
    dates = sorted(independent["effective_date"].dropna())
    coverage_days = (dates[-1] - dates[0]).days + 1 if dates else 0
    date_coverage: dict[str, object] = {
        "first": dates[0].isoformat() if dates else None,
        "last": dates[-1].isoformat() if dates else None,
        "calendar_days": coverage_days,
    }
    reasons: list[str] = []
    thresholds = {
        "independent_projects": policy.minimum_independent_projects,
        "independent_properties": policy.minimum_independent_properties,
        "independent_vendors": policy.minimum_independent_vendors,
        "independent_markets": policy.minimum_independent_markets,
    }
    for field, minimum in thresholds.items():
        if support[field] < minimum:
            reasons.append(f"insufficient_{field}")
    if coverage_days < policy.minimum_date_coverage_days:
        reasons.append("insufficient_date_coverage")
    if eligible.empty:
        reasons.append("no_qualifying_reviewed_outcomes")
    elif float(independent["market_id"].value_counts(normalize=True).max()) > (
        policy.maximum_market_concentration
    ):
        reasons.append("excessive_market_concentration")

    raw: dict[str, float] = {}
    candidate: dict[str, float] = {}
    uncertainty: dict[str, float] = {}
    component_support: dict[str, dict[str, int]] = {}
    component_coverage: dict[str, dict[str, object]] = {}
    direction_stability: dict[str, float | None] = {}
    for component in MARKET_COMPONENTS:
        source_group = eligible.loc[eligible["component"].eq(component)]
        group = independent.loc[independent["component"].eq(component)]
        component_dates = sorted(group["effective_date"].dropna())
        component_support[component] = {
            "eligible_rows": int(len(source_group)),
            "independent_outcome_units": int(len(group)),
            "independent_projects": int(source_group["project_id"].nunique()),
            "independent_properties": int(source_group["property_id"].nunique()),
            "independent_vendors": int(source_group["vendor_id"].nunique()),
            "independent_markets": int(group["market_id"].nunique()),
            "independent_zips": int(group["zip_code"].nunique()),
        }
        component_coverage[component] = {
            "first": component_dates[0].isoformat() if component_dates else None,
            "last": component_dates[-1].isoformat() if component_dates else None,
            "calendar_days": (
                (component_dates[-1] - component_dates[0]).days + 1
                if component_dates
                else 0
            ),
        }
        for field, minimum in thresholds.items():
            if component_support[component][field] < minimum:
                reasons.append(f"insufficient_{component}_{field}")
        if (
            component_coverage[component]["calendar_days"]
            < policy.minimum_date_coverage_days
        ):
            reasons.append(f"insufficient_{component}_date_coverage")
        ratios = pd.to_numeric(group["residual_ratio"], errors="coerce").dropna()
        if ratios.empty:
            raw_factor = 1.0
            shrunk = 1.0
            mad = 0.0
            reasons.append(f"missing_{component}_outcomes")
            stable_share = None
        else:
            raw_factor = float(ratios.median())
            project_count = int(group["project_id"].nunique())
            credibility = project_count / (
                project_count + policy.prior_equivalent_projects
            )
            shrunk = 1.0 + credibility * (raw_factor - 1.0)
            shrunk = min(max(shrunk, policy.factor_floor), policy.factor_cap)
            mad = float((ratios - raw_factor).abs().median())
            market_directions = (
                group.assign(_ratio=pd.to_numeric(group["residual_ratio"]))
                .groupby("market_id")["_ratio"]
                .median()
                .map(lambda value: 0 if math.isclose(value, 1.0) else 1 if value > 1 else -1)
            )
            direction = 0 if math.isclose(raw_factor, 1.0) else 1 if raw_factor > 1 else -1
            if direction and not market_directions.empty:
                stable_share = float((market_directions == direction).mean())
                if stable_share < 0.75:
                    reasons.append(f"unstable_{component}_direction")
            else:
                stable_share = 1.0
        raw[component] = raw_factor
        candidate[component] = shrunk
        uncertainty[component] = mad
        direction_stability[component] = stable_share
    reasons = list(dict.fromkeys(reasons))
    return MarketChallengerResult(
        status="NOT_READY" if reasons else "REVIEW_REQUIRED",
        candidate_factor_by_component=candidate,
        raw_factor_by_component=raw,
        uncertainty_mad_by_component=uncertainty,
        support=support,
        support_by_component=component_support,
        date_coverage=date_coverage,
        date_coverage_by_component=component_coverage,
        direction_stability_by_component=direction_stability,
        reason_codes=tuple(reasons),
        policy=policy,
        compatibility=bound_context,
        training_membership_sha256=_membership_sha256(eligible),
    )


def evaluate_market_challenger(
    test_rows: pd.DataFrame,
    challenger: MarketChallengerResult,
    *,
    training_rows: pd.DataFrame,
) -> dict[str, object]:
    """Compare identical rows after proving identity-closed future holdout.

    ``training_rows`` must be the exact eligible membership used to fit the
    challenger.  The aggregate digest binds that membership without publishing
    row identifiers.  Every property/project/document/family/vendor/market/ZIP
    identity must be disjoint, and test dates must follow training dates.
    """

    if "eligible" in test_rows:
        _require_boolean_eligibility(test_rows, require_all=True)
    required = {
        "record_id",
        "component",
        "baseline_amount",
        "time_normalized_outcome_amount",
        "effective_date",
        "scope_id",
        "market_id",
        *_IDENTITY_COLUMNS,
    }
    missing = required.difference(test_rows.columns).union(
        required.difference(training_rows.columns)
    )
    if missing:
        raise ValueError(f"market evaluation is missing columns: {sorted(missing)}")
    if "eligible" in training_rows:
        _require_boolean_eligibility(training_rows, require_all=True)
    if _membership_sha256(training_rows) != challenger.training_membership_sha256:
        raise ValueError("market evaluation training membership does not match fit")
    leakage_fields = []
    for field in _IDENTITY_COLUMNS:
        train_values = set(training_rows[field].astype(str))
        test_values = set(test_rows[field].astype(str))
        if train_values.intersection(test_values):
            leakage_fields.append(field)
    if leakage_fields:
        raise ValueError(
            "market evaluation identity leakage: " + ", ".join(leakage_fields)
        )
    train_dates = pd.to_datetime(training_rows["effective_date"], errors="raise")
    test_dates = pd.to_datetime(test_rows["effective_date"], errors="raise")
    if not train_dates.empty and not test_dates.empty and test_dates.min() <= train_dates.max():
        raise ValueError("market evaluation is not a strict future holdout")
    evaluated = test_rows.copy()
    actual = pd.to_numeric(
        evaluated["time_normalized_outcome_amount"], errors="coerce"
    )
    baseline = pd.to_numeric(evaluated["baseline_amount"], errors="coerce")
    factors = evaluated["component"].map(
        challenger.candidate_factor_by_component
    )
    candidate = baseline * factors
    baseline_metrics = _metrics(actual, baseline)
    candidate_metrics = _metrics(actual, candidate)
    criteria = {
        "central_error_improved": (
            candidate_metrics["mae"] < baseline_metrics["mae"]
            if challenger.policy.require_central_error_improvement
            else True
        ),
        "p95_non_degraded": (
            candidate_metrics["p95_absolute_error"]
            <= baseline_metrics["p95_absolute_error"]
            if challenger.policy.require_p95_non_degradation
            else True
        ),
        "no_missing_predictions": candidate_metrics["missingness_rate"] == 0,
        "support_ready": challenger.status == "REVIEW_REQUIRED",
    }
    grouped_metrics: dict[str, dict[str, object]] = {}
    for dimension in ("scope_id", "market_id"):
        groups: dict[str, object] = {}
        for ordinal, (_, group) in enumerate(
            evaluated.groupby(dimension, sort=True), start=1
        ):
            positions = group.index
            groups[f"{dimension}_group_{ordinal:03d}"] = {
                "support": int(len(group)),
                "baseline": _metrics(actual.loc[positions], baseline.loc[positions]),
                "challenger": _metrics(actual.loc[positions], candidate.loc[positions]),
            }
        grouped_metrics[dimension] = groups
    effect_values = np.array(
        list(challenger.candidate_factor_by_component.values()), dtype=float
    )
    return {
        "evaluation_version": MARKET_EVALUATION_VERSION,
        "identical_eligible_rows": len(evaluated),
        "row_membership_equal": True,
        "row_membership_sha256": _membership_sha256(evaluated),
        "split_proof": {
            "training_membership_matches_fit": True,
            "identity_fields_disjoint": list(_IDENTITY_COLUMNS),
            "strict_future_holdout": True,
        },
        "metrics": {
            "baseline": baseline_metrics,
            "challenger": candidate_metrics,
        },
        "criteria": criteria,
        "grouped_metrics": grouped_metrics,
        "effect_distribution": {
            "minimum": float(effect_values.min()),
            "maximum": float(effect_values.max()),
            "capped_components": sorted(
                component
                for component, value in challenger.candidate_factor_by_component.items()
                if math.isclose(value, challenger.policy.factor_floor)
                or math.isclose(value, challenger.policy.factor_cap)
            ),
        },
        "reviewer_ready": all(criteria.values()),
        "production_promoted": False,
        "learned_weight": 0.0,
        "private_identifiers_included": False,
    }


def _membership_sha256(frame: pd.DataFrame) -> str:
    """Bind exact fit inputs and membership without exposing private values."""

    missing = set(_MEMBERSHIP_BINDING_COLUMNS).difference(frame.columns)
    if missing:
        raise ValueError(
            f"market membership binding is missing columns: {sorted(missing)}"
        )
    if frame["record_id"].astype(str).duplicated().any():
        raise ValueError("market membership binding requires unique record_id values")

    def canonical(value: object) -> object:
        if value is None or pd.isna(value):
            return {"type": "null"}
        if isinstance(value, (bool, np.bool_)):
            return {"type": "bool", "value": bool(value)}
        if isinstance(value, (int, np.integer)):
            return {"type": "int", "value": int(value)}
        if isinstance(value, (float, np.floating)):
            numeric = float(value)
            return {"type": "float", "value": numeric.hex()}
        if isinstance(value, date):
            return {"type": "date", "value": value.isoformat()}
        return {"type": "text", "value": str(value)}

    rows = []
    for _, row in frame.sort_values("record_id", kind="stable").iterrows():
        rows.append(
            {
                column: canonical(row[column])
                for column in _MEMBERSHIP_BINDING_COLUMNS
            }
        )
    payload = json.dumps(rows, sort_keys=True, separators=(",", ":"))
    return sha256(payload.encode("utf-8")).hexdigest()


def _metrics(actual: pd.Series, prediction: pd.Series) -> dict[str, float]:
    valid = actual.notna() & prediction.notna()
    missingness = 1.0 - float(valid.mean()) if len(actual) else 1.0
    if not valid.any():
        return {
            "mae": math.nan,
            "weighted_mae": math.nan,
            "signed_error": math.nan,
            "underestimation_rate": math.nan,
            "p90_absolute_error": math.nan,
            "p95_absolute_error": math.nan,
            "missingness_rate": missingness,
        }
    observed = actual.loc[valid].astype(float).to_numpy()
    predicted = prediction.loc[valid].astype(float).to_numpy()
    error = predicted - observed
    absolute = np.abs(error)
    weights = np.maximum(observed, 1e-9)
    return {
        "mae": float(np.mean(absolute)),
        "weighted_mae": float(np.average(absolute, weights=weights)),
        "signed_error": float(np.mean(error)),
        "underestimation_rate": float(np.mean(error < 0)),
        "p90_absolute_error": float(np.quantile(absolute, 0.90)),
        "p95_absolute_error": float(np.quantile(absolute, 0.95)),
        "missingness_rate": missingness,
    }


def _assert_identity_closed(frame: pd.DataFrame, role_column: str) -> None:
    for column in _IDENTITY_COLUMNS:
        if not frame.empty and frame.groupby(column)[role_column].nunique().max() > 1:
            raise AssertionError(f"{column} leaked across {role_column}")


__all__ = [
    "DEFAULT_MARKET_POLICY",
    "MARKET_CHALLENGER_VERSION",
    "MARKET_COMPONENTS",
    "MARKET_ELIGIBILITY_VERSION",
    "MARKET_EVALUATION_VERSION",
    "MARKET_SPLIT_VERSION",
    "MarketChallengerPolicy",
    "MarketChallengerResult",
    "MarketCompatibilityContext",
    "assign_market_challenger_splits",
    "evaluate_market_challenger",
    "fit_market_challenger",
    "qualify_market_outcomes",
]
