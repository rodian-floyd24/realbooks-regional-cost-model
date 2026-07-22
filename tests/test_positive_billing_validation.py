from __future__ import annotations

import pandas as pd

from realbooks_cost_model.evaluation import positive_billing_validation as validation
from realbooks_cost_model.pricing import positive_billing_estimator as pb


def _frame() -> pd.DataFrame:
    rows = []
    for i in range(72):
        rows.append(
            {
                "amount": 50.0 + i * 3,
                "service_category": "repairs" if i < 60 else "late_category",
                "sub_category": "borderline" if i < 35 else ("other" if i < 60 else "late"),
                "property_id": f"p{i % 6}",
                "vendor_id": f"v{i % 5}",
                "zip_code": "34232" if i % 2 else "34293",
                "transaction_date": pd.Timestamp("2023-01-01") + pd.Timedelta(days=i),
            }
        )
    return pd.DataFrame(rows)


def test_evidence_validation_is_fold_local_and_labels_stress_separately() -> None:
    frame = pb.prepare_training_frame(_frame())
    interval, fallback, tiers, sensitivity, stress = validation.evaluate_intervals(
        frame, data_snapshot_date="fixture"
    )
    assert not interval.empty and not fallback.empty and not tiers.empty
    assert set(sensitivity["threshold"]) == {2.0, 3.0, 5.0}
    assert set(stress["evaluation_kind"]) == {
        "controlled_subcategory_masking_stress",
        "controlled_category_masking_stress",
    }
    assert set(stress["evidence_tier"]) == {
        "parent_category_fallback",
        "global_fallback",
    }
    assert set(tiers["evaluation_kind"]) == {"natural_outer_holdout"}
    # The full fixture has 35 borderline rows, but outer-fold point-fit support
    # falls below 30. It must not inherit a full-dataset "supported" label.
    borderline_tiers = set(
        tiers.loc[tiers["evidence_tier"].str.contains("subcategory"), "evidence_tier"]
    )
    assert "partially_pooled_subcategory" in borderline_tiers
    version_columns = {"model_version", "calibration_version", "validation_version"}
    for output in (interval, tiers, sensitivity, stress):
        assert version_columns <= set(output.columns)
        assert set(output["model_version"]) == {pb.MODEL_VERSION}
