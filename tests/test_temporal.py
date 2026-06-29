"""Temporal normalization: deflating nominal amounts to constant dollars."""
import os

import pandas as pd
import pytest

from realbooks_cost_model.estimation.build import build_estimator_from_canonical
from realbooks_cost_model.estimation.contracts import EstimateRequest
from realbooks_cost_model.temporal import PRICE_INDEX_PATH, PriceIndex, to_period

REPO = os.path.dirname(os.path.dirname(__file__))
REAL_CANONICAL = os.path.join(REPO, "data", "processed", "k5_canonical_transactions.csv")

_SYNTH = {"2022-01": 100.0, "2022-07": 105.0, "2023-01": 110.0}


def test_to_period_parses_and_handles_garbage():
    assert to_period("2022-03-15") == "2022-03"
    assert to_period("2023-12") == "2023-12"
    assert to_period("not a date") is None
    assert to_period(None) is None


def test_deflate_to_default_latest_base():
    idx = PriceIndex(_SYNTH)                       # default base = max period = 2023-01
    assert idx.base_period == "2023-01"
    assert idx.deflate(100.0, "2022-01-10") == pytest.approx(110.0)   # 100 * 110/100
    assert idx.deflate(110.0, "2023-01-05") == pytest.approx(110.0)   # already base
    assert idx.deflate(100.0, "2024-01-01") is None                  # period uncovered
    assert idx.deflate(None, "2022-01-10") is None


def test_explicit_base_period_and_validation():
    idx = PriceIndex(_SYNTH, base_period="2022-01")
    assert idx.deflate(105.0, "2022-07-01") == pytest.approx(100.0)   # 105 * 100/105
    with pytest.raises(ValueError):
        PriceIndex(_SYNTH, base_period="2030-01")
    with pytest.raises(ValueError):
        PriceIndex({})


def test_deflate_frame_leaves_uncovered_nominal_and_audits():
    df = pd.DataFrame([
        {"amount": 100.0, "transaction_date": "2022-01-10"},
        {"amount": 200.0, "transaction_date": "2024-06-01"},   # uncovered -> nominal
        {"amount": 50.0, "transaction_date": "2023-01-01"},
    ])
    deflated, stats = PriceIndex(_SYNTH).deflate_frame(df)
    assert deflated.loc[0, "amount"] == pytest.approx(110.0)
    assert deflated.loc[0, "nominal_amount"] == 100.0
    assert deflated.loc[1, "amount"] == 200.0                  # uncovered, unchanged
    assert deflated.loc[2, "amount"] == pytest.approx(50.0)
    assert stats == {"base_period": "2023-01", "rows": 3, "covered": 2, "uncovered": 1}


# --------------------------------------------------------------------------- #
# Real CPI-U reference + end-to-end estimator integration
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not os.path.exists(PRICE_INDEX_PATH), reason="price index not collected")
def test_real_price_index_loads_and_rises_over_time():
    idx = PriceIndex.load()
    assert "2022-01" in idx.index and "2023-12" in idx.index
    # CPI-U rose through 2022-2023, so a 2022 dollar is worth more in 2023 dollars.
    assert idx.deflate(100.0, "2022-01-15") > 100.0


@pytest.mark.skipif(not (os.path.exists(REAL_CANONICAL) and os.path.exists(PRICE_INDEX_PATH)),
                    reason="canonical dataset or price index not present")
def test_temporal_build_runs_end_to_end():
    nominal = build_estimator_from_canonical(REAL_CANONICAL)
    real = build_estimator_from_canonical(REAL_CANONICAL, normalize_temporal=True)
    req = EstimateRequest(category="repairs_maintenance", zip_code="34293")
    assert real.estimate_item(req).central_estimate > 0
    # Deflation changes the fitted amounts (to constant base-period dollars).
    assert real._df["amount"].sum() != pytest.approx(nominal._df["amount"].sum())
