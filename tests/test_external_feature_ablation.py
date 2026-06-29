"""Ablation harness: promotion rule logic and an end-to-end smoke run."""
import os

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.experiments.external_feature_ablation import (
    ArmResult,
    decide_promotion,
    run_ablation,
)
from realbooks_cost_model.external.labor_index import OEWS_PATH

# The smoke run builds external features (gitignored OEWS data); the promotion-rule
# unit tests below do not and always run.
_needs_oews = pytest.mark.skipif(
    not os.path.exists(OEWS_PATH),
    reason="external OEWS labor-index data not present (gitignored)",
)


def _arm(name, delta, delta_ci, per_cat):
    return ArmResult(
        name=name,
        mae=2000 + delta,
        mae_ci=(0.0, 0.0),
        delta_vs_baseline=delta,
        delta_ci=delta_ci,
        per_category_mae=per_cat,
    )


BASE_CATS = {"hvac": 100.0, "paint": 100.0}


def test_promotes_credible_improvement_without_regression():
    baseline = _arm("baseline", 0.0, (0.0, 0.0), BASE_CATS)
    arm = _arm("zhvi", -120.0, (-180.0, -40.0), {"hvac": 90.0, "paint": 95.0})
    decide_promotion(arm, baseline, cat_counts={"hvac": 300, "paint": 300})
    assert arm.promoted is True


def test_rejects_when_delta_ci_includes_zero():
    baseline = _arm("baseline", 0.0, (0.0, 0.0), BASE_CATS)
    arm = _arm("zhvi", -120.0, (-180.0, 15.0), {"hvac": 90.0, "paint": 95.0})
    decide_promotion(arm, baseline, cat_counts={"hvac": 300, "paint": 300})
    assert arm.promoted is False


def test_rejects_when_a_sparse_category_regresses():
    baseline = _arm("baseline", 0.0, (0.0, 0.0), BASE_CATS)
    # Aggregate improves and CI is clean, but 'paint' (sparse) deteriorates.
    arm = _arm("zhvi", -120.0, (-180.0, -40.0), {"hvac": 70.0, "paint": 130.0})
    decide_promotion(arm, baseline, cat_counts={"hvac": 300, "paint": 10})
    assert arm.promoted is False
    assert any("paint" in r and "sparse" in r for r in arm.reasons)


def _synthetic_modeling_frame() -> pd.DataFrame:
    rng = np.random.default_rng(0)
    cats = ["hvac_replacement", "plumbing_repair", "painting"]
    base = {"hvac_replacement": 6000, "plumbing_repair": 4000, "painting": 1500}
    zips = ["34232", "33602", "34236"]
    rows = []
    for p in range(20):  # 20 projects -> enough groups for GroupKFold(5)
        for j in range(4):
            c = cats[(p + j) % 3]
            rows.append(
                {
                    "record_id": f"R{p}_{j}",
                    "project_id": f"P{p}",
                    "item_category": c,
                    "zip_code": zips[(p + j) % 3],
                    "project_date": f"2023-{1 + (p % 9):02d}-10",
                    "observed_cost": float(base[c] * (1 + rng.normal(0, 0.1))),
                }
            )
    return pd.DataFrame(rows)


@_needs_oews
def test_run_ablation_smoke_produces_four_arms_with_intervals():
    results, table = run_ablation(_synthetic_modeling_frame())
    names = {r.name for r in results}
    assert names == {"baseline", "bls", "zhvi", "bls_zhvi"}

    baseline = next(r for r in results if r.name == "baseline")
    assert baseline.delta_vs_baseline == 0.0

    for r in results:
        assert len(r.delta_ci) == 2 and r.delta_ci[0] <= r.delta_ci[1]
        assert r.mae > 0
    assert {"arm", "mae", "delta_ci_low", "delta_ci_high", "promoted"} <= set(table.columns)
    assert len(table) == 4
