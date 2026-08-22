"""Reviewed competitive gold-set intake without fabricated outcome support."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
import json
import math
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator

from realbooks_cost_model.pricing.scope_catalog import ScopeCatalog, load_scope_catalog


GOLD_SET_CONTRACT_VERSION = "reviewed-rehab-gold-set.v1"
GOLD_SET_READINESS_VERSION = "reviewed-rehab-gold-set-readiness.v1"


class GoldEvidenceStatus(StrEnum):
    pending_review = "pending_review"
    reviewed_admissible = "reviewed_admissible"
    reviewed_rejected = "reviewed_rejected"
    synthetic_fixture = "synthetic_fixture"


class GoldSetObservation(BaseModel):
    """One scope-aligned project observation across distinct financial stages."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    contract_version: str = GOLD_SET_CONTRACT_VERSION
    observation_id: str = Field(min_length=1)
    property_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    job_scope_id: str = Field(min_length=1)
    scope_id: str = Field(min_length=3)
    action: str = Field(min_length=1)
    quantity: float = Field(gt=0, allow_inf_nan=False)
    unit: str = Field(min_length=1)
    includes_labor: bool
    includes_material: bool
    includes_equipment: bool
    country: str = "US"
    state: str = Field(pattern=r"^[A-Z]{2}$")
    county: str | None = None
    market: str | None = None
    zip_code: str = Field(pattern=r"^\d{5}$")
    property_characteristics_json: str = "{}"
    contractor_provider_token: str = Field(min_length=8)
    quote_date: date | None = None
    economic_date: date
    contractor_quote: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    accepted_bid: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    approved_contract: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    original_scope_final_paid: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    approved_scope_growth_amount: float = Field(default=0, ge=0, allow_inf_nan=False)
    quantity_change_amount: float = Field(default=0, ge=0, allow_inf_nan=False)
    change_orders_amount: float = Field(default=0, ge=0, allow_inf_nan=False)
    total_final_paid: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    source_identity: str = Field(min_length=1)
    evidence_status: GoldEvidenceStatus
    reviewer: str | None = None
    review_timestamp: datetime | None = None
    review_notes: str | None = None
    is_synthetic: bool = False

    @model_validator(mode="after")
    def reconcile_and_govern(self) -> "GoldSetObservation":
        try:
            decoded = json.loads(self.property_characteristics_json)
        except json.JSONDecodeError as exc:
            raise ValueError("property_characteristics_json must be valid JSON") from exc
        if not isinstance(decoded, dict):
            raise ValueError("property_characteristics_json must contain an object")
        reviewed = self.evidence_status in {
            GoldEvidenceStatus.reviewed_admissible,
            GoldEvidenceStatus.reviewed_rejected,
        }
        if reviewed and not (self.reviewer and self.review_timestamp):
            raise ValueError("reviewed observations require reviewer and review_timestamp")
        if self.is_synthetic != (self.evidence_status == GoldEvidenceStatus.synthetic_fixture):
            raise ValueError("synthetic rows must use synthetic_fixture status and vice versa")
        if self.accepted_bid is not None and self.contractor_quote is None:
            raise ValueError("accepted bid requires a contractor quote stage")
        if self.original_scope_final_paid is None:
            if self.total_final_paid is not None or any(
                value > 0
                for value in (
                    self.approved_scope_growth_amount,
                    self.quantity_change_amount,
                    self.change_orders_amount,
                )
            ):
                raise ValueError("final-paid adjustments require original_scope_final_paid")
        else:
            if self.total_final_paid is None:
                raise ValueError("original_scope_final_paid requires total_final_paid")
            expected = (
                self.original_scope_final_paid
                + self.approved_scope_growth_amount
                + self.quantity_change_amount
                + self.change_orders_amount
            )
            if not math.isclose(self.total_final_paid, expected, abs_tol=0.01):
                raise ValueError("total_final_paid does not reconcile to original scope and changes")
        return self


GOLD_SET_COLUMNS = tuple(GoldSetObservation.model_fields)


def blank_gold_set_frame() -> pd.DataFrame:
    """Return a header-only intake surface; absent observations stay absent."""

    return pd.DataFrame(columns=GOLD_SET_COLUMNS)


def load_gold_set(
    source: str | Path | pd.DataFrame,
    *,
    catalog: ScopeCatalog | None = None,
    include_synthetic: bool = False,
) -> list[GoldSetObservation]:
    """Load, validate, and scope-check future reviewed observations."""

    frame = source.copy() if isinstance(source, pd.DataFrame) else pd.read_csv(source, dtype=str)
    missing = set(GOLD_SET_COLUMNS).difference(frame.columns)
    if missing:
        raise ValueError(f"gold-set intake missing columns: {sorted(missing)}")
    if frame.empty:
        return []
    observations: list[GoldSetObservation] = []
    scope_catalog = catalog or load_scope_catalog()
    for raw in frame.loc[:, GOLD_SET_COLUMNS].to_dict(orient="records"):
        payload = {key: (None if pd.isna(value) or value == "" else value) for key, value in raw.items()}
        for key in ("approved_scope_growth_amount", "quantity_change_amount", "change_orders_amount"):
            if payload[key] is None:
                payload[key] = 0
        observation = GoldSetObservation.model_validate(payload)
        scope = scope_catalog.get(observation.scope_id)
        if (observation.unit, observation.action) != (scope.unit, scope.work_action):
            raise ValueError(
                f"gold-set scope unit/action mismatch for {observation.scope_id}: "
                f"{observation.unit}/{observation.action} != {scope.unit}/{scope.work_action}"
            )
        if include_synthetic or not observation.is_synthetic:
            observations.append(observation)
    ids = [row.observation_id for row in observations]
    if len(ids) != len(set(ids)):
        raise ValueError("gold-set observation_id must be unique")
    return observations


def gold_set_readiness(
    observations: Iterable[GoldSetObservation],
    *,
    priority_scope_ids: Iterable[str],
    recommended_jobs: int = 20,
) -> pd.DataFrame:
    """Report actual reviewed final-paid support; never count missing rows as zero cost."""

    rows = [
        row
        for row in observations
        if row.evidence_status == GoldEvidenceStatus.reviewed_admissible
        and not row.is_synthetic
        and row.original_scope_final_paid is not None
    ]
    records: list[dict[str, Any]] = []
    for scope_id in priority_scope_ids:
        scoped = [row for row in rows if row.scope_id == scope_id]
        markets = {row.market for row in scoped if row.market}
        economic_dates = sorted(row.economic_date for row in scoped)
        records.append(
            {
                "readiness_version": GOLD_SET_READINESS_VERSION,
                "scope_id": scope_id,
                "reviewed_final_paid_jobs": len({row.job_scope_id for row in scoped}),
                "independent_contractors": len({row.contractor_provider_token for row in scoped}),
                "independent_properties": len({row.property_id for row in scoped}),
                "florida_markets": len(markets),
                "economic_date_min": economic_dates[0].isoformat() if economic_dates else None,
                "economic_date_max": economic_dates[-1].isoformat() if economic_dates else None,
                "future_time_holdout_available": len(set(economic_dates)) >= 2,
                "recommended_job_collection_goal": recommended_jobs,
                "status": "ready_for_candidate_evaluation" if len({row.job_scope_id for row in scoped}) >= recommended_jobs and len(markets) >= 2 else "NOT_READY",
            }
        )
    return pd.DataFrame(records)

