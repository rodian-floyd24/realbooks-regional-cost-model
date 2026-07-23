"""Fold-fitted, serializable transforms for nullable external features."""

from __future__ import annotations

import json
from hashlib import sha256
from math import isfinite
from pathlib import Path
from typing import Literal, Sequence

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator


IMPUTER_SCHEMA_VERSION = "external-feature-imputer.v1"


class ExternalFeatureImputerArtifact(BaseModel):
    """Training-fold medians and the exact transform contract."""

    model_config = ConfigDict(frozen=True)

    schema_version: Literal["external-feature-imputer.v1"] = IMPUTER_SCHEMA_VERSION
    strategy: Literal["median"] = "median"
    feature_names: tuple[str, ...]
    impute_values: dict[str, float]
    fit_row_count: int = Field(..., gt=0)
    add_missing_indicators: bool = True

    @model_validator(mode="after")
    def _complete(self) -> "ExternalFeatureImputerArtifact":
        if not self.feature_names:
            raise ValueError("at least one external feature is required")
        if len(self.feature_names) != len(set(self.feature_names)):
            raise ValueError("external feature names must be unique")
        if set(self.feature_names) != set(self.impute_values):
            raise ValueError("impute_values must exactly match feature_names")
        if not all(isfinite(value) for value in self.impute_values.values()):
            raise ValueError("impute_values must be finite")
        return self

    @property
    def artifact_id(self) -> str:
        payload = self.model_dump(mode="json")
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return sha256(canonical.encode("utf-8")).hexdigest()[:16]

    def transform(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Apply only the serialized training-fold statistics."""
        missing = set(self.feature_names).difference(frame.columns)
        if missing:
            raise ValueError(f"missing external feature columns: {sorted(missing)}")
        transformed = pd.DataFrame(index=frame.index)
        for name in self.feature_names:
            numeric = pd.to_numeric(frame[name], errors="coerce")
            transformed[name] = numeric.fillna(self.impute_values[name])
            if self.add_missing_indicators:
                transformed[f"{name}__missing"] = numeric.isna().astype("int8")
        return transformed

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.model_dump_json(indent=2), encoding="utf-8")
        return target

    @classmethod
    def load(cls, path: str | Path) -> "ExternalFeatureImputerArtifact":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


def fit_external_feature_imputer(
    training_frame: pd.DataFrame,
    feature_names: Sequence[str],
    *,
    add_missing_indicators: bool = True,
) -> ExternalFeatureImputerArtifact:
    """Fit medians from one caller-supplied training partition only.

    The API intentionally accepts no validation or test dataframe.  Callers
    must serialize the returned artifact and reuse it unchanged in evaluation
    and serving.
    """
    names = tuple(feature_names)
    if training_frame.empty:
        raise ValueError("cannot fit an imputer on an empty training frame")
    missing = set(names).difference(training_frame.columns)
    if missing:
        raise ValueError(f"missing external feature columns: {sorted(missing)}")
    values: dict[str, float] = {}
    for name in names:
        numeric = pd.to_numeric(training_frame[name], errors="coerce")
        if not numeric.notna().any():
            raise ValueError(
                f"training feature {name!r} has no observed values; "
                "do not invent a neutral imputation"
            )
        if not numeric.dropna().map(isfinite).all():
            raise ValueError(f"training feature {name!r} contains nonfinite values")
        values[name] = float(numeric.median())
    return ExternalFeatureImputerArtifact(
        feature_names=names,
        impute_values=values,
        fit_row_count=len(training_frame),
        add_missing_indicators=add_missing_indicators,
    )
