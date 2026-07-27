"""Transport-neutral serving for synthetic-only research estimators."""

from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator

from realbooks_cost_model.governance.pilot_baseline import PILOT_BASELINE_ID
from realbooks_cost_model.research.operational_features import RESEARCH_MODEL_ROLE
from realbooks_cost_model.research.synthetic_estimator_suite import (
    ResearchEstimatorSuite,
)

RESEARCH_RESPONSE_SCHEMA_VERSION = "synthetic-research-response.v1"


class ResearchEstimateRequest(BaseModel):
    """Explicitly synthetic-context request; never a production request."""

    model_config = ConfigDict(extra="forbid")

    model_name: str = Field(min_length=2, max_length=64)
    features: dict[str, str | float | int | None]
    synthetic_context: bool = True
    request_id: str | None = Field(default=None, max_length=128)

    @field_validator("synthetic_context")
    @classmethod
    def require_synthetic_context(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError(
                "research estimators accept synthetic-context requests only"
            )
        return value


class ResearchEstimateResponse(BaseModel):
    """Research response that cannot be mistaken for pilot output."""

    response_schema_version: str = RESEARCH_RESPONSE_SCHEMA_VERSION
    model_role: str = RESEARCH_MODEL_ROLE
    scientific_claim: str = (
        "Simulation-based engineering output; not observed production accuracy."
    )
    governed_pilot_baseline: str = PILOT_BASELINE_ID
    pilot_baseline_used_for_prediction: bool = False
    request_id: str
    model_name: str
    model_version: str
    grain: str
    task: str
    status: str
    point_estimate: float | None = None
    interval_low: float | None = None
    interval_high: float | None = None
    interval_level: str | None = None
    predicted_class: str | None = None
    class_probabilities: dict[str, float] = Field(default_factory=dict)
    high_cost_threshold: float | None = None
    adjustment_factor: float | None = None
    warnings: list[str] = Field(default_factory=list)
    missing_features: list[str] = Field(default_factory=list)
    created_at: str


def serve_research_estimate(
    request: ResearchEstimateRequest,
    *,
    suite: ResearchEstimatorSuite,
) -> ResearchEstimateResponse:
    """Serve one labeled research prediction without touching pilot routing."""
    if request.model_name not in suite.models:
        raise ValueError(f"unknown research model: {request.model_name}")
    artifact = suite.models[request.model_name]
    values: dict[str, Any] = dict(request.features)
    missing = [
        feature
        for feature in artifact.feature_columns
        if feature not in values or values[feature] is None
    ]
    for feature in artifact.categorical_features:
        if feature not in values or values[feature] is None:
            values[feature] = "unknown"
    for feature in artifact.numeric_features:
        if feature not in values or values[feature] is None:
            values[feature] = np.nan
        else:
            try:
                values[feature] = float(values[feature])
            except (TypeError, ValueError) as error:
                raise ValueError(f"{feature} must be numeric") from error
    request_id = request.request_id or f"SYNRESEARCH-{uuid4().hex[:16]}"
    created_at = datetime.now(UTC).isoformat()
    missing_rate = len(missing) / max(len(artifact.feature_columns), 1)
    if missing_rate > 0.50:
        return ResearchEstimateResponse(
            request_id=request_id,
            model_name=artifact.name,
            model_version=artifact.model_version,
            grain=artifact.grain,
            task=artifact.task,
            status="ABSTAIN_INSUFFICIENT_RESEARCH_FEATURES",
            warnings=[
                "More than half of the research feature contract is missing.",
                "Use the governed pilot for its supported target; do not substitute this abstention.",
            ],
            missing_features=missing,
            created_at=created_at,
        )
    prediction = artifact.predict_frame(pd.DataFrame([values])).iloc[0]
    warnings = [
        "RESEARCH_SYNTHETIC_ONLY: performance is simulation-based.",
        "This response does not replace or modify the governed positive-billing pilot.",
    ]
    response = ResearchEstimateResponse(
        request_id=request_id,
        model_name=artifact.name,
        model_version=artifact.model_version,
        grain=artifact.grain,
        task=artifact.task,
        status="RESEARCH_PREDICTION_AVAILABLE",
        warnings=warnings,
        missing_features=missing,
        created_at=created_at,
    )
    if artifact.task == "regression":
        response.point_estimate = float(prediction["point_estimate"])
        response.interval_low = _optional_float(prediction.get("interval_low"))
        response.interval_high = _optional_float(prediction.get("interval_high"))
        response.interval_level = _optional_text(prediction.get("interval_level"))
        response.adjustment_factor = _optional_float(
            prediction.get("predicted_adjustment_factor")
        )
        if (
            response.point_estimate is not None
            and response.interval_low is not None
            and response.interval_high is not None
            and (response.interval_high - response.interval_low)
            / max(response.point_estimate, 1.0)
            > 5.0
        ):
            response.warnings.append(
                "Research interval is extremely wide; route to manual review."
            )
    else:
        response.predicted_class = str(prediction["predicted_class"])
        response.class_probabilities = {
            column.removeprefix("probability_"): float(prediction[column])
            for column in prediction.index
            if column.startswith("probability_")
        }
        response.high_cost_threshold = _optional_float(
            prediction.get("high_cost_threshold")
        )
    return response


def research_estimate_route(
    payload: dict[str, Any],
    *,
    suite: ResearchEstimatorSuite,
) -> dict[str, Any]:
    """Thin JSON adapter suitable for a future API transport."""
    request = ResearchEstimateRequest.model_validate(payload)
    return serve_research_estimate(request, suite=suite).model_dump(mode="json")


def record_research_prediction(
    path: str | Path,
    *,
    request: ResearchEstimateRequest,
    response: ResearchEstimateResponse,
) -> Path:
    """Append one synthetic-only monitoring record to a JSONL research lane."""
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "model_role": RESEARCH_MODEL_ROLE,
        "synthetic_context": True,
        "request": request.model_dump(mode="json"),
        "response": response.model_dump(mode="json"),
    }
    with output.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, sort_keys=True) + "\n")
    return output


def summarize_research_predictions(path: str | Path) -> dict[str, Any]:
    """Return privacy-safe aggregate monitoring counts for the research lane."""
    source = Path(path)
    if not source.exists():
        return {
            "model_role": RESEARCH_MODEL_ROLE,
            "requests": 0,
            "status_counts": {},
            "model_counts": {},
        }
    records = [
        json.loads(line)
        for line in source.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    frame = pd.DataFrame(record["response"] for record in records)
    return {
        "model_role": RESEARCH_MODEL_ROLE,
        "requests": len(frame),
        "status_counts": frame["status"].value_counts().sort_index().to_dict(),
        "model_counts": frame["model_name"].value_counts().sort_index().to_dict(),
    }


def _optional_float(value: object) -> float | None:
    if value is None or pd.isna(value):
        return None
    return float(value)


def _optional_text(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    return str(value)
