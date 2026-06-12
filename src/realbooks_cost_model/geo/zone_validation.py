from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from realbooks_cost_model.geo.geo_crosswalks import load_zip_crosswalk, normalize_county_name, summarize_zip_crosswalk
from realbooks_cost_model.geo.taxonomy import GeoValidationStatus
from realbooks_cost_model.models.credibility import classify_support
from realbooks_cost_model.models.baseline_estimators import (
    build_validation_splits,
    compute_holdout_metrics,
)


LIMITATION_LANGUAGE = (
    "This geographic validation is exploratory and does not finalize pricing zones. "
    "Census/HUD geography can validate administrative consistency, but cost-zone "
    "validity also requires observed transaction support, out-of-sample prediction "
    "performance, and human review. ZCTAs are approximate ZIP representations and "
    "should not be treated as official USPS delivery boundaries."
)


def load_k5_cleaned_transactions(path: str | Path = "data/processed/k5_2023_historical_transactions_cleaned.csv") -> pd.DataFrame:
    """Load cleaned K5 transactions for geographic validation."""
    input_path = Path(path)
    if not input_path.exists():
        raise FileNotFoundError(f"Cleaned K5 transactions not found: {input_path}")
    df = pd.read_csv(
        input_path,
        dtype={"zip_code": "string", "observation_id": "string", "property_id": "string"},
    )
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    return df


def validate_k5_zips(transactions: pd.DataFrame, crosswalk: pd.DataFrame) -> pd.DataFrame:
    """Validate observed K5 ZIP/county/city values against crosswalk rows."""
    _require_columns(
        transactions,
        ("zip_code", "county", "city", "region_zone_id", "region_zone_name", "geo_assignment_method"),
    )
    crosswalk_summary = summarize_zip_crosswalk(crosswalk)
    rows: list[dict[str, Any]] = []
    for zip_code, group in transactions.groupby("zip_code", dropna=False, sort=True):
        observed_counties = sorted({normalize_county_name(value) for value in group["county"].dropna().unique()})
        observed_cities = sorted(str(value).strip() for value in group["city"].dropna().unique())
        region_ids = sorted(str(value) for value in group["region_zone_id"].dropna().unique())
        region_names = sorted(str(value) for value in group["region_zone_name"].dropna().unique())
        methods = sorted(str(value) for value in group["geo_assignment_method"].dropna().unique())
        reference = crosswalk_summary[crosswalk_summary["zip_code"] == zip_code]

        if reference.empty:
            status = "insufficient_reference_data"
            county_status = "missing_reference"
            city_status = "missing_reference"
            notes = "ZIP not found in documented crosswalk."
            authoritative_counties = ""
            authoritative_cbsas = ""
            is_multi = False
        else:
            ref = reference.iloc[0]
            authoritative_counties = ref["county_values"]
            authoritative_cbsas = ref["cbsa_values"]
            ref_county_set = set(authoritative_counties.split(";")) if authoritative_counties else set()
            county_match = set(observed_counties).issubset(ref_county_set)
            county_status = "matches_authoritative" if county_match else "county_mismatch"
            ref_cities = set(ref["city_or_place_values"].split(";")) if ref["city_or_place_values"] else set()
            city_status = "matches_authoritative" if set(observed_cities).intersection(ref_cities) else "needs_review"
            is_multi = bool(ref["is_multi_county_zip"])
            if not county_match:
                status = "inconsistent"
                notes = "Observed county values disagree with documented crosswalk."
            elif is_multi:
                status = GeoValidationStatus.ADMIN_VALIDATED_WITH_WARNING.value
                notes = "ZIP has multiple county mappings; primary county should be reviewed."
            else:
                status = GeoValidationStatus.ADMINISTRATIVELY_VALIDATED.value
                notes = "Observed county aligns with documented crosswalk."

        rows.append(
            {
                "zip_code": zip_code,
                "transaction_count": int(len(group)),
                "current_region_zone_id": ";".join(region_ids),
                "current_region_zone_name": ";".join(region_names),
                "current_geo_assignment_method": ";".join(methods),
                "observed_county_values": ";".join(observed_counties),
                "observed_city_values": ";".join(observed_cities),
                "authoritative_county_values": authoritative_counties,
                "authoritative_cbsa_values": authoritative_cbsas,
                "county_match_status": county_status,
                "city_match_status": city_status,
                "is_multi_county_zip": is_multi,
                "support_class": classify_support(len(group)),
                "validation_status": status,
                "validation_notes": notes,
            }
        )
    return pd.DataFrame(rows)


def validate_provisional_zones(transactions: pd.DataFrame, zip_validation: pd.DataFrame, crosswalk: pd.DataFrame) -> pd.DataFrame:
    """Validate current provisional region-zone composition and support."""
    _require_columns(
        transactions,
        (
            "zip_code",
            "county",
            "city",
            "region_zone_id",
            "region_zone_name",
            "geo_assignment_method",
            "service_category",
            "sub_category",
            "amount",
        ),
    )
    _require_columns(zip_validation, ("zip_code", "validation_status", "is_multi_county_zip"))
    crosswalk_summary = summarize_zip_crosswalk(crosswalk)
    enriched = transactions.merge(
        crosswalk_summary[["zip_code", "cbsa_values", "is_multi_county_zip"]],
        on="zip_code",
        how="left",
    )
    service_medians = enriched.groupby("service_category")["amount"].transform("median")
    enriched["category_adjusted_residual"] = enriched["amount"] - service_medians
    rows = []
    for zone_id, group in enriched.groupby("region_zone_id", dropna=False, sort=True):
        zips = sorted(group["zip_code"].dropna().unique())
        zip_issues = zip_validation[zip_validation["zip_code"].isin(zips)]
        counties = sorted(group["county"].dropna().unique())
        cbsas = sorted(set(";".join(group["cbsa_values"].dropna().astype(str)).split(";")) - {""})
        issue_flags = []
        if len(counties) > 1:
            issue_flags.append("zone_spans_multiple_counties")
        if len(cbsas) > 1:
            issue_flags.append("zone_spans_multiple_cbsas")
        if len(group) < 25:
            issue_flags.append("zone_has_fewer_than_25_observations")
        cv = _cv(group["amount"])
        if cv is not None and cv > 2.0:
            issue_flags.append("high_internal_cost_dispersion")
        if zip_issues["validation_status"].isin(["inconsistent", "insufficient_reference_data", "needs_review"]).any():
            issue_flags.append("contains_zip_with_authoritative_mapping_issue")
        if group["geo_assignment_method"].astype(str).eq("state_fallback").any():
            issue_flags.append("contains_state_fallback_assignment")
        category_mix = group["service_category"].dropna().value_counts(normalize=True)
        if not category_mix.empty and category_mix.iloc[0] > 0.65:
            issue_flags.append("category_mix_imbalance")
        rows.append(
            {
                "region_zone_id": zone_id,
                "region_zone_name": ";".join(sorted(group["region_zone_name"].dropna().astype(str).unique())),
                "zip_count": len(zips),
                "transaction_count": int(len(group)),
                "counties_represented": ";".join(counties),
                "cities_represented": ";".join(sorted(group["city"].dropna().astype(str).unique())),
                "cbsas_represented": ";".join(cbsas),
                "zips_included": ";".join(zips),
                "zips_missing_from_authoritative_crosswalk": ";".join(
                    zip_issues.loc[
                        zip_issues["validation_status"] == "insufficient_reference_data",
                        "zip_code",
                    ]
                ),
                "multi_county_zip_count": int(zip_issues["is_multi_county_zip"].sum()),
                "support_class": classify_support(len(group)),
                "category_coverage": int(group["service_category"].nunique()),
                "service_category_count": int(group["service_category"].nunique()),
                "sub_category_count": int(group["sub_category"].nunique()),
                "total_amount": float(group["amount"].sum()),
                "median_amount": float(group["amount"].median()),
                "iqr_amount": float(group["amount"].quantile(0.75) - group["amount"].quantile(0.25)),
                "coefficient_of_variation": cv,
                "category_adjusted_residual_median": float(group["category_adjusted_residual"].median()),
                "category_adjusted_residual_iqr": float(
                    group["category_adjusted_residual"].quantile(0.75)
                    - group["category_adjusted_residual"].quantile(0.25)
                ),
                "issue_flags": ";".join(issue_flags) if issue_flags else "none",
                "geographic_validation_status": (
                    "needs_review"
                    if issue_flags
                    else GeoValidationStatus.ADMIN_VALIDATED_WITH_WARNING.value
                ),
            }
        )
    return pd.DataFrame(rows)


def evaluate_geographic_groupings(transactions: pd.DataFrame, crosswalk: pd.DataFrame) -> pd.DataFrame:
    """Compare service-only, ZIP, region, county, and CBSA median groupings."""
    df = _transactions_with_cbsa(transactions, crosswalk)
    models = {
        "service_category_median": ["service_category"],
        "service_zip_median": ["service_category", "zip_code"],
        "service_region_zone_median": ["service_category", "region_zone_id"],
        "service_county_median": ["service_category", "county"],
        "service_cbsa_median": ["service_category", "cbsa_code"],
    }
    rows = []
    for split_name, train_idx, test_idx in build_validation_splits(df):
        train = df.loc[train_idx]
        test = df.loc[test_idx]
        global_median = train["amount"].median()
        for model_name, columns in models.items():
            predictions = _median_predictions(train, test, columns, global_median)
            rows.append({"model": model_name, "split": split_name, **compute_holdout_metrics(test["amount"], predictions)})
    return pd.DataFrame(rows).sort_values(["split", "mae"]).reset_index(drop=True)


def build_support_count_diagnostics(transactions: pd.DataFrame, crosswalk: pd.DataFrame) -> pd.DataFrame:
    """Build support-count diagnostics by geography and service category.

    Counts are transaction counts, not independent contractor quotes. They are
    intended to expose sparse ZIP/category cells before fallback and credibility
    weighting are interpreted as strong local evidence.
    """
    _require_columns(transactions, ("zip_code", "county", "service_category", "amount"))
    df = _transactions_with_cbsa(transactions, crosswalk)
    rows: list[dict[str, Any]] = []
    geography_specs = [
        ("zip_code", "zip_code"),
        ("county", "county"),
        ("cbsa", "cbsa_code"),
    ]

    for geography_level, geography_column in geography_specs:
        rows.extend(_support_rows(df, geography_level, geography_column, service_column=None))
        rows.extend(_support_rows(df, geography_level, geography_column, service_column="service_category"))

    rows.extend(_support_rows(df, "service_category", "service_category", service_column=None))
    return pd.DataFrame(rows).sort_values(["diagnostic_level", "geography_level", "geography_value", "service_category"]).reset_index(drop=True)


def build_zone_recommendations(zone_summary: pd.DataFrame, geographic_performance: pd.DataFrame) -> pd.DataFrame:
    """Build keep/merge/split/review recommendations for provisional zones."""
    _require_columns(zone_summary, ("region_zone_id", "transaction_count", "support_class", "geographic_validation_status", "issue_flags"))
    _require_columns(geographic_performance, ("model", "split", "mae"))
    grouped = geographic_performance[geographic_performance["split"].str.startswith("group_property_id")]
    grouped_mae = grouped.groupby("model")["mae"].mean().to_dict()
    service_mae = grouped_mae.get("service_category_median")
    region_mae = grouped_mae.get("service_region_zone_median")
    region_improves = bool(region_mae is not None and service_mae is not None and region_mae < service_mae)
    rows = []
    for _, row in zone_summary.iterrows():
        flags = set(str(row["issue_flags"]).split(";")) if row["issue_flags"] else set()
        if "contains_state_fallback_assignment" in flags:
            recommendation = "manual_review_required"
            rationale = "Zone includes state-fallback assignments and should not be treated as validated."
        elif row["transaction_count"] < 25:
            recommendation = "needs_more_data"
            rationale = "Zone has fewer than 25 observations."
        elif "zone_spans_multiple_counties" in flags or "zone_spans_multiple_cbsas" in flags:
            recommendation = "split_required"
            rationale = "Zone spans multiple administrative geographies without enough validation."
        elif not region_improves:
            recommendation = "merge_with_neighbor"
            rationale = "Region geography has not improved grouped validation versus service-category median."
        else:
            recommendation = "keep_for_mvp"
            rationale = "Zone has support and geography did not trigger major validation issues."
        rows.append(
            {
                "region_zone_id": row["region_zone_id"],
                "transaction_count": int(row["transaction_count"]),
                "support_class": row["support_class"],
                "geographic_validation_status": row["geographic_validation_status"],
                "statistical_validation_status": "improves_grouped_mae" if region_improves else "does_not_improve_grouped_mae",
                "recommendation": recommendation,
                "rationale": rationale,
            }
        )
    return pd.DataFrame(rows)


def run_k5_geographic_zone_validation(
    transactions_path: str | Path = "data/processed/k5_2023_historical_transactions_cleaned.csv",
    crosswalk_path: str | Path | None = None,
    reports_dir: str | Path = "reports",
) -> dict[str, pd.DataFrame]:
    """Run the K5 geographic validation workflow and write reports/tables."""
    reports = Path(reports_dir)
    tables_dir = reports / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)
    transactions = load_k5_cleaned_transactions(transactions_path)
    crosswalk = load_zip_crosswalk(crosswalk_path)
    crosswalk_summary = summarize_zip_crosswalk(crosswalk)
    zip_validation = validate_k5_zips(transactions, crosswalk)
    zone_summary = validate_provisional_zones(transactions, zip_validation, crosswalk)
    support_diagnostics = build_support_count_diagnostics(transactions, crosswalk)
    geo_performance = evaluate_geographic_groupings(transactions, crosswalk)
    recommendations = build_zone_recommendations(zone_summary, geo_performance)

    crosswalk_summary.to_csv(tables_dir / "k5_zip_county_cbsa_crosswalk.csv", index=False)
    zone_summary.to_csv(tables_dir / "k5_zone_validation_summary.csv", index=False)
    zip_validation.to_csv(tables_dir / "k5_zone_support_diagnostics.csv", index=False)
    support_diagnostics.to_csv(tables_dir / "k5_support_count_diagnostics.csv", index=False)
    recommendations.to_csv(tables_dir / "k5_zone_recommendations.csv", index=False)
    geo_performance.to_csv(tables_dir / "k5_geographic_grouping_performance.csv", index=False)
    (reports / "k5_geographic_zone_validation.md").write_text(
        render_geographic_validation_report(zip_validation, zone_summary, geo_performance, recommendations),
        encoding="utf-8",
    )
    return {
        "crosswalk": crosswalk_summary,
        "zip_validation": zip_validation,
        "zone_summary": zone_summary,
        "support_diagnostics": support_diagnostics,
        "geographic_performance": geo_performance,
        "recommendations": recommendations,
    }


def render_geographic_validation_report(
    zip_validation: pd.DataFrame,
    zone_summary: pd.DataFrame,
    geographic_performance: pd.DataFrame,
    recommendations: pd.DataFrame,
) -> str:
    """Render Markdown report for K5 geographic validation."""
    grouped = geographic_performance[geographic_performance["split"].str.startswith("group_property_id")]
    grouped_summary = grouped.groupby("model", as_index=False)["mae"].mean().sort_values("mae")
    return "\n".join(
        [
            "# K5 Geographic Zone Validation",
            "",
            "## Executive Summary",
            "",
            "This report validates current provisional RealBooks/K5 regional zones against documented ZIP/county/CBSA geography and observed K5 transaction support. It does not finalize pricing zones.",
            "",
            "## Data Sources Used",
            "",
            "The workflow uses a documented K5 ZIP subset structured like HUD-USPS ZIP-county/CBSA crosswalk data. Full HUD-USPS and Census TIGER/Line files should replace or augment this subset for broader coverage. ZCTAs are approximate ZIP representations and should not be treated as official USPS delivery boundaries.",
            "",
            "## K5 ZIP Validation Summary",
            "",
            zip_validation.to_markdown(index=False),
            "",
            "## Current Provisional Zone Validation",
            "",
            zone_summary[["region_zone_id", "transaction_count", "counties_represented", "cbsas_represented", "support_class", "issue_flags", "geographic_validation_status"]].to_markdown(index=False),
            "",
            "## Geographic Grouping Performance Comparison",
            "",
            grouped_summary.to_markdown(index=False),
            "",
            "If geography does not improve grouped validation compared with service category alone, geography should remain an auditable fallback feature rather than a claimed accuracy improvement.",
            "",
            "## Zone-Level Recommendations",
            "",
            recommendations.to_markdown(index=False),
            "",
            "## Limitations",
            "",
            LIMITATION_LANGUAGE,
            "",
            "## Next Data Needed",
            "",
            "- Full HUD-USPS ZIP-county/CBSA crosswalk files with vintage metadata.",
            "- Census TIGER/Line county, place, CBSA, and ZCTA references for spatial review.",
            "- Property coordinates or validated addresses for parcel-level checks.",
            "- More K5/RealBooks transactions across zones and categories.",
            "- Continued grouped validation before claiming final cost zones.",
            "",
        ]
    )


def _median_predictions(train: pd.DataFrame, test: pd.DataFrame, columns: list[str], global_median: float) -> pd.Series:
    group_medians = train.groupby(columns, dropna=False)["amount"].median()
    service_medians = train.groupby("service_category")["amount"].median()
    preds = []
    for _, row in test.iterrows():
        key = tuple(row.get(col) for col in columns)
        if len(key) == 1:
            key = key[0]
        value = group_medians.get(key, np.nan)
        if pd.isna(value):
            value = service_medians.get(row.get("service_category"), global_median)
        preds.append(float(value))
    return pd.Series(preds, index=test.index)


def _transactions_with_cbsa(transactions: pd.DataFrame, crosswalk: pd.DataFrame) -> pd.DataFrame:
    crosswalk_summary = summarize_zip_crosswalk(crosswalk)
    df = transactions.merge(crosswalk_summary[["zip_code", "cbsa_values"]], on="zip_code", how="left")
    df["cbsa_code"] = df["cbsa_values"].fillna("").astype(str).str.split(";").str[0].replace("", np.nan)
    return df


def _support_rows(
    df: pd.DataFrame,
    geography_level: str,
    geography_column: str,
    service_column: str | None,
) -> list[dict[str, Any]]:
    group_columns = [geography_column] if service_column is None else [geography_column, service_column]
    rows: list[dict[str, Any]] = []
    for key, group in df.dropna(subset=[geography_column]).groupby(group_columns, dropna=False, sort=True):
        if service_column is None:
            geography_value = key[0] if isinstance(key, tuple) else key
            service_category = "all"
            diagnostic_level = geography_level
        else:
            geography_value, service_category = key
            diagnostic_level = f"{geography_level}_service_category"
        amounts = pd.to_numeric(group["amount"], errors="coerce").dropna()
        rows.append(
            {
                "diagnostic_level": diagnostic_level,
                "geography_level": geography_level,
                "geography_value": str(geography_value),
                "service_category": str(service_category),
                "support_count": int(len(group)),
                "support_class": classify_support(len(group)),
                "median_amount": float(amounts.median()) if not amounts.empty else np.nan,
                "iqr_amount": float(amounts.quantile(0.75) - amounts.quantile(0.25)) if not amounts.empty else np.nan,
            }
        )
    return rows


def _require_columns(df: pd.DataFrame, columns: tuple[str, ...]) -> None:
    missing = [column for column in columns if column not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {', '.join(missing)}")


def _cv(series: pd.Series) -> float | None:
    mean = series.mean()
    if pd.isna(mean) or mean == 0:
        return None
    return float(series.std(ddof=1) / mean)
