"""Cost To Renovate reference priors: shape, classification, and leakage guards."""
import os

import pandas as pd
import pytest

from realbooks_cost_model.external import cost_to_renovate as ctr
from realbooks_cost_model.pipelines.build_training_dataset import build_training_dataframe

WORKBOOK = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "data", "raw", "cost_to_renovate_by_zip.xlsx"
)


# --------------------------------------------------------------------------- #
# Stored reference shape
# --------------------------------------------------------------------------- #
def test_national_priors_have_exactly_239_projects_and_no_zip():
    national = ctr.load_national_priors()
    assert len(national) == 239
    assert not ctr.has_zip_column(national)


def test_state_multipliers_have_exactly_50_states_and_no_zip():
    state = ctr.load_state_multipliers()
    assert len(state) == 50
    assert state["state"].nunique() == 50
    assert not ctr.has_zip_column(state)


def test_florida_multiplier_is_0_92_and_provisional():
    state = ctr.load_state_multipliers()
    fl = state.loc[state["state"] == "FL"].iloc[0]
    assert fl["multiplier"] == pytest.approx(0.92)
    assert fl["classification"] == "provisional"
    assert bool(fl["is_provisional"]) is True


def test_reference_priors_are_benchmark_only():
    ctr.assert_benchmark_only(ctr.load_national_priors())
    ctr.assert_benchmark_only(ctr.load_state_multipliers())


# --------------------------------------------------------------------------- #
# The expanded grid cannot enter any protected usage
# --------------------------------------------------------------------------- #
def _synthetic_expanded_grid(rows: int = 20) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "zip_code": [f"34{200 + i:03d}" for i in range(rows)],
            "renovation_name": ["Accent Wall Installation"] * rows,
            "your_area_amount": [765] * rows,
            "source_name": [ctr.SOURCE_NAME] * rows,
            "eligible_for_training_truth": [False] * rows,
            "eligible_for_geo_validation": [False] * rows,
        }
    )


@pytest.mark.parametrize("usage", ctr.PROTECTED_USAGES)
def test_expanded_grid_rejected_from_every_protected_usage(usage):
    grid = _synthetic_expanded_grid()
    assert ctr.looks_like_expanded_grid(grid)
    with pytest.raises(ctr.CostToRenovateGuardError):
        ctr.enforce_truth_eligible(grid, usage)


def test_drop_benchmark_rows_removes_cost_to_renovate():
    observed = pd.DataFrame(
        {
            "zip_code": ["34205", "34232"],
            "amount": [1200, 800],
            "source_name": ["aaron_historical", "k5"],
            "eligible_for_training_truth": [True, True],
            "eligible_for_geo_validation": [True, True],
        }
    )
    mixed = pd.concat([observed, _synthetic_expanded_grid(3)], ignore_index=True)
    kept = ctr.drop_benchmark_rows(mixed, "training")
    assert len(kept) == 2
    assert set(kept["source_name"]) == {"aaron_historical", "k5"}


def test_guard_is_noop_on_clean_observed_frame():
    observed = pd.DataFrame({"amount": [1.0, 2.0], "category": ["paint", "roof"]})
    for usage in ctr.PROTECTED_USAGES:
        # returns unchanged, no raise
        assert ctr.enforce_truth_eligible(observed, usage) is observed


def test_unknown_usage_is_rejected():
    with pytest.raises(ValueError):
        ctr.enforce_truth_eligible(pd.DataFrame({"amount": [1]}), "exploration")


def test_training_pipeline_rejects_cost_to_renovate_rows():
    poisoned = pd.DataFrame(
        [
            {
                "transaction_id": "ctr_1",
                "amount": 765,
                "category": "painting",
                "state": "FL",
                "zip_code": "34205",
                "source_name": ctr.SOURCE_NAME,
                "eligible_for_training_truth": False,
                "eligible_for_geo_validation": False,
            }
        ]
    )
    with pytest.raises(ctr.CostToRenovateGuardError):
        build_training_dataframe(poisoned)


# --------------------------------------------------------------------------- #
# Real 119,500-row grid (only when the source workbook is available locally)
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not os.path.exists(WORKBOOK), reason="source workbook not present")
def test_real_expanded_grid_is_119500_and_rejected():
    grid = ctr.reconstruct_expanded_grid(
        WORKBOOK, usecols=["ZIP", "Category", "Renovation Name", "Your Area Amount ($)"]
    )
    assert len(grid) == ctr.EXPANDED_GRID_ROWS == 119_500
    for usage in ctr.PROTECTED_USAGES:
        with pytest.raises(ctr.CostToRenovateGuardError):
            ctr.enforce_truth_eligible(grid, usage)
