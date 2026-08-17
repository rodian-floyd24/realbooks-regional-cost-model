"""Build a governed nationwide ZCTA/county/CBSA geography reference.

This module is the credential-free administrative fallback for the exact
HUD-USPS ZIP crosswalk.  Census ZIP Code Tabulation Areas (ZCTAs) are not USPS
ZIP Codes, so every emitted row carries an explicit approximation label.  The
builder retains every ZCTA/county intersection and marks one deterministic
operational default; it never pretends the source is one-to-one.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import zipfile
from datetime import date
from pathlib import Path
from typing import Mapping, Sequence

import pandas as pd


CENSUS_ZCTA_COUNTY_RELATIONSHIP_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/"
    "tab20_zcta520_county20_natl.txt"
)
CENSUS_2020_COUNTY_GAZETTEER_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/"
    "2020_Gazetteer/2020_Gaz_counties_national.zip"
)
CENSUS_2025_COUNTY_GAZETTEER_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/"
    "2025_Gazetteer/2025_Gaz_counties_national.zip"
)
CENSUS_2025_ZCTA_GAZETTEER_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/"
    "2025_Gazetteer/2025_Gaz_zcta_national.zip"
)
CENSUS_2025_CBSA_GAZETTEER_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/"
    "2025_Gazetteer/2025_Gaz_cbsa_national.zip"
)
OMB_2023_CBSA_DELINEATION_URL = (
    "https://www2.census.gov/programs-surveys/metro-micro/geographies/"
    "reference-files/2023/delineation-files/list1_2023.xlsx"
)
SOURCE_DOCUMENTATION_URL = (
    "https://www.census.gov/geographies/reference-files/2020/geo/"
    "relationship-files.html"
)
CBSA_DOCUMENTATION_URL = (
    "https://www.census.gov/geographies/reference-files/time-series/demo/"
    "metro-micro/delineation-files.html"
)
VERSION = "CENSUS-ZCTA2020-COUNTY2020-OMB-CBSA2023-GAZ2025"
GEOGRAPHY_KIND = "census_zcta_approximation"
SOURCE_NAME = "U.S. Census Bureau ZCTA relationship and OMB CBSA delineation"

OUTPUT_COLUMNS = (
    "zip_code",
    "state",
    "state_code",
    "county",
    "county_name",
    "county_fips",
    "cbsa_code",
    "cbsa_name",
    "cbsa_type",
    "city_or_place",
    "latitude",
    "longitude",
    "coordinate_precision",
    "allocation_ratio",
    "allocation_ratio_basis",
    "resolution_rank",
    "is_operational_default",
    "is_multi_county_zip",
    "ambiguity_flag",
    "county_count",
    "primary_county",
    "resolution_method",
    "zone_id",
    "zone_name",
    "pricing_zone_id",
    "pricing_zone",
    "geography_kind",
    "geo_validation_status",
    "source_name",
    "source_vintage",
    "source_file",
    "source_url",
    "retrieval_date",
    "validation_notes",
)


class NationwideGeographyValidationError(ValueError):
    """Raised before publication when an official source violates its contract."""


def parse_pipe_gazetteer(content: bytes, *, required: set[str]) -> pd.DataFrame:
    """Read a Census Gazetteer ZIP with a strict required schema.

    Census published the 2020 files as tab-delimited tables and the 2025 files
    as pipe-delimited tables.  Delimiter detection is limited to those two
    documented shapes.
    """
    raw = _single_table_from_zip(content)
    first_line = raw.splitlines()[0]
    delimiter = "|" if first_line.count(b"|") > first_line.count(b"\t") else "\t"
    frame = pd.read_csv(io.BytesIO(raw), sep=delimiter, dtype="string")
    frame.columns = [str(column).strip() for column in frame.columns]
    for column in frame.columns:
        if isinstance(frame[column].dtype, pd.StringDtype):
            frame[column] = frame[column].str.strip()
    missing = required.difference(frame.columns)
    if missing:
        raise NationwideGeographyValidationError(
            f"Census Gazetteer is missing columns: {sorted(missing)}"
        )
    if frame.empty:
        raise NationwideGeographyValidationError("Census Gazetteer contains no rows")
    return frame


def parse_zcta_county_relationship(content: bytes) -> pd.DataFrame:
    """Normalize the official 2020 ZCTA-to-county relationship file.

    Counties partition a ZCTA's land and water area.  The fallback allocation
    is therefore the intersection's total-area share.  It is an administrative
    geometry rule, not HUD's residential-address allocation.
    """
    frame = pd.read_csv(io.BytesIO(content), sep="|", dtype="string")
    required = {
        "GEOID_ZCTA5_20",
        "AREALAND_ZCTA5_20",
        "AREAWATER_ZCTA5_20",
        "GEOID_COUNTY_20",
        "NAMELSAD_COUNTY_20",
        "AREALAND_PART",
        "AREAWATER_PART",
    }
    missing = required.difference(frame.columns)
    if missing:
        raise NationwideGeographyValidationError(
            f"ZCTA/county relationship is missing columns: {sorted(missing)}"
        )
    frame = frame.dropna(subset=["GEOID_ZCTA5_20"]).copy()
    frame["zip_code"] = frame["GEOID_ZCTA5_20"].astype(str).str.zfill(5)
    frame["county_fips"] = frame["GEOID_COUNTY_20"].astype(str).str.zfill(5)
    if not frame["zip_code"].str.fullmatch(r"\d{5}").all():
        raise NationwideGeographyValidationError("source contains invalid ZCTA codes")
    if not frame["county_fips"].str.fullmatch(r"\d{5}").all():
        raise NationwideGeographyValidationError("source contains invalid county FIPS")
    if frame.duplicated(["zip_code", "county_fips"]).any():
        raise NationwideGeographyValidationError(
            "source repeats a ZCTA/county relationship"
        )

    numeric_columns = (
        "AREALAND_ZCTA5_20",
        "AREAWATER_ZCTA5_20",
        "AREALAND_PART",
        "AREAWATER_PART",
    )
    for column in numeric_columns:
        frame[column] = pd.to_numeric(frame[column], errors="raise")
    denominator = frame["AREALAND_ZCTA5_20"] + frame["AREAWATER_ZCTA5_20"]
    numerator = frame["AREALAND_PART"] + frame["AREAWATER_PART"]
    if (denominator <= 0).any() or (numerator < 0).any():
        raise NationwideGeographyValidationError("source contains invalid area values")
    frame["allocation_ratio"] = numerator / denominator

    ratio_sums = frame.groupby("zip_code")["allocation_ratio"].sum()
    bad_sums = ratio_sums[~ratio_sums.between(0.999999, 1.000001)]
    if not bad_sums.empty:
        sample = ", ".join(bad_sums.index[:5])
        raise NationwideGeographyValidationError(
            f"ZCTA/county total-area shares do not sum to one: {sample}"
        )

    frame = frame.sort_values(
        ["zip_code", "allocation_ratio", "county_fips"],
        ascending=[True, False, True],
        kind="stable",
    ).reset_index(drop=True)
    frame["resolution_rank"] = frame.groupby("zip_code").cumcount() + 1
    frame["county_count"] = frame.groupby("zip_code")["county_fips"].transform(
        "nunique"
    )
    frame["is_operational_default"] = frame["resolution_rank"].eq(1)
    frame["ambiguity_flag"] = frame["county_count"].gt(1)
    return frame[
        [
            "zip_code",
            "county_fips",
            "NAMELSAD_COUNTY_20",
            "allocation_ratio",
            "resolution_rank",
            "county_count",
            "is_operational_default",
            "ambiguity_flag",
        ]
    ].rename(columns={"NAMELSAD_COUNTY_20": "relationship_county_name"})


def parse_cbsa_delineation(content: bytes) -> pd.DataFrame:
    """Read OMB's July 2023 county-based CBSA delineation workbook."""
    frame = pd.read_excel(io.BytesIO(content), sheet_name="List 1", header=2, dtype=str)
    required = {
        "CBSA Code",
        "CBSA Title",
        "Metropolitan/Micropolitan Statistical Area",
        "FIPS State Code",
        "FIPS County Code",
    }
    missing = required.difference(frame.columns)
    if missing:
        raise NationwideGeographyValidationError(
            f"OMB CBSA delineation is missing columns: {sorted(missing)}"
        )
    frame = frame.dropna(subset=["CBSA Code", "FIPS State Code", "FIPS County Code"]).copy()
    frame["cbsa_code"] = frame["CBSA Code"].str.strip().str.zfill(5)
    frame["county_fips"] = (
        frame["FIPS State Code"].str.strip().str.zfill(2)
        + frame["FIPS County Code"].str.strip().str.zfill(3)
    )
    if not frame["cbsa_code"].str.fullmatch(r"\d{5}").all():
        raise NationwideGeographyValidationError("OMB file contains invalid CBSA codes")
    if not frame["county_fips"].str.fullmatch(r"\d{5}").all():
        raise NationwideGeographyValidationError("OMB file contains invalid county FIPS")
    if frame.duplicated("county_fips").any():
        raise NationwideGeographyValidationError(
            "OMB file assigns a county to more than one CBSA"
        )
    return frame[
        [
            "county_fips",
            "cbsa_code",
            "CBSA Title",
            "Metropolitan/Micropolitan Statistical Area",
        ]
    ].rename(
        columns={
            "CBSA Title": "cbsa_name",
            "Metropolitan/Micropolitan Statistical Area": "cbsa_type",
        }
    )


def build_nationwide_zcta_crosswalk(
    *,
    zcta_county_content: bytes,
    county_2020_content: bytes,
    county_2025_content: bytes,
    zcta_2025_content: bytes,
    cbsa_2025_content: bytes,
    cbsa_delineation_content: bytes,
    florida_zone_rows: Sequence[Mapping[str, str]],
    retrieval_date: str,
    source_file: str,
) -> pd.DataFrame:
    """Compose the validated one-to-many nationwide administrative fallback."""
    try:
        date.fromisoformat(retrieval_date)
    except ValueError as exc:
        raise NationwideGeographyValidationError(
            "retrieval_date must be an ISO YYYY-MM-DD date"
        ) from exc

    relationships = parse_zcta_county_relationship(zcta_county_content)
    counties_2020 = _county_gazetteer(county_2020_content)
    counties_2025 = _county_gazetteer(county_2025_content)
    zctas = _zcta_gazetteer(zcta_2025_content)
    cbsas_2025 = _cbsa_gazetteer(cbsa_2025_content)
    delineation = parse_cbsa_delineation(cbsa_delineation_content)
    zones = _florida_zones(florida_zone_rows, counties_2020, counties_2025)

    # The national Gazetteer explicitly covers the 50 states, District of
    # Columbia, and Puerto Rico.  The relationship file also carries Island
    # Areas that are outside that documented Gazetteer coverage; fail-closed
    # by excluding those rows instead of inventing state/county identities.
    relationships = relationships.loc[
        relationships["county_fips"].isin(set(counties_2020["county_fips"]))
    ].copy()

    output = relationships.merge(
        counties_2020, on="county_fips", how="left", validate="many_to_one"
    )
    if output[["state_code", "county_name"]].isna().any().any():
        missing = sorted(output.loc[output["county_name"].isna(), "county_fips"].unique())
        raise NationwideGeographyValidationError(
            f"2020 county identities are missing for: {missing[:10]}"
        )
    relationship_names = output["relationship_county_name"].str.strip()
    gazetteer_names = output["county_name"].str.strip()
    if not relationship_names.eq(gazetteer_names).all():
        raise NationwideGeographyValidationError(
            "2020 relationship county names disagree with the 2020 Gazetteer"
        )

    output = output.merge(zctas, on="zip_code", how="left", validate="many_to_one")
    if output[["latitude", "longitude"]].isna().any().any():
        missing = sorted(output.loc[output["latitude"].isna(), "zip_code"].unique())
        raise NationwideGeographyValidationError(
            f"2025 ZCTA Gazetteer is missing reference coordinates: {missing[:10]}"
        )
    output = output.merge(delineation, on="county_fips", how="left", validate="many_to_one")
    known_cbsa_names = set(cbsas_2025["cbsa_name_gazetteer"])
    unexpected_cbsa_names = sorted(
        {
            f"{name} Metro Area" if kind == "Metropolitan Statistical Area" else f"{name} Micro Area"
            for name, kind in output[["cbsa_name", "cbsa_type"]].dropna().itertuples(index=False)
            if (f"{name} Metro Area" if kind == "Metropolitan Statistical Area" else f"{name} Micro Area")
            not in known_cbsa_names
        }
    )
    if unexpected_cbsa_names:
        raise NationwideGeographyValidationError(
            "OMB CBSA names disagree with the 2025 Gazetteer: "
            + ", ".join(unexpected_cbsa_names[:5])
        )
    output = output.merge(zones, on="county_fips", how="left", validate="many_to_one")

    primary_names = (
        output.loc[output["is_operational_default"], ["zip_code", "county_name"]]
        .set_index("zip_code")["county_name"]
        .str.removesuffix(" County")
    )
    output["state"] = output["state_code"]
    output["county"] = output["county_name"].str.removesuffix(" County")
    output["primary_county"] = output["zip_code"].map(primary_names)
    output["city_or_place"] = ""
    output["coordinate_precision"] = "zip_centroid"
    output["allocation_ratio_basis"] = "zcta_total_area_share"
    output["is_multi_county_zip"] = output["ambiguity_flag"]
    output["resolution_method"] = "largest_zcta_total_area_share_then_county_fips"
    output["zone_id"] = output["pricing_zone_id"]
    output["zone_name"] = output["pricing_zone"]
    output["geography_kind"] = GEOGRAPHY_KIND
    output["geo_validation_status"] = "administratively_validated_zcta_approximation"
    output["source_name"] = SOURCE_NAME
    output["source_vintage"] = VERSION
    output["source_file"] = source_file
    output["source_url"] = CENSUS_ZCTA_COUNTY_RELATIONSHIP_URL
    output["retrieval_date"] = retrieval_date
    output["validation_notes"] = (
        "Census ZCTA approximation; not an exact USPS ZIP or HUD address-ratio "
        "crosswalk. CBSA is joined through the selected county; blank means the "
        "county is outside the July 2023 CBSA delineation or has a county-vintage mismatch."
    )
    output["pricing_zone_id"] = output["pricing_zone_id"].fillna("")
    output["pricing_zone"] = output["pricing_zone"].fillna("")
    output["zone_id"] = output["zone_id"].fillna("")
    output["zone_name"] = output["zone_name"].fillna("")
    output["cbsa_code"] = output["cbsa_code"].fillna("")
    output["cbsa_name"] = output["cbsa_name"].fillna("")
    output["cbsa_type"] = output["cbsa_type"].fillna("")
    return output[list(OUTPUT_COLUMNS)].sort_values(
        ["zip_code", "resolution_rank"], kind="stable"
    ).reset_index(drop=True)


def build_manifest(
    frame: pd.DataFrame,
    *,
    retrieval_date: str,
    artifact_path: str,
    artifact_sha256: str,
    source_hashes: Mapping[str, str],
) -> dict[str, object]:
    """Return a machine-auditable manifest for a published fallback artifact."""
    default_rows = frame.loc[frame["is_operational_default"]]
    florida_defaults = default_rows.loc[default_rows["state_code"].eq("FL")]
    return {
        "schema_version": "nationwide-zcta-county-cbsa-manifest.v1",
        "dataset_id": "nationwide_zcta_county_cbsa_crosswalk",
        "status": "acquired_validated_active_fallback",
        "geography_kind": GEOGRAPHY_KIND,
        "source_vintage": VERSION,
        "retrieval_date": retrieval_date,
        "artifact": {
            "path": artifact_path,
            "sha256": artifact_sha256,
            "row_count": int(len(frame)),
            "unique_zcta_count": int(frame["zip_code"].nunique()),
            "ambiguous_zcta_count": int(
                default_rows["ambiguity_flag"].astype(bool).sum()
            ),
            "state_and_territory_code_count": int(frame["state_code"].nunique()),
            "leading_zero_zcta_count": int(
                default_rows["zip_code"].str.startswith("0").sum()
            ),
            "default_rows_with_cbsa_count": int(
                default_rows["cbsa_code"].astype(str).str.len().gt(0).sum()
            ),
            "default_rows_without_cbsa_count": int(
                default_rows["cbsa_code"].astype(str).str.len().eq(0).sum()
            ),
            "florida_zcta_count": int(len(florida_defaults)),
            "florida_county_count": int(
                frame.loc[frame["state_code"].eq("FL"), "county_fips"].nunique()
            ),
            "florida_zone_count": int(
                frame.loc[frame["state_code"].eq("FL"), "pricing_zone_id"].nunique()
            ),
            "columns": list(OUTPUT_COLUMNS),
        },
        "sources": {
            "zcta_county_relationship": {
                "url": CENSUS_ZCTA_COUNTY_RELATIONSHIP_URL,
                "vintage": "2020 Census",
                "sha256": source_hashes["zcta_county_relationship"],
            },
            "county_gazetteer_2020": {
                "url": CENSUS_2020_COUNTY_GAZETTEER_URL,
                "sha256": source_hashes["county_gazetteer_2020"],
            },
            "county_gazetteer_2025": {
                "url": CENSUS_2025_COUNTY_GAZETTEER_URL,
                "sha256": source_hashes["county_gazetteer_2025"],
            },
            "zcta_gazetteer_2025": {
                "url": CENSUS_2025_ZCTA_GAZETTEER_URL,
                "sha256": source_hashes["zcta_gazetteer_2025"],
            },
            "cbsa_gazetteer_2025": {
                "url": CENSUS_2025_CBSA_GAZETTEER_URL,
                "sha256": source_hashes["cbsa_gazetteer_2025"],
            },
            "omb_cbsa_delineation_2023": {
                "url": OMB_2023_CBSA_DELINEATION_URL,
                "vintage": "July 2023 / OMB Bulletin 23-01",
                "sha256": source_hashes["omb_cbsa_delineation_2023"],
            },
        },
        "selection_policy": {
            "primary": "largest ZCTA total-area share",
            "tie_break": "ascending five-digit county FIPS",
            "all_zcta_county_memberships_retained": True,
            "not_hud_address_ratio": True,
        },
        "limitations": [
            "ZCTAs approximate USPS delivery ZIP Codes and are not exact substitutes.",
            "The 2020 ZCTA/county relationship predates Connecticut's 2022 county-equivalent change; affected Connecticut CBSA joins remain blank rather than being guessed.",
            "Coverage is the 50 states, District of Columbia, and Puerto Rico; Island Areas excluded by the national Gazetteer are not fabricated.",
            "PO-box and other USPS ZIP behavior can differ from Census ZCTAs.",
            "Florida zone assignments are stakeholder approved; local multipliers remain 1.00 pending scope-aligned outcome validation.",
        ],
        "hud_replacement_rule": (
            "A validated HUD-USPS ZIP/county plus ZIP/CBSA snapshot supersedes "
            "this fallback for exact USPS ZIP resolution."
        ),
    }


def write_crosswalk(path: Path, frame: pd.DataFrame) -> None:
    """Atomically write a deterministic gzip CSV."""
    if frame.empty:
        raise NationwideGeographyValidationError("refusing to publish an empty crosswalk")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    with temporary.open("wb") as binary:
        with gzip.GzipFile(fileobj=binary, mode="wb", filename="", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                frame.to_csv(
                    text,
                    index=False,
                    columns=list(OUTPUT_COLUMNS),
                    lineterminator="\n",
                    quoting=csv.QUOTE_MINIMAL,
                )
    temporary.replace(path)


def write_manifest(path: Path, manifest: Mapping[str, object]) -> None:
    """Atomically write a deterministic JSON manifest."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_text(
        json.dumps(dict(manifest), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def sha256(content_or_path: bytes | Path) -> str:
    """Return a SHA-256 digest for source bytes or a generated artifact."""
    content = (
        content_or_path.read_bytes()
        if isinstance(content_or_path, Path)
        else content_or_path
    )
    return hashlib.sha256(content).hexdigest()


def _single_table_from_zip(content: bytes) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            candidates = [
                name
                for name in archive.namelist()
                if name.lower().endswith((".txt", ".csv", ".tsv"))
            ]
            if len(candidates) != 1:
                raise NationwideGeographyValidationError(
                    "official ZIP must contain exactly one text table"
                )
            return archive.read(candidates[0])
    except zipfile.BadZipFile as exc:
        raise NationwideGeographyValidationError(
            "official source is not a valid ZIP archive"
        ) from exc


def _county_gazetteer(content: bytes) -> pd.DataFrame:
    frame = parse_pipe_gazetteer(content, required={"USPS", "GEOID", "NAME"})
    output = frame[["USPS", "GEOID", "NAME"]].rename(
        columns={"USPS": "state_code", "GEOID": "county_fips", "NAME": "county_name"}
    )
    output["county_fips"] = output["county_fips"].str.zfill(5)
    if output.duplicated("county_fips").any():
        raise NationwideGeographyValidationError("county Gazetteer repeats a FIPS")
    return output


def _zcta_gazetteer(content: bytes) -> pd.DataFrame:
    frame = parse_pipe_gazetteer(content, required={"GEOID", "INTPTLAT", "INTPTLONG"})
    output = frame[["GEOID", "INTPTLAT", "INTPTLONG"]].rename(
        columns={"GEOID": "zip_code", "INTPTLAT": "latitude", "INTPTLONG": "longitude"}
    )
    output["zip_code"] = output["zip_code"].str.zfill(5)
    output["latitude"] = pd.to_numeric(output["latitude"], errors="raise")
    output["longitude"] = pd.to_numeric(output["longitude"], errors="raise")
    if output.duplicated("zip_code").any():
        raise NationwideGeographyValidationError("ZCTA Gazetteer repeats a GEOID")
    return output


def _cbsa_gazetteer(content: bytes) -> pd.DataFrame:
    frame = parse_pipe_gazetteer(content, required={"GEOID", "NAME"})
    output = frame[["GEOID", "NAME"]].rename(
        columns={"GEOID": "cbsa_code", "NAME": "cbsa_name_gazetteer"}
    )
    output["cbsa_code"] = output["cbsa_code"].str.zfill(5)
    if output.duplicated("cbsa_code").any():
        raise NationwideGeographyValidationError("CBSA Gazetteer repeats a GEOID")
    return output


def _florida_zones(
    rows: Sequence[Mapping[str, str]],
    counties_2020: pd.DataFrame,
    counties_2025: pd.DataFrame,
) -> pd.DataFrame:
    frame = pd.DataFrame(rows, dtype="string")
    required = {"county_fips", "county_name", "state_code", "pricing_zone_id", "pricing_zone"}
    missing = required.difference(frame.columns)
    if missing:
        raise NationwideGeographyValidationError(
            f"Florida zone table is missing columns: {sorted(missing)}"
        )
    frame = frame.loc[frame["state_code"].str.upper().eq("FL")].copy()
    frame["county_fips"] = frame["county_fips"].str.zfill(5)
    if len(frame) != 67 or frame["county_fips"].nunique() != 67:
        raise NationwideGeographyValidationError(
            "Florida zone table must contain 67 unique county FIPS"
        )
    for vintage, counties in (("2020", counties_2020), ("2025", counties_2025)):
        official = counties.loc[counties["state_code"].eq("FL"), ["county_fips", "county_name"]]
        comparison = frame[["county_fips", "county_name"]].merge(
            official,
            on="county_fips",
            how="outer",
            suffixes=("_zone", "_official"),
            indicator=True,
        )
        if (
            len(comparison) != 67
            or not comparison["_merge"].eq("both").all()
            or not comparison["county_name_zone"].str.removesuffix(" County").eq(
                comparison["county_name_official"].str.removesuffix(" County")
            ).all()
        ):
            raise NationwideGeographyValidationError(
                f"Florida zone identities disagree with the {vintage} Census Gazetteer"
            )
    return frame[["county_fips", "pricing_zone_id", "pricing_zone"]]
