"""Stage 3 v2 honest-baseline acceptance tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from realbooks_cost_model.evaluation import grouped_validation as gv
from realbooks_cost_model.evaluation import stage3_honest_baseline as s3

CANONICAL_PROMPT_CSV = Path("outputs/canonical_expenses/transactions.csv")


def _synthetic() -> pd.DataFrame:
    rng = np.random.RandomState(3)
    n = 180
    scopes = rng.choice(["repairs", "hvac", "plumbing"], size=n)
    base = {"repairs": 200.0, "hvac": 1500.0, "plumbing": 600.0}
    properties = [f"prop_{i % 18}" for i in range(n)]
    zips_by_property = {f"prop_{i}": f"342{30 + (i % 5):02d}" for i in range(18)}
    return pd.DataFrame(
        {
            "canonical_transaction_id": [f"t{i}" for i in range(n)],
            "amount": [base[s] * rng.lognormal(0, 0.25) for s in scopes],
            "service_category": scopes,
            "source_type": "live_transaction",
            "property_id": properties,
            "vendor_id": [f"vendor_{i % 21}" for i in range(n)],
            "zip_code": [zips_by_property[p] for p in properties],
            "county": "Sarasota",
            "geo_assignment_method": "zip_exact",
            "metro_area": [f"metro_{i % 4}" for i in range(n)],
            "property_type": "single_family",
            "canonical_event_date": pd.Timestamp("2023-01-01") + pd.to_timedelta(np.arange(n), unit="D"),
            "transaction_date": pd.Timestamp("2023-01-01") + pd.to_timedelta(np.arange(n), unit="D"),
        }
    )


def test_stage3_runs_all_required_modes_and_models():
    res = s3.run_stage3(_synthetic(), s3.Stage3Config(n_random_splits=3, n_bootstrap=50))
    modes = set(res.by_mode_model["mode"])
    assert {gv.MODE_RANDOM, gv.MODE_PROPERTY, gv.MODE_VENDOR, gv.MODE_TIME, s3.MODE_SPATIAL_METRO} <= modes
    assert set(res.by_mode_model["model_name"]) == {s3.MODEL_MEDIAN_SCOPE, s3.MODEL_ELASTIC_NET}


def test_metrics_include_mae_mase_and_bootstrap_cis_without_mape(tmp_path):
    res = s3.run_stage3(_synthetic(), s3.Stage3Config(n_random_splits=3, n_bootstrap=50))
    required = {
        "mae_dollar",
        "mae_ci_low",
        "mae_ci_high",
        "mase_cost",
        "mase_ci_low",
        "mase_ci_high",
        "mae_log_cost",
        "log_mae_ci_low",
        "log_mae_ci_high",
    }
    assert required <= set(res.by_mode_model.columns)
    assert res.by_mode_model["mae_dollar"].notna().all()
    assert res.by_mode_model["mase_cost"].notna().all()
    assert not any("mape" in col.lower() for col in res.by_mode_model.columns)
    report = s3.write_stage3_report(res, tmp_path).read_text()
    assert "mape" not in report.lower()


def test_optimism_gap_reported_by_model():
    res = s3.run_stage3(_synthetic(), s3.Stage3Config(n_random_splits=3, n_bootstrap=50))
    assert {"mode", "model_name", "random_mae", "hard_split_mae", "optimism_gap"} <= set(res.optimism_gap.columns)
    assert not res.optimism_gap.empty


def test_stage3_is_reproducible():
    cfg = s3.Stage3Config(n_random_splits=3, n_bootstrap=50)
    a = s3.run_stage3(_synthetic(), cfg).by_mode_model
    b = s3.run_stage3(_synthetic(), cfg).by_mode_model
    pd.testing.assert_frame_equal(a, b)


def test_real_prompt_inventory_runs_when_present():
    if not CANONICAL_PROMPT_CSV.exists():
        return
    df = pd.read_csv(CANONICAL_PROMPT_CSV, dtype={"zip_code": str})
    res = s3.run_stage3(df, s3.Stage3Config(n_random_splits=3, n_bootstrap=50))
    assert res.n_rows == 1202
    assert s3.MODE_SPATIAL_METRO in set(res.by_mode_model["mode"])


def test_stage3_receives_canonical_subcategory_and_no_job_size() -> None:
    frame = _synthetic()
    frame["sub_category"] = ["a" if i % 2 else "b" for i in range(len(frame))]
    prepared = s3.prepare_stage3_frame(frame)
    categorical, numeric = s3._feature_columns(prepared)
    assert categorical == [s3.s1.CATEGORY_KEY, "sub_category"]
    assert numeric == []
    assert "job_size" not in categorical + numeric


def test_equivalent_metro_suffixes_collapse() -> None:
    frame = _synthetic().iloc[:8].copy()
    frame["metro_area"] = ["Punta Gorda", "Punta Gorda, FL"] * 4
    assert s3.prepare_stage3_frame(frame)["_metro_key"].nunique() == 1
