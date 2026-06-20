"""Cost-guide loader tests — benchmark forcing, state-multiplier, taxonomy.

The xlsx reader is monkeypatched with synthetic rows so these run with no xlsx
I/O (robust on any machine). The real reader is exercised end-to-end by the CLI.
"""

from __future__ import annotations

import pandas as pd
import pytest

from realbooks_cost_model.ingestion import cost_guide
from realbooks_cost_model.ingestion import provenance as prov
from realbooks_cost_model.ingestion.schema import AUDIT_COLUMNS

_NATIONALS = [
    {"Category": "Kitchen", "Renovation Name": "Kitchen Faucet Replacement", "National Average ($)": 300},
    {"Category": "Bath", "Renovation Name": "Toilet Replacement", "National Average ($)": 250},
    # near-duplicate-but-distinct names must both survive (not deduped away)
    {"Category": "Kitchen", "Renovation Name": "Countertop Replacement", "National Average ($)": 3000},
    {"Category": "Kitchen", "Renovation Name": "Countertop Replacement (Stone/Quartz)", "National Average ($)": 4200},
]
_MULTIPLIERS = [
    {"State": "FL", "ZIP": "33101", "Multiplier": 0.92},
    {"State": "FL", "ZIP": "33601", "Multiplier": 0.92},
    {"State": "FL", "ZIP": "34230", "Multiplier": 0.92},
    {"State": "NY", "ZIP": "10001", "Multiplier": 1.25},
]


@pytest.fixture
def patched_reader(monkeypatch):
    def fake_iter_rows(path, sheet):
        # Header is at row 0 for these synthetic sheets.
        rows = _NATIONALS if "National" in sheet else _MULTIPLIERS
        header = list(rows[0].keys())
        yield header
        for r in rows:
            yield [r[k] for k in header]

    def fake_read_sheet_dicts(path, sheet, header_row_index=0):
        return _NATIONALS if "National" in sheet else _MULTIPLIERS

    monkeypatch.setattr(cost_guide.xlsx_reader, "iter_rows", fake_iter_rows)
    monkeypatch.setattr(cost_guide.xlsx_reader, "read_sheet_dicts", fake_read_sheet_dicts)


def test_cost_to_renovate_forces_benchmark_and_state_multiplier(patched_reader):
    result = cost_guide.load_cost_to_renovate("dummy.xlsx", collection_date="2026-06-14", state="FL")

    # Every benchmark row carries the forced benchmark stamp.
    assert len(result.benchmark_rows) == 4
    for row in result.benchmark_rows:
        assert row["source_type"] == "cost_guide"
        assert row["cost_role"] == "benchmark"
        assert row["confidence_level"] == "low"
        assert row["geography_precision"] == "state"
        assert row["observed_or_benchmark"] == "benchmark"
        assert row["triage"] == prov.Triage.USABLE_BENCHMARK_ONLY.value

    # FL multiplier 0.92 applied: 300 -> 276, 250 -> 230.
    by_name = {r["line_item_description"]: r["amount"] for r in result.benchmark_rows}
    assert by_name["Kitchen Faucet Replacement"] == 276
    assert by_name["Toilet Replacement"] == 230

    # Near-duplicate-but-distinct names are both present.
    assert "Countertop Replacement" in by_name
    assert "Countertop Replacement (Stone/Quartz)" in by_name


def test_cost_to_renovate_emits_full_taxonomy(patched_reader):
    result = cost_guide.load_cost_to_renovate("dummy.xlsx", collection_date="2026-06-14", state="FL")
    assert len(result.taxonomy) == 4
    sample = next(t for t in result.taxonomy if t["renovation_name"] == "Kitchen Faucet Replacement")
    assert sample["national_average"] == 300
    assert sample["fl_area_amount"] == 276
    assert sample["state_multiplier"] == 0.92


def test_cost_to_renovate_rows_pass_the_firewall(patched_reader):
    result = cost_guide.load_cost_to_renovate("dummy.xlsx", collection_date="2026-06-14", state="FL")
    frame = pd.DataFrame(result.benchmark_rows, columns=list(AUDIT_COLUMNS))
    prov.assert_benchmark_firewall(frame)            # must not raise
    assert prov.zip_validation_eligible(frame).empty  # firewalled out entirely
    assert prov.observed_cost_pool(frame).empty       # never in the observed pool
