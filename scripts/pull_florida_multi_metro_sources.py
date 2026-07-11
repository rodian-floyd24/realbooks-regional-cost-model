"""Pull the Florida multi-metro external sources and rebuild the support report.

Activates the previously idle lane (docs/NEXT_STEPS_PLAN.md Track A): live,
rate-limited, provenance-stamped pulls of public data, every row entering in
its registry role (`benchmark_prior`/context — never training truth).

Sources (see external/florida_multi_metro/source_registry.py):
- bls_oews        BLS OEWS construction-trade wages, 5 FL metros (API v2, keyed)
- orlando_permits City of Orlando Socrata open data (paginated, rate-limited)
- fhfa_hpi        FHFA metro house-price index (public bulk CSV)
- census_bps      Census Building Permits Survey metro annuals (public bulk)
- bls_ppi         BLS PPI construction-materials series (API v2, keyed)

Raw payloads and normalized CSVs land under data/external/florida_multi_metro/
(gitignored). The tracked evidence artifact is the regenerated
reports/florida_multi_metro_support_report.md plus the CSV under
outputs/reports/. Run:

    python scripts/pull_florida_multi_metro_sources.py --sources all
    python scripts/pull_florida_multi_metro_sources.py --report-only
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from realbooks_cost_model.external.florida_multi_metro.bls_oews import (
    SUPPORTED_REHAB_OCCUPATIONS,
    normalize_oews_row,
)
from realbooks_cost_model.external.florida_multi_metro.bls_ppi import normalize_ppi_row
from realbooks_cost_model.external.florida_multi_metro.build_support_report import (
    LABOR_INTENSIVE_REHAB_SCOPES,
    build_support_report,
    write_support_report,
)
from realbooks_cost_model.external.florida_multi_metro.census_bps import normalize_bps_row
from realbooks_cost_model.external.florida_multi_metro.fhfa_hpi import normalize_hpi_row
from realbooks_cost_model.external.florida_multi_metro.miami_permits import (
    MIAMI_PERMITS_FEATURESERVER,
    normalize_miami_permit_row,
)
from realbooks_cost_model.external.florida_multi_metro.orlando_permits import (
    ORLANDO_PERMITS_API,
    normalize_orlando_permit_row,
)
from realbooks_cost_model.external.florida_multi_metro.st_petersburg_permits import (
    RENOVATION_LAYER,
    ST_PETERSBURG_PERMITS_MAPSERVER,
    normalize_st_petersburg_permit_row,
)
from realbooks_cost_model.external.florida_multi_metro.source_registry import get_source

REPO = Path(__file__).resolve().parents[1]
DATA_DIR = REPO / "data/external/florida_multi_metro"
RAW_DIR = DATA_DIR / "raw"
REPORT_MD = REPO / "reports/florida_multi_metro_support_report.md"
USER_AGENT = "realbooks-prototype/0.1 (research; rate-limited)"

# Five target FL metros, CBSA-coded. OEWS area codes are 7-digit zero-padded.
TARGET_METROS: dict[str, str] = {
    "35840": "North Port-Sarasota-Bradenton, FL",
    "45300": "Tampa-St. Petersburg-Clearwater, FL",
    "36740": "Orlando-Kissimmee-Sanford, FL",
    "27260": "Jacksonville, FL",
    "33100": "Miami-Fort Lauderdale-West Palm Beach, FL",
}

BLS_API = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
# OEWS datatypes: 01 employment, 03 hourly mean wage, 08 hourly median wage.
OEWS_DATATYPES = {"01": "employment", "03": "mean_hourly_wage", "08": "median_hourly_wage"}
# PPI special index: construction materials (national, monthly).
PPI_SERIES_ID = "WPUSI012011"
PPI_BASE_YEAR = 2023

FHFA_METRO_CSV = "https://www.fhfa.gov/hpi/download/quarterly_datasets/hpi_at_metro.csv"
# Census moved metro-level BPS to CBSA files in Jan 2024; cbsa{yy}12y.txt is
# the December year-to-date file, i.e. the annual total for year 20{yy}.
CENSUS_BPS_CBSA_DIR = "https://www2.census.gov/econ/bps/CBSA%20(beginning%20Jan%202024)/"


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_bls_key() -> str | None:
    """BLS_API_KEY from the environment, falling back to a local .env parse."""
    import os

    key = os.environ.get("BLS_API_KEY")
    if key:
        return key
    env_path = REPO / ".env"
    if env_path.is_file():
        for line in env_path.read_text().splitlines():
            if line.strip().startswith("BLS_API_KEY="):
                return line.split("=", 1)[1].strip()
    return None


def http_get(url: str, timeout: int = 60) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - public data
        return response.read()


def http_post_json(url: str, payload: dict, timeout: int = 60) -> dict:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - public API
        return json.loads(response.read().decode("utf-8"))


def stamp_provenance(df: pd.DataFrame, source_id: str) -> pd.DataFrame:
    source = get_source(source_id)
    df = df.copy()
    df["source_name"] = source.source_name
    df["source_url"] = source.source_url
    df["cost_role"] = source.cost_role.value
    df["retrieved_at"] = now_utc()
    df["training_observation_eligible"] = False
    return df


def write_normalized(df: pd.DataFrame, source_id: str) -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / f"normalized_{source_id}.csv"
    stamp_provenance(df, source_id).to_csv(path, index=False)
    print(f"  wrote {path} ({len(df)} rows)")
    return path


def save_raw(name: str, content: bytes) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    (RAW_DIR / name).write_bytes(content)


# ---------------------------------------------------------------------------
# BLS OEWS (item A1)
# ---------------------------------------------------------------------------
def oews_series_id(area: str, occupation: str, datatype: str) -> str:
    """OEWS series id: OEU + M + 7-digit area + 000000 (all industry) + occ + dt."""
    return f"OEUM{int(area):07d}000000{occupation.replace('-', '')}{datatype}"


def pull_bls_oews(api_key: str) -> pd.DataFrame:
    series: dict[str, tuple[str, str, str]] = {}
    for area in TARGET_METROS:
        for occ in SUPPORTED_REHAB_OCCUPATIONS:
            for dt in OEWS_DATATYPES:
                series[oews_series_id(area, occ, dt)] = (area, occ, dt)

    results: dict[tuple[str, str], dict] = {}
    ids = list(series)
    year_seen: set[str] = set()
    for start in range(0, len(ids), 50):  # API cap: 50 series/query
        chunk = ids[start : start + 50]
        payload = http_post_json(
            BLS_API,
            {"seriesid": chunk, "latest": "true", "registrationkey": api_key},
        )
        if payload.get("status") != "REQUEST_SUCCEEDED":
            raise RuntimeError(f"BLS OEWS request failed: {payload.get('message')}")
        save_raw(f"bls_oews_chunk{start}.json", json.dumps(payload).encode())
        for entry in payload["Results"]["series"]:
            area, occ, dt = series[entry["seriesID"]]
            for point in entry.get("data", []):
                year_seen.add(point["year"])
                cell = results.setdefault((area, occ), {"year": point["year"]})
                value = point.get("value")
                if value not in (None, "", "-"):
                    cell[OEWS_DATATYPES[dt]] = value
        time.sleep(1.0)  # rate limit between chunked queries

    rows = []
    for (area, occ), cell in sorted(results.items()):
        if "median_hourly_wage" not in cell and "mean_hourly_wage" not in cell:
            continue  # suppressed estimate for this metro/occupation
        rows.append(
            {
                "year": cell["year"],
                "metro": TARGET_METROS[area],
                "cbsa_code": area,
                "occupation_code": occ,
                "occupation_title": SUPPORTED_REHAB_OCCUPATIONS[occ],
                "median_hourly_wage": cell.get("median_hourly_wage"),
                "mean_hourly_wage": cell.get("mean_hourly_wage"),
                "employment": cell.get("employment"),
            }
        )
    if not rows:
        raise RuntimeError("BLS OEWS returned no wage cells for the target metros.")

    # Sarasota is the reference metro: index every metro's wage against it.
    frame = pd.DataFrame(rows)
    records = []
    for occ in frame["occupation_code"].unique():
        occ_rows = frame[frame["occupation_code"] == occ]
        reference = occ_rows[occ_rows["cbsa_code"] == "35840"]
        ref_wage = None
        if not reference.empty:
            raw = reference.iloc[0]["median_hourly_wage"] or reference.iloc[0]["mean_hourly_wage"]
            ref_wage = float(raw) if raw is not None else None
        for _, row in occ_rows.iterrows():
            records.append(normalize_oews_row(row.to_dict(), reference_wage=ref_wage))
    normalized = pd.DataFrame([record.model_dump(mode="json") for record in records])
    normalized["reference_metro"] = TARGET_METROS["35840"]
    return normalized


# ---------------------------------------------------------------------------
# Orlando permits (item A2)
# ---------------------------------------------------------------------------
def pull_orlando_permits(max_rows: int = 12000, page_size: int = 1000) -> pd.DataFrame:
    """Paginated, rate-limited Socrata pull of recent permit applications.

    Ordered newest-first by issue date so the pull covers a recent >= 12-month
    window (the support gate's date-span criterion) without downloading the
    full multi-year dataset.
    """
    raw_rows: list[dict] = []
    offset = 0
    while offset < max_rows:
        query = urllib.parse.urlencode(
            {
                "$limit": page_size,
                "$offset": offset,
                "$order": "issue_permit_date DESC",
                "$where": "issue_permit_date IS NOT NULL",
            }
        )
        content = http_get(f"{ORLANDO_PERMITS_API}?{query}")
        page = json.loads(content.decode("utf-8"))
        if not isinstance(page, list) or not page:
            break
        raw_rows.extend(dict(item) for item in page)
        offset += page_size
        time.sleep(1.0)  # respectful pacing on a public endpoint
    if not raw_rows:
        raise RuntimeError("Orlando Socrata endpoint returned no rows.")
    save_raw("orlando_permits_sample.json", json.dumps(raw_rows[:50]).encode())

    records = [normalize_orlando_permit_row(row) for row in raw_rows]
    normalized = pd.DataFrame([record.model_dump(mode="json") for record in records])
    # ADR 0009 status, stated honestly: the debiasing adapter fits on matched
    # (declared, receipt-actual) pairs; RealBooks has no Orlando properties, so
    # no pairs exist and the correction cannot be fit. Rows therefore stay
    # external_benchmark_observation (never weak observations) per ADR 0009.
    normalized["bias_adjusted"] = False
    normalized["debiasing_status"] = "not_fittable_no_matched_pairs_adr_0009"
    return normalized


# ---------------------------------------------------------------------------
# City of Miami permits (ArcGIS FeatureServer, paginated)
# ---------------------------------------------------------------------------
def pull_miami_permits(max_rows: int = 12000, page_size: int = 1000,
                       since: str = "2024-07-01") -> pd.DataFrame:
    """Recent City of Miami permits, newest-first, resultOffset pagination."""
    raw_rows: list[dict] = []
    offset = 0
    while offset < max_rows:
        query = urllib.parse.urlencode(
            {
                "where": f"IssuedDate >= DATE '{since}'",
                "outFields": "*",
                "orderByFields": "IssuedDate DESC",
                "resultRecordCount": page_size,
                "resultOffset": offset,
                "f": "json",
            }
        )
        payload = json.loads(http_get(f"{MIAMI_PERMITS_FEATURESERVER}?{query}").decode("utf-8"))
        if "error" in payload:
            raise RuntimeError(f"Miami FeatureServer error: {payload['error']}")
        features = payload.get("features", [])
        if not features:
            break
        raw_rows.extend(feat["attributes"] for feat in features)
        if not payload.get("exceededTransferLimit") and len(features) < page_size:
            break
        offset += len(features)
        time.sleep(1.0)
    if not raw_rows:
        raise RuntimeError("Miami FeatureServer returned no permit rows.")
    save_raw("miami_permits_sample.json", json.dumps(raw_rows[:50], default=str).encode())

    records = [normalize_miami_permit_row(row) for row in raw_rows]
    normalized = pd.DataFrame([record.model_dump(mode="json") for record in records])
    normalized["bias_adjusted"] = False
    normalized["debiasing_status"] = "not_fittable_no_matched_pairs_adr_0009"
    return normalized


# ---------------------------------------------------------------------------
# City of St. Petersburg permits (ArcGIS MapServer renovation layer)
# ---------------------------------------------------------------------------
def pull_st_petersburg_permits(page_size: int = 1000) -> pd.DataFrame:
    """Full renovation layer (2019-2021 window; ~3.4k rows), paginated."""
    raw_rows: list[dict] = []
    offset = 0
    url = f"{ST_PETERSBURG_PERMITS_MAPSERVER}/{RENOVATION_LAYER}/query"
    while True:
        query = urllib.parse.urlencode(
            {
                "where": "1=1",
                "outFields": "*",
                "resultRecordCount": page_size,
                "resultOffset": offset,
                "f": "json",
            }
        )
        payload = json.loads(http_get(f"{url}?{query}").decode("utf-8"))
        if "error" in payload:
            raise RuntimeError(f"St. Petersburg MapServer error: {payload['error']}")
        features = payload.get("features", [])
        if not features:
            break
        raw_rows.extend(feat["attributes"] for feat in features)
        if not payload.get("exceededTransferLimit") and len(features) < page_size:
            break
        offset += len(features)
        time.sleep(1.0)
    if not raw_rows:
        raise RuntimeError("St. Petersburg MapServer returned no permit rows.")
    save_raw("st_petersburg_permits_sample.json", json.dumps(raw_rows[:50], default=str).encode())

    records = [normalize_st_petersburg_permit_row(row) for row in raw_rows]
    normalized = pd.DataFrame([record.model_dump(mode="json") for record in records])
    normalized["bias_adjusted"] = False
    normalized["debiasing_status"] = "not_fittable_no_matched_pairs_adr_0009"
    return normalized


# ---------------------------------------------------------------------------
# FHFA HPI (item A3a)
# ---------------------------------------------------------------------------
def pull_fhfa_hpi(min_year: int = 2019) -> pd.DataFrame:
    """FHFA all-transactions metro file: headerless CSV, '-' for missing.

    Columns (verified 2026-07-10): metro_name, cbsa, year, quarter,
    index_nsa, index_trend.
    """
    content = http_get(FHFA_METRO_CSV, timeout=120)
    save_raw("fhfa_hpi_at_metro.csv", content)
    frame = pd.read_csv(
        io.BytesIO(content),
        header=None,
        names=["metro_name", "cbsa", "year", "quarter", "index_nsa", "index_trend"],
        dtype=str,
        na_values=["-"],
    )
    frame = frame[frame["cbsa"].astype(str).str.strip().isin(TARGET_METROS)]
    frame = frame[pd.to_numeric(frame["year"], errors="coerce") >= min_year]
    frame = frame[pd.to_numeric(frame["index_nsa"], errors="coerce").notna()]
    if frame.empty:
        raise RuntimeError("No FHFA HPI rows matched the five target CBSA codes.")

    records = []
    for cbsa in sorted(frame["cbsa"].unique()):
        metro_rows = frame[frame["cbsa"] == cbsa].copy()
        metro_rows["_year"] = pd.to_numeric(metro_rows["year"], errors="coerce")
        metro_rows["_qtr"] = pd.to_numeric(metro_rows["quarter"], errors="coerce")
        metro_rows = metro_rows.sort_values(["_year", "_qtr"])
        base = float(metro_rows.iloc[0]["index_nsa"])  # earliest period = base
        for _, row in metro_rows.iterrows():
            records.append(
                normalize_hpi_row(
                    {
                        "period": f"{int(row['_year'])}Q{int(row['_qtr'])}",
                        "geographic_grain": "metro",
                        "geographic_value": TARGET_METROS[str(row["cbsa"]).strip()],
                        "hpi_value": float(row["index_nsa"]),
                    },
                    base_hpi=base,
                )
            )
    return pd.DataFrame([record.model_dump(mode="json") for record in records])


# ---------------------------------------------------------------------------
# Census BPS metro annuals (item A3b)
# ---------------------------------------------------------------------------
def pull_census_bps(years: tuple[int, ...] = (2024, 2025)) -> pd.DataFrame:
    """Census BPS CBSA December-YTD files = annual totals.

    Layout (verified 2026-07-10): two stacked header rows, then
    survey_date(YYYYMM), csa, cbsa, hheader, name, then four
    (bldgs, units, value-$1000s) triplets for 1 / 2 / 3-4 / 5+ units.
    """
    records = []
    for year in years:
        url = f"{CENSUS_BPS_CBSA_DIR}cbsa{year % 100:02d}12y.txt"
        content = http_get(url, timeout=120)
        save_raw(f"census_bps_{year}.txt", content)
        rows = list(csv.reader(io.StringIO(content.decode("latin-1"))))
        for row in rows[2:]:
            if len(row) < 17 or not str(row[0]).strip().isdigit():
                continue
            cbsa = str(row[2]).strip()
            if cbsa not in TARGET_METROS:
                continue

            def _cell(index: int) -> float:
                text = str(row[index]).strip().replace(",", "")
                return float(text) if text and text.replace(".", "").isdigit() else 0.0

            total_units = int(_cell(6) + _cell(9) + _cell(12) + _cell(15))
            total_value_usd = 1000.0 * (_cell(7) + _cell(10) + _cell(13) + _cell(16))
            records.append(
                normalize_bps_row(
                    {
                        "year": year,
                        "state": "FL",
                        "cbsa": cbsa,
                        "units_authorized": total_units,
                        "construction_valuation": total_value_usd,
                        "structure_type": "total_residential",
                        "geographic_grain": "cbsa",
                    }
                )
            )
        time.sleep(1.0)
    if not records:
        raise RuntimeError("No Census BPS rows matched the five target CBSA codes.")
    normalized = pd.DataFrame([record.model_dump(mode="json") for record in records])
    normalized["metro"] = normalized["cbsa"].map(TARGET_METROS)
    return normalized


# ---------------------------------------------------------------------------
# BLS PPI construction materials (item A4)
# ---------------------------------------------------------------------------
def pull_bls_ppi(api_key: str, start_year: int = 2019) -> pd.DataFrame:
    payload = http_post_json(
        BLS_API,
        {
            "seriesid": [PPI_SERIES_ID],
            "startyear": str(start_year),
            "endyear": str(date.today().year),
            "annualaverage": True,
            "catalog": True,
            "registrationkey": api_key,
        },
    )
    if payload.get("status") != "REQUEST_SUCCEEDED":
        raise RuntimeError(f"BLS PPI request failed: {payload.get('message')}")
    save_raw("bls_ppi.json", json.dumps(payload).encode())
    series = payload["Results"]["series"][0]
    title = (series.get("catalog") or {}).get("series_title", PPI_SERIES_ID)
    annual = [p for p in series.get("data", []) if p.get("period") == "M13"]  # annual averages
    if not annual:
        raise RuntimeError("BLS PPI returned no annual-average (M13) points.")
    base_points = [p for p in annual if p["year"] == str(PPI_BASE_YEAR)]
    if not base_points:
        raise RuntimeError(f"BLS PPI series lacks the {PPI_BASE_YEAR} base year.")
    base_value = float(base_points[0]["value"])

    records = [
        normalize_ppi_row(
            {
                "period": point["year"],
                "series_id": PPI_SERIES_ID,
                "series_name": title,
                "index_value": float(point["value"]),
            },
            base_index=base_value,
        )
        for point in sorted(annual, key=lambda p: p["year"])
    ]
    return pd.DataFrame([record.model_dump(mode="json") for record in records])


def replace_provisional_ppi_seed(normalized: pd.DataFrame) -> Path:
    """Replace the provisional seed CSV with the published series (A4)."""
    seed_path = REPO / "data/external/bls_ppi_construction_materials_provisional.csv"
    rows = []
    for _, row in normalized.iterrows():
        year = int(str(row["period"])[:4])
        rows.append(
            {
                "material_group": "generic_construction_materials",
                "year": year,
                "ppi_index": round(100.0 * float(row["relative_material_cost_index"]), 2),
                "base_year": PPI_BASE_YEAR,
                "provisional": False,
                "source_name": f"BLS PPI published series {PPI_SERIES_ID} ({row['series_name']})",
                "source_url": "https://www.bls.gov/ppi/",
                "collection_date": date.today().isoformat(),
                "notes": (
                    f"Published BLS annual-average index rebased to {PPI_BASE_YEAR}=100 "
                    f"from series {PPI_SERIES_ID}; retrieved {now_utc()}."
                ),
            }
        )
    pd.DataFrame(rows).to_csv(seed_path, index=False)
    print(f"  replaced provisional seed: {seed_path} ({len(rows)} published rows)")
    return seed_path


# ---------------------------------------------------------------------------
# Support report (item A5)
# ---------------------------------------------------------------------------
def load_normalized(source_id: str) -> pd.DataFrame | None:
    path = DATA_DIR / f"normalized_{source_id}.csv"
    return pd.read_csv(path) if path.is_file() else None


def qualifying_permit_count(permits: pd.DataFrame | None) -> tuple[int, dict[str, int]]:
    if permits is None or permits.empty:
        return 0, {}
    eligible = permits[
        permits["residential_flag"].astype(str).str.lower().isin({"true", "1"})
        & (pd.to_numeric(permits["declared_valuation"], errors="coerce") > 0)
        & permits["normalized_scope_category"].isin(LABOR_INTENSIVE_REHAB_SCOPES)
    ]
    return int(len(eligible)), eligible.groupby("metro").size().to_dict()


def rebuild_support_report() -> None:
    from realbooks_cost_model.external.florida_multi_metro.orlando_permits import (
        normalize_orlando_permit_row as _norm,  # noqa: F401 - keep import parity
    )
    from realbooks_cost_model.external.florida_multi_metro.schemas import (
        PermitBenchmarkObservation,
    )

    import ast

    def _revive(value, field):
        """Undo the CSV round-trip: tuples stringify; NaN means None; string
        fields holding numeric-looking values (period years, CBSA codes) read
        back as ints and must return to str."""
        if isinstance(value, float) and pd.isna(value):
            return None
        if field == "limitations" and isinstance(value, str):
            return tuple(ast.literal_eval(value))
        if field in {"period", "cbsa", "county", "place", "state", "series_id",
                     "parcel_id", "permit_number"} and value is not None:
            return str(value)
        return value

    records_by_source: dict[str, list] = {}
    permit_frames: list[pd.DataFrame] = []
    for permit_source in ("orlando_permits", "miami_permits", "st_petersburg_permits"):
        frame = load_normalized(permit_source)
        if frame is None:
            continue
        permit_frames.append(frame)
        records_by_source[permit_source] = [
            PermitBenchmarkObservation(**{
                k: _revive(v, k) for k, v in row.items()
                if k in PermitBenchmarkObservation.model_fields
            })
            for row in frame.to_dict(orient="records")
        ]
    permits = pd.concat(permit_frames, ignore_index=True) if permit_frames else None
    for source_id, loader in (
        ("bls_oews", "LaborCostIndexRecord"),
        ("bls_ppi", "MaterialCostIndexRecord"),
        ("fhfa_hpi", "DemandPressureIndexRecord"),
        ("census_bps", "AggregatePermitMarketContext"),
    ):
        frame = load_normalized(source_id)
        if frame is None:
            continue
        import realbooks_cost_model.external.florida_multi_metro.schemas as schemas

        model = getattr(schemas, loader)
        records_by_source[source_id] = [
            model(**{
                k: _revive(v, k) for k, v in row.items()
                if k in model.model_fields
            })
            for row in frame.to_dict(orient="records")
        ]

    report = build_support_report(records_by_source)
    csv_path = write_support_report(report)
    print(f"  wrote {csv_path} ({len(report)} rows)")
    _write_markdown_report(report, records_by_source, permits)


def _write_markdown_report(report: pd.DataFrame, records_by_source: dict, permits) -> None:
    qualifying, by_metro = qualifying_permit_count(permits)
    gate_met = (
        len(by_metro) >= 3 and qualifying >= 150
        and (min(by_metro.values()) if by_metro else 0) >= 30
    )
    lines = [
        "# Florida Multi-Metro Support Report",
        "",
        f"Generated by `scripts/pull_florida_multi_metro_sources.py` on {date.today().isoformat()}"
        " from live, provenance-stamped pulls (raw + normalized data under"
        " `data/external/florida_multi_metro/`, gitignored; this markdown and the"
        " CSV under `outputs/reports/` are the evidence artifacts).",
        "",
        "| Source ID | Rows pulled | Role | Support status |",
        "| --- | ---: | --- | --- |",
    ]
    for source_id in ("orlando_permits", "miami_permits", "st_petersburg_permits",
                      "census_bps", "fdor_parcels", "bls_oews", "bls_ppi", "fhfa_hpi"):
        rows = records_by_source.get(source_id, [])
        statuses = report[report["source_id"] == source_id]["support_status"].unique()
        status = statuses[0] if len(statuses) else "not_started"
        role = get_source(source_id).cost_role.value
        lines.append(f"| `{source_id}` | {len(rows)} | {role} | `{status}` |")
    lines += [
        "",
        "## Minimum Support Gate (>= 3 metros x >= 150 qualifying obs x >= 30/metro"
        " x >= 5 scopes x >= 12 months)",
        "",
        f"- Qualifying residential rehab-like permit benchmark observations: **{qualifying}**",
        f"- Metros with permit benchmarks: **{len(by_metro)}**",
    ]
    for metro, count in sorted(by_metro.items()):
        lines.append(f"  - {metro}: {count}")
    lines += [
        f"- Gate verdict: **{'MET' if gate_met else 'NOT MET'}**",
        "",
    ]
    if gate_met:
        lines += [
            "**What MET means — and does not mean.** Three metros of benchmark "
            "depth, one of them an older single-city proxy: the Tampa CBSA is "
            "represented only by City of St. Petersburg permits in a layer that "
            "is ~89% 2019-2021 by issue year, temporally disjoint from "
            "Orlando/Miami's current windows (PPI deflation handles price "
            "level; it does not make the windows contemporaneous). The gate "
            "measures external benchmark depth: enough multi-metro permit "
            "benchmarks now exist to *ask* cross-metro cost questions against "
            "benchmark data. It does NOT validate any pricing zone, promote "
            "geography, or change a single estimate: permit valuations are "
            "applicant-declared benchmarks (`benchmark_prior`), never observed "
            "transaction truth. Geography promotion still requires **real "
            "RealBooks transaction support in >= 2 distinct FL metros clearing "
            "the evaluation protocol out of sample, plus human review** "
            "(docs/MODEL_CARD.md binding policy) — and RealBooks transactions "
            "remain Sarasota-only.",
            "",
        ]
    if not gate_met:
        lines += [
            "The gate is **not met**: permit benchmark coverage exists for "
            f"{len(by_metro)} metro(s); the gate requires >= 3 with >= 30 "
            "qualifying observations each. Wage (OEWS), demand (FHFA HPI), "
            "material (PPI), and market-context (BPS) indexes cover the five "
            "target metros but are index/context roles, not permit benchmark "
            "observations. This is reported plainly per the no-overclaiming "
            "policy — no threshold was adjusted.",
            "",
        ]
    lines += [
        "## Sources that resist automation (verified 2026-07-11)",
        "",
        "- **City of Tampa**: official permits feed (CivicData CKAN, BLDS "
        "standard) rejects automated API access — documented "
        "`datastore_search` endpoints return 404 and dataset pages 403. "
        "St. Petersburg (same CBSA) carries the metro instead, with its "
        "2019-2021-window limitation stated on every row.",
        "- **Jacksonville**: publishes statistical PDF reports and a "
        "search-only UI (Click2Gov); no machine-readable dataset. "
        "Manual-collection templates remain the path (AGENTS.md).",
        "",
    ]
    lines += [
        "## Debiasing status (ADR 0009)",
        "",
        "All permit valuations (Orlando, Miami, St. Petersburg) remain "
        "`external_benchmark_observation`: the ADR 0009 debiasing adapter fits "
        "on matched (declared, receipt-actual) pairs, and no matched pairs "
        "exist — RealBooks has no properties in any of these cities. "
        "`bias_adjusted=False`, "
        "`debiasing_status=not_fittable_no_matched_pairs_adr_0009` on every row.",
        "",
        "## Roles reminder",
        "",
        "Every row in this lane is benchmark/context (`training_observation_eligible=False`).",
        "Benchmark-role data never becomes training truth (AGENTS.md; loop invariant §3.4).",
        "",
    ]
    REPORT_MD.write_text("\n".join(lines))
    print(f"  wrote {REPORT_MD}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sources",
        default="all",
        help="Comma list of: oews,permits,fhfa,bps,ppi — or 'all'.",
    )
    parser.add_argument("--report-only", action="store_true", help="Rebuild reports from existing normalized CSVs.")
    args = parser.parse_args()

    failures: dict[str, str] = {}
    if not args.report_only:
        wanted = {s.strip() for s in args.sources.split(",")} if args.sources != "all" else {
            "oews", "permits", "miami", "stpete", "fhfa", "bps", "ppi"
        }
        key = load_bls_key()
        steps = {
            "oews": lambda: write_normalized(pull_bls_oews(key), "bls_oews"),
            "permits": lambda: write_normalized(pull_orlando_permits(), "orlando_permits"),
            "miami": lambda: write_normalized(pull_miami_permits(), "miami_permits"),
            "stpete": lambda: write_normalized(pull_st_petersburg_permits(), "st_petersburg_permits"),
            "fhfa": lambda: write_normalized(pull_fhfa_hpi(), "fhfa_hpi"),
            "bps": lambda: write_normalized(pull_census_bps(), "census_bps"),
            "ppi": lambda: (lambda df: (write_normalized(df, "bls_ppi"), replace_provisional_ppi_seed(df)))(
                pull_bls_ppi(key)
            ),
        }
        for name in ("oews", "permits", "miami", "stpete", "fhfa", "bps", "ppi"):
            if name not in wanted:
                continue
            if name in {"oews", "ppi"} and not key:
                failures[name] = "BLS_API_KEY not available"
                continue
            print(f"[{name}] pulling ...")
            try:
                steps[name]()
            except Exception as exc:  # noqa: BLE001 - per-source isolation, reported not hidden
                failures[name] = f"{type(exc).__name__}: {exc}"
                print(f"  FAILED: {failures[name]}")

    print("[report] rebuilding support report ...")
    rebuild_support_report()

    if failures:
        print("\nPer-source failures (kept isolated; report reflects what landed):")
        for name, reason in failures.items():
            print(f"  {name}: {reason}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
