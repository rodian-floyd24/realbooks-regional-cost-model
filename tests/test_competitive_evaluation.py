from __future__ import annotations

import pandas as pd
import pytest

from realbooks_cost_model.evaluation.competitive import (
    competitive_metrics,
    evaluate_candidates,
    promotion_gate,
)


def _rows(candidate: str = "candidate") -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "observation_id": f"o-{index}",
                "candidate_id": candidate,
                "property_id": f"p-{index}",
                "project_id": f"j-{index}",
                "scope_id": "electrical__panel",
                "target_financial_stage": "original_scope_final_paid",
                "source_system": "reviewed_operations",
                "evidence_tier": "reviewed_final_paid",
                "actual_amount": actual,
                "estimate": estimate,
                "interval_low": estimate * 0.7,
                "interval_high": estimate * 1.4,
                "supported": True,
                "abstained": False,
                "leakage_group_id": f"family-{index}",
                "split_name": "property_holdout",
                "model_partition": "evaluation",
                "is_synthetic": False,
            }
            for index, (actual, estimate) in enumerate(((0, 0), (100, 80), (200, 220)))
        ]
    )


def test_metrics_cover_percentage_policy_tail_intervals_and_support() -> None:
    metrics = competitive_metrics(_rows())
    assert metrics["n_scored"] == 3
    assert metrics["percentage_metric_n"] == 2
    assert metrics["median_absolute_percentage_error"] == pytest.approx(0.15)
    assert metrics["p90_absolute_error"] == pytest.approx(20)
    assert metrics["supported_estimate_rate"] == 1
    assert metrics["abstention_rate"] == 0
    assert metrics["interval_coverage"] == 1


def test_evaluation_excludes_synthetic_and_rejects_leakage_overlap() -> None:
    frame = _rows()
    synthetic = frame.iloc[[0]].copy()
    synthetic["observation_id"] = "synthetic"
    synthetic["is_synthetic"] = True
    report = evaluate_candidates(pd.concat([frame, synthetic], ignore_index=True))
    assert report["synthetic_rows_excluded"] == 1
    assert report["evaluation_rows"] == 3

    leaking = pd.concat([frame, frame.iloc[[0]].assign(observation_id="train", model_partition="training")])
    with pytest.raises(ValueError, match="leakage-family overlap"):
        evaluate_candidates(leaking)


def test_gate_can_only_make_candidate_eligible_for_human_review() -> None:
    candidate = competitive_metrics(pd.concat([_rows()] * 7, ignore_index=True).assign(
        observation_id=lambda x: [f"candidate-{i}" for i in range(len(x))]
    ))
    incumbent = dict(candidate)
    incumbent["median_absolute_percentage_error"] = 0.30
    incumbent["mae"] = candidate["mae"] * 1.1
    incumbent["p90_absolute_error"] = candidate["p90_absolute_error"] * 1.1
    incumbent["severe_underestimation_rate"] = candidate["severe_underestimation_rate"]
    result = promotion_gate(
        candidate_id="candidate",
        candidate_metrics=candidate,
        incumbent_metrics=incumbent,
        priority_scope_regressions=0,
        leakage_overlap_count=0,
        source_count=2,
        maximum_source_share=0.6,
    )
    assert result["status"] == "eligible_for_human_review"
    assert result["automatic_production_promotion"] is False

