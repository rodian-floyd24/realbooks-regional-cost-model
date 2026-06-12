from collections.abc import Iterable, Mapping
from dataclasses import asdict, is_dataclass
from numbers import Integral, Real
import re
from typing import Any

import numpy as np
import pandas as pd
from sklearn.neighbors import BallTree

from realbooks_cost_model.geo.distance import safe_haversine_distance_miles


ZipRecordLike = Mapping[str, Any] | Any
ZIP_5_RE = re.compile(r"^\d{5}$")
ZIP_PLUS_4_RE = re.compile(r"^\d{5}-\d{4}$")


def normalize_zip_code(zip_code: Any) -> str:
    """
    Normalize a ZIP code while preserving string semantics.

    ZIP+4 inputs keep the first five digits. Integer inputs are left-padded to
    five digits when shorter than five. Invalid or empty ZIPs raise ValueError.
    """
    if zip_code is None:
        raise ValueError("ZIP code is required.")

    if isinstance(zip_code, bool):
        raise ValueError("ZIP code must be a string or integer.")

    if isinstance(zip_code, Integral):
        normalized = str(zip_code).zfill(5)
    elif isinstance(zip_code, Real):
        if not zip_code.is_integer():
            raise ValueError(f"Invalid ZIP code: {zip_code!r}")
        normalized = str(int(zip_code)).zfill(5)
    elif isinstance(zip_code, str):
        normalized = str(zip_code).strip()
    else:
        raise ValueError("ZIP code must be a string or integer.")

    if not normalized:
        raise ValueError("ZIP code cannot be empty.")

    if ZIP_PLUS_4_RE.fullmatch(normalized):
        return normalized[:5]

    if not ZIP_5_RE.fullmatch(normalized):
        raise ValueError("ZIP code must normalize to five digits.")

    return normalized


def find_nearest_zip_with_data(
    target_zip: str,
    zip_records: Iterable[ZipRecordLike] | pd.DataFrame,
    zips_with_data: Iterable[str | int],
) -> str | None:
    """
    Find the nearest ZIP code with usable pricing data.

    Returns the target ZIP itself when it already has data. Records with missing
    or invalid coordinates are ignored.
    """
    try:
        target_zip_str = normalize_zip_code(target_zip)
    except ValueError:
        return None

    zips_with_data_normalized = _normalize_zip_set(zips_with_data)

    if target_zip_str in zips_with_data_normalized:
        return target_zip_str

    records = coerce_zip_records_to_dataframe(zip_records)
    target_row = _get_zip_row(records, target_zip_str)

    if target_row is None:
        return None

    target_coordinates = _valid_coordinate_pair(target_row)
    if target_coordinates is None:
        return None

    candidates = _candidate_zip_coordinates(records, zips_with_data_normalized)
    if candidates.empty:
        return None

    tree = BallTree(np.radians(candidates[["latitude", "longitude"]].to_numpy(dtype=float)), metric="haversine")
    _, indices = tree.query(np.radians(np.array([target_coordinates], dtype=float)), k=1)
    return str(candidates.iloc[int(indices[0][0])]["zip_code"])


def lookup_zip_centroid(
    target_zip: str,
    zip_records: Iterable[ZipRecordLike] | pd.DataFrame,
) -> dict[str, Any] | None:
    """
    Return ZIP-centroid coordinates with explicit low-precision metadata.

    These coordinates are suitable for sparse fallback and support diagnostics.
    They must not be treated as rooftop or exact provider/job coordinates.
    """
    try:
        target_zip_str = normalize_zip_code(target_zip)
    except ValueError:
        return None

    records = coerce_zip_records_to_dataframe(zip_records)
    target_row = _get_zip_row(records, target_zip_str)
    if target_row is None or _valid_coordinate_pair(target_row) is None:
        return None

    return {
        "zip_code": target_zip_str,
        "latitude": float(target_row["latitude"]),
        "longitude": float(target_row["longitude"]),
        "coordinate_precision": "zip_centroid",
        "flags": ["low_geocode_precision", "zip_centroid_approximation"],
    }


def inherit_zone_from_nearest_zip(
    target_zip: str,
    zip_records: Iterable[ZipRecordLike] | pd.DataFrame,
    zone_assignments: Mapping[str | int, str],
) -> str | None:
    """
    Inherit a pricing zone from the nearest ZIP code with a known zone.

    If the target ZIP already has a zone assignment, that zone is returned.
    Otherwise the nearest ZIP with an assignment and usable coordinates is used.
    """
    try:
        target_zip_str = normalize_zip_code(target_zip)
    except ValueError:
        return None

    normalized_assignments = normalize_zone_assignments(zone_assignments)

    if target_zip_str in normalized_assignments:
        return normalized_assignments[target_zip_str]

    nearest_zip = find_nearest_zip_with_data(
        target_zip=target_zip_str,
        zip_records=zip_records,
        zips_with_data=normalized_assignments.keys(),
    )

    if nearest_zip is None:
        return None

    return normalized_assignments[nearest_zip]


def compute_zip_distance_matrix(
    zip_records: Iterable[ZipRecordLike] | pd.DataFrame,
) -> pd.DataFrame:
    """
    Compute pairwise ZIP-code distances in miles.

    Returns a square DataFrame indexed and columned by ZIP code strings.
    Distances involving missing or invalid coordinates are NaN.
    """
    records = coerce_zip_records_to_dataframe(zip_records)
    records_by_zip = {
        row["zip_code"]: row
        for _, row in records.iterrows()
    }
    zip_codes = list(records_by_zip.keys())
    matrix = pd.DataFrame(index=zip_codes, columns=zip_codes, dtype=float)

    for origin_zip, origin_row in records_by_zip.items():
        for destination_zip, destination_row in records_by_zip.items():

            if origin_zip == destination_zip:
                matrix.loc[origin_zip, destination_zip] = 0.0
                continue

            distance = safe_haversine_distance_miles(
                origin_row["latitude"],
                origin_row["longitude"],
                destination_row["latitude"],
                destination_row["longitude"],
            )

            matrix.loc[origin_zip, destination_zip] = distance

    return matrix


def normalize_zone_assignments(
    zone_assignments: Mapping[str | int, str],
) -> dict[str, str]:
    """
    Normalize ZIP-to-zone assignment mappings.

    ZIP keys are canonicalized and zone IDs are stripped. Invalid ZIP keys or
    blank zone IDs raise ValueError so bad reference mappings fail early.
    """
    normalized: dict[str, str] = {}

    for zip_code, zone_id in zone_assignments.items():
        normalized_zip = normalize_zip_code(zip_code)
        normalized_zone_id = str(zone_id).strip()

        if not normalized_zone_id:
            raise ValueError("zone_id cannot be blank.")

        normalized[normalized_zip] = normalized_zone_id

    return normalized


def coerce_zip_records_to_dataframe(
    zip_records: Iterable[ZipRecordLike] | pd.DataFrame,
) -> pd.DataFrame:
    """
    Coerce ZIP reference records to a normalized DataFrame.

    Supports pandas DataFrames, dictionaries, dataclasses, Pydantic-like models,
    and simple objects with `zip_code`, `latitude`, and `longitude` attributes.
    """
    if isinstance(zip_records, pd.DataFrame):
        source_df = zip_records.copy()
    else:
        source_df = pd.DataFrame([_record_to_dict(record) for record in zip_records])

    required_columns = ["zip_code", "latitude", "longitude"]
    missing_columns = [col for col in required_columns if col not in source_df.columns]

    if missing_columns:
        raise ValueError(f"Missing required ZIP record columns: {missing_columns}")

    records = source_df[required_columns].copy()
    records["zip_code"] = records["zip_code"].map(normalize_zip_code)

    return records.drop_duplicates(subset=["zip_code"], keep="last").reset_index(drop=True)


def _normalize_zip_set(zip_codes: Iterable[str | int]) -> set[str]:
    normalized: set[str] = set()

    for zip_code in zip_codes:
        try:
            normalized.add(normalize_zip_code(zip_code))
        except ValueError:
            continue

    return normalized


def _get_zip_row(records: pd.DataFrame, zip_code: str) -> pd.Series | None:
    matches = records.loc[records["zip_code"] == zip_code]

    if matches.empty:
        return None

    return matches.iloc[0]


def _candidate_zip_coordinates(records: pd.DataFrame, zip_codes: set[str]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for candidate_zip in sorted(zip_codes):
        candidate_row = _get_zip_row(records, candidate_zip)
        if candidate_row is None:
            continue
        coordinates = _valid_coordinate_pair(candidate_row)
        if coordinates is None:
            continue
        rows.append(
            {
                "zip_code": candidate_zip,
                "latitude": coordinates[0],
                "longitude": coordinates[1],
            }
        )
    return pd.DataFrame(rows)


def _valid_coordinate_pair(row: pd.Series) -> tuple[float, float] | None:
    distance = safe_haversine_distance_miles(row["latitude"], row["longitude"], row["latitude"], row["longitude"])
    if distance is None:
        return None
    return float(row["latitude"]), float(row["longitude"])


def _record_to_dict(record: ZipRecordLike) -> dict[str, Any]:
    if isinstance(record, Mapping):
        return dict(record)

    if is_dataclass(record):
        return asdict(record)

    if hasattr(record, "model_dump"):
        return record.model_dump()

    return {
        "zip_code": getattr(record, "zip_code", None),
        "latitude": getattr(record, "latitude", None),
        "longitude": getattr(record, "longitude", None),
    }
