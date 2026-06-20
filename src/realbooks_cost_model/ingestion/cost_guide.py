"""Cost-guide loaders (Cost To Renovate; Angi) — BENCHMARK only.

Every row these loaders emit is force-tagged with benchmark provenance
(``source_type=cost_guide``, ``cost_role=benchmark``, ``confidence_level=low``,
``geography_precision=state``, ``observed_or_benchmark=benchmark``) regardless
of source content, and is triaged ``usable_benchmark_only``. The firewall in
``ingestion.provenance`` then structurally prevents these rows from ever being
treated as observed rehab cost or entering a ZIP-level validation path.

Cost To Renovate is a confirmed pure **state-multiplier** model: a single state
multiplier (Florida = 0.92) applied to 239 national-average project prices, so
every Florida ZIP yields an identical adjusted price — there is **no sub-state /
ZIP signal**. We therefore emit one benchmark row per project at *state* level,
not per ZIP. Angi is national-only with no geography column.

Each loader also emits the 239-project (or N-service) **taxonomy artifact** to
feed service-category / subcategory refinement — its own output, separate from
the triage dataset.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from realbooks_cost_model.ingestion import provenance as prov
from realbooks_cost_model.ingestion import xlsx_reader
from realbooks_cost_model.ingestion.schema import AUDIT_COLUMNS, empty_row

DEFAULT_STATE = "FL"


@dataclass
class CostGuideResult:
    source_name: str
    benchmark_rows: list[dict]          # triage audit rows (usable_benchmark_only)
    taxonomy: list[dict]                # project-type taxonomy artifact rows
    warnings: list[str] = field(default_factory=list)


def _find_header_index(rows: list[list[object]], must_contain: str) -> int:
    """0-based index of the first row containing a cell matching ``must_contain``."""
    needle = must_contain.strip().lower()
    for i, row in enumerate(rows[:10]):
        for cell in row:
            if cell is not None and needle in str(cell).strip().lower():
                return i
    return 0


def _to_float(value: object) -> float | None:
    if value is None:
        return None
    text = str(value).replace("$", "").replace(",", "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _benchmark_row(
    *,
    source_file: str,
    source_name: str,
    report_name: str,
    category: str | None,
    project_name: str,
    amount: float | None,
    collection_date: str,
) -> dict:
    row = empty_row()
    row.update(
        {
            "source_file": source_file,
            "report_name": report_name,
            "property_label": None,
            "transaction_date": None,
            "merchant": None,
            "raw_category": category,
            "amount": amount,
            "evidence_type": "benchmark_cost_guide",
            "rehab_relevance": "n/a_benchmark",
            "contamination_flag": False,
            "contamination_reason": "",
            "receipt_present": False,
            "ocr_warning": False,
            "project_zip_source": None,
            "project_zip": None,
            "purchase_zip": None,
            "is_return": False,
            "line_item_description": project_name,
            "normalized_vendor": source_name,
            "normalized_cost_category": None,  # human maps benchmark→taxonomy downstream
            "triage": prov.Triage.USABLE_BENCHMARK_ONLY.value,
        }
    )
    row.update(prov.benchmark_provenance(source_name=source_name, collection_date=collection_date))
    return row


def load_cost_to_renovate(
    path: str | Path,
    *,
    collection_date: str,
    state: str = DEFAULT_STATE,
    source_name: str = "Cost To Renovate (costtorenovate.com)",
) -> CostGuideResult:
    """Load Cost To Renovate as state-level benchmark rows + the project taxonomy."""
    path = Path(path)
    warnings: list[str] = []

    # National Averages: Category / Renovation Name / National Average ($)
    na_rows = list(xlsx_reader.iter_rows(path, "National Averages"))
    na_header = _find_header_index(na_rows, "Renovation")
    nationals = xlsx_reader.read_sheet_dicts(path, "National Averages", header_row_index=na_header)

    # ZIP Multipliers: State / ZIP / Region/City / Multiplier / Delta (%)
    mult_rows = list(xlsx_reader.iter_rows(path, "ZIP Multipliers"))
    mult_header = _find_header_index(mult_rows, "Multiplier")
    multipliers = xlsx_reader.read_sheet_dicts(path, "ZIP Multipliers", header_row_index=mult_header)

    state_mults = {
        round(float(m), 4)
        for r in multipliers
        if str(_first(r, "State")).strip().upper() == state.upper()
        and (m := _to_float(_first(r, "Multiplier"))) is not None
    }
    if len(state_mults) == 1:
        multiplier = next(iter(state_mults))
    elif len(state_mults) > 1:
        multiplier = min(state_mults)
        warnings.append(
            f"{state} has multiple distinct multipliers {sorted(state_mults)} "
            "(expected exactly one — state-multiplier model); using the minimum."
        )
    else:
        multiplier = None
        warnings.append(f"No {state} multiplier found in ZIP Multipliers sheet; amounts left null.")

    benchmark_rows: list[dict] = []
    taxonomy: list[dict] = []
    seen_projects: set[str] = set()
    for r in nationals:
        project = _first(r, "Renovation Name", "Renovation", "Project")
        if project is None or str(project).strip() == "":
            continue
        project = str(project).strip()
        category = _first(r, "Category")
        national_avg = _to_float(_first(r, "National Average ($)", "National Average", "National Avg"))
        area_amount = round(national_avg * multiplier) if (national_avg is not None and multiplier) else None

        # Taxonomy artifact keeps near-duplicate-but-distinct names verbatim.
        taxonomy.append(
            {
                "category": str(category).strip() if category is not None else None,
                "renovation_name": project,
                "national_average": national_avg,
                f"{state.lower()}_area_amount": area_amount,
                "state_multiplier": multiplier,
                "source_name": source_name,
            }
        )
        if project in seen_projects:
            continue  # one benchmark row per distinct project name (state level)
        seen_projects.add(project)
        benchmark_rows.append(
            _benchmark_row(
                source_file=path.name,
                source_name=source_name,
                report_name=f"Cost To Renovate — {state} state-multiplier benchmark (×{multiplier})",
                category=str(category).strip() if category is not None else None,
                project_name=project,
                amount=area_amount,
                collection_date=collection_date,
            )
        )

    warnings.append(
        f"State-multiplier benchmark: {len(benchmark_rows)} project rows at {state} "
        f"×{multiplier}. No ZIP-level signal — all {state} ZIPs share one multiplier."
    )
    return CostGuideResult(source_name, benchmark_rows, taxonomy, warnings)


def load_angi(
    path: str | Path,
    *,
    collection_date: str,
    source_name: str = "Angi Renovation Cost Guide",
) -> CostGuideResult:
    """Load Angi 'All Services' as national benchmark rows + the service taxonomy."""
    path = Path(path)
    warnings: list[str] = []
    rows = list(xlsx_reader.iter_rows(path, "All Services"))
    header = _find_header_index(rows, "Service")
    services = xlsx_reader.read_sheet_dicts(path, "All Services", header_row_index=header)

    benchmark_rows: list[dict] = []
    taxonomy: list[dict] = []
    for r in services:
        service = _first(r, "Service / Project", "Service/Project", "Service", "Project")
        if service is None or str(service).strip() == "":
            continue  # skip interleaved ALL-CAPS category header rows (null service col)
        service = str(service).strip()
        category = _first(r, "Category")
        low = _to_float(_first(r, "Low ($)", "Low Cost", "Low"))
        high = _to_float(_first(r, "High ($)", "High Cost", "High"))
        avg = _to_float(_first(r, "Average ($)", "Avg ($)", "Average", "Avg"))
        unit = _first(r, "Unit")
        taxonomy.append(
            {
                "category": str(category).strip() if category is not None else None,
                "service_name": service,
                "low": low,
                "high": high,
                "average": avg,
                "unit": str(unit).strip() if unit is not None else None,
                "source_name": source_name,
            }
        )
        benchmark_rows.append(
            _benchmark_row(
                source_file=path.name,
                source_name=source_name,
                report_name="Angi Renovation Cost Guide (national benchmark)",
                category=str(category).strip() if category is not None else None,
                project_name=service,
                amount=avg if avg is not None else (round((low + high) / 2) if (low and high) else None),
                collection_date=collection_date,
            )
        )
    warnings.append(
        f"Angi is national-only (no geography column); {len(benchmark_rows)} service rows "
        "stamped state-precision per benchmark firewall (national is coarser than state)."
    )
    return CostGuideResult(source_name, benchmark_rows, taxonomy, warnings)


def _first(record: dict, *keys: str) -> object:
    lowered = {str(k).strip().lower(): v for k, v in record.items()}
    for key in keys:
        if key in record and record[key] is not None:
            return record[key]
        lk = key.strip().lower()
        if lk in lowered and lowered[lk] is not None:
            return lowered[lk]
    return None


def benchmark_rows_to_columns(rows: list[dict]) -> list[dict]:
    """Project benchmark rows onto the canonical audit column order."""
    return [{col: row.get(col) for col in AUDIT_COLUMNS} for row in rows]
