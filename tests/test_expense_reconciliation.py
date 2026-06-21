"""Reconciliation: classification, one-to-one matching, dedup, dollar accounting."""
import os

import pandas as pd
import pytest

from realbooks_cost_model.reconciliation.expense_reconciliation import (
    STATUS_AGGREGATE,
    STATUS_EXACT,
    STATUS_NEW,
    STATUS_PROBABLE,
    STATUS_UNRESOLVED,
    build_canonical_transactions,
    build_reconciliation_ledger,
    normalize_vendor,
    to_cents,
)

REPO = os.path.dirname(os.path.dirname(__file__))
K5_REAL = os.path.join(REPO, "data", "processed", "k5_2023_historical_transactions_cleaned.csv")
EXP_REAL = os.path.join(REPO, "data", "processed", "k5_expense_reports_transactions.csv")
CW_REAL = os.path.join(REPO, "data", "reference", "property_geo_crosswalk.csv")
FIXTURES = os.path.join(REPO, "tests", "fixtures", "reconciliation")


# --------------------------------------------------------------------------- #
# Normalization units
# --------------------------------------------------------------------------- #
def test_vendor_normalization_aliases():
    assert normalize_vendor("Lowe's Home Centers LLC") == "lowes"
    assert normalize_vendor("vendor_lowe_s") == "lowes"
    assert normalize_vendor("The Home Depot") == "homedepot"
    assert normalize_vendor("Aqua-Pro Drilling & Water Purification Company LLC") == "aquapro"
    assert normalize_vendor("vendor_unknown") == "unknown"


def test_to_cents():
    assert to_cents(5500.0) == 550000
    assert to_cents(76.83) == 7683


# --------------------------------------------------------------------------- #
# Synthetic end-to-end covering every status + one-to-one + dollars
# --------------------------------------------------------------------------- #
def _synthetic():
    k5 = pd.DataFrame([
        {"observation_id": "k5_1", "amount": 100.00, "service_category": "materials",
         "transaction_date": "2023-03-10", "property_id": "prop_x", "vendor_id": "vendor_lowe_s",
         "state": "FL", "county": "Sarasota", "zip_code": "34293"},
        {"observation_id": "k5_2", "amount": 5500.00, "service_category": "repairs",
         "transaction_date": "2023-12-31", "property_id": "prop_x", "vendor_id": "vendor_unknown",
         "state": "FL", "county": "Sarasota", "zip_code": "34293"},
        {"observation_id": "k5_4", "amount": 77.00, "service_category": "materials",
         "transaction_date": "2023-12-30", "property_id": "prop_x", "vendor_id": "vendor_unknown",
         "state": "FL", "county": "Sarasota", "zip_code": "34293"},
        {"observation_id": "k5_3", "amount": 50.00, "service_category": "materials",
         "transaction_date": "2023-05-01", "property_id": "prop_y", "vendor_id": "vendor_home_depot",
         "state": "FL", "county": "Sarasota", "zip_code": "34232"},
    ])
    crosswalk = pd.DataFrame([
        {"property_id": "aliasA", "matched_k5_property_id": "prop_x"},
        {"property_id": "aliasB", "matched_k5_property_id": "prop_x"},
        {"property_id": "aliasY", "matched_k5_property_id": "prop_y"},
        {"property_id": "aliasUn", "matched_k5_property_id": None},
    ])

    def row(rid, tid, alias, amt, date, vendor, grain="line_item", cat="materials"):
        return {"report_id": rid, "transaction_id": tid, "property_id": alias, "amount": amt,
                "transaction_date": date, "vendor": vendor, "category": cat, "grain": grain,
                "source_file": f"{rid}.pdf", "state": "FL", "county": None,
                "zip_code": "34293", "metro_area": None}

    expense = pd.DataFrame([
        # R1: fingerprint-confirmed report (3/3 match prop_x) -> all exact
        row("R1", "R1-1", "aliasA", 100.00, "2023-03-12", "Lowe's"),     # exact via date (±2d)
        row("R1", "R1-2", "aliasA", 5500.00, "2023-08-28", "Aqua-Pro"),  # exact via fingerprint
        row("R1", "R1-3", "aliasA", 77.00, "2023-01-01", "Misc"),        # exact via fingerprint
        # R2: one-to-one tie + a genuinely new row
        row("R2", "R2-1", "aliasB", 100.00, "2023-09-09", "Lowe's"),     # probable: k5_1 already claimed
        row("R2", "R2-2", "aliasB", 999.00, "2023-04-04", "NewCo"),      # unique_to_current_k5_extract
        # R5: property+amount only, weak -> probable
        row("R5", "R5-1", "aliasY", 50.00, "2022-01-01", "Random"),      # probable: date 485d, no fp
        # unresolved + aggregate
        row("R3", "R3-1", "aliasUn", 33.00, "2023-02-02", "X"),          # unresolved (no canon)
        row("R4", "R4-1", "aliasA", 1000.00, None, None, grain="category_aggregate"),
    ])
    return k5, expense, crosswalk


def test_synthetic_classification_counts_and_statuses():
    k5, expense, cw = _synthetic()
    led = build_reconciliation_ledger(k5, expense, cw)
    assert len(led) == len(expense) == 8
    counts = led.set_index("source_expense_row_id")["match_status"].to_dict()
    assert counts["R1-1"] == "exact_existing"          # date corroborated
    assert counts["R1-2"] == "exact_existing"          # report fingerprint ($5,500 case)
    assert counts["R1-3"] == "exact_existing"
    assert counts["R2-1"] == STATUS_PROBABLE           # one-to-one: candidate already claimed
    assert counts["R2-2"] == STATUS_NEW
    assert counts["R5-1"] == STATUS_PROBABLE           # property+amount only, weak
    assert counts["R3-1"] == STATUS_UNRESOLVED
    assert counts["R4-1"] == STATUS_AGGREGATE


def test_synthetic_one_to_one_and_aggregate_flags():
    k5, expense, cw = _synthetic()
    led = build_reconciliation_ledger(k5, expense, cw)
    exact = led[led.match_status == STATUS_EXACT]
    # No K5 transaction absorbed by more than one exact match.
    assert exact["matched_k5_transaction_id"].is_unique
    assert set(exact["matched_k5_transaction_id"]) == {"k5_1", "k5_2", "k5_4"}
    agg = led[led.match_status == STATUS_AGGREGATE].iloc[0]
    assert agg["line_item_truth_eligible"] == False
    # Only extract-unique rows are line-item truth eligible.
    assert led.loc[led.line_item_truth_eligible, "match_status"].eq(STATUS_NEW).all()


def test_synthetic_canonical_dedup_and_dollars():
    k5, expense, cw = _synthetic()
    led = build_reconciliation_ledger(k5, expense, cw)
    canon = build_canonical_transactions(k5, expense, led)

    n_new = int((led.match_status == STATUS_NEW).sum())
    assert len(canon) == len(k5) + n_new == 5
    assert canon["canonical_transaction_id"].is_unique
    # Extract-unique dollars are appended; exact dollars are NOT.
    new_rows = canon[canon.primary_source == "k5_expense_report"]
    assert round(new_rows["amount"].sum(), 2) == 999.00
    # Exact matches enriched existing rows in place (not appended).
    enriched = canon[canon.reconciliation_status == "enriched_by_expense"]
    assert set(enriched["canonical_transaction_id"]) == {"k5_1", "k5_2", "k5_4"}
    # The $5,500 placeholder-vendor K5 row got vendor-enriched from the report.
    k5_2 = canon[canon.canonical_transaction_id == "k5_2"].iloc[0]
    assert bool(k5_2["vendor_enriched_from_expense_report"]) is True
    assert k5_2["enriched_vendor"] == "Aqua-Pro"


def test_field_level_provenance_and_separate_dates():
    k5, expense, cw = _synthetic()
    led = build_reconciliation_ledger(k5, expense, cw)
    canon = build_canonical_transactions(k5, expense, led).set_index("canonical_transaction_id")

    # Wording fix: expense_report_verified replaces receipt_verified.
    assert "expense_report_verified" in canon.columns
    assert "receipt_verified" not in canon.columns

    # Plain K5 row: posting basis, no receipt date.
    k5_3 = canon.loc["k5_3"]
    assert k5_3["canonical_date_basis"] == "k5_posting_date"
    assert str(k5_3["posting_date"]) == "2023-05-01"
    assert pd.isna(k5_3["receipt_date"])
    assert bool(k5_3["expense_report_verified"]) is False
    assert k5_3["date_source"] == "k5_posting"

    # Exact-enriched row preserves BOTH dates (does not overwrite posting).
    k5_2 = canon.loc["k5_2"]
    assert str(k5_2["posting_date"]) == "2023-12-31"      # K5 bank posting preserved
    assert str(k5_2["receipt_date"]) == "2023-08-28"      # purchase date from report
    assert str(k5_2["canonical_event_date"]) == "2023-08-28"
    assert k5_2["canonical_date_basis"] == "expense_receipt_date"
    assert k5_2["vendor_source"] == "expense_report"

    # Appended extract-unique row: receipt date, no posting, crosswalk property.
    new = canon[canon.primary_source == "k5_expense_report"].iloc[0]
    assert pd.isna(new["posting_date"])
    assert new["canonical_date_basis"] == "expense_receipt_date"
    assert new["property_source"] == "crosswalk"
    assert new["amount_source"] == "expense_report"


# --------------------------------------------------------------------------- #
# Real-data integration (skip if gitignored processed files absent)
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not (os.path.exists(K5_REAL) and os.path.exists(EXP_REAL)),
                    reason="processed K5/expense data not present")
def test_real_reconciliation_dedups_englewood_and_balances():
    k5 = pd.read_csv(K5_REAL, dtype={"zip_code": "string"})
    expense = pd.read_csv(EXP_REAL, dtype={"zip_code": "string", "property_id": "string"})
    cw = pd.read_csv(CW_REAL, dtype={"property_id": "string"})
    led = build_reconciliation_ledger(k5, expense, cw)

    assert len(led) == len(expense)  # every expense row once
    assert round(led["expense_amount_cents"].sum() / 100, 2) == 18525.16
    # The $5,500 Aqua-Pro well is an exact existing match, not new.
    well = led[led.source_expense_row_id == "R00f1IGpLU0y-003"].iloc[0]
    assert well["match_status"] == "exact_existing"
    assert pd.notna(well["matched_k5_transaction_id"])
    # sarasota (unresolved alias) -> unresolved.
    sara = led[led.expense_property_alias == "sarasota"]
    assert (sara["match_status"] == "unresolved").all()
    # Shamrock contributes only the two category aggregates.
    assert (led[led.expense_property_alias == "shamrock"]["match_status"]
            == STATUS_AGGREGATE).all()

    canon = build_canonical_transactions(k5, expense, led)
    n_new = int((led.match_status == STATUS_NEW).sum())
    assert len(canon) == len(k5) + n_new
    assert canon["canonical_transaction_id"].is_unique
    # No exact match double-counted: matched K5 ids are unique.
    exact = led[led.match_status == STATUS_EXACT]
    assert exact["matched_k5_transaction_id"].is_unique


# --------------------------------------------------------------------------- #
# Sanitized fixtures reproducing the real scenarios (always run in CI)
# --------------------------------------------------------------------------- #
def _load_fixtures():
    k5 = pd.read_csv(os.path.join(FIXTURES, "k5_sample.csv"), dtype={"zip_code": "string"})
    expense = pd.read_csv(os.path.join(FIXTURES, "expense_sample.csv"),
                          dtype={"zip_code": "string", "property_id": "string"})
    cw = pd.read_csv(os.path.join(FIXTURES, "crosswalk_sample.csv"), dtype={"property_id": "string"})
    return k5, expense, cw


def test_fixture_englewood_fingerprint_resolves_to_exact():
    led = build_reconciliation_ledger(*_load_fixtures()).set_index("source_expense_row_id")
    # All three Englewood items (incl. the $5,500 well) are exact via report fingerprint.
    for rid in ["RENG-001", "RENG-002", "RENG-003"]:
        assert led.loc[rid, "match_status"] == STATUS_EXACT
    assert led.loc["RENG-003", "match_method"] == "report_fingerprint"
    assert led.loc["RENG-003", "matched_k5_transaction_id"] == "k5_eng_well"


def test_fixture_palm_creek_one_day_difference_is_exact_by_date():
    led = build_reconciliation_ledger(*_load_fixtures()).set_index("source_expense_row_id")
    row = led.loc["RPALM-001"]
    assert row["match_status"] == STATUS_EXACT
    assert row["match_method"] == "exact_property_amount_date"
    assert row["date_difference_days"] == 1


def test_fixture_piedmont_coincidental_amount_is_probable():
    led = build_reconciliation_ledger(*_load_fixtures()).set_index("source_expense_row_id")
    row = led.loc["RPIED-001"]
    # 2022 expense matching a 2023 K5 Lowe's amount only -> probable, withheld for review.
    assert row["match_status"] == STATUS_PROBABLE
    assert bool(row["review_required"]) is True
    assert bool(row["line_item_truth_eligible"]) is False


def test_fixture_shamrock_aggregate_is_aggregate_only():
    led = build_reconciliation_ledger(*_load_fixtures()).set_index("source_expense_row_id")
    row = led.loc["RSHAM-cat-01"]
    assert row["match_status"] == STATUS_AGGREGATE
    assert bool(row["line_item_truth_eligible"]) is False


def test_fixture_canonical_dedup_dates_preserved():
    k5, expense, cw = _load_fixtures()
    led = build_reconciliation_ledger(k5, expense, cw)
    canon = build_canonical_transactions(k5, expense, led)
    # 5 K5 rows + only the genuinely-new rows appended (none here: all are exact/
    # probable/aggregate), so canonical == K5 base (no double-count).
    n_new = int((led.match_status == STATUS_NEW).sum())
    assert len(canon) == len(k5) + n_new
    well = canon.set_index("canonical_transaction_id").loc["k5_eng_well"]
    assert str(well["posting_date"]) == "2023-12-31"     # preserved
    assert str(well["receipt_date"]) == "2023-08-28"     # added from report
    assert bool(well["expense_report_verified"]) is True
