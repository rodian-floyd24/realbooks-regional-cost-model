"""Service-taxonomy refinement of the broad accounting categories."""
import os

import pandas as pd
import pytest

from realbooks_cost_model.estimation.build import build_estimator_from_canonical
from realbooks_cost_model.estimation.contracts import EstimateRequest
from realbooks_cost_model.taxonomy import (
    BROAD_CATEGORIES,
    classify_job_size,
    classify_trade,
    infer_labor_material,
    refine_service,
    refine_transactions,
)

REPO = os.path.dirname(os.path.dirname(__file__))
REAL_CANONICAL = os.path.join(REPO, "data", "processed", "k5_canonical_transactions.csv")


# --------------------------------------------------------------------------- #
# Dimension classifiers
# --------------------------------------------------------------------------- #
def test_classify_trade_from_subcategory_then_vendor():
    assert classify_trade(subcategory="flooring_materials") == "flooring"
    assert classify_trade(subcategory="roofing") == "roofing"
    assert classify_trade(vendor="vendor_floor_and_decor") == "flooring"
    assert classify_trade(subcategory="general_materials") == "general"  # no trade signal


def test_infer_labor_material():
    assert infer_labor_material("repairs_maintenance", "general_materials", "vendor_lowes") == "material"
    assert infer_labor_material("contractor_labor", "general_contractor", "vendor_jose_perez") == "labor"
    assert infer_labor_material("repairs_maintenance", None, None) == "material"   # category default
    assert infer_labor_material("contractor_labor", None, None) == "labor"        # category default
    assert infer_labor_material("utilities", None, None) == "labor_and_material"  # neutral default


def test_classify_job_size_bands():
    assert classify_job_size(50) == "small"
    assert classify_job_size(800) == "medium"
    assert classify_job_size(5000) == "large"
    assert classify_job_size(None) is None
    assert classify_job_size(0) is None


# --------------------------------------------------------------------------- #
# refine_service
# --------------------------------------------------------------------------- #
def test_refine_broad_category_splits_into_trade_and_material():
    r = refine_service("repairs_maintenance", subcategory="flooring_materials",
                       vendor="vendor_floor_and_decor", amount=300)
    assert r["service_type"] == "flooring_material"
    assert r["trade"] == "flooring" and r["labor_or_material"] == "material"
    assert r["job_size"] == "medium" and r["refined"] is True


def test_refine_contractor_labor_defaults_to_labor():
    r = refine_service("contractor_labor", subcategory="roofing", vendor="vendor_marcal_construction", amount=4000)
    assert r["service_type"] == "roofing_labor"
    assert r["labor_or_material"] == "labor" and r["job_size"] == "large"


def test_non_broad_category_passes_through_unchanged():
    r = refine_service("landscaping", subcategory=None, vendor="vendor_x", amount=120)
    assert r["service_type"] == "landscaping" and r["refined"] is False
    assert "landscaping" not in BROAD_CATEGORIES  # guard the assumption


def test_refine_transactions_adds_columns_and_is_deterministic():
    df = pd.DataFrame([
        {"category": "repairs_maintenance", "subcategory": "general_materials",
         "vendor": "vendor_lowes", "amount": 40},
        {"category": "contractor_labor", "subcategory": "handyman",
         "vendor": "vendor_luis_orbea", "amount": 1500},
        {"category": "landscaping", "subcategory": None, "vendor": None, "amount": 90},
    ])
    out = refine_transactions(df)
    assert {"service_type", "trade", "labor_or_material", "job_size", "refined"} <= set(out.columns)
    assert out.loc[0, "service_type"] == "general_material"
    assert out.loc[1, "service_type"] == "general_labor"
    assert out.loc[2, "service_type"] == "landscaping"
    assert refine_transactions(df).equals(out)  # deterministic


# --------------------------------------------------------------------------- #
# End-to-end: refined estimator on real data
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not os.path.exists(REAL_CANONICAL),
                    reason="canonical dataset not present (run reconciliation first)")
def test_refined_build_splits_broad_categories_on_real_data():
    refined = build_estimator_from_canonical(REAL_CANONICAL, refine_categories=True)
    cats = set(refined._df["category"])
    # The broad categories are gone, replaced by finer service types.
    assert "repairs_maintenance" not in cats and "contractor_labor" not in cats
    assert any(c.endswith("_material") for c in cats)
    assert any(c.endswith("_labor") for c in cats)
    # And an estimate still resolves against a refined cohort.
    it = refined.estimate_item(EstimateRequest(category="general_material", zip_code="34293"))
    assert it.central_estimate > 0
