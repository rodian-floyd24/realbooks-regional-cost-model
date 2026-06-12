"""Tests for the seed-workbook extraction prototype.

The private BRRRS workbook never enters the repo, so these tests build a tiny
synthetic workbook with the same layout (label column A, user-input column B,
'Typical Costs' column C, section headers, rollup formulas) and synthetic
prices. No real seed prices appear here.
"""

import importlib.util
from pathlib import Path

import pytest

openpyxl = pytest.importorskip("openpyxl")

from realbooks_cost_model.seed import CpiAdjustment, make_seed_record

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "extract_seed_pricing.py"


def load_extractor():
    spec = importlib.util.spec_from_file_location("extract_seed_pricing", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def extractor():
    return load_extractor()


@pytest.fixture()
def synthetic_workbook(tmp_path):
    """Tiny synthetic workbook mirroring the BRRRS 'Rehab' sheet layout."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Rehab"
    ws["A3"] = "REHAB ANALYSIS"
    ws["A4"] = "REPAIRS"
    # Section: lump-sum items.
    ws["A5"] = "Kitchen"
    ws["C5"] = "Typical Costs"
    ws["A6"] = "Full Replacement"
    ws["B6"] = 0
    ws["C6"] = 1234
    # Section: unit-text items.
    ws["A8"] = "Paint"
    ws["A9"] = "Ceilings & Walls"
    ws["B9"] = 0
    ws["C9"] = "$3.00/SF"
    ws["A10"] = "Doors"
    ws["B10"] = 0
    ws["C10"] = "$111/door"
    # Ambiguous rows: range and unknown unit token.
    ws["A12"] = "Misc. Costs"
    ws["A13"] = "Pro Pictures"
    ws["B13"] = 0
    ws["C13"] = "$80 - $150"
    ws["A14"] = "Junk Removal"
    ws["B14"] = 0
    ws["C14"] = "$250/10 yards of trash"
    # Rollup algorithm (outside the item range; must not become candidates).
    ws["A91"] = "Rehab Total"
    ws["B91"] = "=SUM(B4:B89)"
    ws["A93"] = "REHAB TOTAL"
    ws["B93"] = "=B91*1.1"
    path = tmp_path / "synthetic_brrrs.xlsx"
    wb.save(path)
    return path


class TestExtraction:
    def test_extracts_candidates_with_source_metadata(self, extractor, synthetic_workbook):
        candidates, ambiguities, algorithm_notes = extractor.extract_candidates(synthetic_workbook)
        by_label = {c["label"]: c for c in candidates}

        kitchen = by_label["Full Replacement"]
        assert kitchen["sheet_name"] == "Rehab"
        assert kitchen["source_cell"] == "C6"
        assert kitchen["section"] == "Kitchen"
        assert kitchen["base_seed_price"] == 1234.0
        assert kitchen["scope_unit_guess"] == "job"
        assert kitchen["extraction_status"] == "candidate"

    def test_unit_text_prices_parsed_to_controlled_units(self, extractor, synthetic_workbook):
        candidates, _, _ = extractor.extract_candidates(synthetic_workbook)
        by_label = {c["label"]: c for c in candidates}
        assert by_label["Ceilings & Walls"]["base_seed_price"] == 3.0
        assert by_label["Ceilings & Walls"]["scope_unit_guess"] == "sqft"
        assert by_label["Doors"]["base_seed_price"] == 111.0
        assert by_label["Doors"]["scope_unit_guess"] == "each"

    def test_ambiguous_rows_flagged_not_guessed(self, extractor, synthetic_workbook):
        candidates, ambiguities, _ = extractor.extract_candidates(synthetic_workbook)
        by_label = {c["label"]: c for c in candidates}
        assert by_label["Pro Pictures"]["extraction_status"] == "needs_review"
        assert by_label["Pro Pictures"]["scope_unit_guess"] == ""
        assert by_label["Junk Removal"]["extraction_status"] == "needs_review"
        assert by_label["Junk Removal"]["scope_unit_guess"] == ""
        assert len(ambiguities) == 2

    def test_rollup_rows_are_metadata_not_candidates(self, extractor, synthetic_workbook):
        candidates, _, algorithm_notes = extractor.extract_candidates(synthetic_workbook)
        labels = {c["label"] for c in candidates}
        assert "Rehab Total" not in labels
        assert "REHAB TOTAL" not in labels
        assert any("B91" in note for note in algorithm_notes)

    def test_candidates_are_not_transaction_shaped(self, extractor, synthetic_workbook):
        # Governance: extraction output must not look like live transactions.
        candidates, _, _ = extractor.extract_candidates(synthetic_workbook)
        for candidate in candidates:
            for forbidden in ("amount", "zip_code", "transaction_date", "vendor_id", "source_type"):
                assert forbidden not in candidate

    def test_candidate_flows_into_seed_record_with_metadata(self, extractor, synthetic_workbook):
        candidates, _, _ = extractor.extract_candidates(synthetic_workbook)
        kitchen = next(c for c in candidates if c["label"] == "Full Replacement")
        record = make_seed_record(
            seed_record_id="seed-test-0001",
            parent_category=kitchen["section"].lower(),
            seed_category="kitchen_full_replacement",
            base_seed_price=float(kitchen["base_seed_price"]),
            cpi=CpiAdjustment(cpi_uplift_rate=0.042, notes="injected test rate"),
            scope_unit=kitchen["scope_unit_guess"],
            formula_source_cell=kitchen["source_cell"],
            sheet_name=kitchen["sheet_name"],
            workbook_source=synthetic_workbook.name,
            seed_source="synthetic test workbook",
            seed_source_version="test",
        )
        # 1234 * 1.042 = 1285.8 -> rounds UP to 1300.
        assert record.adjusted_seed_price == 1300.0
        assert record.adjusted_seed_price % 50 == 0
        assert record.formula_source_cell == "C6"
        assert record.sheet_name == "Rehab"
        assert record.source_type == "seed"
