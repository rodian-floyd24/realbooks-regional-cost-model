from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from realbooks_cost_model.data.validators import normalize_state_abbreviation
from realbooks_cost_model.geo.authoritative_sources import documented_k5_crosswalk_source
from realbooks_cost_model.geo.zipcodes import normalize_zip_code


DEFAULT_K5_CROSSWALK_PATH = Path("data/reference/k5_zip_county_cbsa_crosswalk.csv")

CROSSWALK_COLUMNS = [
    "zip_code",
    "state",
    "county",
    "county_fips",
    "cbsa_code",
    "cbsa_name",
    "city_or_place",
    "source_name",
    "source_vintage",
    "source_file",
    "allocation_ratio",
    "is_multi_county_zip",
    "primary_county",
    "validation_notes",
]


def built_in_k5_zip_crosswalk() -> pd.DataFrame:
    """
    Return a documented K5 ZIP crosswalk subset.

    The rows follow HUD-USPS-style ZIP-county allocation semantics. They are
    intentionally limited to ZIPs observed in the K5 MVP dataset and should be
    replaced by full official HUD-USPS/Census files for production geography.
    """
    source = documented_k5_crosswalk_source()
    base = source.to_dict()
    rows = [
        _row("33952", "FL", "Charlotte", "12015", "39460", "Punta Gorda, FL", "Port Charlotte", 1.0, "Charlotte", "Observed K5 ZIP in Charlotte County.", base),
        _row("34223", "FL", "Sarasota", "12115", "35840", "North Port-Bradenton-Sarasota, FL", "Englewood", 1.0, "Sarasota", "Observed K5 ZIP in Sarasota County.", base),
        _row("34224", "FL", "Sarasota", "12115", "35840", "North Port-Bradenton-Sarasota, FL", "Englewood", 0.62, "Sarasota", "ZIP may cross county boundaries; allocation indicates Sarasota primary in this documented subset.", base),
        _row("34224", "FL", "Charlotte", "12015", "39460", "Punta Gorda, FL", "Englewood", 0.38, "Sarasota", "Secondary county allocation retained for multi-county warning.", base),
        _row("34232", "FL", "Sarasota", "12115", "35840", "North Port-Bradenton-Sarasota, FL", "Sarasota", 1.0, "Sarasota", "Observed K5 ZIP in Sarasota County.", base),
        _row("34243", "FL", "Manatee", "12081", "35840", "North Port-Bradenton-Sarasota, FL", "Sarasota", 0.70, "Manatee", "ZIP crosses county boundary; K5 observed county should be reviewed.", base),
        _row("34243", "FL", "Sarasota", "12115", "35840", "North Port-Bradenton-Sarasota, FL", "Sarasota", 0.30, "Manatee", "Secondary county allocation retained for multi-county warning.", base),
        _row("34275", "FL", "Sarasota", "12115", "35840", "North Port-Bradenton-Sarasota, FL", "Nokomis", 1.0, "Sarasota", "Observed K5 ZIP in Sarasota County.", base),
        _row("34293", "FL", "Sarasota", "12115", "35840", "North Port-Bradenton-Sarasota, FL", "Venice", 1.0, "Sarasota", "Observed K5 ZIP in Sarasota County.", base),
    ]
    return normalize_zip_crosswalk(pd.DataFrame(rows))


def load_zip_crosswalk(path: str | Path | None = None) -> pd.DataFrame:
    """Load, normalize, and validate a ZIP crosswalk from CSV.

    When `path` is omitted, the repository reference CSV is used if present.
    The small built-in K5 subset remains a fallback for package users who import
    the module without the repository data directory.
    """
    if path is None and DEFAULT_K5_CROSSWALK_PATH.exists():
        path = DEFAULT_K5_CROSSWALK_PATH
    if path is None:
        return built_in_k5_zip_crosswalk()
    crosswalk_path = Path(path)
    if not crosswalk_path.exists():
        raise FileNotFoundError(f"ZIP crosswalk not found: {crosswalk_path}")
    crosswalk = normalize_zip_crosswalk(pd.read_csv(crosswalk_path, dtype={"zip_code": "string", "county_fips": "string", "cbsa_code": "string"}))
    validate_zip_crosswalk(crosswalk)
    return crosswalk


def normalize_zip_crosswalk(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize ZIP crosswalk fields and preserve one-to-many relationships."""
    missing = {"zip_code", "state", "county"}.difference(df.columns)
    if missing:
        raise ValueError(f"Missing required crosswalk columns: {sorted(missing)}")
    normalized = df.copy()
    for column in CROSSWALK_COLUMNS:
        if column not in normalized.columns:
            normalized[column] = None
    normalized["zip_code"] = normalized["zip_code"].map(normalize_zip_code)
    normalized["state"] = normalized["state"].map(normalize_state_abbreviation)
    normalized["county"] = normalized["county"].map(normalize_county_name)
    normalized["primary_county"] = normalized["primary_county"].map(lambda value: normalize_county_name(value) if pd.notna(value) else None)
    normalized["allocation_ratio"] = pd.to_numeric(normalized["allocation_ratio"], errors="coerce")
    invalid_ratio = normalized["allocation_ratio"].notna() & ~normalized["allocation_ratio"].between(0, 1)
    if invalid_ratio.any():
        raise ValueError("allocation_ratio must be between 0 and 1 when provided.")
    normalized["source_name"] = normalized["source_name"].fillna(documented_k5_crosswalk_source().source_name)
    normalized["source_vintage"] = normalized["source_vintage"].fillna(documented_k5_crosswalk_source().source_vintage)
    normalized["source_file"] = normalized["source_file"].fillna("unknown")

    county_counts = normalized.groupby("zip_code")["county"].transform("nunique")
    normalized["is_multi_county_zip"] = county_counts > 1
    primary_by_zip = {
        zip_code: _primary_county_value(group)
        for zip_code, group in normalized.groupby("zip_code", sort=False)
    }
    normalized["primary_county"] = normalized["zip_code"].map(primary_by_zip)
    return normalized[CROSSWALK_COLUMNS].sort_values(["zip_code", "allocation_ratio"], ascending=[True, False]).reset_index(drop=True)


def validate_zip_crosswalk(df: pd.DataFrame) -> None:
    """Validate normalized ZIP/county/CBSA reference data.

    The validation is intentionally administrative rather than statistical. It
    checks that ZIPs remain strings, source metadata is present, one-to-many
    county mappings are explicit, and allocation ratios are internally
    coherent enough to be auditable.
    """
    normalized = normalize_zip_crosswalk(df)
    missing_metadata = normalized[["source_name", "source_vintage", "source_file"]].isna().any(axis=1)
    if missing_metadata.any():
        raise ValueError("Crosswalk rows must include source_name, source_vintage, and source_file.")

    duplicated = normalized.duplicated(subset=["zip_code", "county", "county_fips", "cbsa_code"], keep=False)
    if duplicated.any():
        duplicate_zips = sorted(normalized.loc[duplicated, "zip_code"].unique())
        raise ValueError(f"Duplicate ZIP geography rows found: {duplicate_zips}")

    ratio_rows = normalized[normalized["allocation_ratio"].notna()]
    if ratio_rows.empty:
        return

    ratio_sums = ratio_rows.groupby("zip_code")["allocation_ratio"].sum()
    bad_sums = ratio_sums[~ratio_sums.between(0.99, 1.01)]
    if not bad_sums.empty:
        bad_zip_values = ", ".join(bad_sums.index.astype(str))
        raise ValueError(f"allocation_ratio values must sum to 1.0 by ZIP: {bad_zip_values}")


def summarize_zip_crosswalk(df: pd.DataFrame) -> pd.DataFrame:
    """Collapse a one-to-many ZIP crosswalk into one auditable row per ZIP."""
    normalized = normalize_zip_crosswalk(df)
    rows: list[dict[str, Any]] = []
    for zip_code, group in normalized.groupby("zip_code", sort=True):
        rows.append(
            {
                "zip_code": zip_code,
                "state": ",".join(sorted(group["state"].dropna().unique())),
                "county_values": _join_unique(group["county"]),
                "county_fips_values": _join_unique(group["county_fips"]),
                "cbsa_values": _join_unique(group["cbsa_code"]),
                "cbsa_names": _join_unique(group["cbsa_name"]),
                "city_or_place_values": _join_unique(group["city_or_place"]),
                "is_multi_county_zip": bool(group["is_multi_county_zip"].any()),
                "primary_county": group["primary_county"].dropna().iloc[0] if group["primary_county"].notna().any() else None,
                "source_name": _join_unique(group["source_name"]),
                "source_vintage": _join_unique(group["source_vintage"]),
                "source_file": _join_unique(group["source_file"]),
                "validation_notes": " | ".join(group["validation_notes"].dropna().astype(str).unique()),
            }
        )
    return pd.DataFrame(rows)


def normalize_county_name(value: Any) -> str:
    """Normalize county names for crosswalk matching."""
    text = str(value).strip()
    if not text:
        raise ValueError("county cannot be blank.")
    lowered = text.lower().replace(" county", "")
    return lowered.title()


def _row(
    zip_code: str,
    state: str,
    county: str,
    county_fips: str,
    cbsa_code: str,
    cbsa_name: str,
    city_or_place: str,
    allocation_ratio: float,
    primary_county: str,
    notes: str,
    source: dict[str, str],
) -> dict[str, Any]:
    return {
        "zip_code": zip_code,
        "state": state,
        "county": county,
        "county_fips": county_fips,
        "cbsa_code": cbsa_code,
        "cbsa_name": cbsa_name,
        "city_or_place": city_or_place,
        "allocation_ratio": allocation_ratio,
        "primary_county": primary_county,
        "validation_notes": notes,
        **source,
    }


def _primary_county_value(group: pd.DataFrame) -> str:
    if group["primary_county"].notna().any():
        return str(group["primary_county"].dropna().iloc[0])
    elif group["allocation_ratio"].notna().any():
        return str(group.sort_values("allocation_ratio", ascending=False)["county"].iloc[0])
    return str(group["county"].mode().iloc[0])


def _join_unique(series: pd.Series) -> str:
    values = [str(value) for value in series.dropna().unique() if str(value)]
    return ";".join(sorted(values))
