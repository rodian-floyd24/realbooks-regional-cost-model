from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from realbooks_cost_model.geo.zipcodes import normalize_zip_code


@dataclass(frozen=True)
class SupportThresholds:
    min_support_zip: int = 10
    min_support_zone: int = 15
    min_support_county: int = 20
    min_support_cbsa: int = 25
    min_support_state: int = 30
    max_cost_cv: float = 1.0


GEO_COLUMNS = {
    "zip": ("normalized_zip", "zip_code"),
    "zone": ("zone_id",),
    "city": ("city",),
    "county": ("county_fips", "county_name"),
    "cbsa": ("cbsa_code",),
    "state": ("state",),
}

# Source types that are priors/assumptions, not observed transaction evidence.
# They must never increase support counts, credibility weight, or geography
# validation in the canonical pricing resolver (ADR 0010 for synthetic).
NON_OBSERVED_SOURCE_TYPES = frozenset({"seed", "synthetic"})


def exclude_non_observed_sources(df: pd.DataFrame) -> pd.DataFrame:
    """Drop seed/synthetic rows so only observed transactions carry evidence.

    Defense in depth: the synthetic lane carries three labels (``source_type``,
    ``model_role``, ``observed_transaction``), so a frame that lost its
    ``source_type`` column (e.g. through a column subset) is still filtered by
    the surviving labels rather than passing wholesale as observed evidence.
    """
    mask = pd.Series(False, index=df.index)
    if "source_type" in df.columns:
        source_type = df["source_type"].fillna("").astype(str).str.strip().str.lower()
        mask |= source_type.isin(NON_OBSERVED_SOURCE_TYPES)
    if "model_role" in df.columns:
        model_role = df["model_role"].fillna("").astype(str).str.strip().str.lower()
        mask |= model_role == "synthetic_scenario_prior"
    if "observed_transaction" in df.columns:
        # Handles bool and CSV-string forms; NaN/unknown is NOT treated as
        # synthetic (absence of the label is not evidence of a prior).
        observed = df["observed_transaction"].fillna("").astype(str).str.strip().str.lower()
        mask |= observed.isin({"false", "0"})
    return df[~mask]


def format_geo_id(value: Any) -> str | None:
    """Render one geography identifier as a stable string key.

    Integral floats render without the ``.0`` suffix: a numeric-typed
    county_fips/cbsa_code column upcast to float by a left join with missing
    ZIPs must still produce the same key ("12115") as the raw reference row,
    or support lookups silently miss.
    """
    if value is None or pd.isna(value):
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text = str(value).strip()
    return text or None


def build_geographic_support_table(
    transactions: pd.DataFrame,
    geo_reference: pd.DataFrame | None = None,
    thresholds: SupportThresholds = SupportThresholds(),
) -> pd.DataFrame:
    """Compute support diagnostics by service category and geography."""
    output_columns = [
        "service_category",
        "geo_level",
        "geo_id",
        "geo_label",
        "support_count",
        "median_cost",
        "mean_cost",
        "std_cost",
        "iqr_cost",
        "min_cost",
        "max_cost",
        "most_recent_transaction_date",
        "oldest_transaction_date",
        "recency_days",
        "cost_cv",
        "is_credible",
        "credibility_reason",
    ]
    if transactions.empty or "service_category" not in transactions.columns:
        return pd.DataFrame(columns=output_columns)

    df = transactions.copy()
    cost_col = "observed_cost" if "observed_cost" in df.columns else "amount" if "amount" in df.columns else None
    if cost_col is None:
        return pd.DataFrame(columns=output_columns)
    df[cost_col] = pd.to_numeric(df[cost_col], errors="coerce")
    df = df[df[cost_col].notna() & (df[cost_col] >= 0)]
    # Seed-pricing and synthetic scenario-prior rows are priors, not live
    # transaction evidence. They must never increase support counts used by
    # the canonical pricing resolver.
    df = exclude_non_observed_sources(df)
    df["service_category"] = df["service_category"].map(_normalize_category)
    df = df[df["service_category"].notna()]
    df = _normalize_transaction_zips(df)
    df = _enrich_with_geo_reference(df, geo_reference)

    if "transaction_date" in df.columns:
        df["transaction_date"] = pd.to_datetime(df["transaction_date"], errors="coerce")
        max_date = pd.Timestamp.today().normalize()
    else:
        max_date = pd.NaT

    rows: list[dict[str, Any]] = []
    for geo_level, candidates in GEO_COLUMNS.items():
        column = next((candidate for candidate in candidates if candidate in df.columns), None)
        if column is None:
            continue
        rows.extend(_group_rows(df, cost_col, geo_level, column, thresholds, max_date))

    rows.extend(_group_rows(df, cost_col, "service_category_baseline", None, thresholds, max_date))
    return pd.DataFrame(rows, columns=output_columns).sort_values(["service_category", "geo_level", "geo_id"]).reset_index(drop=True)


def get_support_for_geo(
    support_table: pd.DataFrame,
    service_category: str,
    geo_level: str,
    geo_id: str,
) -> dict[str, Any]:
    """Return support diagnostics for a service/geography cell."""
    if support_table.empty:
        return {}
    service = _normalize_category(service_category)
    rows = support_table[
        (support_table["service_category"] == service)
        & (support_table["geo_level"] == geo_level)
        & (support_table["geo_id"].astype(str) == (format_geo_id(geo_id) or ""))
    ]
    if rows.empty:
        return {}
    return rows.iloc[0].to_dict()


def _group_rows(
    df: pd.DataFrame,
    cost_col: str,
    geo_level: str,
    geo_column: str | None,
    thresholds: SupportThresholds,
    max_date: pd.Timestamp,
) -> list[dict[str, Any]]:
    group_columns = ["service_category"] if geo_column is None else ["service_category", geo_column]
    rows: list[dict[str, Any]] = []
    for key, group in df.dropna(subset=group_columns).groupby(group_columns, sort=True, dropna=False):
        if geo_column is None:
            service_category = key[0] if isinstance(key, tuple) else key
            geo_id = service_category
            geo_label = service_category
        else:
            service_category, raw_geo_id = key
            geo_id = format_geo_id(raw_geo_id)
            if geo_id is None:
                continue
            geo_label = geo_id
        costs = group[cost_col].astype(float)
        count = int(len(costs))
        q1 = costs.quantile(0.25)
        q3 = costs.quantile(0.75)
        mean = float(costs.mean())
        std = float(costs.std(ddof=1)) if count > 1 else 0.0
        cost_cv = None if mean == 0 else float(std / mean)
        oldest, newest, recency_days = _date_summary(group, max_date)
        credible, reason = _credibility(count, geo_level, cost_cv, service_category, thresholds)
        rows.append(
            {
                "service_category": service_category,
                "geo_level": geo_level,
                "geo_id": str(geo_id),
                "geo_label": geo_label,
                "support_count": count,
                "median_cost": float(costs.median()),
                "mean_cost": mean,
                "std_cost": std,
                "iqr_cost": float(q3 - q1),
                "min_cost": float(costs.min()),
                "max_cost": float(costs.max()),
                "most_recent_transaction_date": newest,
                "oldest_transaction_date": oldest,
                "recency_days": recency_days,
                "cost_cv": cost_cv,
                "is_credible": credible,
                "credibility_reason": reason,
            }
        )
    return rows


def _credibility(count: int, geo_level: str, cost_cv: float | None, service_category: str | None, thresholds: SupportThresholds) -> tuple[bool, str]:
    if not service_category:
        return False, "missing_service_category"
    minimum = {
        "zip": thresholds.min_support_zip,
        "zone": thresholds.min_support_zone,
        "county": thresholds.min_support_county,
        "cbsa": thresholds.min_support_cbsa,
        "state": thresholds.min_support_state,
        "city": thresholds.min_support_zone,
        "service_category_baseline": 1,
    }.get(geo_level, thresholds.min_support_state)
    if count < minimum:
        return False, f"support_below_minimum_{minimum}"
    if cost_cv is not None and cost_cv > thresholds.max_cost_cv and count < minimum * 3:
        return False, "cost_cv_too_high"
    return True, "credible"


def _date_summary(group: pd.DataFrame, max_date: pd.Timestamp) -> tuple[str | None, str | None, int | None]:
    if "transaction_date" not in group.columns:
        return None, None, None
    dates = group["transaction_date"].dropna()
    if dates.empty or pd.isna(max_date):
        return None, None, None
    oldest = dates.min()
    newest = dates.max()
    return oldest.date().isoformat(), newest.date().isoformat(), max(0, int((max_date - newest).days))


def _normalize_category(value: Any) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip().lower()
    return text or None


def _normalize_zip_or_none(value: Any) -> str | None:
    try:
        return normalize_zip_code(value)
    except ValueError:
        return None


def _normalize_transaction_zips(df: pd.DataFrame) -> pd.DataFrame:
    normalized = df.copy()
    if "normalized_zip" in normalized.columns:
        normalized["normalized_zip"] = normalized["normalized_zip"].map(_normalize_zip_or_none)
    elif "zip_code" in normalized.columns:
        normalized["normalized_zip"] = normalized["zip_code"].map(_normalize_zip_or_none)
    else:
        normalized["normalized_zip"] = None
    return normalized


def _enrich_with_geo_reference(df: pd.DataFrame, geo_reference: pd.DataFrame | None) -> pd.DataFrame:
    if geo_reference is None or geo_reference.empty or "zip_code" not in geo_reference.columns:
        return df

    reference = geo_reference.copy()
    reference["normalized_zip"] = reference["zip_code"].map(_normalize_zip_or_none)
    reference = reference[reference["normalized_zip"].notna()]
    if reference.empty:
        return df

    enrich_columns = [
        "normalized_zip",
        "zip_code",
        "zone_id",
        "region_zone_id",
        "city",
        "county_fips",
        "county_name",
        "county",
        "cbsa_code",
        "state",
    ]
    reference = reference[[column for column in enrich_columns if column in reference.columns]]
    # keep="first" matches the resolver's _reference_row (rows.iloc[0]) and the
    # crosswalk convention that a multi-county ZIP's primary county row comes
    # first. keep="last" credited support to one county while the resolver
    # walked another (e.g. ZIP 34224: support -> Charlotte, walk -> Sarasota).
    reference = reference.drop_duplicates(subset=["normalized_zip"], keep="first")
    merged = df.merge(reference, on="normalized_zip", how="left", suffixes=("", "_reference"))

    for column in GEO_COLUMNS["zone"] + GEO_COLUMNS["city"] + GEO_COLUMNS["county"] + GEO_COLUMNS["cbsa"] + GEO_COLUMNS["state"]:
        reference_column = f"{column}_reference"
        if reference_column not in merged.columns:
            continue
        if column in merged.columns:
            merged[column] = merged[column].where(merged[column].notna() & (merged[column].astype(str).str.strip() != ""), merged[reference_column])
        else:
            merged[column] = merged[reference_column]
        merged = merged.drop(columns=[reference_column])

    if "zip_code_reference" in merged.columns:
        if "zip_code" in merged.columns:
            merged["zip_code"] = merged["zip_code"].where(merged["zip_code"].notna() & (merged["zip_code"].astype(str).str.strip() != ""), merged["zip_code_reference"])
        else:
            merged["zip_code"] = merged["zip_code_reference"]
        merged = merged.drop(columns=["zip_code_reference"])

    return merged
