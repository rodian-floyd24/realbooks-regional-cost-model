from __future__ import annotations

from functools import lru_cache
import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd

from realbooks_cost_model.data.validators import normalize_state_abbreviation
from realbooks_cost_model.geo.authoritative_sources import documented_k5_crosswalk_source
from realbooks_cost_model.geo.zipcodes import normalize_zip_code


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_HUD_CROSSWALK_PATHS = (
    REPOSITORY_ROOT / "data/reference/hud_usps_zip_geography_crosswalk.csv.gz",
    REPOSITORY_ROOT / "data/reference/hud_usps_zip_geography_crosswalk.csv",
)
DEFAULT_HUD_MANIFEST_PATH = (
    REPOSITORY_ROOT
    / "data/reference/hud_usps_zip_geography_crosswalk.manifest.json"
)
DEFAULT_NATIONWIDE_CROSSWALK_PATH = (
    REPOSITORY_ROOT
    / "data/reference/nationwide_zcta_county_cbsa_crosswalk.v2020-2025.csv.gz"
)
DEFAULT_K5_CROSSWALK_PATH = (
    REPOSITORY_ROOT / "data/reference/k5_zip_county_cbsa_crosswalk.csv"
)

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
    "allocation_ratio_basis",
    "resolution_rank",
    "is_operational_default",
    "is_multi_county_zip",
    "primary_county",
    "latitude",
    "longitude",
    "coordinate_precision",
    "zone_id",
    "zone_name",
    "pricing_zone_id",
    "pricing_zone",
    "geography_kind",
    "geo_validation_status",
    "source_url",
    "retrieval_date",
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
    if path is None:
        path = default_zip_crosswalk_path()
    if path is None:
        return built_in_k5_zip_crosswalk()
    crosswalk_path = Path(path)
    if not crosswalk_path.exists():
        raise FileNotFoundError(f"ZIP crosswalk not found: {crosswalk_path}")
    file_stat = crosswalk_path.stat()
    return _load_zip_crosswalk_cached(
        str(crosswalk_path.resolve()), file_stat.st_mtime_ns, file_stat.st_size
    ).copy()


@lru_cache(maxsize=8)
def _load_zip_crosswalk_cached(
    resolved_path: str, mtime_ns: int, size: int
) -> pd.DataFrame:
    """Read and validate one immutable file version once per process."""
    del mtime_ns, size  # cache-key-only invalidation fields
    crosswalk_path = Path(resolved_path)
    crosswalk = normalize_zip_crosswalk(
        pd.read_csv(crosswalk_path, dtype="string", low_memory=False)
    )
    _validate_normalized_zip_crosswalk(crosswalk)
    return crosswalk


def default_zip_crosswalk_path() -> Path | None:
    """Return the highest-authority materialized request-time crosswalk.

    A composed, validated HUD-USPS artifact has precedence.  Until one exists,
    the official Census ZCTA approximation provides nationwide administrative
    fallback.  The K5 subset remains the final package-development fallback.
    """
    hud_candidate = _validated_hud_crosswalk_path()
    if hud_candidate is not None:
        return hud_candidate
    for candidate in (DEFAULT_NATIONWIDE_CROSSWALK_PATH, DEFAULT_K5_CROSSWALK_PATH):
        if candidate.is_file():
            return candidate
    return None


def _validated_hud_crosswalk_path() -> Path | None:
    """Return the HUD runtime artifact only when its active manifest matches."""
    if not DEFAULT_HUD_MANIFEST_PATH.is_file():
        return None
    try:
        manifest = json.loads(DEFAULT_HUD_MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if manifest.get("status") != "acquired_validated_active":
        return None
    expected_hash = str((manifest.get("artifact") or {}).get("sha256") or "")
    for candidate in DEFAULT_HUD_CROSSWALK_PATHS:
        if not candidate.is_file() or not expected_hash:
            continue
        actual_hash = hashlib.sha256(candidate.read_bytes()).hexdigest()
        if actual_hash == expected_hash:
            return candidate
    return None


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
    normalized["state"] = normalized["state"].map(_normalize_reference_state)
    normalized["county"] = normalized["county"].map(normalize_county_name)
    normalized["primary_county"] = normalized["primary_county"].map(lambda value: normalize_county_name(value) if pd.notna(value) else None)
    normalized["allocation_ratio"] = pd.to_numeric(normalized["allocation_ratio"], errors="coerce")
    normalized["resolution_rank"] = pd.to_numeric(
        normalized["resolution_rank"], errors="coerce"
    ).astype("Int64")
    normalized["is_operational_default"] = normalized[
        "is_operational_default"
    ].map(_boolean_or_false)
    for column, width in (("county_fips", 5), ("cbsa_code", 5)):
        normalized[column] = normalized[column].map(
            lambda value: _normalized_code(value, width=width)
        )
    for column in ("latitude", "longitude"):
        normalized[column] = pd.to_numeric(normalized[column], errors="coerce")
    invalid_ratio = normalized["allocation_ratio"].notna() & ~normalized["allocation_ratio"].between(0, 1)
    if invalid_ratio.any():
        raise ValueError("allocation_ratio must be between 0 and 1 when provided.")
    normalized["source_name"] = normalized["source_name"].fillna(
        documented_k5_crosswalk_source().source_name
    )
    normalized["source_vintage"] = normalized["source_vintage"].fillna(
        documented_k5_crosswalk_source().source_vintage
    )
    normalized["source_file"] = normalized["source_file"].fillna("unknown")

    county_counts = normalized.groupby("zip_code")["county"].transform("nunique")
    normalized["is_multi_county_zip"] = county_counts > 1
    primary_by_zip: dict[str, str] = {}
    explicit_primary = normalized.loc[
        normalized["primary_county"].notna(), ["zip_code", "primary_county"]
    ].drop_duplicates("zip_code")
    primary_by_zip.update(
        explicit_primary.set_index("zip_code")["primary_county"].astype(str).to_dict()
    )
    operational_primary = normalized.loc[
        normalized["is_operational_default"], ["zip_code", "county"]
    ].sort_values(["zip_code", "county"], kind="stable").drop_duplicates("zip_code")
    for zip_value, county_value in operational_primary.itertuples(index=False):
        primary_by_zip.setdefault(str(zip_value), str(county_value))
    ratio_primary = normalized.sort_values(
        ["zip_code", "allocation_ratio", "county"],
        ascending=[True, False, True],
        kind="stable",
    ).drop_duplicates("zip_code")
    for zip_value, county_value in ratio_primary[["zip_code", "county"]].itertuples(
        index=False
    ):
        primary_by_zip.setdefault(str(zip_value), str(county_value))
    normalized["primary_county"] = normalized["zip_code"].map(primary_by_zip)
    return normalized[CROSSWALK_COLUMNS].sort_values(
        ["zip_code", "is_operational_default", "allocation_ratio", "county_fips"],
        ascending=[True, False, False, True],
        kind="stable",
    ).reset_index(drop=True)


def validate_zip_crosswalk(df: pd.DataFrame) -> None:
    """Validate normalized ZIP/county/CBSA reference data.

    The validation is intentionally administrative rather than statistical. It
    checks that ZIPs remain strings, source metadata is present, one-to-many
    county mappings are explicit, and allocation ratios are internally
    coherent enough to be auditable.
    """
    normalized = normalize_zip_crosswalk(df)
    _validate_normalized_zip_crosswalk(normalized)


def _validate_normalized_zip_crosswalk(normalized: pd.DataFrame) -> None:
    """Validate a frame that already passed ``normalize_zip_crosswalk``."""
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
    operational = group.loc[group["is_operational_default"].map(_boolean_or_false)]
    if not operational.empty:
        return str(operational.sort_values("county_fips").iloc[0]["county"])
    if group["primary_county"].notna().any():
        return str(group["primary_county"].dropna().iloc[0])
    elif group["allocation_ratio"].notna().any():
        return str(group.sort_values("allocation_ratio", ascending=False)["county"].iloc[0])
    return str(group["county"].mode().iloc[0])


def _join_unique(series: pd.Series) -> str:
    values = [str(value) for value in series.dropna().unique() if str(value)]
    return ";".join(sorted(values))


def _boolean_or_false(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None or pd.isna(value):
        return False
    return str(value).strip().lower() in {"true", "1", "yes"}


def _normalized_code(value: Any, *, width: int) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    return text.zfill(width)


def _normalize_reference_state(value: Any) -> str:
    """Normalize state/territory codes without weakening transaction validation."""
    text = str(value).strip().upper()
    if len(text) != 2 or not text.isalpha():
        raise ValueError(f"Invalid two-letter reference state/territory code: {value!r}")
    try:
        return normalize_state_abbreviation(text)
    except ValueError:
        # Official national Census reference data also include Puerto Rico.
        return text
