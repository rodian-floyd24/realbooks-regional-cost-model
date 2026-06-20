"""Receipt-triage classification, firewall, PII, and attribution tests.

All fixtures are synthetic — no xlsx/PDF I/O — so the proofs are deterministic
and environment-independent.
"""

from __future__ import annotations

import pandas as pd
import pytest

from realbooks_cost_model.ingestion import classification as cls
from realbooks_cost_model.ingestion import cost_guide
from realbooks_cost_model.ingestion import pii
from realbooks_cost_model.ingestion import provenance as prov
from realbooks_cost_model.ingestion import receipt_triage as rt
from realbooks_cost_model.ingestion.schema import AUDIT_COLUMNS

RULES = cls.TriageRules()


def _classify(**kw):
    return cls.classify(cls.RawExpenseEntry(**kw), RULES)


# --------------------------------------------------------------------------- #
# exclude: meals / IT / pet / auto
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "merchant,category,skus",
    [
        ("Starbucks", "Meals & Entertainment", ("latte",)),
        ("Dunkin", "Meals & Entertainment", ("coffee", "donut")),
        ("NAPA Auto Parts", "Auto", ("motor oil",)),
        # IT gear mis-categorized as Office Supplies must STILL exclude:
        ("Amazon", "Office Supplies", ("eero mesh wifi 3-pack",)),
        ("Comcast", "Office Supplies", ("xFi Pod",)),
        ("Amazon", "Supplies", ("dog food 40lb",)),
        ("Chewy", "Supplies", ("dog carrier",)),
    ],
)
def test_non_rehab_lines_are_excluded(merchant, category, skus):
    result = _classify(merchant=merchant, raw_category=category, line_item_skus=skus, amount=25.0)
    assert result.rehab_relevance == cls.REHAB_NON
    assert result.triage == prov.Triage.EXCLUDE.value


# --------------------------------------------------------------------------- #
# needs_manual_review: mixed order, return, failed service, cash, tools, illegible
# --------------------------------------------------------------------------- #
def test_mixed_order_routes_to_manual_review():
    result = _classify(
        merchant="Amazon", raw_category="Supplies", amount=180.0,
        line_item_skus=("Moen kitchen faucet", "dog food 40lb"),
    )
    assert result.triage == prov.Triage.NEEDS_MANUAL_REVIEW.value
    assert result.contamination_flag
    assert "mixed order" in result.contamination_reason


def test_explicit_mixed_flag_routes_to_manual_review():
    result = _classify(merchant="Amazon", raw_category="Supplies", amount=99.0, looks_mixed_order=True)
    assert result.triage == prov.Triage.NEEDS_MANUAL_REVIEW.value


def test_return_is_flagged_and_not_netted_out():
    result = _classify(merchant="Lowe's", raw_category="Repairs & Maintenance", amount=-11.51)
    assert result.is_return is True
    assert result.triage == prov.Triage.NEEDS_MANUAL_REVIEW.value
    assert "return" in result.contamination_reason


def test_failed_service_routes_to_manual_review():
    result = _classify(
        merchant="SOS Septic", raw_category="Professional Services", amount=295.0,
        notes="could not unclog, recommend a plumber",
    )
    assert result.triage == prov.Triage.NEEDS_MANUAL_REVIEW.value
    assert "no value" in result.contamination_reason or "could not" in result.contamination_reason.lower() or "service" in result.contamination_reason


def test_cash_no_receipt_lowers_evidence_to_manual_review():
    result = _classify(merchant="The Home Depot", raw_category="Supplies", amount=60.0,
                       receipt_present=False, line_item_skus=("caulk",))
    assert result.triage == prov.Triage.NEEDS_MANUAL_REVIEW.value
    assert result.evidence_type == "observed_cash_no_receipt"


def test_durable_tool_kept_distinct_and_reviewed():
    result = _classify(merchant="The Home Depot", raw_category="Supplies", amount=120.0,
                       line_item_skus=("Bosch laser level",))
    assert result.rehab_relevance == cls.REHAB_TOOL
    assert result.triage == prov.Triage.NEEDS_MANUAL_REVIEW.value


def test_illegible_amount_never_fabricated():
    result = _classify(merchant="Lowe's", raw_category="Repairs & Maintenance",
                       amount=None, amount_legible=False, line_item_skus=("tile",))
    assert result.triage == prov.Triage.NEEDS_MANUAL_REVIEW.value
    assert result.ocr_warning is True


# --------------------------------------------------------------------------- #
# ocr_warning on SmartScan mismatch
# --------------------------------------------------------------------------- #
def test_smartscan_mismatch_sets_ocr_warning():
    result = _classify(merchant="Lowe's", raw_category="Repairs & Maintenance", amount=200.0,
                       smartscan_mismatch=True, line_item_skus=("vanity",))
    assert result.ocr_warning is True
    assert result.triage == prov.Triage.NEEDS_MANUAL_REVIEW.value


# --------------------------------------------------------------------------- #
# clean rehab cost reaches usable_rehab_cost
# --------------------------------------------------------------------------- #
def test_clean_material_reaches_usable_rehab_cost():
    result = _classify(merchant="Lowe's", raw_category="Repairs & Maintenance",
                       amount=240.0, line_item_skus=("kitchen faucet", "shower valve"))
    assert result.rehab_relevance == cls.REHAB_MATERIAL
    assert result.normalized_cost_category == "repairs_maintenance"
    assert result.triage == prov.Triage.USABLE_REHAB_COST.value


def test_clean_professional_service_reaches_usable_rehab_cost():
    result = _classify(merchant="ABC Plumbing", raw_category="Professional Services", amount=782.0)
    assert result.rehab_relevance == cls.REHAB_PROFESSIONAL
    assert result.triage == prov.Triage.USABLE_REHAB_COST.value


def test_unmapped_category_defaults_to_manual_review():
    result = _classify(merchant="Some Vendor", raw_category="Miscellaneous",
                       amount=100.0, line_item_skus=("grout",))
    assert result.normalized_cost_category is None
    assert result.triage == prov.Triage.NEEDS_MANUAL_REVIEW.value


# --------------------------------------------------------------------------- #
# vendor dedup
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Lowe's Home Centers LLC", "Lowe's"),
        ("Love's Home Centers", "Lowe's"),          # OCR error
        ("LOWES", "Lowe's"),
        ("S.O.S. SEPTIC, Inc.", "SOS Septic"),
        ("homedepot.com", "The Home Depot"),
        ("AMZN Mktp US*2Y4AB", "Amazon"),
    ],
)
def test_vendor_alias_dedup(raw, expected):
    assert cls.normalize_vendor(raw, RULES) == expected


# --------------------------------------------------------------------------- #
# project ZIP attribution uses shipping, never billing
# --------------------------------------------------------------------------- #
def test_attribution_prefers_shipping_over_billing():
    z, source = rt.resolve_project_zip(
        shipping_zip_candidates=["34239"], property_label="Sarasota",
    )
    assert z == "34239" and source == "shipping_address"


def test_attribution_filters_out_billing_zip():
    # Only the constant billing ZIP is present → must NOT attribute it.
    z, source = rt.resolve_project_zip(
        shipping_zip_candidates=[rt.BILLING_ADDRESS_ZIP], property_label="400 Maraviya",
    )
    assert z is None and source == "unknown"


def test_attribution_falls_back_to_property_label_map():
    z, source = rt.resolve_project_zip(
        shipping_zip_candidates=[], property_label="1327 Piedmont",
        property_zip_map={"1327 Piedmont": "34292"},
    )
    assert z == "34292" and source == "property_label"


# --------------------------------------------------------------------------- #
# end-to-end report triage + provenance + PII
# --------------------------------------------------------------------------- #
def _sample_report() -> rt.ReportExtraction:
    return rt.ReportExtraction(
        source_file="ExpenseReportR00YSarasota.pdf",
        report_name="Sarasota",
        property_label="Sarasota",
        collection_date="2026-05-31",
        project_zip="34239",
        project_zip_source="shipping_address",
        expense_entries=[
            {"merchant_raw": "Lowe's Home Centers LLC", "raw_category": "Repairs & Maintenance",
             "amount_text": "$240.00", "amount_legible": True, "receipt_present": True,
             "line_item_skus": ["kitchen faucet"], "line_date": "2023-03-14",
             "store_zip": "34232", "notes": "Visa ending in 4821 auth code 005512"},
            {"merchant_raw": "Starbucks", "raw_category": "Meals & Entertainment",
             "amount_text": "$8.10", "amount_legible": True, "receipt_present": True,
             "line_item_skus": ["latte"], "line_date": "2023-03-14"},
        ],
    )


def test_triage_report_builds_canonical_rows_with_observed_provenance():
    rows = rt.triage_report(_sample_report(), RULES)
    assert len(rows) == 2
    for row in rows:
        assert set(AUDIT_COLUMNS).issubset(row.keys())
        assert row["source_type"] == prov.SourceType.EXPENSIFY_RECEIPT.value
        assert row["observed_or_benchmark"] == prov.ObservedOrBenchmark.OBSERVED.value
        assert row["transaction_date"]  # receipt date, present
    material, meal = rows
    assert material["triage"] == prov.Triage.USABLE_REHAB_COST.value
    assert material["project_zip"] == "34239" and material["purchase_zip"] == "34232"
    assert meal["triage"] == prov.Triage.EXCLUDE.value


def test_pii_is_stripped_from_output():
    rows = rt.triage_report(_sample_report(), RULES)
    # The notes carried a card last-4 + auth code; it must not survive anywhere.
    pii.assert_no_pii(rows, text_fields=rt.PII_TEXT_FIELDS)
    blob = " ".join(str(v) for row in rows for v in row.values())
    assert "4821" not in blob
    assert "005512" not in blob


# --------------------------------------------------------------------------- #
# benchmark firewall — the centerpiece
# --------------------------------------------------------------------------- #
def _benchmark_frame():
    rows = [
        cost_guide._benchmark_row(
            source_file="cost_to_renovate_by_zip.xlsx", source_name="Cost To Renovate",
            report_name="Cost To Renovate — FL ×0.92", category="Kitchen",
            project_name="Kitchen Faucet Replacement", amount=276.0, collection_date="2026-06-14",
        )
    ]
    observed = rt.triage_report(_sample_report(), RULES)
    return pd.DataFrame(rows + observed, columns=list(AUDIT_COLUMNS))


def test_benchmark_rows_are_benchmark_only_and_never_usable_rehab_cost():
    frame = _benchmark_frame()
    benchmark = frame[frame.apply(prov.is_benchmark, axis=1)]
    assert len(benchmark) == 1
    assert set(benchmark["triage"]) == {prov.Triage.USABLE_BENCHMARK_ONLY.value}
    assert (benchmark["triage"] != prov.Triage.USABLE_REHAB_COST.value).all()
    # validate passes (no breach)
    prov.validate_triage_frame(frame)


def test_benchmark_cannot_enter_zip_validation_path():
    frame = _benchmark_frame()
    eligible = prov.zip_validation_eligible(frame)
    assert not eligible.apply(prov.is_benchmark, axis=1).any()
    # The only ZIP-eligible rows are observed receipt rows with zip precision.
    assert set(eligible["observed_or_benchmark"]) <= {prov.ObservedOrBenchmark.OBSERVED.value}


def test_firewall_raises_if_benchmark_mislabelled_usable_rehab_cost():
    frame = _benchmark_frame()
    frame.loc[frame.apply(prov.is_benchmark, axis=1), "triage"] = prov.Triage.USABLE_REHAB_COST.value
    with pytest.raises(ValueError, match="firewall breach"):
        prov.assert_benchmark_firewall(frame)


def test_firewall_raises_if_benchmark_claims_zip_precision():
    frame = _benchmark_frame()
    frame.loc[frame.apply(prov.is_benchmark, axis=1), "geography_precision"] = prov.GeographyPrecision.ZIP.value
    with pytest.raises(ValueError, match="firewall breach"):
        prov.assert_benchmark_firewall(frame)


def test_observed_cost_pool_excludes_benchmark():
    frame = _benchmark_frame()
    pool = prov.observed_cost_pool(frame)
    assert not pool.apply(prov.is_benchmark, axis=1).any()


# --------------------------------------------------------------------------- #
# benchmark provenance forcing + determinism
# --------------------------------------------------------------------------- #
def test_benchmark_provenance_is_forced_low_state():
    stamp = prov.benchmark_provenance("Cost To Renovate", "2026-06-14")
    assert stamp["source_type"] == "cost_guide"
    assert stamp["cost_role"] == "benchmark"
    assert stamp["confidence_level"] == "low"
    assert stamp["geography_precision"] == "state"
    assert stamp["observed_or_benchmark"] == "benchmark"


def test_triage_is_deterministic_and_idempotent():
    a = rt.triage_report(_sample_report(), RULES)
    b = rt.triage_report(_sample_report(), RULES)
    assert a == b
