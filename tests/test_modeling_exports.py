def test_modeling_package_exports_public_api():
    from realbooks_cost_model.modeling import (
        BlendedCostEstimate,
        blend_seed_external_live,
        calculate_seed_external_prior,
        credibility_weight,
        effective_sample_size_weight,
        estimate_blended_cost,
        validate_nonnegative_cost,
    )

    assert BlendedCostEstimate is not None
    assert blend_seed_external_live is not None
    assert calculate_seed_external_prior is not None
    assert credibility_weight is not None
    assert effective_sample_size_weight is not None
    assert estimate_blended_cost is not None
    assert validate_nonnegative_cost is not None


def test_baseline_model_trains_and_reports_rmse():
    import pandas as pd

    from realbooks_cost_model.models.baseline import train_baseline_model

    df = pd.DataFrame(
        [
            {
                "region_id": f"FL_ZIP_342{index % 10:02d}",
                "category": "paint" if index % 2 == 0 else "flooring",
                "subcategory": "interior" if index % 3 == 0 else "general",
                "property_type": "single_family" if index % 2 == 0 else "condo",
                "amount": 500 + (index * 25),
            }
            for index in range(20)
        ]
    )

    model, metrics = train_baseline_model(df)

    assert model is not None
    assert metrics["n_train"] == 16
    assert metrics["n_test"] == 4
    assert metrics["rmse"] >= 0
