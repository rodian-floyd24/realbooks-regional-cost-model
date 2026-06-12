import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.evaluation import scope_residualization as sr
from realbooks_cost_model.evaluation import statistical_validation as sv


SMALL_CONFIG = sv.ValidationConfig(n_splits=5, test_size=0.3, seed=42, k=25, min_support=5, n_bootstrap=50)


def _base_transactions(n_per_zip: int = 30, with_scope: bool = False) -> pd.DataFrame:
    rng = np.random.RandomState(7)
    rows = []
    for zip_code, zip_shift in (("34232", 0.0), ("34285", 80.0)):
        for idx in range(n_per_zip):
            scope = float((idx % 5) + 1)
            cost = 200.0 + zip_shift + rng.normal(0, 5)
            if with_scope:
                cost += 120.0 * scope  # scope drives cost on this fixture
            row = {
                "amount": cost,
                "service_category": "repairs_maintenance",
                "zip_code": zip_code,
                "county": "Sarasota",
                "state": "FL",
            }
            if with_scope:
                row["scope_quantity"] = scope
            rows.append(row)
    return pd.DataFrame(rows)


def test_no_scope_fields_is_clean_noop_with_warning_not_crash():
    df = _base_transactions(with_scope=False)
    result = sr.evaluate_geography_before_after(df, config=SMALL_CONFIG)

    assert not result.scope_adjustment_active
    assert result.scope_columns_used == ()
    assert any("No numeric job-scope proxy" in w for w in result.warnings)

    preds = result.predictions
    # Residual workflow reduces exactly to the category-baseline residual:
    # before/after model predictions coincide row by row.
    np.testing.assert_allclose(preds[sr.AFTER_MODEL_BASELINE], preds[sv.MODEL_CATEGORY])
    np.testing.assert_allclose(preds[sr.AFTER_MODEL_GEO], preds[sv.MODEL_GEO])
    np.testing.assert_allclose(preds[sr.AFTER_MODEL_CREDIBILITY], preds[sv.MODEL_CREDIBILITY])


def test_scope_baseline_is_fit_on_training_fold_only():
    train = pd.DataFrame(
        {
            "_cost": [100.0, 120.0, 140.0, 160.0],
            "_category": ["a"] * 4,
            "scope_quantity": [1.0, 2.0, 3.0, 4.0],
        }
    )
    model = sr.fit_scope_baseline(train)
    assert model.is_scope_adjusted

    # Held-out rows with wildly different scope/cost cannot change the fit:
    # the model is frozen after fitting, and residuals are computed out-of-sample.
    test = pd.DataFrame(
        {
            "_cost": [10_000.0, 20_000.0],
            "_category": ["a", "a"],
            "scope_quantity": [100.0, 200.0],
        }
    )
    before = (model.coefficients, model.intercept, dict(model.impute_values))
    residuals = sr.compute_out_of_sample_residuals(model, test)
    assert (model.coefficients, model.intercept, dict(model.impute_values)) == before
    expected = test["_cost"].to_numpy() - sr.predict_scope_baseline(model, test)
    np.testing.assert_allclose(residuals, expected)


def test_residualization_reduces_within_category_variance_on_scope_driven_fixture():
    df = _base_transactions(with_scope=True)
    work = df.rename(columns={"amount": "_cost", "service_category": "_category"})

    model = sr.fit_scope_baseline(work)
    assert model.is_scope_adjusted
    assert "scope_quantity" in model.scope_columns

    raw_residual = work["_cost"] - work["_cost"].median()
    scope_residual = sr.compute_out_of_sample_residuals(model, work)
    assert float(np.var(scope_residual)) < 0.5 * float(np.var(raw_residual))


def test_geography_on_residuals_evaluates_and_separates_phases():
    df = _base_transactions(with_scope=True)
    result = sr.evaluate_geography_before_after(df, config=SMALL_CONFIG)

    assert result.scope_adjustment_active
    assert "scope_quantity" in result.scope_columns_used

    overall = result.overall
    phases = set(overall["phase"])
    assert phases == {"before_raw_cost", "after_scope_residualization"}
    for column in ("mae", "log_mae"):
        assert overall[column].notna().all()

    # The residual geographic effect is reported against the scope baseline,
    # not the raw-cost baseline.
    after_geo = overall[overall["model_name"] == sr.AFTER_MODEL_GEO].iloc[0]
    assert np.isfinite(after_geo["mae_improvement_pct_vs_baseline"])
    # Promotion bar vocabulary is unchanged.
    assert set(overall["validation_status"]) <= {
        sv.STATUS_PROVISIONAL,
        sv.STATUS_PENDING_REVIEW,
        sv.STATUS_NOT_APPLICABLE,
    }


def test_missing_scope_columns_warn_not_crash_and_private_columns_rejected():
    df = _base_transactions(with_scope=False)
    result = sr.evaluate_geography_before_after(
        df, config=SMALL_CONFIG, scope_columns=("scope_quantity", "labor_hours")
    )
    assert result.warnings

    with pytest.raises(ValueError, match="Private/raw fields"):
        sr.fit_scope_baseline(
            df.rename(columns={"amount": "_cost", "service_category": "_category"}),
            scope_columns=("notes",),
        )


def test_experimental_clustering_reuses_the_shared_residualizer():
    from realbooks_cost_model.geo import experimental_candidate_zones as ecz

    assert ecz.DEFAULT_SCOPE_PROXY_COLUMNS is sr.NUMERIC_SCOPE_PROXY_COLUMNS
    assert ecz.PRIVATE_FIELD_BLOCKLIST is sr.PRIVATE_FIELD_BLOCKLIST

    work = pd.DataFrame(
        {
            "_cost": [100.0, 130.0, 160.0, 190.0, 220.0, 250.0],
            "_category": ["repairs_maintenance"] * 6,
            "_zip": ["34232"] * 3 + ["34285"] * 3,
            "scope_quantity": [1.0, 2.0, 3.0, 1.0, 2.0, 3.0],
        }
    )
    out, used, warnings = ecz._add_adjusted_residuals(work, ("scope_quantity",))
    assert used == ["scope_quantity"]
    assert not warnings

    shared_model = sr.fit_scope_baseline(work, scope_columns=("scope_quantity",))
    np.testing.assert_allclose(
        out["_adjusted_residual"].to_numpy(),
        sr.compute_out_of_sample_residuals(shared_model, work),
    )
