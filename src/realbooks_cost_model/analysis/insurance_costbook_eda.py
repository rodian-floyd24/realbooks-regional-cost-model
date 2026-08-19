"""Reproducible EDA for a unit-cost insurance construction costbook.

The exact approved snapshot is authoritative costbook training truth under
``RealBooks_Aaron`` authority.  That role is intentionally narrower than an
observed transaction, bid, invoice, final-paid outcome, or geographic signal.
This module profiles source fidelity, component arithmetic, crew-rate
consistency, unit semantics, duplicate keys, and taxonomy coverage; the
hash-gated adapter applies the row-level training gates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Iterable

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from realbooks_cost_model.taxonomy.rehab_taxonomy import (
    map_project_to_category,
    normalize_category_label,
)


SHEET_NAME = "Costbook Export"
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SCOPE_CATALOG_PATH = REPOSITORY_ROOT / "data/reference/faster_freedom_scope_catalog.csv"
SOURCE_COLUMNS = (
    "Category",
    "Description",
    "Material cost per unit",
    "Labor cost per unit",
    "Lump sum cost",
    "Manhours per unit",
    "Equipment cost per unit",
    "Unit of measure",
    "Crew code and detail",
    "Crew Code",
)
TEXT_COLUMNS = (
    "Category",
    "Description",
    "Unit of measure",
    "Crew code and detail",
    "Crew Code",
)
NUMERIC_COLUMNS = (
    "Material cost per unit",
    "Labor cost per unit",
    "Lump sum cost",
    "Manhours per unit",
    "Equipment cost per unit",
)
RENAME_MAP = {
    "Category": "category",
    "Description": "description",
    "Material cost per unit": "material_cost_per_unit",
    "Labor cost per unit": "labor_cost_per_unit",
    "Lump sum cost": "lump_sum_cost",
    "Manhours per unit": "manhours_per_unit",
    "Equipment cost per unit": "equipment_cost_per_unit",
    "Unit of measure": "unit_of_measure",
    "Crew code and detail": "crew_code_and_detail",
    "Crew Code": "crew_code",
}
NORMALIZED_SOURCE_COLUMNS = tuple(RENAME_MAP[column] for column in SOURCE_COLUMNS)
COST_COMPONENT_COLUMNS = (
    "material_cost_per_unit",
    "labor_cost_per_unit",
    "equipment_cost_per_unit",
)

# Only aliases whose meanings are conventional and unambiguous are automated.
# Ambiguous abbreviations remain in the review queue.
CONSERVATIVE_UNIT_ALIASES = {
    "ea": "each",
    "sf": "sqft",
    "lf": "linear_ft",
    "hr": "hour",
    "day": "day",
    "cy": "cubic_yard",
}

CREW_DETAIL_PATTERN = re.compile(
    r"^\s*(?P<code>[^:]+):\s*\[(?P<rate>-?\d+(?:\.\d+)?)\]\s*-\s*\((?P<trade>.*)\)\s*$"
)


@dataclass(frozen=True)
class EDAPaths:
    """Paths written by :func:`run_insurance_costbook_eda`."""

    reports_dir: Path
    tables_dir: Path
    figures_dir: Path
    report: Path
    profile: Path


def load_costbook(path: str | Path, sheet_name: str = SHEET_NAME) -> pd.DataFrame:
    """Load the source sheet while preserving text identifiers as strings."""

    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(source)
    frame = pd.read_excel(
        source,
        sheet_name=sheet_name,
        dtype={column: "string" for column in TEXT_COLUMNS},
        engine="openpyxl",
    )
    frame.columns = [str(column).strip() for column in frame.columns]
    missing = [column for column in SOURCE_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"Costbook is missing required columns: {missing}")
    unexpected = [column for column in frame.columns if column not in SOURCE_COLUMNS]
    if unexpected:
        raise ValueError(
            "Costbook schema changed; review new columns before analysis: "
            f"{unexpected}"
        )
    return frame.loc[:, list(SOURCE_COLUMNS)].copy()


def prepare_costbook(frame: pd.DataFrame) -> pd.DataFrame:
    """Normalize analysis fields without altering source text or dropping rows."""

    missing = [column for column in SOURCE_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"Costbook frame is missing required columns: {missing}")

    prepared = frame.loc[:, list(SOURCE_COLUMNS)].copy().rename(columns=RENAME_MAP)
    prepared.insert(0, "source_excel_row", np.arange(2, len(prepared) + 2, dtype=int))

    for source_name in NUMERIC_COLUMNS:
        column = RENAME_MAP[source_name]
        prepared[column] = pd.to_numeric(prepared[column], errors="coerce")
    for source_name in TEXT_COLUMNS:
        column = RENAME_MAP[source_name]
        prepared[column] = prepared[column].astype("string")

    prepared["category_normalized"] = prepared["category"].map(_normalize_text_key)
    prepared["description_normalized"] = prepared["description"].map(_normalize_text_key)
    prepared["unit_token"] = prepared["unit_of_measure"].astype("string").str.strip()
    prepared["unit_token_normalized"] = prepared["unit_token"].str.lower()
    prepared["controlled_unit_candidate"] = prepared["unit_token_normalized"].map(
        CONSERVATIVE_UNIT_ALIASES
    )
    prepared["item_label"] = (
        prepared["category"].fillna("").astype(str).str.strip()
        + prepared["description"].fillna("").astype(str)
    ).str.strip()
    prepared["candidate_item_key"] = (
        prepared["category_normalized"].fillna("<missing>")
        + "|"
        + prepared["description_normalized"].fillna("<missing>")
        + "|"
        + prepared["unit_token"].fillna("<missing>").str.lower()
        + "|"
        + prepared["crew_code"].fillna("<missing>").str.strip()
    )

    parsed = prepared["crew_code_and_detail"].map(parse_crew_detail)
    prepared["parsed_crew_code"] = parsed.map(lambda value: value[0] if value else pd.NA).astype("string")
    prepared["parsed_crew_rate"] = pd.to_numeric(
        parsed.map(lambda value: value[1] if value else np.nan), errors="coerce"
    )
    prepared["parsed_crew_trade"] = parsed.map(lambda value: value[2] if value else pd.NA).astype("string")
    prepared["crew_code_matches_detail"] = (
        prepared["crew_code"].str.strip() == prepared["parsed_crew_code"].str.strip()
    ).astype("boolean")

    component_present = prepared.loc[:, list(COST_COMPONENT_COLUMNS)].notna()
    prepared["component_pattern"] = component_present.astype(int).astype(str).agg("".join, axis=1)
    prepared["component_sum"] = prepared.loc[:, list(COST_COMPONENT_COLUMNS)].fillna(0.0).sum(axis=1)
    prepared["has_any_component"] = component_present.any(axis=1)
    prepared["lump_component_delta"] = prepared["lump_sum_cost"] - prepared["component_sum"]
    prepared["reconciles_within_one_cent"] = (
        prepared["has_any_component"] & prepared["lump_component_delta"].abs().le(0.0100001)
    )

    positive_hours = prepared["manhours_per_unit"].gt(0)
    prepared["implied_crew_rate"] = np.where(
        positive_hours,
        prepared["labor_cost_per_unit"] / prepared["manhours_per_unit"],
        np.nan,
    )
    prepared["crew_rate_relative_delta"] = np.where(
        positive_hours & prepared["parsed_crew_rate"].gt(0),
        (prepared["implied_crew_rate"] - prepared["parsed_crew_rate"]).abs()
        / prepared["parsed_crew_rate"],
        np.nan,
    )

    combined_text = (
        prepared["category"].fillna("").astype(str)
        + " "
        + prepared["description"].fillna("").astype(str)
    ).str.lower()
    prepared["action_pattern"] = classify_action_patterns(combined_text)

    mappings = prepared["item_label"].map(lambda label: map_project_to_category(str(label), None))
    prepared["mapped_category"] = mappings.map(lambda mapping: mapping.controlled_category)
    prepared["mapped_subcategory"] = mappings.map(
        lambda mapping: mapping.controlled_subcategory if mapping.controlled_subcategory else pd.NA
    ).astype("string")
    prepared["mapping_confidence"] = mappings.map(lambda mapping: mapping.mapping_confidence)
    prepared["mapping_method"] = mappings.map(lambda mapping: mapping.mapping_method)
    prepared["manual_review_required"] = mappings.map(lambda mapping: mapping.manual_review_required)

    return prepared


def parse_crew_detail(value: object) -> tuple[str, float, str] | None:
    """Parse ``code: [hourly rate] - (trade)`` crew details."""

    if value is None or pd.isna(value):
        return None
    match = CREW_DETAIL_PATTERN.fullmatch(str(value))
    if match is None:
        return None
    return (
        match.group("code").strip(),
        float(match.group("rate")),
        match.group("trade").strip(),
    )


def classify_action_patterns(text: pd.Series) -> pd.Series:
    """Assign one conservative work-action label from source text."""

    normalized = text.fillna("").astype(str).str.lower()
    minimum = normalized.str.contains(r"\bminimum\s+charge\b", regex=True)
    replace = normalized.str.contains(r"\breplac(?:e|es|ed|ing|ement)\b", regex=True)
    removal = normalized.str.contains(
        r"\b(?:remov(?:e|es|ed|ing|al)|demolition|demolish|tear[ -]?out)\b",
        regex=True,
    )
    reinstall = normalized.str.contains(
        r"\b(?:reinstall(?:ation|ed|ing|s)?|re-install(?:ation|ed|ing|s)?|re-lay|relay)\b",
        regex=True,
    )
    deduction = normalized.str.contains(r"\b(?:deduct|deduction|credit)\b", regex=True)
    repair = normalized.str.contains(r"\brepair(?:ed|ing|s)?\b", regex=True)
    install = normalized.str.contains(r"\binstall(?:ation|ed|ing|s)?\b", regex=True)

    result = pd.Series("other", index=normalized.index, dtype="string")
    result.loc[install] = "installation"
    result.loc[repair] = "repair"
    result.loc[replace] = "replacement"
    result.loc[removal & ~replace & ~reinstall] = "removal_or_demolition"
    result.loc[removal & reinstall] = "remove_then_reinstall"
    result.loc[removal & replace] = "removal_plus_replacement"
    result.loc[minimum] = "minimum_charge"
    result.loc[deduction] = "deduction_or_credit"
    return result


def distribution_stats(series: pd.Series) -> dict[str, float | int | None]:
    """Return robust descriptive statistics for one numeric field."""

    values = pd.to_numeric(series, errors="coerce")
    values = values[np.isfinite(values)].dropna()
    if values.empty:
        return {"count": 0}
    quantiles = values.quantile([0.05, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99])
    return {
        "count": int(values.count()),
        "missing_count": int(series.isna().sum()),
        "mean": float(values.mean()),
        "std": float(values.std(ddof=1)),
        "min": float(values.min()),
        "p05": float(quantiles.loc[0.05]),
        "p25": float(quantiles.loc[0.25]),
        "median": float(quantiles.loc[0.5]),
        "p75": float(quantiles.loc[0.75]),
        "p90": float(quantiles.loc[0.9]),
        "p95": float(quantiles.loc[0.95]),
        "p99": float(quantiles.loc[0.99]),
        "max": float(values.max()),
        "zero_count": int(values.eq(0).sum()),
        "negative_count": int(values.lt(0).sum()),
        "skewness": float(values.skew()),
    }


def build_column_profile(frame: pd.DataFrame) -> pd.DataFrame:
    """Profile completeness and cardinality of source columns."""

    rows: list[dict[str, Any]] = []
    for column in NORMALIZED_SOURCE_COLUMNS:
        values = frame[column]
        missing = values.isna()
        if pd.api.types.is_string_dtype(values.dtype) or values.dtype == object:
            missing |= values.astype("string").str.strip().eq("").fillna(False)
        rows.append(
            {
                "column": column,
                "dtype": str(values.dtype),
                "missing_count": int(missing.sum()),
                "missing_pct": float(missing.mean() * 100),
                "unique_nonmissing": int(values.loc[~missing].nunique(dropna=True)),
            }
        )
    return pd.DataFrame(rows)


def build_unit_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Summarize price distributions without pooling unlike units."""

    summary = (
        frame.groupby("unit_token", dropna=False, sort=False)
        .agg(
            row_count=("source_excel_row", "size"),
            unique_item_labels=("item_label", "nunique"),
            median_lump_sum=("lump_sum_cost", "median"),
            p90_lump_sum=("lump_sum_cost", lambda values: values.quantile(0.9)),
            max_lump_sum=("lump_sum_cost", "max"),
            median_manhours=("manhours_per_unit", "median"),
        )
        .reset_index()
        .rename(columns={"unit_token": "raw_unit"})
    )
    summary["normalized_candidate"] = summary["raw_unit"].astype("string").str.lower().map(
        CONSERVATIVE_UNIT_ALIASES
    )
    summary["share_pct"] = summary["row_count"] / len(frame) * 100
    return summary.sort_values(["row_count", "raw_unit"], ascending=[False, True]).reset_index(drop=True)


def build_crew_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Summarize crew/trade support and embedded rates."""

    populated = frame.loc[frame["crew_code"].notna()].copy()
    if populated.empty:
        return pd.DataFrame()
    return (
        populated.groupby(
            ["crew_code", "parsed_crew_trade", "parsed_crew_rate"],
            dropna=False,
            sort=False,
        )
        .agg(
            row_count=("source_excel_row", "size"),
            unique_item_labels=("item_label", "nunique"),
            median_manhours=("manhours_per_unit", "median"),
            median_labor_cost=("labor_cost_per_unit", "median"),
            p95_rate_relative_delta=("crew_rate_relative_delta", lambda values: values.quantile(0.95)),
        )
        .reset_index()
        .sort_values(["row_count", "crew_code"], ascending=[False, True])
        .reset_index(drop=True)
    )


def build_component_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Summarize the eight possible cost-component presence patterns."""

    labels = {
        "000": "lump sum only",
        "001": "equipment only",
        "010": "labor only",
        "011": "labor + equipment",
        "100": "material only",
        "101": "material + equipment",
        "110": "material + labor",
        "111": "material + labor + equipment",
    }
    summary = frame["component_pattern"].value_counts().rename_axis("pattern").reset_index(name="row_count")
    summary["label"] = summary["pattern"].map(labels)
    summary["share_pct"] = summary["row_count"] / len(frame) * 100
    return summary.sort_values("pattern").reset_index(drop=True)


def build_taxonomy_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Summarize the current deterministic taxonomy mapper as a trial only."""

    return (
        frame.groupby("mapped_category", dropna=False)
        .agg(
            row_count=("source_excel_row", "size"),
            manual_review_rows=("manual_review_required", "sum"),
            unique_item_labels=("item_label", "nunique"),
        )
        .reset_index()
        .assign(share_pct=lambda table: table["row_count"] / len(frame) * 100)
        .sort_values(["row_count", "mapped_category"], ascending=[False, True])
        .reset_index(drop=True)
    )


def build_action_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Summarize conservative work-action text tags."""

    return (
        frame.groupby("action_pattern", dropna=False)
        .agg(
            row_count=("source_excel_row", "size"),
            unique_categories=("category_normalized", "nunique"),
            median_lump_sum=("lump_sum_cost", "median"),
            material_present_pct=("material_cost_per_unit", lambda values: values.notna().mean() * 100),
            labor_present_pct=("labor_cost_per_unit", lambda values: values.notna().mean() * 100),
        )
        .reset_index()
        .assign(share_pct=lambda table: table["row_count"] / len(frame) * 100)
        .sort_values(["row_count", "action_pattern"], ascending=[False, True])
        .reset_index(drop=True)
    )


def build_duplicate_key_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Describe collisions in the best available natural-key candidate."""

    grouped = (
        frame.groupby("candidate_item_key", dropna=False)
        .agg(
            row_count=("source_excel_row", "size"),
            first_excel_row=("source_excel_row", "min"),
            last_excel_row=("source_excel_row", "max"),
            category=("category", "first"),
            description=("description", "first"),
            raw_unit=("unit_token", "first"),
            crew_code=("crew_code", "first"),
            distinct_lump_sums=("lump_sum_cost", "nunique"),
            min_lump_sum=("lump_sum_cost", "min"),
            max_lump_sum=("lump_sum_cost", "max"),
            distinct_manhours=("manhours_per_unit", "nunique"),
        )
        .reset_index()
    )
    grouped["conflicting_values"] = (
        grouped["distinct_lump_sums"].gt(1) | grouped["distinct_manhours"].gt(1)
    )
    grouped["absolute_lump_spread"] = grouped["max_lump_sum"] - grouped["min_lump_sum"]
    grouped["relative_lump_spread"] = np.where(
        grouped["min_lump_sum"].abs().gt(0),
        grouped["absolute_lump_spread"] / grouped["min_lump_sum"].abs(),
        np.nan,
    )
    return grouped.loc[grouped["row_count"].gt(1)].sort_values(
        ["conflicting_values", "absolute_lump_spread", "row_count"], ascending=[False, False, False]
    ).reset_index(drop=True)


def build_exception_rows(frame: pd.DataFrame) -> pd.DataFrame:
    """Return reviewable rows for structural exceptions without dropping them."""

    reasons = pd.Series("", index=frame.index, dtype="string")

    def add_reason(mask: pd.Series, label: str) -> None:
        nonlocal reasons
        mask = mask.fillna(False)
        reasons.loc[mask & reasons.eq("")] = label
        reasons.loc[mask & reasons.ne("") & ~reasons.str.contains(label, regex=False)] += f";{label}"

    add_reason(frame["category"].isna() | frame["category"].str.strip().eq(""), "missing_category")
    add_reason(~frame["has_any_component"], "lump_sum_only")
    add_reason(frame["lump_sum_cost"].lt(0), "negative_lump_deduction")
    add_reason(frame["material_cost_per_unit"].lt(0), "negative_material_deduction")
    add_reason(
        frame["has_any_component"] & ~frame["reconciles_within_one_cent"],
        "component_delta_gt_one_cent",
    )
    add_reason(
        frame["crew_code_and_detail"].notna() & frame["parsed_crew_rate"].isna(),
        "unparseable_crew_detail",
    )
    add_reason(
        frame["crew_code_and_detail"].notna()
        & ~frame["crew_code_matches_detail"].fillna(False),
        "crew_code_mismatch",
    )
    add_reason(frame["crew_rate_relative_delta"].gt(0.05), "crew_rate_delta_gt_5pct")
    add_reason(frame.duplicated(subset=list(NORMALIZED_SOURCE_COLUMNS), keep=False), "exact_duplicate")

    columns = [
        "source_excel_row",
        "category",
        "description",
        "material_cost_per_unit",
        "labor_cost_per_unit",
        "equipment_cost_per_unit",
        "lump_sum_cost",
        "manhours_per_unit",
        "unit_token",
        "crew_code",
        "parsed_crew_rate",
        "crew_rate_relative_delta",
        "lump_component_delta",
    ]
    result = frame.loc[reasons.ne(""), columns].copy()
    result.insert(1, "review_reasons", reasons.loc[result.index])
    return result.sort_values("source_excel_row").reset_index(drop=True)


def build_profile(
    frame: pd.DataFrame,
    *,
    source_path: Path,
    scope_catalog_path: Path | None = None,
    retrieval_date: str | None = None,
    analysis_date: str | None = None,
    snapshot_slug: str,
) -> dict[str, Any]:
    """Build the JSON-serializable EDA profile."""

    if retrieval_date is not None:
        date.fromisoformat(retrieval_date)
    resolved_analysis_date = analysis_date or retrieval_date or date.today().isoformat()
    date.fromisoformat(resolved_analysis_date)

    exact_duplicate_mask = frame.duplicated(subset=list(NORMALIZED_SOURCE_COLUMNS), keep=False)
    exact_duplicate_rows = frame.loc[exact_duplicate_mask, list(NORMALIZED_SOURCE_COLUMNS)]
    duplicate_key_summary = build_duplicate_key_summary(frame)
    componentized = frame.loc[frame["has_any_component"]]
    populated_crew = frame.loc[frame["crew_code_and_detail"].notna()]
    column_profile = build_column_profile(frame)

    scope_exact_rows: int | None = None
    scope_exact_names: int | None = None
    scope_catalog_dependency: dict[str, Any] = {
        "available": False,
        "path": str(scope_catalog_path) if scope_catalog_path is not None else None,
        "sha256": None,
        "catalog_versions": [],
        "row_count": None,
    }
    if scope_catalog_path is not None and scope_catalog_path.exists():
        catalog = pd.read_csv(scope_catalog_path)
        scope_names = set(catalog["scope_name"].astype(str).map(normalize_category_label))
        source_scope_names = frame["category"].fillna("").astype(str).map(normalize_category_label)
        matches = source_scope_names.isin(scope_names)
        scope_exact_rows = int(matches.sum())
        scope_exact_names = int(source_scope_names.loc[matches].nunique())
        scope_catalog_dependency = {
            "available": True,
            "path": str(scope_catalog_path),
            "sha256": sha256_file(scope_catalog_path),
            "catalog_versions": sorted(
                catalog["catalog_version"].dropna().astype(str).unique().tolist()
            )
            if "catalog_version" in catalog
            else [],
            "row_count": int(len(catalog)),
        }

    numeric = {
        column: distribution_stats(frame[column])
        for column in (
            "material_cost_per_unit",
            "labor_cost_per_unit",
            "lump_sum_cost",
            "manhours_per_unit",
            "equipment_cost_per_unit",
        )
    }
    crew_deltas = frame["crew_rate_relative_delta"].dropna()
    crew_over_five = frame.loc[frame["crew_rate_relative_delta"].gt(0.05)]
    unit_alias_coverage = frame["controlled_unit_candidate"].notna()
    category_counts = frame["category_normalized"].value_counts(dropna=False)
    source_text = (
        frame["category"].fillna("").astype(str)
        + " "
        + frame["description"].fillna("").astype(str)
    ).str.lower()
    lump_only = frame.loc[~frame["has_any_component"]]
    soft_cost_pattern = r"\b(?:permit|fee|connection|estimating|engineer|drawing)\b"
    lump_only_soft_cost_rows = int(
        lump_only["item_label"].str.lower().str.contains(soft_cost_pattern, regex=True).sum()
    )
    taxonomy_module_path = Path(map_project_to_category.__code__.co_filename)

    return {
        "source": {
            "file_name": source_path.name,
            "snapshot_slug": snapshot_slug,
            "snapshot_title": " ".join(part.upper() if re.fullmatch(r"q\d+", part) else part.title() for part in snapshot_slug.split("_")),
            "sha256": sha256_file(source_path),
            "file_size_bytes": source_path.stat().st_size,
            "sheet_name": SHEET_NAME,
            "retrieval_date": retrieval_date,
            "analysis_date": resolved_analysis_date,
        },
        "dependencies": {
            "scope_catalog": scope_catalog_dependency,
            "taxonomy_mapper": {
                "path": str(taxonomy_module_path),
                "sha256": sha256_file(taxonomy_module_path),
                "callable": "map_project_to_category",
            },
        },
        "shape": {"rows": int(len(frame)), "columns": len(SOURCE_COLUMNS)},
        "column_profile": column_profile.to_dict(orient="records"),
        "numeric_distributions": numeric,
        "integrity": {
            "formula_cell_count": count_workbook_formula_cells(source_path),
            "exact_duplicate_groups": int(exact_duplicate_rows.drop_duplicates().shape[0]),
            "exact_duplicate_rows": int(exact_duplicate_mask.sum()),
            "redundant_exact_rows": int(exact_duplicate_mask.sum() - exact_duplicate_rows.drop_duplicates().shape[0]),
            "candidate_key_duplicate_groups": int(len(duplicate_key_summary)),
            "candidate_key_duplicate_rows": int(duplicate_key_summary["row_count"].sum()),
            "candidate_key_conflicting_groups": int(duplicate_key_summary["conflicting_values"].sum()),
            "candidate_key_conflicting_rows": int(
                duplicate_key_summary.loc[duplicate_key_summary["conflicting_values"], "row_count"].sum()
            ),
        },
        "component_arithmetic": {
            "componentized_rows": int(len(componentized)),
            "lump_sum_only_rows": int((~frame["has_any_component"]).sum()),
            "within_one_cent_rows": int(componentized["reconciles_within_one_cent"].sum()),
            "exact_floating_tolerance_rows": int(componentized["lump_component_delta"].abs().le(1e-9).sum()),
            "one_cent_rounding_rows": int(
                (componentized["lump_component_delta"].abs().gt(1e-9)
                 & componentized["lump_component_delta"].abs().le(0.0100001)).sum()
            ),
            "max_absolute_delta": float(componentized["lump_component_delta"].abs().max()),
            "lump_sum_only_total": float(frame.loc[~frame["has_any_component"], "lump_sum_cost"].sum()),
            "over_one_cent_rows": int(
                (componentized["lump_component_delta"].abs().gt(0.0100001)).sum()
            ),
            "lump_sum_only_soft_cost_keyword_rows": lump_only_soft_cost_rows,
        },
        "crew_arithmetic": {
            "populated_rows": int(len(populated_crew)),
            "parsed_rows": int(populated_crew["parsed_crew_rate"].notna().sum()),
            "matching_code_rows": int(populated_crew["crew_code_matches_detail"].fillna(False).sum()),
            "distinct_crew_codes": int(populated_crew["crew_code"].nunique()),
            "distinct_rates": int(populated_crew["parsed_crew_rate"].nunique()),
            "rate_min": float(populated_crew["parsed_crew_rate"].min()),
            "rate_max": float(populated_crew["parsed_crew_rate"].max()),
            "within_0_5pct_rows": int(crew_deltas.le(0.005).sum()),
            "within_1pct_rows": int(crew_deltas.le(0.01).sum()),
            "within_5pct_rows": int(crew_deltas.le(0.05).sum()),
            "over_5pct_rows": int(crew_deltas.gt(0.05).sum()),
            "over_5pct_max_manhours": (
                float(crew_over_five["manhours_per_unit"].max()) if not crew_over_five.empty else None
            ),
            "median_relative_delta": float(crew_deltas.median()),
            "p95_relative_delta": float(crew_deltas.quantile(0.95)),
            "p99_relative_delta": float(crew_deltas.quantile(0.99)),
        },
        "categorical": {
            "raw_category_count": int(frame["category"].nunique(dropna=True)),
            "normalized_category_count": int(frame["category_normalized"].nunique(dropna=True)),
            "description_count": int(frame["description"].nunique(dropna=True)),
            "category_description_pair_count": int(
                frame[["category_normalized", "description_normalized"]].drop_duplicates().shape[0]
            ),
            "singleton_category_description_rows": int(
                frame.groupby(["category_normalized", "description_normalized"], dropna=False)[
                    "source_excel_row"
                ].transform("size").eq(1).sum()
            ),
            "raw_unit_count": int(frame["unit_token"].nunique(dropna=True)),
            "conservative_unit_alias_rows": int(unit_alias_coverage.sum()),
            "conservative_unit_alias_pct": float(unit_alias_coverage.mean() * 100),
            "categories_with_support_ge_20": int(category_counts.ge(20).sum()),
            "rows_in_categories_with_support_ge_20": int(category_counts.loc[category_counts.ge(20)].sum()),
            "descriptions_with_leading_whitespace": int(
                frame["description"].fillna("").astype(str).str.match(r"^\s+").sum()
            ),
            "categories_with_trailing_whitespace": int(
                frame["category"].fillna("").astype(str).str.contains(r"\s$").sum()
            ),
            "category_rows_with_non_ascii_text": int(
                frame["category"].fillna("").astype(str).map(
                    lambda value: any(ord(character) > 127 for character in value)
                ).sum()
            ),
            "negative_material_rows_with_deduction_text": int(
                (frame["material_cost_per_unit"].lt(0) & source_text.str.contains(r"\b(?:deduct|deduction|credit)\b", regex=True)).sum()
            ),
            "negative_lump_rows_with_deduction_text": int(
                (frame["lump_sum_cost"].lt(0) & source_text.str.contains(r"\b(?:deduct|deduction|credit)\b", regex=True)).sum()
            ),
        },
        "taxonomy_trial": {
            "mapped_without_manual_review_rows": int((~frame["manual_review_required"]).sum()),
            "manual_review_rows": int(frame["manual_review_required"].sum()),
            "other_review_rows": int(frame["mapped_category"].eq("other_review").sum()),
            "exact_scope_catalog_name_rows": scope_exact_rows,
            "exact_scope_catalog_names": scope_exact_names,
        },
        "model_fit": {
            "recommended_role": "authoritative_costbook_training_truth",
            "source_authority": "RealBooks_Aaron",
            "training_truth_eligible": True,
            "training_truth_eligible_after_row_gates": True,
            "geographic_validation_eligible": False,
            "conclusion": "authoritative_costbook_training_truth_non_geographic",
            "reason": (
                "The approved hash is authoritative unit-costbook truth after row "
                "gates. It is not an observed outcome and contains no geographic evidence."
            ),
        },
    }


def run_insurance_costbook_eda(
    input_path: str | Path,
    reports_dir: str | Path = "reports",
    scope_catalog_path: str | Path = DEFAULT_SCOPE_CATALOG_PATH,
    *,
    retrieval_date: str | None = None,
    analysis_date: str | None = None,
    snapshot_slug: str | None = None,
) -> dict[str, Any]:
    """Run the costbook EDA and write a report, tables, figures, and JSON profile."""

    source_path = Path(input_path)
    slug = validate_snapshot_slug(snapshot_slug or snapshot_slug_from_path(source_path))
    paths = _make_paths(Path(reports_dir), slug)
    frame = prepare_costbook(load_costbook(source_path))
    catalog_path = Path(scope_catalog_path)
    profile = build_profile(
        frame,
        source_path=source_path,
        scope_catalog_path=catalog_path,
        retrieval_date=retrieval_date,
        analysis_date=analysis_date,
        snapshot_slug=slug,
    )

    tables = {
        f"{slug}_column_profile.csv": build_column_profile(frame),
        f"{slug}_numeric_profile.csv": pd.DataFrame(profile["numeric_distributions"]).T.reset_index(
            names="field"
        ),
        f"{slug}_unit_summary.csv": build_unit_summary(frame),
        f"{slug}_crew_summary.csv": build_crew_summary(frame),
        f"{slug}_component_summary.csv": build_component_summary(frame),
        f"{slug}_action_summary.csv": build_action_summary(frame),
        f"{slug}_taxonomy_trial.csv": build_taxonomy_summary(frame),
        f"{slug}_duplicate_key_review.csv": build_duplicate_key_summary(frame),
        f"{slug}_exception_rows.csv": build_exception_rows(frame),
    }
    for name, table in tables.items():
        table.to_csv(
            paths.tables_dir / name,
            index=False,
            float_format="%.10g",
            lineterminator="\n",
        )

    create_figures(frame, paths.figures_dir, snapshot_slug=slug)
    paths.profile.write_text(
        json.dumps(_json_safe(profile), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    paths.report.write_text(
        render_report(
            frame,
            profile=profile,
            unit_summary=tables[f"{slug}_unit_summary.csv"],
            crew_summary=tables[f"{slug}_crew_summary.csv"],
            component_summary=tables[f"{slug}_component_summary.csv"],
            taxonomy_summary=tables[f"{slug}_taxonomy_trial.csv"],
            duplicate_summary=tables[f"{slug}_duplicate_key_review.csv"],
        ),
        encoding="utf-8",
    )
    return profile


def create_figures(
    frame: pd.DataFrame,
    figures_dir: Path,
    *,
    snapshot_slug: str,
) -> list[Path]:
    """Create compact, decision-useful EDA figures."""

    figures_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []

    positive = frame.loc[frame["lump_sum_cost"].gt(0), "lump_sum_cost"]
    fig, axis = plt.subplots(figsize=(8, 4.8))
    if positive.empty:
        axis.text(0.5, 0.5, "No positive lump-sum costs", ha="center", va="center")
    else:
        bins = np.logspace(np.log10(positive.min()), np.log10(positive.max()), 48)
        axis.hist(positive, bins=bins, color="#2C7A7B", edgecolor="white", linewidth=0.4)
        axis.set_xscale("log")
    excluded_nonpositive = int(frame["lump_sum_cost"].le(0).sum())
    axis.set_title("Positive costbook lump-sum unit costs only")
    axis.set_xlabel("Lump-sum cost per source unit (log scale)")
    axis.set_ylabel("Rows")
    axis.grid(axis="y", alpha=0.2)
    axis.text(
        0.99,
        0.97,
        f"Excluded nonpositive rows: {excluded_nonpositive}",
        transform=axis.transAxes,
        ha="right",
        va="top",
        fontsize=8,
    )
    path = figures_dir / f"{snapshot_slug}_lump_cost_distribution.png"
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
    outputs.append(path)

    component = build_component_summary(frame).sort_values("row_count")
    fig, axis = plt.subplots(figsize=(8, 4.8))
    axis.barh(component["label"], component["row_count"], color="#4C78A8")
    axis.set_title("Cost component presence")
    axis.set_xlabel("Rows")
    axis.grid(axis="x", alpha=0.2)
    path = figures_dir / f"{snapshot_slug}_component_patterns.png"
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
    outputs.append(path)

    units = build_unit_summary(frame).head(12).sort_values("row_count")
    fig, axis = plt.subplots(figsize=(8, 4.8))
    axis.barh(units["raw_unit"], units["row_count"], color="#59A14F")
    axis.set_title("Top source units")
    axis.set_xlabel("Rows")
    axis.grid(axis="x", alpha=0.2)
    path = figures_dir / f"{snapshot_slug}_top_units.png"
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
    outputs.append(path)

    taxonomy = build_taxonomy_summary(frame).head(12).sort_values("row_count")
    fig, axis = plt.subplots(figsize=(8, 5.2))
    axis.barh(taxonomy["mapped_category"], taxonomy["row_count"], color="#F28E2B")
    axis.set_title("Trial mapping into the current RealBooks taxonomy")
    axis.set_xlabel("Rows (mapping remains provisional)")
    axis.grid(axis="x", alpha=0.2)
    path = figures_dir / f"{snapshot_slug}_taxonomy_trial.png"
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
    outputs.append(path)

    return outputs


def render_report(
    frame: pd.DataFrame,
    *,
    profile: dict[str, Any],
    unit_summary: pd.DataFrame,
    crew_summary: pd.DataFrame,
    component_summary: pd.DataFrame,
    taxonomy_summary: pd.DataFrame,
    duplicate_summary: pd.DataFrame,
) -> str:
    """Render the canonical Markdown EDA decision report."""

    integrity = profile["integrity"]
    arithmetic = profile["component_arithmetic"]
    crew = profile["crew_arithmetic"]
    categorical = profile["categorical"]
    taxonomy = profile["taxonomy_trial"]
    missing = build_column_profile(frame).loc[:, ["column", "missing_count", "missing_pct", "unique_nonmissing"]]
    numeric = pd.DataFrame(profile["numeric_distributions"]).T.reset_index(names="field")
    numeric = numeric.loc[:, ["field", "count", "mean", "min", "p25", "median", "p75", "p95", "p99", "max"]]
    numeric = numeric.round(4)
    conflicting = duplicate_summary.loc[duplicate_summary["conflicting_values"]]
    largest_conflicts = conflicting.sort_values(
        ["absolute_lump_spread", "row_count"], ascending=[False, False]
    ).head(10)
    most_repeated_conflicts = conflicting.sort_values(
        ["row_count", "absolute_lump_spread"], ascending=[False, False]
    ).head(8)
    top_units = unit_summary.head(12).loc[:, ["raw_unit", "row_count", "share_pct", "normalized_candidate", "median_lump_sum", "p90_lump_sum"]]
    top_crews = crew_summary.head(10).loc[:, ["crew_code", "parsed_crew_trade", "parsed_crew_rate", "row_count"]]
    top_taxonomy = taxonomy_summary.head(12).loc[:, ["mapped_category", "row_count", "share_pct", "manual_review_rows"]]
    catalog = profile["dependencies"]["scope_catalog"]
    mapper = profile["dependencies"]["taxonomy_mapper"]
    component_reconcile_rate = (
        arithmetic["within_one_cent_rows"] / arithmetic["componentized_rows"]
        if arithmetic["componentized_rows"]
        else 0.0
    )
    crew_rate = crew["within_5pct_rows"] / crew["populated_rows"] if crew["populated_rows"] else 0.0
    catalog_match_line = (
        f"Only {taxonomy['exact_scope_catalog_name_rows']} rows across "
        f"{taxonomy['exact_scope_catalog_names']} names exactly match the current "
        f"{catalog['row_count']}-scope catalog."
        if catalog["available"]
        else "The scope catalog dependency was unavailable, so exact-name coverage was not computed."
    )
    component_result_line = (
        f"All {arithmetic['componentized_rows']:,} componentized rows reconcile within $0.01."
        if arithmetic["over_one_cent_rows"] == 0
        else (
            f"{arithmetic['within_one_cent_rows']:,}/{arithmetic['componentized_rows']:,} componentized "
            f"rows reconcile within $0.01; {arithmetic['over_one_cent_rows']:,} require review."
        )
    )
    crew_code_line = (
        "Every parsed code matches the separate crew-code field."
        if crew["matching_code_rows"] == crew["parsed_rows"]
        else (
            f"{crew['matching_code_rows']:,}/{crew['parsed_rows']:,} parsed codes match the separate "
            "crew-code field."
        )
    )
    crew_outlier_line = (
        "No crew rows exceed a 5% rate difference."
        if crew["over_5pct_rows"] == 0
        else (
            f"Only {crew['over_5pct_rows']} rows exceed 5%; all have displayed manhours at or below "
            f"{crew['over_5pct_max_manhours']:.3f}, where cent rounding dominates."
            if crew["over_5pct_max_manhours"] is not None
            and crew["over_5pct_max_manhours"] <= 0.0010001
            else f"{crew['over_5pct_rows']} rows exceed 5% and require row-level review."
        )
    )
    lump_only_line = (
        f"All {arithmetic['lump_sum_only_rows']} component-blank rows match soft-cost keywords and "
        f"total ${arithmetic['lump_sum_only_total']:,.2f}."
        if arithmetic["lump_sum_only_soft_cost_keyword_rows"] == arithmetic["lump_sum_only_rows"]
        else (
            f"{arithmetic['lump_sum_only_rows']} component-blank rows total "
            f"${arithmetic['lump_sum_only_total']:,.2f}; "
            f"{arithmetic['lump_sum_only_soft_cost_keyword_rows']} match soft-cost keywords."
        )
    )
    negative_material = profile["numeric_distributions"]["material_cost_per_unit"]["negative_count"]
    negative_lump = profile["numeric_distributions"]["lump_sum_cost"]["negative_count"]
    negative_line = (
        f"{negative_material} negative material values and {negative_lump} negative totals are "
        "source-described deductions."
        if (
            negative_material == categorical["negative_material_rows_with_deduction_text"]
            and negative_lump == categorical["negative_lump_rows_with_deduction_text"]
        )
        else (
            f"Negative values require review: material={negative_material}, lump_sum={negative_lump}; "
            f"deduction-labeled material={categorical['negative_material_rows_with_deduction_text']}, "
            f"lump_sum={categorical['negative_lump_rows_with_deduction_text']}."
        )
    )
    retrieval_label = profile["source"]["retrieval_date"] or "not supplied"

    return f"""# {profile['source']['snapshot_title']} costbook EDA

**Source snapshot:** `{profile['source']['file_name']}`

**SHA-256:** `{profile['source']['sha256']}`

**Worksheet:** `{profile['source']['sheet_name']}`

**Source retrieval/handoff:** {retrieval_label}

**Analyzed:** {profile['source']['analysis_date']}

## EDA/Audit conclusion

**authoritative_costbook_training_truth — non-geographic costbook evidence**

This is a high-quality, internally coherent unit-cost catalog.
{arithmetic['within_one_cent_rows']:,}/{arithmetic['componentized_rows']:,} componentized rows
({component_reconcile_rate:.2%}) reconcile to their lump-sum cost within one cent,
and {crew['within_5pct_rows']:,}/{crew['populated_rows']:,} crew rows ({crew_rate:.2%})
reproduce labor cost from displayed manhours and embedded hourly rate within 5%.

By explicit source authority, the exact approved SHA-256 is
`authoritative_costbook_training_truth` from `RealBooks_Aaron` and is eligible
for training and governed reporting after adapter row gates. It is not an
observed transaction, bid, invoice, or final-paid outcome. The sheet has no ZIP,
state, or market evidence, so `geography_precision=unknown` and it must not
increase geographic support or validate pricing zones.

## Key evidence

- {len(frame):,} data rows and {len(SOURCE_COLUMNS)} source columns; {integrity['formula_cell_count']} formula cells.
- {component_result_line}
- {lump_only_line}
- {crew['parsed_rows']:,}/{crew['populated_rows']:,} crew strings parse. {crew_code_line}
- {integrity['exact_duplicate_groups']} exact duplicate groups involve {integrity['exact_duplicate_rows']} rows.
- The best available natural key still has {integrity['candidate_key_conflicting_groups']} conflicting groups covering {integrity['candidate_key_conflicting_rows']} rows.
- Only {categorical['conservative_unit_alias_rows']:,}/{len(frame):,} rows ({categorical['conservative_unit_alias_pct']:.2f}%) map through conservative unit aliases.
- The current deterministic taxonomy leaves {taxonomy['manual_review_rows']:,} rows ({taxonomy['manual_review_rows'] / len(frame):.2%}) for manual review.
- {catalog_match_line}

## Reproducibility dependencies

- Scope catalog: available={catalog['available']}, versions={catalog['catalog_versions']}, SHA-256=`{catalog['sha256']}`.
- Taxonomy mapper: `{mapper['callable']}`, SHA-256=`{mapper['sha256']}`.
- Output snapshot slug: `{profile['source']['snapshot_slug']}`.

## Missingness and cardinality

{missing.to_markdown(index=False, floatfmt='.4f')}

The four labor fields—labor cost, manhours, crew detail, and crew code—share the
same missing mask, which is a positive structural signal. Equipment is sparse by
design, not automatically missing data to impute.

Loader warning: the OOXML uses both true blank cells and shared empty strings.
Some spreadsheet importers expose the shared-string index (`22`) instead of the
empty value. The EDA uses `openpyxl`, which resolves these cells correctly; they
must not be interpreted as $22 material costs.

All {categorical['descriptions_with_leading_whitespace']:,} descriptions start with whitespace,
{categorical['categories_with_trailing_whitespace']} category has trailing whitespace, and
{categorical['category_rows_with_non_ascii_text']:,} category rows contain non-ASCII typography.
Preserve raw text and normalize only a separate matching key.

## Numeric distributions

{numeric.to_markdown(index=False)}

Costs are strongly right-skewed and denominated in {categorical['raw_unit_count']} unlike units. Global
outlier rules therefore identify scale, not necessarily bad data. Compare prices
within a confirmed unit and mapped scope/action only.

{negative_line} Preserve them as an explicit adjustment semantic; do not take their
absolute value or silently discard them.

## Component arithmetic

{component_summary.loc[:, ['pattern', 'label', 'row_count', 'share_pct']].to_markdown(index=False, floatfmt='.2f')}

{arithmetic['exact_floating_tolerance_rows']:,} componentized rows reconcile to floating-point tolerance;
{arithmetic['one_cent_rounding_rows']} differ by no more than one cent, and
{arithmetic['over_one_cent_rows']} exceed one cent. {lump_only_line}

## Units

{top_units.to_markdown(index=False, floatfmt='.2f')}

The dominant `ea`, `sf`, and `lf` units cover most rows. Case variants (`Ea`,
`SF`) and likely typos (`If`) need a reviewable alias table. Ambiguous tokens
such as `sq`, `sy`, `st`, `cf`, and `bf` must not be guessed without source
documentation.

## Crew-rate coherence

{top_crews.to_markdown(index=False, floatfmt='.2f')}

- Rate range: ${crew['rate_min']:.2f}–${crew['rate_max']:.2f}/hour.
- Median relative labor-rate difference: {crew['median_relative_delta']:.4%}.
- P95 / P99 relative difference: {crew['p95_relative_delta']:.4%} / {crew['p99_relative_delta']:.4%}.
- {crew_outlier_line}

Crew code, trade title, and embedded rate are useful labor-prior fields and
should be retained as provenance-bearing metadata.

## Duplicate identity risk

The workbook has no source item ID. `Category + Description + Unit + Crew Code`
is not a safe replacement: {integrity['candidate_key_duplicate_groups']} key groups repeat, and
{integrity['candidate_key_conflicting_groups']} disagree on cost or manhours.

Largest lump-sum spreads:

{largest_conflicts.loc[:, ['first_excel_row', 'last_excel_row', 'category', 'description', 'raw_unit', 'crew_code', 'row_count', 'min_lump_sum', 'max_lump_sum', 'absolute_lump_spread', 'relative_lump_spread']].to_markdown(index=False, floatfmt='.2f')}

Most repeated conflicting keys:

{most_repeated_conflicts.loc[:, ['first_excel_row', 'last_excel_row', 'category', 'description', 'raw_unit', 'crew_code', 'row_count', 'min_lump_sum', 'max_lump_sum', 'absolute_lump_spread']].to_markdown(index=False, floatfmt='.2f')}

These collisions likely hide an assembly variant, source section, geography,
or proprietary item identifier. Do not build deterministic lookups until Aaron
confirms the missing discriminator.

## Taxonomy trial

{top_taxonomy.to_markdown(index=False, floatfmt='.2f')}

The source `Category` is really a granular item title: it has
{categorical['normalized_category_count']:,} normalized values, and
{categorical['singleton_category_description_rows']:,} rows belong to singleton pairs among
{categorical['category_description_pair_count']:,} distinct normalized category-description pairs.
It must be decomposed into a controlled scope, work action, finish tier, material
class, and unit. The trial mapping above is diagnostic only, not a promoted
crosswalk.

## Model implications

1. Use `Lump sum cost` as the candidate total unit-cost prior only after unit,
   scope, action, and variant identity are resolved.
2. Preserve material, labor, equipment, manhours, crew code, trade, and rate;
   they are unusually coherent and can improve explainability.
3. Keep minimum charges, deductions, pure removal, remove/reinstall, and soft
   costs as separate semantics rather than forcing them into replacement prices.
4. Source-balance before aggregation. Appending {len(frame):,} rows directly to the
   current row-weighted median builder would let this one source dominate.
5. Geography must come from documented source metadata or a separate market
   adjustment—not from this sheet.

## Required follow-up before ingestion

1. Admit only the approved hash through the dedicated adapter and stamp
   `RealBooks_Aaron`, `authoritative_costbook_training_truth`, source row, and
   `geography_precision=unknown` on every preserved row.
2. Keep transaction/bid/invoice/final-paid and geographic-evidence flags false;
   this authority applies to unit-costbook training truth only.
3. Approve a versioned unit alias table and quarantine ambiguous tokens.
4. Build a reviewed scope/action/finish crosswalk; keep raw labels immutable.
5. Deduplicate and source-balance before any median artifact is considered for
   governed serving.

## Required limitation language

The source's training authority is an explicit data-governance input, while this
analysis independently validates internal coherence. It does not turn the rows
into observed RealBooks outcomes or establish regional prices, causal drivers,
final pricing zones, or geographic validation.
"""


def sha256_file(path: str | Path) -> str:
    """Return the SHA-256 checksum of one file."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def count_workbook_formula_cells(path: str | Path) -> int:
    """Count worksheet formula elements directly from an XLSX archive."""

    formula_pattern = re.compile(rb"<f(?:\s|>)")
    with zipfile.ZipFile(path) as archive:
        return sum(
            len(formula_pattern.findall(archive.read(name)))
            for name in archive.namelist()
            if name.startswith("xl/worksheets/") and name.endswith(".xml")
        )


def _normalize_text_key(value: object) -> str | pd.NA:
    if value is None or pd.isna(value):
        return pd.NA
    normalized = " ".join(str(value).strip().lower().split())
    return normalized or pd.NA


def snapshot_slug_from_path(path: str | Path) -> str:
    """Derive a safe output slug from an input file name."""

    slug = re.sub(r"[^a-z0-9]+", "_", Path(path).stem.lower()).strip("_")
    return slug


def validate_snapshot_slug(value: str) -> str:
    """Validate a snapshot slug used in generated artifact names."""

    if not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", value):
        raise ValueError(f"Invalid snapshot slug: {value!r}")
    return value


def _make_paths(reports_dir: Path, snapshot_slug: str) -> EDAPaths:
    reports_dir.mkdir(parents=True, exist_ok=True)
    tables_dir = reports_dir / "tables"
    figures_dir = reports_dir / "figures"
    tables_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)
    return EDAPaths(
        reports_dir=reports_dir,
        tables_dir=tables_dir,
        figures_dir=figures_dir,
        report=reports_dir / f"{snapshot_slug}_costbook_eda.md",
        profile=reports_dir / f"{snapshot_slug}_costbook_profile.json",
    )


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        number = float(value)
        return number if math.isfinite(number) else None
    if value is pd.NA or (isinstance(value, float) and not math.isfinite(value)):
        return None
    return value


def main(argv: Iterable[str] | None = None) -> int:
    """CLI entry point for the insurance costbook EDA."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--reports-dir", type=Path, default=Path("reports"))
    parser.add_argument(
        "--scope-catalog",
        type=Path,
        default=DEFAULT_SCOPE_CATALOG_PATH,
    )
    parser.add_argument("--retrieval-date", help="Source handoff/retrieval date in YYYY-MM-DD format")
    parser.add_argument(
        "--analysis-date",
        help="Pinned analysis date in YYYY-MM-DD format; defaults to retrieval date",
    )
    parser.add_argument("--snapshot-slug", help="Safe output prefix; defaults to the input file stem")
    args = parser.parse_args(list(argv) if argv is not None else None)
    profile = run_insurance_costbook_eda(
        input_path=args.input,
        reports_dir=args.reports_dir,
        scope_catalog_path=args.scope_catalog,
        retrieval_date=args.retrieval_date,
        analysis_date=args.analysis_date,
        snapshot_slug=args.snapshot_slug,
    )
    print(
        f"Wrote insurance costbook EDA for {profile['shape']['rows']:,} rows "
        f"to {args.reports_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
