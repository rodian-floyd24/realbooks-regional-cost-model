"""Stage 4 LightGBM promotion-gate tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.evaluation import grouped_validation as gv
from realbooks_cost_model.evaluation import stage4_lightgbm_primary as s4

CANONICAL_PROMPT_CSV = Path("outputs/canonical_expenses/transactions.csv")

def _synthetic() -> pd.DataFrame:
    rng = np.random.RandomState(4)
    n = 180
    scopes = rng.choice(["repairs", "hvac", "plumbing"], size=n)
    base = {"repairs": 200.0, "hvac": 1500.0, "plumbing": 600.0}
    properties = [f"prop_{i % 18}" for i in range(n)]
    zips_by_property = {f"prop_{i}": f"342{30 + (i % 5):02d}" for i in range(18)}
    metros = [
        "North Port-Sarasota-Bradenton, FL",
        "Miami-Fort Lauderdale-Pompano Beach, FL",
        "Jacksonville, FL",
        "Tampa-St. Petersburg-Clearwater, FL",
    ]
    return pd.DataFrame(
        {
            "canonical_transaction_id": [f"t{i}" for i in range(n)],
            "amount": [base[s] * rng.lognormal(0, 0.3) for s in scopes],
            "service_category": scopes,
            "source_type": "live_transaction",
            "property_id": properties,
            "vendor_id": [f"vendor_{i % 21}" for i in range(n)],
            "zip_code": [zips_by_property[p] for p in properties],
            "county": "Sarasota",
            "geo_assignment_method": "zip_exact",
            "metro_area": [metros[i % len(metros)] for i in range(n)],
            "property_type": "single_family",
            "canonical_event_date": pd.Timestamp("2023-01-01") + pd.to_timedelta(np.arange(n), unit="D"),
            "transaction_date": pd.Timestamp("2023-01-01") + pd.to_timedelta(np.arange(n), unit="D"),
        }
    )


def _small_config() -> s4.Stage4Config:
    return s4.Stage4Config(
        stage3_config=s4.s3.Stage3Config(n_random_splits=2, n_bootstrap=25),
        promotion_mase_improvement=0.02,
    )


def test_stage4_runs_lightgbm_all_modes():
    res = s4.run_stage4(_synthetic(), _small_config())
    modes = set(res.by_mode["mode"])
    assert {gv.MODE_RANDOM, gv.MODE_PROPERTY, gv.MODE_VENDOR, gv.MODE_TIME, s4.s3.MODE_SPATIAL_METRO} <= modes
    assert {"baseline_mase", "lightgbm_mase", "mase_improvement_pct"} <= set(res.by_mode.columns)


def test_stage4_has_promotion_summary_and_verdict():
    res = s4.run_stage4(_synthetic(), _small_config())
    assert res.verdict in {s4.VERDICT_PROMOTED, s4.VERDICT_BLOCKED}
    assert {"promotion_threshold", "hard_splits_improved"} <= set(res.hard_split_summary.columns)


def test_non_load_bearing_material_index_excluded_when_real_inventory_present():
    if not CANONICAL_PROMPT_CSV.exists():
        return
    df = pd.read_csv(CANONICAL_PROMPT_CSV, dtype={"zip_code": str})
    res = s4.run_stage4(df, _small_config())
    assert any("material_cost_index" in warning for warning in res.warnings)


def test_report_contains_no_causal_feature_claims(tmp_path):
    res = s4.run_stage4(_synthetic(), _small_config())
    report = s4.write_stage4_report(res, tmp_path).read_text().lower()
    assert "causal" not in report
    assert "random-only wins do not count" in report


def test_lightgbm_uses_subcategory_and_excludes_external_vintages() -> None:
    frame = _synthetic()
    frame["sub_category"] = ["a" if i % 2 else "b" for i in range(len(frame))]
    _, categorical, numeric, excluded = s4._prepare_model_frame(frame)
    assert categorical == [s4.s3.s1.CATEGORY_KEY, "sub_category"]
    assert numeric == []
    assert {"job_size", "labor_cost_index", "material_cost_index", "demand_pressure_index"} <= set(excluded)
