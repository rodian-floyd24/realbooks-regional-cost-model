"""Unit tests for the additive ZIP -> zone vocabulary design study.

All fixtures are synthetic and test-only. These tests never read the real K5
data, never change existing zone mappings, and never promote a zone.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.evaluation import statistical_validation as sv
from realbooks_cost_model.geo import zone_design as zd
from realbooks_cost_model.geo.zones import (
    STATIC_ZIP_TO_ZONE,
    assign_regional_cost_zone,
    assign_zip_to_initial_zone,
    get_initial_sarasota_zones,
)

# The 7 ZIPs actually present in the cleaned K5 dataset (documented, not read here).
K5_DATA_ZIPS = {"33952", "34223", "34224", "34232", "34243", "34275", "34293"}


def _toy_df() -> pd.DataFrame:
    rows = []
    plan = [("34232", "paint", 60), ("34243", "paint", 240), ("34293", "paint", 120),
            ("34275", "roof", 5000), ("34223", "roof", 4800)]
    for zip_code, category, base in plan:
        for i in range(30):
            rows.append((category, zip_code, "Sarasota", "FL", base + i))
    return pd.DataFrame(rows, columns=["service_category", "zip_code", "county", "state", "amount"])


# ---------------------------------------------------------------------------
# Candidate assignment correctness (reusing existing functions)
# ---------------------------------------------------------------------------
def test_candidate_a_reuses_provisional_four_zone():
    assert zd.assign_candidate_a_zone("34232") == assign_zip_to_initial_zone("34232")
    assert zd.assign_candidate_a_zone("34232") == "SRQ_CENTRAL_LWR_ADJACENT"
    assert zd.assign_candidate_a_zone("00000") is None


def test_candidate_b_reuses_static_vocabulary():
    assert zd.assign_candidate_b_zone("34232") == "SRQ_CENTRAL_LWR_ADJACENT"
    # county fallback when ZIP not in the static table
    assert zd.assign_candidate_b_zone("34999", county="Sarasota", state="FL") == "SARASOTA_COUNTY_GENERAL"
    # UNKNOWN collapses to None
    assert zd.assign_candidate_b_zone("34999", county=None, state=None) is None


def test_candidate_c_revised_market_known_zips():
    assert zd.assign_candidate_c_zone("34232") == "C_CENTRAL_SARASOTA"
    assert zd.assign_candidate_c_zone("34243") == "C_LAKEWOOD_RANCH_ADJACENT"  # split from central
    assert zd.assign_candidate_c_zone("34275") == "C_OSPREY_NOKOMIS"           # split from Venice
    assert zd.assign_candidate_c_zone("34293") == "C_VENICE"
    assert zd.assign_candidate_c_zone("33952") == "C_CHARLOTTE_PORT_CHARLOTTE"
    assert zd.assign_candidate_c_zone("99999") is None  # unknown ZIP not invented


def test_candidate_c_uses_only_known_repo_zips():
    known = set(K5_DATA_ZIPS) | set(STATIC_ZIP_TO_ZONE)
    for zone in get_initial_sarasota_zones():
        known |= set(zone.included_zip_codes)
    assert set(zd.REVISED_MARKET_ZONE_CANDIDATE).issubset(known), \
        "Candidate C must only use ZIPs already known to the repo data/zone tables."
    # all 7 K5 ZIPs receive a Candidate C zone
    for zip_code in K5_DATA_ZIPS:
        assert zd.assign_candidate_c_zone(zip_code) is not None


# ---------------------------------------------------------------------------
# Candidate D (experimental diagnostic clusters)
# ---------------------------------------------------------------------------
def test_candidate_d_diagnostic_clusters_label_zips():
    features = zd.build_zip_summary_features(_toy_df())
    clusters = zd.assign_diagnostic_clusters(features, n_clusters=3)
    assert clusters  # non-empty mapping
    assert all(label.startswith("DIAG_CLUSTER_") for label in clusters.values())
    assert set(clusters).issubset(set(_toy_df()["zip_code"].astype(str)))


# ---------------------------------------------------------------------------
# attach_candidate_zone
# ---------------------------------------------------------------------------
def test_attach_candidate_zone_shapes_and_unassigned_na():
    df = _toy_df().copy()
    df.loc[len(df)] = ["paint", "99999", "Nowhere", "ZZ", 100]  # unknown ZIP
    series = zd.attach_candidate_zone(df, zd.CANDIDATE_C)
    assert len(series) == len(df)
    assert pd.isna(series.iloc[-1])  # unknown ZIP -> NA


# ---------------------------------------------------------------------------
# Evaluation determinism + structure
# ---------------------------------------------------------------------------
def test_evaluate_zone_candidate_is_deterministic():
    config = sv.ValidationConfig(n_splits=6, test_size=0.25, seed=42, n_bootstrap=80)
    r1 = zd.evaluate_zone_candidate(_toy_df(), zd.CANDIDATE_C, config)
    r2 = zd.evaluate_zone_candidate(_toy_df(), zd.CANDIDATE_C, config)
    mae1 = r1.overall.set_index("model_name")["mae"]
    mae2 = r2.overall.set_index("model_name")["mae"]
    assert mae1.round(6).equals(mae2.round(6))
    # baseline model is present and zone models compared against it
    assert zd.MODEL_BASELINE in set(r1.overall["model_name"])
    assert zd.MODEL_ZONE in set(r1.overall["model_name"])
    assert zd.MODEL_ZONE_CRED in set(r1.overall["model_name"])


def test_compare_candidates_runs_all():
    config = sv.ValidationConfig(n_splits=4, test_size=0.25, seed=42, n_bootstrap=50)
    results = zd.compare_candidates(_toy_df(), config)
    assert {zd.CANDIDATE_A, zd.CANDIDATE_B, zd.CANDIDATE_C}.issubset(set(results))


# ---------------------------------------------------------------------------
# Conservative status rule
# ---------------------------------------------------------------------------
def test_classify_zone_status_is_conservative_and_never_validated():
    assert zd.classify_zone_status(10, 5, 8.0, 90.0, 2.0) == zd.STATUS_INSUFFICIENT       # too few obs/support
    assert zd.classify_zone_status(100, 40, -3.0, 90.0, 2.0) == zd.STATUS_UNDERPERFORMS    # negative improvement
    assert zd.classify_zone_status(100, 40, 2.0, 90.0, 2.0) == zd.STATUS_PROVISIONAL       # below 5% threshold
    promising = zd.classify_zone_status(100, 40, 8.0, 85.0, 2.0)
    assert promising == zd.STATUS_PROMISING
    for n, s, imp, pct, ci in [(10, 5, 8, 90, 2), (100, 40, -3, 90, 2), (100, 40, 8, 85, 2)]:
        assert zd.classify_zone_status(n, s, imp, pct, ci) != "validated"


# ---------------------------------------------------------------------------
# Report generation + demo-safe language
# ---------------------------------------------------------------------------
def test_run_and_write_zone_study_generates_reports(tmp_path):
    csv_path = tmp_path / "syn_transactions.csv"
    _toy_df().to_csv(csv_path, index=False)
    out_dir = tmp_path / "reports"
    config = sv.ValidationConfig(n_splits=6, test_size=0.25, seed=42, n_bootstrap=80)
    paths = zd.run_and_write_zone_study(csv_path, config, out_dir, include_diagnostic=True, run_command="pytest")

    for key in ("summary", "metrics", "by_category", "by_zone", "support_counts"):
        assert paths[key].exists(), f"missing report: {key}"

    summary = paths["summary"].read_text().lower()
    assert "provisional" in summary
    assert "validated zones" not in summary
    assert "production-ready" not in summary
    # support diagnostics carry a sparsity flag
    support = pd.read_csv(paths["support_counts"])
    assert "sparsity_flag" in support.columns


# ---------------------------------------------------------------------------
# Hard constraint: existing zone mappings are untouched
# ---------------------------------------------------------------------------
def test_existing_zone_mappings_unchanged():
    assert assign_regional_cost_zone("34232").regional_cost_zone == "SRQ_CENTRAL_LWR_ADJACENT"
    assert assign_regional_cost_zone("34236-1234").regional_cost_zone == "SRQ_COASTAL_CORE"
    assert assign_zip_to_initial_zone("34239") == "SRQ_CENTRAL_LWR_ADJACENT"
    assert assign_zip_to_initial_zone("34242") == "SRQ_COASTAL_PREMIUM_BARRIER"
