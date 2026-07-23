from __future__ import annotations

from math import inf

import pandas as pd
import pytest

from realbooks_cost_model.external.feature_transform import (
    ExternalFeatureImputerArtifact,
    fit_external_feature_imputer,
)


def test_imputation_is_fitted_from_training_fold_only():
    train = pd.DataFrame({"labor_index": [1.0, None, 3.0]})
    validation = pd.DataFrame({"labor_index": [1000.0, None]})

    artifact = fit_external_feature_imputer(train, ["labor_index"])
    transformed = artifact.transform(validation)

    assert artifact.impute_values == {"labor_index": 2.0}
    assert transformed["labor_index"].tolist() == [1000.0, 2.0]
    assert transformed["labor_index__missing"].tolist() == [0, 1]


def test_serialized_transform_reproduces_fitted_output(tmp_path):
    train = pd.DataFrame(
        {
            "labor_index": [0.9, 1.1, None],
            "material_index": [None, 1.0, 1.2],
        }
    )
    score = pd.DataFrame(
        {"labor_index": [None, 1.0], "material_index": [0.8, None]}
    )
    artifact = fit_external_feature_imputer(
        train, ["labor_index", "material_index"]
    )
    path = artifact.save(tmp_path / "external_feature_imputer.json")
    loaded = ExternalFeatureImputerArtifact.load(path)

    pd.testing.assert_frame_equal(artifact.transform(score), loaded.transform(score))
    assert loaded.artifact_id == artifact.artifact_id
    assert loaded.fit_row_count == 3


def test_all_missing_training_feature_does_not_get_neutral_default():
    with pytest.raises(ValueError, match="do not invent"):
        fit_external_feature_imputer(
            pd.DataFrame({"labor_index": [None, None]}), ["labor_index"]
        )


def test_nonfinite_training_feature_is_rejected():
    with pytest.raises(ValueError, match="nonfinite"):
        fit_external_feature_imputer(
            pd.DataFrame({"labor_index": [1.0, inf]}), ["labor_index"]
        )
