from __future__ import annotations

"""
Legacy grouped-median prototype estimator.

The current K5 MVP estimator milestone lives in
`realbooks_cost_model.models.baseline_estimators`. This module remains for
older demos/tests that use canonical modeling-table fields such as
`item_category` and `observed_cost`.
"""

from dataclasses import dataclass
from typing import Any

import pandas as pd

from realbooks_cost_model.data.validators import normalize_optional_zip_code
from realbooks_cost_model.geo.zones import assign_zip_to_initial_zone
from realbooks_cost_model.modeling.credibility import compute_mvp_credibility_score


@dataclass(frozen=True)
class GroupedCostEstimate:
    """JSON-serializable MVP estimate from grouped historical cost observations."""

    zip_code: str | None
    item_category: str
    predicted_cost: float | None
    low_estimate: float | None
    high_estimate: float | None
    fallback_level_used: str
    regional_cost_zone: str | None
    county: str | None
    state: str | None
    observation_count: int
    credibility_score: float
    credibility_label: str
    source_mix: dict[str, float]
    warnings: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a plain dictionary for API responses, tests, and demos."""
        return {
            "zip_code": self.zip_code,
            "item_category": self.item_category,
            "predicted_cost": self.predicted_cost,
            "low_estimate": self.low_estimate,
            "high_estimate": self.high_estimate,
            "fallback_level_used": self.fallback_level_used,
            "regional_cost_zone": self.regional_cost_zone,
            "county": self.county,
            "state": self.state,
            "observation_count": self.observation_count,
            "credibility_score": self.credibility_score,
            "credibility_label": self.credibility_label,
            "source_mix": dict(self.source_mix),
            "warnings": list(self.warnings or []),
        }


class GroupedMedianEstimator:
    """
    Legacy deterministic grouped-median prototype using geographic fallback.

    The fallback order is ZIP, regional cost zone, county, state, then global
    item median. RealBooks/internal observations are treated as the primary
    labeled source; external rows may be present but only affect the returned
    source-mix diagnostic. This is not the canonical quote/resolution path.
    """

    def __init__(
        self,
        min_observations: int = 5,
        cost_column: str = "observed_cost",
        category_column: str = "item_category",
    ) -> None:
        if min_observations <= 0:
            raise ValueError("min_observations must be positive.")

        self.min_observations = min_observations
        self.cost_column = cost_column
        self.category_column = category_column
        self._df: pd.DataFrame | None = None

    def fit(self, observations: pd.DataFrame) -> "GroupedMedianEstimator":
        """
        Store validated observations for grouped median prediction.

        Required columns are `item_category` and `observed_cost` by default.
        Optional geography columns are normalized when present. ZIP codes remain
        strings to preserve leading zeroes.
        """
        missing = {self.category_column, self.cost_column}.difference(observations.columns)
        if missing:
            raise ValueError(f"Missing required estimator columns: {sorted(missing)}")

        df = observations.copy()
        df[self.category_column] = df[self.category_column].map(_normalize_text)
        df[self.cost_column] = pd.to_numeric(df[self.cost_column], errors="coerce")
        df = df[df[self.category_column].notna()]
        df = df[df[self.cost_column].notna()]
        df = df[df[self.cost_column] >= 0]

        if "validation_status" in df.columns:
            status = df["validation_status"].fillna("").astype(str).str.lower()
            df = df[~status.str.startswith("failed")]

        df["zip_code"] = df["zip_code"].map(_normalize_optional_zip) if "zip_code" in df.columns else None
        df["regional_cost_zone"] = (
            df["regional_cost_zone"].where(df["regional_cost_zone"].notna(), df["zip_code"].map(assign_zip_to_initial_zone))
            if "regional_cost_zone" in df.columns
            else df["zip_code"].map(assign_zip_to_initial_zone)
        )

        for column in ("regional_cost_zone", "county", "state", "source_type"):
            if column not in df.columns:
                df[column] = None

        df["regional_cost_zone"] = df["regional_cost_zone"].map(_normalize_optional_label)
        df["county"] = df["county"].map(_normalize_optional_label)
        df["state"] = df["state"].map(lambda value: _normalize_optional_label(value, uppercase=True))
        df["source_type"] = df["source_type"].map(_normalize_optional_label)

        self._df = df.reset_index(drop=True)
        return self

    def predict(
        self,
        item_category: str,
        zip_code: str | int | None = None,
        regional_cost_zone: str | None = None,
        zone: str | None = None,
        county: str | None = None,
        state: str | None = None,
    ) -> dict[str, Any]:
        """
        Estimate cost for a location and item category.

        Returns predicted cost, fallback level, observation count, credibility
        score, source mix, and interquartile bounds. `zone` is accepted as a
        compatibility alias for `regional_cost_zone`.
        """
        if self._df is None:
            raise ValueError("Estimator must be fit before predict.")

        category = _normalize_text(item_category)
        if category is None:
            raise ValueError("item_category is required.")

        normalized_zip = _normalize_optional_zip(zip_code)
        query_zone = _normalize_optional_label(regional_cost_zone or zone)
        if query_zone is None and normalized_zip is not None:
            query_zone = assign_zip_to_initial_zone(normalized_zip)

        query_county = _normalize_optional_label(county)
        query_state = _normalize_optional_label(state, uppercase=True)

        item_df = self._df[self._df[self.category_column] == category]
        candidates = [
            ("zip_code", normalized_zip, self.min_observations),
            ("regional_cost_zone", query_zone, self.min_observations),
            ("county", query_county, self.min_observations),
            ("state", query_state, self.min_observations),
            ("global", None, 1),
        ]

        for fallback_level, value, required_count in candidates:
            if fallback_level == "global":
                cohort = item_df
            elif value is None:
                continue
            else:
                cohort = item_df[item_df[fallback_level] == value]

            if len(cohort) >= required_count:
                return self._summarize(
                    cohort=cohort,
                    zip_code=normalized_zip,
                    item_category=category,
                    fallback_level=fallback_level,
                    regional_cost_zone=query_zone,
                    county=query_county,
                    state=query_state,
                ).to_dict()

        return GroupedCostEstimate(
            zip_code=normalized_zip,
            item_category=category,
            predicted_cost=None,
            low_estimate=None,
            high_estimate=None,
            fallback_level_used="none",
            regional_cost_zone=query_zone,
            county=query_county,
            state=query_state,
            observation_count=0,
            credibility_score=0.0,
            credibility_label="low",
            source_mix={"internal_realbooks": 0.0, "external_benchmark": 0.0},
            warnings=["No valid observations for item_category."],
        ).to_dict()

    def _summarize(
        self,
        cohort: pd.DataFrame,
        zip_code: str | None,
        item_category: str,
        fallback_level: str,
        regional_cost_zone: str | None,
        county: str | None,
        state: str | None,
    ) -> GroupedCostEstimate:
        costs = cohort[self.cost_column]
        observation_count = int(len(cohort))
        source_mix = _source_mix(cohort["source_type"])
        credibility_score = compute_mvp_credibility_score(
            n_observations=observation_count,
            fallback_level=fallback_level,
            source_mix=source_mix,
        )

        return GroupedCostEstimate(
            zip_code=zip_code,
            item_category=item_category,
            predicted_cost=float(costs.median()),
            low_estimate=float(costs.quantile(0.25)),
            high_estimate=float(costs.quantile(0.75)),
            fallback_level_used=fallback_level,
            regional_cost_zone=regional_cost_zone,
            county=county,
            state=state,
            observation_count=observation_count,
            credibility_score=credibility_score,
            credibility_label=_credibility_label(credibility_score),
            source_mix=source_mix,
            warnings=[],
        )


def _normalize_text(value: Any) -> str | None:
    if pd.isna(value):
        return None

    text = str(value).strip().lower()
    return text or None


def _normalize_optional_label(value: Any, uppercase: bool = False) -> str | None:
    if pd.isna(value):
        return None

    text = str(value).strip()
    if not text:
        return None

    return text.upper() if uppercase else text


def _normalize_optional_zip(value: Any) -> str | None:
    try:
        return normalize_optional_zip_code(value)
    except ValueError:
        return None


def _source_mix(source_type: pd.Series) -> dict[str, float]:
    total = len(source_type)
    if total == 0:
        return {"internal_realbooks": 0.0, "external_benchmark": 0.0}

    normalized = source_type.fillna("").astype(str).str.strip().str.lower()
    internal = float((normalized == "internal_realbooks").sum() / total)
    external = float((normalized == "external_benchmark").sum() / total)

    return {
        "internal_realbooks": internal,
        "external_benchmark": external,
    }


def _credibility_label(score: float) -> str:
    if score >= 0.75:
        return "high"
    if score >= 0.50:
        return "moderate_high"
    if score >= 0.25:
        return "moderate"
    return "low"
