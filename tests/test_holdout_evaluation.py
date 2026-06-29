"""Property/vendor/time held-out evaluation harness."""
import os

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.experiments.holdout_evaluation import (
    _scheme_splits,
    bls_coverage_k5,
    build_features,
    run_holdout,
)
from realbooks_cost_model.external.labor_index import OEWS_PATH

# Every test here builds external features, which read the gitignored OEWS labor
# index; skip the module when that data is absent (e.g. in CI), matching the
# reconciliation/estimator real-data tests.
pytestmark = pytest.mark.skipif(
    not os.path.exists(OEWS_PATH),
    reason="external OEWS labor-index data not present (gitignored)",
)


def _synthetic_k5() -> pd.DataFrame:
    rng = np.random.default_rng(0)
    cats = ["repairs_maintenance", "plumbing", "electrical"]
    base = {"repairs_maintenance": 500, "plumbing": 800, "electrical": 300}
    zips = ["34232", "33602"]
    rows = []
    for i in range(60):
        c = cats[i % 3]
        rows.append(
            {
                "service_category": c,
                "amount": float(base[c] * (1 + rng.normal(0, 0.1))),
                "zip_code": zips[i % 2],
                "transaction_date": f"2023-{1 + (i % 12):02d}-10",
                "property_id": f"prop_{i % 6}",
                "vendor_id": f"vendor_{i % 8}",
            }
        )
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def holdout_table() -> pd.DataFrame:
    return run_holdout(_synthetic_k5())


def test_run_holdout_covers_all_three_schemes(holdout_table):
    assert set(holdout_table["scheme"]) == {"property", "vendor", "time"}
    assert set(holdout_table["arm"]) == {"baseline", "bls", "zhvi", "bls_zhvi"}
    assert len(holdout_table) == 12


def test_baseline_rows_have_zero_delta_and_are_not_credible(holdout_table):
    base = holdout_table[holdout_table["arm"] == "baseline"]
    assert (base["delta_vs_baseline"] == 0).all()
    assert (~base["credible_improvement"]).all()


def test_time_scheme_sorts_chronologically_and_holds_out_tail():
    feats = build_features(_synthetic_k5())
    sub, splits = _scheme_splits(feats, "time")
    assert sub["transaction_date"].is_monotonic_increasing
    # Forward-chaining: the first block is never a test fold, so not all rows scored.
    evaluated = set()
    for _, test_idx in splits:
        evaluated.update(test_idx.tolist())
    assert len(evaluated) < len(sub)


def test_bls_coverage_reported():
    cov = bls_coverage_k5(_synthetic_k5())
    assert {"rows", "bls_observed", "bls_imputed", "pct_observed"} <= set(cov.columns)
    assert cov.loc[0, "rows"] == 60
