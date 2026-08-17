"""Build active state rehab-cost multipliers from official public data.

The state benchmark separates the two broad mechanisms that can be supported
consistently nationwide:

* labor: BLS OEWS annual mean wage for construction and extraction occupations
  (SOC 47-0000); and
* materials: BEA Regional Price Parity for goods.

Both indexes are rebased to Florida because the served catalog's governed
operational anchor is Sarasota County, Florida.  The checked-in reference
multiplier uses a 50/50 labor/material mix.  Runtime scope calculations may use
the catalog's scope-specific labor/material shares instead.
"""

from __future__ import annotations

import argparse
import csv
from datetime import date
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pandas as pd


REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.data.validators import US_STATE_ABBREVIATIONS  # noqa: E402


BLS_URL = "https://www.bls.gov/oes/special-requests/oesm25st.zip"
BEA_URL = "https://apps.bea.gov/regional/zip/SARPP.zip"
BLS_VINTAGE = "May 2025"
BEA_VINTAGE = "2024"
OCCUPATION_CODE = "47-0000"
REFERENCE_STATE = "FL"
REFERENCE_LABOR_SHARE = 0.50
REFERENCE_MATERIAL_SHARE = 0.50
VERSION = "official-state-rehab-cost-multipliers.v1"
BASELINE_GEOGRAPHY = "Sarasota County, Florida"

DEFAULT_BLS_RAW = (
    REPO / "data/raw/public_benchmarks/bls_oews_state_construction_2025.csv"
)
DEFAULT_BEA_RAW = (
    REPO / "data/raw/public_benchmarks/bea_state_goods_rpp_2024.csv"
)
DEFAULT_OUTPUT = REPO / "data/reference/state_rehab_cost_multipliers.v1.csv"
DEFAULT_MANIFEST = (
    REPO / "data/reference/state_rehab_cost_multipliers.v1.manifest.json"
)


def _sha256(payload: bytes) -> str:
    return sha256(payload).hexdigest()


def _csv_bytes(frame: pd.DataFrame) -> bytes:
    buffer = io.StringIO()
    frame.to_csv(buffer, index=False, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    return buffer.getvalue().encode("utf-8")


def _json_bytes(payload: dict[str, object]) -> bytes:
    return (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_or_check(path: Path, payload: bytes, *, check: bool) -> None:
    if check:
        if not path.is_file() or path.read_bytes() != payload:
            raise SystemExit(f"stale or missing artifact: {path.relative_to(REPO)}")
        print(f"current: {path.relative_to(REPO)}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    print(f"wrote: {path.relative_to(REPO)}")


def extract_bls_rows(
    archive_path: Path,
    *,
    retrieved_at: date,
) -> pd.DataFrame:
    """Extract the official 51-state SOC 47-0000 rows from the BLS archive."""

    archive_bytes = archive_path.read_bytes()
    with ZipFile(io.BytesIO(archive_bytes)) as archive:
        workbook_name = next(
            name for name in archive.namelist() if name.endswith("state_M2025_dl.xlsx")
        )
        with archive.open(workbook_name) as workbook:
            source = pd.read_excel(workbook)
    selected = source.loc[
        source["OCC_CODE"].astype(str).eq(OCCUPATION_CODE)
        & source["PRIM_STATE"].astype(str).isin(US_STATE_ABBREVIATIONS)
    ].copy()
    if len(selected) != len(US_STATE_ABBREVIATIONS):
        raise ValueError(
            "BLS source must contain one construction-occupation row for every "
            f"state and DC; found {len(selected)}"
        )
    if selected["PRIM_STATE"].duplicated().any():
        raise ValueError("BLS source contains duplicate state construction rows")
    wage = pd.to_numeric(selected["A_MEAN"], errors="raise")
    if wage.le(0).any():
        raise ValueError("BLS annual mean wages must be positive")
    result = pd.DataFrame(
        {
            "state": selected["PRIM_STATE"].astype(str),
            "state_name": selected["AREA_TITLE"].astype(str),
            "occupation_code": selected["OCC_CODE"].astype(str),
            "occupation_title": selected["OCC_TITLE"].astype(str),
            "total_employment": pd.to_numeric(selected["TOT_EMP"], errors="raise"),
            "annual_mean_wage": wage,
            "source_name": "BLS Occupational Employment and Wage Statistics",
            "source_url": BLS_URL,
            "source_vintage": BLS_VINTAGE,
            "retrieved_at": retrieved_at.isoformat(),
            "source_archive_sha256": _sha256(archive_bytes),
        }
    )
    return result.sort_values("state").reset_index(drop=True)


def extract_bea_rows(
    archive_path: Path,
    *,
    retrieved_at: date,
) -> pd.DataFrame:
    """Extract 2024 state goods RPP rows from the official BEA archive."""

    archive_bytes = archive_path.read_bytes()
    with ZipFile(io.BytesIO(archive_bytes)) as archive:
        csv_name = next(
            name for name in archive.namelist() if name.endswith("SARPP_STATE_2008_2024.csv")
        )
        with archive.open(csv_name) as source_file:
            source = pd.read_csv(source_file)
    selected = source.loc[
        source["Description"].astype(str).str.strip().eq("RPPs: Goods")
        & source["GeoName"].astype(str).str.strip().ne("United States")
    ].copy()
    if len(selected) != len(US_STATE_ABBREVIATIONS):
        raise ValueError(
            "BEA source must contain one goods RPP row for every state and DC; "
            f"found {len(selected)}"
        )
    goods = pd.to_numeric(selected[BEA_VINTAGE], errors="raise")
    if goods.le(0).any():
        raise ValueError("BEA goods RPP values must be positive")
    result = pd.DataFrame(
        {
            "state_name": selected["GeoName"].astype(str).str.strip(),
            "bea_geofips": selected["GeoFIPS"].astype(str).str.replace('"', '', regex=False),
            "line_code": pd.to_numeric(selected["LineCode"], errors="raise").astype(int),
            "description": selected["Description"].astype(str).str.strip(),
            "goods_rpp": goods,
            "source_name": "BEA Regional Price Parities",
            "source_url": BEA_URL,
            "source_vintage": BEA_VINTAGE,
            "retrieved_at": retrieved_at.isoformat(),
            "source_archive_sha256": _sha256(archive_bytes),
        }
    )
    return result.sort_values("state_name").reset_index(drop=True)


def build_state_multipliers(
    bls: pd.DataFrame,
    bea: pd.DataFrame,
    *,
    effective_date: date,
) -> pd.DataFrame:
    """Return an active, Florida-rebased state multiplier table."""

    required_bls = {"state", "state_name", "annual_mean_wage"}
    required_bea = {"state_name", "goods_rpp"}
    if missing := required_bls - set(bls):
        raise ValueError(f"BLS extract missing columns: {sorted(missing)}")
    if missing := required_bea - set(bea):
        raise ValueError(f"BEA extract missing columns: {sorted(missing)}")
    merged = bls.merge(
        bea[["state_name", "goods_rpp"]],
        on="state_name",
        how="left",
        validate="one_to_one",
    )
    if set(merged["state"].astype(str)) != US_STATE_ABBREVIATIONS:
        raise ValueError("official state multiplier coverage must equal 50 states plus DC")
    if merged["goods_rpp"].isna().any():
        missing_names = merged.loc[merged["goods_rpp"].isna(), "state_name"].tolist()
        raise ValueError(f"BEA goods RPP missing for: {missing_names}")
    wage = pd.to_numeric(merged["annual_mean_wage"], errors="raise")
    goods = pd.to_numeric(merged["goods_rpp"], errors="raise")
    florida = merged.loc[merged["state"].astype(str).eq(REFERENCE_STATE)]
    if len(florida) != 1:
        raise ValueError("exactly one Florida reference row is required")
    fl_wage = float(florida.iloc[0]["annual_mean_wage"])
    fl_goods = float(florida.iloc[0]["goods_rpp"])
    labor_index = wage / fl_wage
    material_index = goods / fl_goods
    multiplier = (
        REFERENCE_LABOR_SHARE * labor_index
        + REFERENCE_MATERIAL_SHARE * material_index
    )
    if not multiplier.between(0.75, 1.50).all():
        raise ValueError("derived state multipliers exceeded the governed sanity range")
    source = "BLS OEWS construction wages + BEA goods RPP"
    source_url = f"{BLS_URL}; {BEA_URL}"
    source_year = f"BLS {BLS_VINTAGE}; BEA {BEA_VINTAGE}"
    method = (
        "Florida-rebased additive index: 0.50 * (state BLS SOC 47-0000 annual "
        "mean wage / Florida wage) + 0.50 * (state BEA goods RPP / Florida goods "
        "RPP); no additional inflation adjustment"
    )
    notes = (
        "Active state benchmark only; scope calculations replace the 50/50 "
        "reference weights with catalog labor/material shares. Not county-level "
        "precision or transaction truth."
    )
    result = pd.DataFrame(
        {
            "state": merged["state"].astype(str),
            "state_name": merged["state_name"].astype(str),
            "multiplier": multiplier.round(8),
            "baseline_geography": BASELINE_GEOGRAPHY,
            "source": source,
            "source_url": source_url,
            "source_year": source_year,
            "inflation_adjustment_method": method,
            "effective_date": effective_date.isoformat(),
            "version": VERSION,
            "validation_status": "active_official_state_benchmark",
            "source_index": multiplier.round(8),
            "baseline_index": 1.0,
            "state_labor_index": labor_index.round(8),
            "state_material_index": material_index.round(8),
            "bls_annual_mean_wage": wage.astype(float),
            "fl_bls_annual_mean_wage": fl_wage,
            "bea_goods_rpp": goods.astype(float),
            "fl_bea_goods_rpp": fl_goods,
            "reference_labor_share": REFERENCE_LABOR_SHARE,
            "reference_material_share": REFERENCE_MATERIAL_SHARE,
            "cost_role": "benchmark_prior",
            "eligible_for_training_truth": False,
            "notes": notes,
        }
    )
    return result.sort_values("state").reset_index(drop=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bls-archive", type=Path)
    parser.add_argument("--bea-archive", type=Path)
    parser.add_argument("--bls-raw", type=Path, default=DEFAULT_BLS_RAW)
    parser.add_argument("--bea-raw", type=Path, default=DEFAULT_BEA_RAW)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--retrieved-at", type=date.fromisoformat, default=date(2026, 8, 17))
    parser.add_argument("--effective-date", type=date.fromisoformat, default=date(2026, 8, 17))
    parser.add_argument("--check", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if bool(args.bls_archive) != bool(args.bea_archive):
        raise SystemExit("provide both --bls-archive and --bea-archive, or neither")
    if args.bls_archive and args.bea_archive:
        bls = extract_bls_rows(args.bls_archive, retrieved_at=args.retrieved_at)
        bea = extract_bea_rows(args.bea_archive, retrieved_at=args.retrieved_at)
        _write_or_check(args.bls_raw, _csv_bytes(bls), check=args.check)
        _write_or_check(args.bea_raw, _csv_bytes(bea), check=args.check)
    else:
        bls = pd.read_csv(args.bls_raw, dtype={"state": "string"})
        bea = pd.read_csv(args.bea_raw, dtype={"bea_geofips": "string"})
    multipliers = build_state_multipliers(
        bls,
        bea,
        effective_date=args.effective_date,
    )
    multiplier_bytes = _csv_bytes(multipliers)
    manifest = {
        "artifact": str(args.output.relative_to(REPO)),
        "artifact_sha256": _sha256(multiplier_bytes),
        "artifact_version": VERSION,
        "baseline_geography": BASELINE_GEOGRAPHY,
        "effective_date": args.effective_date.isoformat(),
        "formula": (
            "scope_multiplier = labor_share * state_labor_index + "
            "material_share * state_material_index; the published reference "
            "multiplier uses labor_share=material_share=0.50"
        ),
        "reference_labor_share": REFERENCE_LABOR_SHARE,
        "reference_material_share": REFERENCE_MATERIAL_SHARE,
        "state_count": len(multipliers),
        "minimum_multiplier": float(multipliers["multiplier"].min()),
        "maximum_multiplier": float(multipliers["multiplier"].max()),
        "validation_status": "active_official_state_benchmark",
        "eligible_for_training_truth": False,
        "sources": {
            "bls_oews": {
                "url": BLS_URL,
                "vintage": BLS_VINTAGE,
                "occupation_code": OCCUPATION_CODE,
                "raw_extract": str(args.bls_raw.relative_to(REPO)),
                "raw_extract_sha256": _sha256(_csv_bytes(bls)),
                "source_archive_sha256": str(bls.iloc[0]["source_archive_sha256"]),
            },
            "bea_rpp": {
                "url": BEA_URL,
                "vintage": BEA_VINTAGE,
                "series": "RPPs: Goods",
                "raw_extract": str(args.bea_raw.relative_to(REPO)),
                "raw_extract_sha256": _sha256(_csv_bytes(bea)),
                "source_archive_sha256": str(bea.iloc[0]["source_archive_sha256"]),
            },
        },
    }
    _write_or_check(args.output, multiplier_bytes, check=args.check)
    _write_or_check(args.manifest, _json_bytes(manifest), check=args.check)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
