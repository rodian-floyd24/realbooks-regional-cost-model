"""Stage 5 — canonical geography-mechanism buildout, availability-gated (§6).

"Geography" is decomposed into named MECHANISMS, each carrying source,
resolution, freshness, and a missingness profile. The hard rule: a mechanism is
either **built from a real feature** or explicitly marked **unavailable /
research_only** — never an empty scientific-looking column, and never a
county/state label silently passed off as a mechanism.

Mechanisms on this book:
- ``labor_cost_index``    — BUILT. BLS OEWS metro × trade wage index (real, geographic).
- ``material_cost_index`` — BUILT (provisional). National BLS PPI temporal index;
  K5 is single-year so the applied value is the base (1.000). Seed values for other
  years are flagged provisional pending live BLS ingestion.
- ``demand_pressure_index`` — BUILT (diagnostic only). Zillow ZHVI is a broad
  housing-market context series, not a construction-cost mechanism.
- ``administrative_location`` — AVAILABLE, weak proxy (ZIP/county/CBSA). Not a
  mechanism; kept honestly labeled, never overinterpreted.
- ``permit_cost``    — UNAVAILABLE (schema exists; no permit data for this book).
- ``permit_friction`` — RESEARCH_ONLY. A DISTINCT symbol from permit cost; never
  fabricated from cost.
- ``property_site_access`` — UNAVAILABLE (requires schema fields that don't exist).

Provenance: this module lives in ``features`` and reads only ``data/`` + the
``external`` layer — it never imports the additive ``seed`` package (governance).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from realbooks_cost_model.evaluation import stage1_baseline as s1
from realbooks_cost_model.external.bitemporal import MissingReason
from realbooks_cost_model.geo.normalization import normalize_florida_metro

# Build-status vocabulary.
BUILT = "built"
BUILT_PROVISIONAL = "built_provisional"
UNAVAILABLE = "unavailable"
RESEARCH_ONLY = "research_only"
WEAK_PROXY = "available_weak_proxy"
LOAD_BEARING = "LOAD_BEARING"
NON_LOAD_BEARING = "NON_LOAD_BEARING"

# REVIEW: require real within-scope variation in at least 3 scope cells. A single
# accidental off-year or sparse category cannot make a sourced index load-bearing.
INFORMATIVENESS_VARIANCE_FLOOR = 1e-8
INFORMATIVENESS_MIN_GROUPS = 3

ADMIN_LOCATION_SOURCE = "administrative location (ZIP/county/CBSA/state)"

OEWS_INDEX_PATH = "data/processed/oews_category_labor_index_by_metro.csv"
PPI_SEED_PATH = "data/external/bls_ppi_construction_materials_provisional.csv"
ZHVI_PATH = "data/external/zillow_zhvi_fl_by_zip.csv"

# K5 service_category -> OEWS trade. Most K5 categories are accounting buckets, so
# they map to general_labor; the trades map where they exist. # REVIEW: hand-mapped.
K5_TO_OEWS_TRADE: dict[str, str] = {
    "hvac": "hvac_replacement",
    "plumbing": "plumbing_repair",
    "electrical": "electrical",
    "contractor_labor": "general_labor",
    "repairs_maintenance": "general_labor",
    "landscaping": "general_labor",
    "sealing": "painting",
}
OEWS_DEFAULT_TRADE = "general_labor"


def _normalize_metro(value: object) -> str | None:
    return normalize_florida_metro(value)


@dataclass
class MechanismProfile:
    name: str
    build_status: str
    source: str
    resolution: str            # metro | national | zip | county | n/a
    freshness: str             # reference year / collection date / n/a
    feature_column: str | None
    missingness_pct: float | None
    notes: str
    information_status: str | None = None
    informative_group_count: int | None = None
    overall_distinct_values: int | None = None
    overall_variance: float | None = None
    variance_floor: float | None = None

    def to_dict(self) -> dict:
        return {
            "mechanism": self.name,
            "build_status": self.build_status,
            "source": self.source,
            "resolution": self.resolution,
            "freshness": self.freshness,
            "feature_column": self.feature_column or "",
            "missingness_pct": (round(self.missingness_pct, 2) if self.missingness_pct is not None else None),
            "information_status": self.information_status or "",
            "informative_group_count": self.informative_group_count,
            "overall_distinct_values": self.overall_distinct_values,
            "overall_variance": (
                round(self.overall_variance, 10) if self.overall_variance is not None else None
            ),
            "variance_floor": self.variance_floor,
            "notes": self.notes,
        }


@dataclass
class InformativenessResult:
    feature_column: str
    information_status: str
    informative_group_count: int
    overall_distinct_values: int
    overall_variance: float
    variance_floor: float
    group_col: str


def classify_index_informativeness(
    df: pd.DataFrame,
    feature_column: str,
    *,
    group_col: str = s1.CATEGORY_KEY,
    variance_floor: float = INFORMATIVENESS_VARIANCE_FLOOR,
    min_informative_groups: int = INFORMATIVENESS_MIN_GROUPS,
) -> InformativenessResult:
    """Classify whether a sourced index carries enough within-scope signal.

    Sourced does not mean informative. An index is load-bearing only if it clears
    a within-group variance floor in at least ``min_informative_groups`` scope
    cells. This prevents constant/provisional columns from being used as
    mechanism evidence merely because they have provenance.
    """
    if feature_column not in df.columns:
        raise KeyError(feature_column)
    if group_col not in df.columns:
        raise KeyError(group_col)
    series = pd.to_numeric(df[feature_column], errors="coerce")
    overall_variance = float(series.var(skipna=True)) if series.notna().any() else 0.0
    distinct = int(series.nunique(dropna=True))
    informative = 0
    for _, group in df.assign(_feature=series).dropna(subset=["_feature"]).groupby(group_col):
        values = group["_feature"].astype(float)
        variance = float(values.var()) if len(values) > 1 else 0.0
        if variance > variance_floor:
            informative += 1
    status = LOAD_BEARING if informative >= min_informative_groups else NON_LOAD_BEARING
    return InformativenessResult(
        feature_column=feature_column,
        information_status=status,
        informative_group_count=informative,
        overall_distinct_values=distinct,
        overall_variance=overall_variance,
        variance_floor=variance_floor,
        group_col=group_col,
    )


def annotate_informativeness(enriched: pd.DataFrame, profiles: list[MechanismProfile]) -> None:
    """Populate information-status fields on built mechanism profiles in place."""
    for profile in profiles:
        if profile.build_status not in (BUILT, BUILT_PROVISIONAL) or not profile.feature_column:
            continue
        result = classify_index_informativeness(enriched, profile.feature_column)
        profile.information_status = result.information_status
        profile.informative_group_count = result.informative_group_count
        profile.overall_distinct_values = result.overall_distinct_values
        profile.overall_variance = result.overall_variance
        profile.variance_floor = result.variance_floor


# ---------------------------------------------------------------------------
# Individual mechanism builders
# ---------------------------------------------------------------------------
def build_labor_cost_index(work: pd.DataFrame, *, oews_path: str | Path = OEWS_INDEX_PATH) -> tuple[pd.Series, MechanismProfile]:
    """Per-row BLS OEWS labor index by (metro, trade). Geographic + trade-specific."""
    oews = pd.read_csv(oews_path)
    oews["_metro"] = oews["metro"].map(_normalize_metro)
    lookup = {(r["_metro"], r["item_category"]): float(r["labor_index"]) for _, r in oews.iterrows()}
    metros = work.get("metro_area", pd.Series([None] * len(work), index=work.index)).map(_normalize_metro)
    cats = work[s1.CATEGORY_KEY].astype(str)

    values, resolved = [], []
    for metro, cat in zip(metros, cats):
        trade = K5_TO_OEWS_TRADE.get(cat, OEWS_DEFAULT_TRADE)
        v = lookup.get((metro, trade))
        if v is None:
            v = lookup.get((metro, OEWS_DEFAULT_TRADE))
        values.append(v if v is not None else np.nan)
        resolved.append(v is not None)
    series = pd.Series(values, index=work.index, name="labor_cost_index")
    missing = 100.0 * (1.0 - float(np.mean(resolved)))
    profile = MechanismProfile(
        name="labor_cost_index", build_status=BUILT,
        source="BLS OEWS metro construction wages -> service-category labor index",
        resolution="metro x trade", freshness="OEWS reference year 2025 (collected 2026-06-21)",
        feature_column="labor_cost_index", missingness_pct=missing,
        notes="Real geographic index; varies by metro AND trade, so it is not a county/state relabel. "
              "Unresolved rows remain null with an explicit missing reason; a genuine 1.000 "
              "reference-level observation remains distinguishable from missingness.",
    )
    return series, profile


def build_material_cost_index(work: pd.DataFrame, *, ppi_path: str | Path = PPI_SEED_PATH) -> tuple[pd.Series, MechanismProfile]:
    """Per-row national PPI temporal material index. K5 is single-year -> base 1.000."""
    ppi = pd.read_csv(ppi_path)
    base_year = int(ppi["base_year"].iloc[0])
    base_value = float(ppi.loc[ppi["year"] == base_year, "ppi_index"].iloc[0])
    by_year = {int(r["year"]): float(r["ppi_index"]) for _, r in ppi.iterrows()}

    dates = pd.to_datetime(work.get("_date", pd.Series(pd.NaT, index=work.index)), errors="coerce")
    if dates.isna().all() and "transaction_date" in work.columns:
        dates = pd.to_datetime(work["transaction_date"], errors="coerce")
    years = dates.dt.year
    values, resolved = [], []
    for y in years:
        if pd.notna(y) and int(y) in by_year:
            values.append(by_year[int(y)] / base_value)
            resolved.append(True)
        else:
            values.append(np.nan)
            resolved.append(False)
    series = pd.Series(values, index=work.index, name="material_cost_index")
    missing = 100.0 * (1.0 - float(np.mean(resolved))) if len(resolved) else 100.0
    # The fence is data-driven: any provisional row in the seed keeps
    # BUILT_PROVISIONAL; a fully published series (live BLS ingestion,
    # 2026-07-10) lifts it to BUILT. Placeholders returning would re-fence.
    any_provisional = bool(ppi.get("provisional", pd.Series(dtype=bool)).astype(bool).any())
    profile = MechanismProfile(
        name="material_cost_index",
        build_status=BUILT_PROVISIONAL if any_provisional else BUILT,
        source=(
            "BLS PPI construction materials (provisional seed)"
            if any_provisional
            else "BLS PPI construction materials (published series, live API pull)"
        ),
        resolution="national (temporal)",
        freshness=(
            f"base year {base_year}; off-base years provisional"
            if any_provisional
            else f"published annual averages rebased to {base_year}=100"
        ),
        feature_column="material_cost_index", missingness_pct=missing,
        notes="National temporal index; it does not identify cross-metro material prices. K5 is "
              f"predominantly {base_year} (applied index 1.000). "
              + ("Off-base years are PROVISIONAL pending live BLS PPI ingestion."
                 if any_provisional
                 else "Off-base years use the published BLS annual-average series.")
              + " Unresolved periods remain null rather than receiving a neutral 1.000.",
    )
    return series, profile


def build_demand_pressure_index(work: pd.DataFrame, *, zhvi_path: str | Path = ZHVI_PATH) -> tuple[pd.Series, MechanismProfile]:
    """Per-row Zillow ZHVI market-context diagnostic.

    ZHVI is not a construction-input, contractor-supply, or permit-friction
    mechanism.  It remains available only for diagnostic challenger work.
    """
    if not Path(zhvi_path).exists():
        series = pd.Series(np.nan, index=work.index, name="demand_pressure_index")
        return series, MechanismProfile(
            name="demand_pressure_index", build_status=UNAVAILABLE,
            source="Zillow ZHVI", resolution="zip", freshness="n/a", feature_column=None,
            missingness_pct=100.0, notes="ZHVI file absent.",
        )
    zhvi = pd.read_csv(zhvi_path, dtype={"zip_code": str})
    lookup = {str(r["zip_code"]): float(r["zhvi_index_vs_fl_median"]) for _, r in zhvi.iterrows()
              if pd.notna(r.get("zhvi_index_vs_fl_median"))}
    zips = work.get("_zip", work.get("zip_code", pd.Series([None] * len(work), index=work.index))).astype("string")
    values = [lookup.get(str(z)) for z in zips]
    resolved = [v is not None for v in values]
    series = pd.Series([v if v is not None else np.nan for v in values], index=work.index, name="demand_pressure_index")
    missing = 100.0 * (1.0 - float(np.mean(resolved))) if len(resolved) else 100.0
    profile = MechanismProfile(
        name="demand_pressure_index", build_status=BUILT,
        source="Zillow ZHVI (ZIP, all homes) broad market diagnostic vs FL median",
        resolution="zip", freshness="collected 2026-06-21 (ZHVI through 2026-05)",
        feature_column="demand_pressure_index", missingness_pct=missing,
        notes="Broad housing-market diagnostic with real ZIP variation. It is not a "
              "construction-cost mechanism and has production weight 0.0.",
    )
    return series, profile


def _unavailable_profiles() -> list[MechanismProfile]:
    """Mechanisms with no sourceable feature on this book — explicitly gated."""
    return [
        MechanismProfile(
            name="administrative_location", build_status=WEAK_PROXY, source=ADMIN_LOCATION_SOURCE,
            resolution="zip/county/cbsa/state", freshness="from the transaction record",
            feature_column="county", missingness_pct=None,
            notes="Available but a WEAK proxy. Kept honestly labeled; never treated as a cost mechanism.",
        ),
        MechanismProfile(
            name="permit_cost", build_status=UNAVAILABLE,
            source="municipal fee schedules / county permit valuations (schema: wave2.permit_schema)",
            resolution="county/municipality", freshness="n/a", feature_column=None, missingness_pct=100.0,
            notes="Schema exists (CountyPermitRecord) but NO permit-cost data is ingested for this book. "
                  "Marked unavailable rather than backfilled. DISTINCT from permit_friction.",
        ),
        MechanismProfile(
            name="permit_friction", build_status=RESEARCH_ONLY,
            source="(none — delay/rework/discretionary-review is not sourceable here)",
            resolution="n/a", freshness="n/a", feature_column=None, missingness_pct=100.0,
            notes="A DISTINCT symbol from permit_cost. Friction-as-experienced-delay is research-only and is "
                  "NEVER fabricated from permit cost.",
        ),
        MechanismProfile(
            name="property_site_access", build_status=UNAVAILABLE,
            source="internal project/property fields", resolution="property", freshness="n/a",
            feature_column=None, missingness_pct=100.0,
            notes="Requires site-access schema fields that do not exist (only property_type is present). Gated on existence.",
        ),
    ]


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
@dataclass
class MechanismRegistry:
    enriched: pd.DataFrame
    profiles: list[MechanismProfile]
    n_rows: int
    warnings: list[str] = field(default_factory=list)

    @property
    def profile_table(self) -> pd.DataFrame:
        return pd.DataFrame([p.to_dict() for p in self.profiles])

    def built_mechanisms(self) -> list[MechanismProfile]:
        return [p for p in self.profiles if p.build_status in (BUILT, BUILT_PROVISIONAL)]


def assert_no_mechanism_equals_admin_location(registry: MechanismRegistry) -> None:
    """No BUILT mechanism column may be a silent relabel of administrative location.

    Each built mechanism must (a) carry a non-admin source, (b) be numeric, and
    (c) NOT be constant within a single administrative unit when it claims sub-unit
    resolution (i.e. it must carry information beyond the county/state label).
    """
    df = registry.enriched
    for p in registry.built_mechanisms():
        col = p.feature_column
        assert col in df.columns, f"{p.name}: feature column missing"
        assert p.source != ADMIN_LOCATION_SOURCE, f"{p.name}: source is administrative location"
        assert pd.api.types.is_numeric_dtype(df[col]), f"{p.name}: not a numeric index"
        # Information beyond the admin label: the labor index must vary within a
        # single county (it depends on trade), proving it is not a county relabel.
        if p.name == "labor_cost_index" and "county" in df.columns:
            within = df.groupby("county")[col].nunique()
            assert (within > 1).any(), "labor_cost_index is constant within county (admin relabel)"


def build_geography_mechanisms(df: pd.DataFrame) -> MechanismRegistry:
    work = s1.prepare_stage1_frame(df)
    if "_date" not in work.columns and "transaction_date" in work.columns:
        work["_date"] = pd.to_datetime(work["transaction_date"], errors="coerce")

    labor, p_labor = build_labor_cost_index(work)
    material, p_material = build_material_cost_index(work)
    demand, p_demand = build_demand_pressure_index(work)

    enriched = work.copy()
    enriched["labor_cost_index"] = labor
    enriched["labor_cost_index_missing_reason"] = labor.isna().map(
        {True: MissingReason.UNRESOLVED_GEOGRAPHY.value, False: None}
    )
    enriched["material_cost_index"] = material
    enriched["material_cost_index_missing_reason"] = material.isna().map(
        {True: MissingReason.UNAVAILABLE_AS_OF.value, False: None}
    )
    enriched["demand_pressure_index"] = demand
    enriched["demand_pressure_index_missing_reason"] = demand.isna().map(
        {True: MissingReason.UNRESOLVED_GEOGRAPHY.value, False: None}
    )

    profiles = [p_labor, p_material, p_demand, *_unavailable_profiles()]
    annotate_informativeness(enriched, profiles)
    warnings = [
        f"{p.name}: {p.build_status}" for p in profiles if p.build_status in (UNAVAILABLE, RESEARCH_ONLY)
    ]
    registry = MechanismRegistry(enriched=enriched, profiles=profiles, n_rows=int(len(work)), warnings=warnings)
    assert_no_mechanism_equals_admin_location(registry)
    return registry


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def write_stage5_report(registry: MechanismRegistry, output_dir: str | Path) -> dict[str, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    report_path = out / "stage5_geography_mechanisms_summary.md"
    table_path = out / "stage5_mechanism_profiles.csv"
    registry.profile_table.to_csv(table_path, index=False)

    pt = registry.profile_table
    cols = [
        "mechanism",
        "build_status",
        "information_status",
        "informative_group_count",
        "source",
        "resolution",
        "freshness",
        "missingness_pct",
    ]
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for _, r in pt.iterrows():
        lines.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    table_md = "\n".join(lines)

    content = f"""# Stage 5 — Geography Mechanisms (availability-gated)

"Geography" decomposed into mechanisms, each gated on REAL feature availability.
No empty scientific-looking columns; nothing backfilled with admin labels.
{registry.n_rows:,} rows.

## Mechanism profiles (source / resolution / freshness / missingness)

{table_md}

## Notes per mechanism

{chr(10).join(f"- **{p.name}** ({p.build_status}): {p.notes}" for p in registry.profiles)}

## Guarantees

- `labor_cost_index` and `material_cost_index` are built, sourced, and provenance-stamped.
- Built index columns are classified as `LOAD_BEARING` or `NON_LOAD_BEARING`
  using within-scope variance evidence; sourced-and-wired is not treated as
  informative by default.
- No built mechanism column equals administrative location (asserted: each is a
  numeric, non-admin-sourced index; labor varies within county by trade).
- `permit_cost` and `permit_friction` are DISTINCT symbols; friction is research-only
  and never fabricated from cost.
- Every unavailable mechanism is explicitly marked, not silently dropped or faked.
"""
    report_path.write_text(content)
    return {"report": report_path, "profiles": table_path}
