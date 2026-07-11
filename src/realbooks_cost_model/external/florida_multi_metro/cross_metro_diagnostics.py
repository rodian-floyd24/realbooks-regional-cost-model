"""Cross-metro benchmark diagnostics: permit valuations vs the OEWS wage index.

DIAGNOSTIC ONLY. Every input here is benchmark/context role (applicant-declared
permit valuations, federal wage indexes); nothing in this module feeds support
counts, credibility weights, training, or any estimate. The question it lets a
human ask is narrow: *do declared rehab-permit valuations differ across FL
metros, and do those differences track relative labor costs?* It cannot answer
whether RealBooks' own costs differ by metro — that requires real transactions
in >= 2 metros clearing the evaluation protocol (docs/MODEL_CARD.md).

Known comparability limits (stated in every report this module builds):

- Valuations are applicant/self-reported, jurisdiction conventions differ
  (permit thresholds, what requires a permit, valuation-entry habits), so
  LEVEL differences across cities partly measure administrative practice.
- Windows differ: St. Petersburg publishes 2019-2021 only; Orlando/Miami are
  current. Medians are therefore also shown in 2023 dollars via the published
  BLS PPI construction-materials series — a materials-only deflator that does
  not capture labor inflation.
- The OEWS index is metro-level labor input price, not contractor quotes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from realbooks_cost_model.external.florida_multi_metro.build_support_report import (
    LABOR_INTENSIVE_REHAB_SCOPES,
)

# Cells below this qualifying-row count are reported as UNDERPOWERED and get
# no median (mirrors the repo's support-bar discipline; strengthen-only).
MIN_CELL_N = 30

PPI_BASE_YEAR = 2023

# Scopes with one unambiguous OEWS trade. Mixed scopes (kitchen, bathroom,
# flooring, renovation, ...) use the metro's all-trades median index instead —
# mapping them to a single trade would be false precision.
SCOPE_TRADE_MAP: dict[str, str] = {
    "roofing": "47-2181",      # Roofers
    "hvac": "49-9021",         # HVAC mechanics/installers
    "electrical": "47-2111",   # Electricians
    "plumbing": "47-2152",     # Plumbers/pipefitters
}

# Sources whose declared valuation is stamped at APPLICATION grain: every
# trade sub-permit carries the whole project's value. Fingerprinted on the
# pulled St. Petersburg lane 2026-07-11: 92.9% of rows share an application
# number and 100% of applications carry one valuation across all their
# sub-permits. For these sources, a "plumbing" row's valuation is NOT a
# plumbing job's value — trade-scope cells are a category mismatch against
# per-permit sources and are excluded from cross-metro ratios. Only the
# whole-project scopes below denote (approximately) the same unit as a
# per-permit source's renovation permit.
WHOLE_PROJECT_VALUATION_SOURCES = frozenset({"st_petersburg_permits"})
COMPARABLE_WHOLE_PROJECT_SCOPES = frozenset({"renovation", "general_rehab"})


def valuation_unit_for(source_id: str | None) -> str:
    if source_id in WHOLE_PROJECT_VALUATION_SOURCES:
        return "per_application_whole_project"
    return "per_permit"

BANNED_REPORT_PHRASES = (
    "validated pricing",
    "validated zone",
    "pricing zone is validated",
    "geography is validated",
)


def qualifying_permits(permits: pd.DataFrame) -> pd.DataFrame:
    """The same qualifying filter the support gate uses."""
    residential = permits["residential_flag"].astype(str).str.lower().isin({"true", "1"})
    valuation = pd.to_numeric(permits["declared_valuation"], errors="coerce")
    in_scope = permits["normalized_scope_category"].isin(LABOR_INTENSIVE_REHAB_SCOPES)
    out = permits[residential & (valuation > 0) & in_scope].copy()
    out["declared_valuation"] = pd.to_numeric(out["declared_valuation"], errors="coerce")
    return out


def ppi_deflator(ppi: pd.DataFrame) -> dict[int, float]:
    """year -> multiply-by factor converting nominal USD to PPI_BASE_YEAR USD.

    Materials-only (BLS PPI construction materials, rebased 2023=100); labor
    inflation is NOT captured. Years missing from the table reuse the nearest
    available year's factor.
    """
    table = {int(r["year"]): 100.0 / float(r["ppi_index"]) for _, r in ppi.iterrows()
             if float(r["ppi_index"]) > 0}
    return table


def _deflate(valuation: float, year: int | None, deflator: dict[int, float]) -> float | None:
    if valuation is None or pd.isna(valuation):
        return None
    if year is None or not deflator:
        return float(valuation)
    if year in deflator:
        return float(valuation) * deflator[year]
    nearest = min(deflator, key=lambda y: abs(y - year))
    return float(valuation) * deflator[nearest]


def scope_cell_stats(
    permits: pd.DataFrame,
    deflator: dict[int, float] | None = None,
    min_n: int = MIN_CELL_N,
) -> pd.DataFrame:
    """Per metro x scope: n, raw median/IQR, and PPI-adjusted median.

    Cells with n < min_n carry status=UNDERPOWERED and no medians — small
    permit cells are noise, not evidence.
    """
    work = qualifying_permits(permits)
    years = pd.to_datetime(work["issued_date"], errors="coerce").dt.year
    if deflator:
        work = work.assign(
            _adj=[_deflate(v, None if pd.isna(y) else int(y), deflator)
                  for v, y in zip(work["declared_valuation"], years)]
        )
    else:
        work = work.assign(_adj=work["declared_valuation"])

    if "source_id" not in work.columns:
        work = work.assign(source_id=None)

    rows: list[dict[str, Any]] = []
    for (source_id, metro, scope), group in work.groupby(
        ["source_id", "metro", "normalized_scope_category"], dropna=False
    ):
        n = int(len(group))
        unit = valuation_unit_for(source_id)
        comparable = unit == "per_permit" or scope in COMPARABLE_WHOLE_PROJECT_SCOPES
        cell: dict[str, Any] = {
            "source_id": source_id,
            "metro": metro,
            "scope": scope,
            "n": n,
            "valuation_unit": unit,
            "comparable": comparable,
            "date_min": str(pd.to_datetime(group["issued_date"], errors="coerce").min().date())
            if group["issued_date"].notna().any() else None,
            "date_max": str(pd.to_datetime(group["issued_date"], errors="coerce").max().date())
            if group["issued_date"].notna().any() else None,
        }
        if n < min_n:
            cell.update({"status": "UNDERPOWERED", "median_raw": None, "p25_raw": None,
                         "p75_raw": None, "median_2023usd": None})
        else:
            vals = group["declared_valuation"].dropna()
            cell.update({
                "status": "ok",
                "median_raw": round(float(vals.median()), 2),
                "p25_raw": round(float(vals.quantile(0.25)), 2),
                "p75_raw": round(float(vals.quantile(0.75)), 2),
                "median_2023usd": round(float(group["_adj"].dropna().median()), 2),
            })
        rows.append(cell)
    return pd.DataFrame(rows).sort_values(["scope", "metro"]).reset_index(drop=True)


def wage_index_by_metro(oews: pd.DataFrame) -> pd.DataFrame:
    """Per metro: the all-trades median relative index plus per-trade indexes.

    ``relative_labor_cost_index`` is wage / Sarasota reference wage per trade
    (built at pull time); the metro summary is the median across trades.
    """
    idx = oews.copy()
    idx["relative_labor_cost_index"] = pd.to_numeric(
        idx["relative_labor_cost_index"], errors="coerce"
    )
    summaries = []
    for metro, group in idx.groupby("metro"):
        per_trade = {
            str(r["occupation_code"]): float(r["relative_labor_cost_index"])
            for _, r in group.iterrows()
            if pd.notna(r["relative_labor_cost_index"])
        }
        indexes = list(per_trade.values())
        summaries.append({
            "metro": metro,
            "all_trades_median_index": round(float(group["relative_labor_cost_index"].median()), 4),
            # The median compresses real per-trade spread (e.g. a metro can be
            # +13% on electricians while median ~1.0); report the span too.
            "per_trade_min": round(min(indexes), 4) if indexes else None,
            "per_trade_max": round(max(indexes), 4) if indexes else None,
            "n_trades": int(group["occupation_code"].nunique()),
            "per_trade": per_trade,
        })
    return pd.DataFrame(summaries)


def scope_wage_index(metro_row: dict[str, Any], scope: str) -> tuple[float | None, str]:
    """(index, basis) for one metro x scope: mapped trade or all-trades median."""
    trade = SCOPE_TRADE_MAP.get(scope)
    per_trade = metro_row.get("per_trade") or {}
    if trade and trade in per_trade:
        return per_trade[trade], f"trade {trade}"
    value = metro_row.get("all_trades_median_index")
    return (float(value) if value is not None else None), "all-trades median"


def cross_metro_ratios(
    cells: pd.DataFrame,
    wage: pd.DataFrame,
    reference_metro: str,
) -> pd.DataFrame:
    """Valuation ratio vs wage ratio per scope, each metro against the reference.

    Ratios use the PPI-adjusted medians and only scopes where BOTH the metro
    and the reference cell are powered (n >= MIN_CELL_N) AND the cell is unit
    comparable: trade-scope cells from whole-project-valuation sources are a
    category mismatch (see WHOLE_PROJECT_VALUATION_SOURCES) and never enter a
    ratio. The wage ratio is the scope-mapped index divided by the reference
    metro's same-basis index.
    """
    wage_rows = {r["metro"]: r for r in wage.to_dict(orient="records")}
    ok = cells[(cells["status"] == "ok") & cells["comparable"].astype(bool)]
    ref_cells = {r["scope"]: r for r in ok[ok["metro"] == reference_metro].to_dict(orient="records")}

    rows = []
    for record in ok[ok["metro"] != reference_metro].to_dict(orient="records"):
        ref = ref_cells.get(record["scope"])
        if not ref:
            continue
        metro_wage = wage_rows.get(record["metro"])
        ref_wage = wage_rows.get(reference_metro)
        wage_ratio = None
        basis = "unavailable"
        if metro_wage and ref_wage:
            m_idx, basis = scope_wage_index(metro_wage, record["scope"])
            r_idx, _ = scope_wage_index(ref_wage, record["scope"])
            if m_idx and r_idx:
                wage_ratio = round(m_idx / r_idx, 3)
        rows.append({
            "scope": record["scope"],
            "metro": record["metro"],
            "n": record["n"],
            "reference_metro": reference_metro,
            "reference_n": ref["n"],
            "valuation_ratio_2023usd": round(
                record["median_2023usd"] / ref["median_2023usd"], 3
            ) if ref["median_2023usd"] else None,
            "wage_ratio": wage_ratio,
            "wage_basis": basis,
        })
    return pd.DataFrame(rows).sort_values(["scope", "metro"]).reset_index(drop=True)


@dataclass(frozen=True)
class DiagnosticsResult:
    cells: pd.DataFrame
    wage: pd.DataFrame
    ratios: pd.DataFrame
    reference_metro: str


def run_diagnostics(
    permits: pd.DataFrame,
    oews: pd.DataFrame,
    ppi: pd.DataFrame | None,
    reference_metro: str,
) -> DiagnosticsResult:
    deflator = ppi_deflator(ppi) if ppi is not None and not ppi.empty else {}
    cells = scope_cell_stats(permits, deflator=deflator)
    wage = wage_index_by_metro(oews)
    # Rebase the wage summary onto the SAME reference metro the valuation
    # ratios use, so the headline juxtaposition (valuation swing vs wage
    # swing) is measured off one base. The Sarasota-based column stays: it is
    # the transaction home market and the OEWS pull's native reference.
    reference_rows = wage[wage["metro"] == reference_metro]
    if not reference_rows.empty:
        reference_index = float(reference_rows.iloc[0]["all_trades_median_index"])
        if reference_index > 0:
            wage = wage.assign(
                index_vs_reference=(wage["all_trades_median_index"] / reference_index).round(4)
            )
    ratios = cross_metro_ratios(cells, wage, reference_metro)
    return DiagnosticsResult(cells=cells, wage=wage, ratios=ratios,
                             reference_metro=reference_metro)


def assert_no_banned_language(markdown: str) -> None:
    """Diagnostic reports may never carry promotion language."""
    lowered = markdown.lower()
    offenders = [phrase for phrase in BANNED_REPORT_PHRASES if phrase in lowered]
    if offenders:
        raise ValueError(f"Diagnostic report contains banned promotion language: {offenders}")
