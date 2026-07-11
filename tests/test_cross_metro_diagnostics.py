"""Offline tests for the cross-metro benchmark diagnostics (no network)."""

import pandas as pd
import pytest

from realbooks_cost_model.external.florida_multi_metro.cross_metro_diagnostics import (
    assert_no_banned_language,
    cross_metro_ratios,
    ppi_deflator,
    qualifying_permits,
    run_diagnostics,
    scope_cell_stats,
    wage_index_by_metro,
)

ORLANDO = "Orlando-Kissimmee-Sanford, FL"
MIAMI = "Miami-Fort Lauderdale-West Palm Beach, FL"


def _permits(metro: str, scope: str, n: int, valuation: float, year: int = 2025,
             residential: bool = True, source_id: str = "per_permit_source") -> list[dict]:
    return [
        {
            "source_id": source_id,
            "metro": metro,
            "normalized_scope_category": scope,
            "declared_valuation": valuation + i,
            "residential_flag": residential,
            "issued_date": f"{year}-06-{(i % 28) + 1:02d}",
        }
        for i in range(n)
    ]


def _oews(metro: str, index: float) -> list[dict]:
    return [
        {"metro": metro, "occupation_code": code, "relative_labor_cost_index": index}
        for code in ("47-2031", "47-2111", "47-2152", "47-2181", "49-9021")
    ]


def test_qualifying_filter_mirrors_the_gate() -> None:
    frame = pd.DataFrame(
        _permits(ORLANDO, "roofing", 3, 1000.0)
        + _permits(ORLANDO, "roofing", 2, 1000.0, residential=False)   # non-residential out
        + _permits(ORLANDO, "other", 2, 1000.0)                        # non-rehab scope out
        + [{"metro": ORLANDO, "normalized_scope_category": "roofing",
            "declared_valuation": 0.0, "residential_flag": True,
            "issued_date": "2025-06-01"}]                              # zero valuation out
    )
    assert len(qualifying_permits(frame)) == 3


def test_underpowered_cells_carry_no_median() -> None:
    frame = pd.DataFrame(
        _permits(ORLANDO, "roofing", 40, 10000.0) + _permits(MIAMI, "roofing", 5, 20000.0)
    )
    cells = scope_cell_stats(frame)
    by_metro = {r["metro"]: r for r in cells.to_dict(orient="records")}
    assert by_metro[ORLANDO]["status"] == "ok"
    assert by_metro[ORLANDO]["median_raw"] is not None
    assert by_metro[MIAMI]["status"] == "UNDERPOWERED"
    assert pd.isna(by_metro[MIAMI]["median_raw"])  # None -> NaN inside the frame


def test_ppi_deflation_moves_old_valuations_to_base_dollars() -> None:
    ppi = pd.DataFrame([
        {"year": 2019, "ppi_index": 80.0},
        {"year": 2023, "ppi_index": 100.0},
    ])
    deflator = ppi_deflator(ppi)
    frame = pd.DataFrame(_permits(ORLANDO, "roofing", 40, 8000.0, year=2019))
    cells = scope_cell_stats(frame, deflator=deflator)
    row = cells.iloc[0]
    # 2019 dollars scaled by 100/80 = 1.25x into 2023 dollars.
    assert row["median_2023usd"] == pytest.approx(row["median_raw"] * 1.25, rel=1e-6)


def test_ratios_use_mapped_trade_and_skip_underpowered_cells() -> None:
    permits = pd.DataFrame(
        _permits(ORLANDO, "roofing", 40, 10000.0)
        + _permits(MIAMI, "roofing", 40, 15000.0)
        + _permits(MIAMI, "kitchen", 5, 50000.0)  # underpowered -> no ratio
    )
    oews = pd.DataFrame(_oews(ORLANDO, 0.95) + _oews(MIAMI, 1.045))
    result = run_diagnostics(permits, oews, ppi=None, reference_metro=ORLANDO)

    assert len(result.ratios) == 1
    row = result.ratios.iloc[0]
    assert row["scope"] == "roofing"
    assert row["wage_basis"] == "trade 47-2181"
    assert row["wage_ratio"] == pytest.approx(1.045 / 0.95, abs=1e-3)
    assert row["valuation_ratio_2023usd"] == pytest.approx(1.5, abs=0.01)


def test_wage_index_summary_is_per_metro_median() -> None:
    oews = pd.DataFrame(_oews(ORLANDO, 0.9) + _oews(MIAMI, 1.1))
    wage = wage_index_by_metro(oews)
    by_metro = {r["metro"]: r for r in wage.to_dict(orient="records")}
    assert by_metro[ORLANDO]["all_trades_median_index"] == pytest.approx(0.9)
    assert by_metro[MIAMI]["n_trades"] == 5


def test_whole_project_trade_cells_are_excluded_from_ratios() -> None:
    """A whole-project-valuation source's trade-scope cells are a category
    mismatch (sub-permits carry the whole application's value) and must never
    enter a cross-metro ratio; its renovation scope — the whole-project
    unit — remains comparable."""
    tampa = "Tampa-St. Petersburg-Clearwater, FL"
    permits = pd.DataFrame(
        _permits(ORLANDO, "plumbing", 40, 2500.0)
        + _permits(ORLANDO, "renovation", 40, 14000.0)
        + _permits(tampa, "plumbing", 40, 30000.0, source_id="st_petersburg_permits")
        + _permits(tampa, "renovation", 40, 18000.0, source_id="st_petersburg_permits")
    )
    oews = pd.DataFrame(_oews(ORLANDO, 0.96) + _oews(tampa, 0.99))
    result = run_diagnostics(permits, oews, ppi=None, reference_metro=ORLANDO)

    cells = {(r["metro"], r["scope"]): r for r in result.cells.to_dict(orient="records")}
    assert cells[(tampa, "plumbing")]["comparable"] is False
    assert cells[(tampa, "plumbing")]["valuation_unit"] == "per_application_whole_project"
    assert cells[(tampa, "renovation")]["comparable"] is True
    assert cells[(ORLANDO, "plumbing")]["comparable"] is True

    ratio_scopes = set(result.ratios["scope"])
    assert ratio_scopes == {"renovation"}  # the 12x plumbing "ratio" never exists


def test_banned_promotion_language_is_rejected() -> None:
    with pytest.raises(ValueError, match="banned promotion language"):
        assert_no_banned_language("This proves the pricing zone is validated.")
    assert_no_banned_language("Diagnostic only; no zone is promoted.")  # passes


def test_generated_report_carries_diagnostic_framing() -> None:
    """The actual report builder output must self-identify as diagnostic and
    pass the banned-language guard."""
    import importlib.util
    import sys
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts/report_cross_metro_benchmark_diagnostics.py"
    spec = importlib.util.spec_from_file_location("cross_metro_report", script)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    permits = pd.DataFrame(
        _permits(ORLANDO, "roofing", 40, 10000.0) + _permits(MIAMI, "roofing", 40, 15000.0)
    )
    oews = pd.DataFrame(_oews(ORLANDO, 0.95) + _oews(MIAMI, 1.05))
    result = run_diagnostics(permits, oews, ppi=None, reference_metro=ORLANDO)
    markdown = module._build_markdown(result)

    assert_no_banned_language(markdown)
    assert "DIAGNOSTIC ONLY" in markdown
    assert "cannot answer" in markdown
    assert "service-category median remains" in markdown
