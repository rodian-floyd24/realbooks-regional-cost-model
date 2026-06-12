"""Unit tests for the additive category-refinement analysis (synthetic only).

These fixtures never read the real K5 data, never change estimator/resolver/zone
behavior, and never promote a category or zone.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.analysis import category_refinement as cr
from realbooks_cost_model.evaluation import statistical_validation as sv
from realbooks_cost_model.geo import zone_design as zd


def _toy_df() -> pd.DataFrame:
    rows = []
    plan = [
        ("repairs_maintenance", "general_materials", "34232", 100),
        ("repairs_maintenance", "flooring_materials", "34243", 800),
        ("contractor_labor", "general_contractor", "34293", 2000),
        ("contractor_labor", "handyman", "34275", 600),
        ("landscaping", "lawn_service", "34232", 120),
    ]
    for category, sub, zip_code, base in plan:
        for i in range(34):
            rows.append((category, sub, zip_code, "Sarasota", "FL", base + i))
    return pd.DataFrame(rows, columns=["service_category", "sub_category", "zip_code", "county", "state", "amount"])


# 1. Broad categories identified
def test_identify_broad_categories():
    df = _toy_df()
    broad = cr.identify_broad_categories(df, min_count=60)
    assert "repairs_maintenance" in broad  # 68 rows
    assert "contractor_labor" in broad      # 68 rows
    assert "landscaping" not in broad        # 34 rows < 60


# 2. Existing subcategories summarized
def test_summarize_existing_subcategories():
    summary = cr.summarize_existing_subcategories(_toy_df())
    rm = summary[summary["service_category"] == "repairs_maintenance"]
    assert set(rm["sub_category"]) == {"general_materials", "flooring_materials"}
    assert (rm["n"] == 34).all()
    assert np.isclose(rm["share_of_category"].sum(), 100.0, atol=0.5)


# 3. Refined labels deterministic + correct
def test_refined_labels_deterministic_and_mapped():
    df = _toy_df()
    a = cr.propose_refined_category_labels(df, min_support=30)
    b = cr.propose_refined_category_labels(df, min_support=30)
    assert a.equals(b)
    labels = set(a.unique())
    assert "repairs_general_materials" in labels
    assert "repairs_flooring_materials" in labels
    assert "labor_general_contractor" in labels
    assert "labor_handyman" in labels
    assert "landscaping" in labels  # no usable sub-signal -> unchanged


# 3b. LEAKAGE GUARD: refined labels must not depend on amount (the target)
def test_refined_labels_independent_of_amount():
    df = _toy_df()
    base = cr.propose_refined_category_labels(df, min_support=30)
    shuffled = df.copy()
    rng = np.random.RandomState(0)
    shuffled["amount"] = rng.permutation(shuffled["amount"].to_numpy())
    after = cr.propose_refined_category_labels(shuffled, min_support=30)
    assert base.equals(after)


# 4. Unknown/missing fields fall back safely
def test_missing_subcategory_falls_back_safely():
    df = _toy_df()
    df.loc[len(df)] = ["repairs_maintenance", np.nan, "34232", "Sarasota", "FL", 150]
    labels = cr.propose_refined_category_labels(df, min_support=30)
    # the lone missing-sub row collapses to a supported label or the broad category — never crashes
    assert labels.iloc[-1] in {"repairs_other", "repairs_maintenance", "repairs_general_materials"}
    scoped = cr.infer_scope_features(df)
    assert scoped["labor_vs_materials"].isin({"labor", "materials", cr.UNKNOWN}).all()


# 6. Job-scope features use controlled labels
def test_scope_features_use_controlled_labels():
    scoped = cr.infer_scope_features(_toy_df())
    assert scoped["labor_vs_materials"].isin({"labor", "materials", cr.UNKNOWN}).all()
    assert scoped["trade_type"].isin(
        {"roofing", "electrical", "hvac", "plumbing", "painting", "landscaping",
         "flooring", "kitchen_bath", "general", "materials", cr.UNKNOWN}).all()
    assert scoped["emergency_or_standard"].eq(cr.UNKNOWN).all()  # no signal in K5 2023


# 7. ZIP support buckets
def test_support_gap_buckets():
    assert cr.support_gap_bucket(3) == "unusable(n<5)"
    assert cr.support_gap_bucket(7) == "very_weak(5-9)"
    assert cr.support_gap_bucket(15) == "weak_exploratory(10-24)"
    assert cr.support_gap_bucket(30) == "usable_caution(25-49)"
    assert cr.support_gap_bucket(80) == "stronger(50+)"


# 8. Evaluation runs deterministically
def test_evaluate_refined_baseline_is_deterministic():
    config = sv.ValidationConfig(n_splits=6, test_size=0.25, seed=42, n_bootstrap=80)
    r1 = cr.compare_original_vs_refined_baseline(_toy_df(), config)
    r2 = cr.compare_original_vs_refined_baseline(_toy_df(), config)
    m1 = r1.overall.set_index("model_name")["mae"].round(6)
    m2 = r2.overall.set_index("model_name")["mae"].round(6)
    assert m1.equals(m2)
    # with cost driven by refined label, refined should not be worse than original here
    refined_mae = r1.overall.loc[r1.overall["model_name"] == cr.MODEL_REFINED, "mae"].iloc[0]
    orig_mae = r1.overall.loc[r1.overall["model_name"] == cr.MODEL_ORIGINAL, "mae"].iloc[0]
    assert refined_mae <= orig_mae + 1e-6


# 5 + 9. Reports generated to tmp_path; no raw private columns exported
def test_reports_generated_and_no_private_columns(tmp_path):
    df = _toy_df()
    df["notes"] = "[REDACTED_FOR_PRIVACY]"
    df["vendor_id"] = "vendor_secret"
    df["property_id"] = "prop_secret"
    config = sv.ValidationConfig(n_splits=6, test_size=0.25, seed=42, n_bootstrap=80)
    result = cr.compare_original_vs_refined_baseline(df, config)

    csv_paths = cr.write_category_refinement_csvs(result, tmp_path)
    cr.write_job_scope_feature_dictionary(cr.infer_scope_features(df), tmp_path)
    gap = cr.zip_support_gap_table(cr.attach_refined_category(df))
    cr.write_zip_support_gap_reports(gap, tmp_path)
    summary = cr.write_category_refinement_summary(
        result, cr.summarize_category_heterogeneity(df), cr.summarize_existing_subcategories(df),
        cr.identify_broad_categories(df, min_count=60), tmp_path, config)

    for name in ("category_refinement_metrics.csv", "category_refinement_by_category.csv",
                 "category_refinement_residuals.csv", "job_scope_feature_dictionary.md",
                 "zip_support_gap_analysis.md", "zip_support_gap_analysis.csv"):
        assert (tmp_path / name).exists(), f"missing {name}"
    assert summary.exists()

    residuals = pd.read_csv(tmp_path / "category_refinement_residuals.csv")
    for forbidden in ("notes", "vendor", "property_id", "observation_id", "address", "customer", "invoice"):
        assert not any(forbidden in c.lower() for c in residuals.columns), f"private column leaked: {forbidden}"

    text = (tmp_path / "category_refinement_summary.md").read_text().lower()
    assert "redacted_for_privacy" not in text
    assert "vendor_secret" not in text


# 10. Candidate C remains experimental / non-canonical
def test_candidate_c_remains_non_canonical_and_additive():
    df = _toy_df()
    before_zone = df.copy()
    refined = cr.attach_refined_category(df)
    # additive: refined is a new column; original frame content is unchanged
    assert "refined_service_category" in refined.columns
    pd.testing.assert_frame_equal(df, before_zone)  # input not mutated
    # Candidate C exists but is documented experimental / non-canonical
    assert zd.CANDIDATE_C == "C_revised_market"
    assert "experimental" in zd.__doc__.lower()
    assert "not canonical" in zd.__doc__.lower() or "non-canonical" in zd.__doc__.lower()
