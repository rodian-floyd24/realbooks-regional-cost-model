from __future__ import annotations

import pandas as pd
import pytest

from realbooks_cost_model.modeling.competitive_baselines import (
    fit_robust_baselines,
    predict_robust_baselines,
)


def test_baselines_exclude_priors_and_use_deterministic_fallbacks() -> None:
    training = pd.DataFrame(
        [
            {"scope_id": "a", "target_value": 10, "estimator_use": "supervised_target", "financial_stage": "final_paid", "leakage_group_id": "train-1"},
            {"scope_id": "a", "target_value": 30, "estimator_use": "supervised_target", "financial_stage": "final_paid", "leakage_group_id": "train-2"},
            {"scope_id": "b", "target_value": 1000, "estimator_use": "prior_anchor", "financial_stage": "investor_planning_prior", "leakage_group_id": "prior"},
        ]
    )
    artifact = fit_robust_baselines(training, partial_pool_k=2)
    assert artifact.global_median == 20
    predictions = predict_robust_baselines(
        artifact,
        pd.DataFrame([{"scope_id": "a", "leakage_group_id": "test-1"}, {"scope_id": "missing", "leakage_group_id": "test-2"}]),
    )
    hierarchy = predictions.loc[predictions["candidate_id"].eq("hierarchical_scope_median")]
    assert hierarchy["estimate"].tolist() == [20, 20]
    scope_only = predictions.loc[predictions["candidate_id"].eq("controlled_scope_median")]
    assert scope_only["abstained"].tolist() == [False, True]

    with pytest.raises(ValueError, match="leakage-family overlap"):
        predict_robust_baselines(
            artifact, pd.DataFrame([{"scope_id": "a", "leakage_group_id": "train-1"}])
        )

