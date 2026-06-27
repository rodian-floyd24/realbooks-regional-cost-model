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
    assert counts["R1-1"] == "exact_existing"          # date corroborated (±2d)
    # Fingerprint alone no longer promotes (finding #2): both held for review.
    assert counts["R1-2"] == STATUS_PROBABLE           # $5,500, fingerprint-only
    assert counts["R1-3"] == STATUS_PROBABLE           # $77 ~a year apart, fingerprint-only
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
    # Only the date-corroborated $100 match is exact now (finding #2).
    assert set(exact["matched_k5_transaction_id"]) == {"k5_1"}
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
    # Only the date-corroborated exact match enriches in place (finding #2).
    enriched = canon[canon.reconciliation_status == "enriched_by_expense"]
    assert set(enriched["canonical_transaction_id"]) == {"k5_1"}
    # The $5,500 placeholder-vendor K5 row is now a fingerprint-only PROBABLE
    # match: held for review and NOT auto-enriched from the report.
    k5_2 = canon[canon.canonical_transaction_id == "k5_2"].iloc[0]
    assert bool(k5_2["vendor_enriched_from_expense_report"]) is False
    assert pd.isna(k5_2["enriched_vendor"])
    assert k5_2["reconciliation_status"] == "k5_only"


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

    # Exact-enriched row preserves BOTH dates (does not overwrite posting). k5_1 is
    # the date-corroborated $100 match; R1-1 carries receipt date 2023-03-12.
    k5_1 = canon.loc["k5_1"]
    assert str(k5_1["posting_date"]) == "2023-03-10"      # K5 bank posting preserved
    assert str(k5_1["receipt_date"]) == "2023-03-12"      # purchase date from report
    assert str(k5_1["canonical_event_date"]) == "2023-03-12"
    assert k5_1["canonical_date_basis"] == "expense_receipt_date"
    # k5_1's vendor was already known (not a placeholder), so it is not overwritten.
    assert k5_1["vendor_source"] == "k5"

    # The fingerprint-only $5,500 match is probable: k5_2 stays K5-only, posting
    # date preserved, no receipt date borrowed from the report (finding #2).
    k5_2 = canon.loc["k5_2"]
    assert str(k5_2["posting_date"]) == "2023-12-31"
    assert pd.isna(k5_2["receipt_date"])
    assert k5_2["canonical_date_basis"] == "k5_posting_date"
    assert bool(k5_2["expense_report_verified"]) is False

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
    # The $5,500 Aqua-Pro well matches a K5 row on property+amount only via the
    # report fingerprint (no independent date/vendor), so it is probable -- held for
    # review, not auto-absorbed (finding #2).
    well = led[led.source_expense_row_id == "R00f1IGpLU0y-003"].iloc[0]
    assert well["match_status"] == STATUS_PROBABLE
    assert pd.notna(well["matched_k5_transaction_id"])
    assert bool(well["review_required"]) is True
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


def test_fixture_englewood_fingerprint_is_probable_not_exact():
    led = build_reconciliation_ledger(*_load_fixtures()).set_index("source_expense_row_id")
    # The Englewood items match on property+amount only (K5 vendors are placeholders
    # and the dates disagree by 70-125 days), so the report fingerprint alone leaves
    # them probable and held for review -- never exact (finding #2).
    for rid in ["RENG-001", "RENG-002", "RENG-003"]:
        assert led.loc[rid, "match_status"] == STATUS_PROBABLE
        assert bool(led.loc[rid, "review_required"]) is True
    assert led.loc["RENG-003", "match_method"] == "property_amount_fingerprint"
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
    canon = build_canonical_transactions(k5, expense, led).set_index("canonical_transaction_id")
    # 5 K5 rows + only the genuinely-new rows appended (none here), so canonical ==
    # K5 base (no double-count).
    n_new = int((led.match_status == STATUS_NEW).sum())
    assert len(canon) == len(k5) + n_new

    # Palm Creek is the only independently corroborated match (date diff 1 day), so
    # it -- not the fingerprint-only well -- is the row enriched in place.
    palm = canon.loc["k5_palm"]
    assert str(palm["posting_date"]) == "2023-02-10"     # K5 posting preserved
    assert str(palm["receipt_date"]) == "2023-02-09"     # added from report
    assert bool(palm["expense_report_verified"]) is True

    # The $5,500 well is fingerprint-only -> probable -> NOT enriched (finding #2).
    well = canon.loc["k5_eng_well"]
    assert str(well["posting_date"]) == "2023-12-31"     # preserved
    assert pd.isna(well["receipt_date"])                 # no receipt borrowed
    assert bool(well["expense_report_verified"]) is False
