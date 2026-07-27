"""Bitemporal external-feature records and leakage-safe selection modes.

External observations are mechanism evidence, context, or priors.  They are
never silently converted into RealBooks transaction truth.  Reference time,
public release time, and repository ingestion time remain separate.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from enum import StrEnum
from hashlib import sha256
from math import isfinite
from pathlib import Path
from typing import Iterable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


BITEMPORAL_SCHEMA_VERSION = "external-feature-bitemporal.v1"
HISTORICAL_AS_OF_SCHEMA_VERSION = "historical-as-of-join.v1"
CURRENT_DOLLAR_RESTATEMENT_SCHEMA_VERSION = "current-dollar-restatement.v1"
EXTERNAL_FEATURE_CONTRACT_VERSION = "external-feature-contract.v1"


class Mechanism(StrEnum):
    LABOR_PRICE = "labor_price"
    MATERIAL_PRICE = "material_price"
    CONTRACTOR_SUPPLY = "contractor_supply"
    DEMAND_SHOCK = "demand_shock"
    PERMIT_FRICTION = "permit_friction"
    PROPERTY_CONTEXT = "property_context"
    BROAD_PRICE_LEVEL = "broad_price_level"
    BENCHMARK_PRIOR = "benchmark_prior"


class SourceRole(StrEnum):
    OBSERVED_MECHANISM = "observed_mechanism"
    TEMPORAL_INDEX = "temporal_index"
    DIAGNOSTIC = "diagnostic"
    BENCHMARK_PRIOR = "benchmark_prior"
    PLAUSIBILITY_BOUND = "plausibility_bound"
    OUTCOME_LABEL_PROHIBITED = "outcome_label_prohibited"


class RevisionStatus(StrEnum):
    PRELIMINARY = "preliminary"
    REVISED = "revised"
    FINAL = "final"
    UNKNOWN = "unknown"


class MissingReason(StrEnum):
    UNRESOLVED_GEOGRAPHY = "unresolved_geography"
    UNPUBLISHED = "unpublished"
    DISCLOSURE_SUPPRESSED = "disclosure_suppressed"
    UNAVAILABLE_AS_OF = "unavailable_as_of"
    UNSUPPORTED_SCOPE = "unsupported_scope"
    SOURCE_ERROR = "source_error"
    INVALID_OBSERVATION = "invalid_observation"
    NOT_APPLICABLE = "not_applicable"
    UNKNOWN = "unknown"


class JoinMode(StrEnum):
    HISTORICAL_AS_OF = "historical_as_of"
    CURRENT_DOLLAR_RESTATEMENT = "current_dollar_restatement"


PROHIBITED_TRAINING_ROLES = {
    SourceRole.BENCHMARK_PRIOR,
    SourceRole.PLAUSIBILITY_BOUND,
    SourceRole.OUTCOME_LABEL_PROHIBITED,
}


class BitemporalExternalFeature(BaseModel):
    """Canonical external observation with bitemporal and role metadata."""

    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    schema_version: Literal["external-feature-bitemporal.v1"] = (
        BITEMPORAL_SCHEMA_VERSION
    )
    source_id: str = Field(..., min_length=1)
    series_id: str = Field(..., min_length=1)
    mechanism: Mechanism
    geo_type: str = Field(..., min_length=1)
    geo_id: str = Field(..., min_length=1)
    geography_type: str | None = None
    geography_id: str | None = None
    geography_vintage: str = "not_recorded_legacy"
    scope_or_trade_id: str = Field(..., min_length=1)
    scope_type: str = "trade_or_scope"
    scope_id: str | None = None
    reference_start: date
    reference_end: date
    release_date: date
    available_at: datetime | None = None
    ingested_at: datetime
    vintage: str = Field(..., min_length=1)
    source_vintage: str | None = None
    revision_status: RevisionStatus
    value: float | None = None
    unit: str | None = None
    base_period: str | None = None
    source_role: SourceRole
    training_eligible: bool = False
    missing_reason: MissingReason | None = None
    source_url: str | None = None
    redistribution_status: str | None = None
    transformation_version: str | None = None
    raw_snapshot_checksum: str = "not_recorded_legacy"
    license_or_terms_note: str = "not_recorded_legacy"

    @model_validator(mode="before")
    @classmethod
    def _populate_additive_canonical_fields(cls, value: object) -> object:
        """Migrate v1 fixtures while emitting the complete operational schema."""

        if not isinstance(value, dict):
            return value
        payload = dict(value)
        payload.setdefault("geography_type", payload.get("geo_type"))
        payload.setdefault("geography_id", payload.get("geo_id"))
        payload.setdefault("scope_id", payload.get("scope_or_trade_id"))
        payload.setdefault("source_vintage", payload.get("vintage"))
        if payload.get("available_at") is None and payload.get("release_date") is not None:
            release = date.fromisoformat(str(payload["release_date"]))
            payload["available_at"] = datetime.combine(
                release, datetime.min.time(), tzinfo=timezone.utc
            )
        return payload

    @field_validator("available_at", "ingested_at")
    @classmethod
    def _timezone_required(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("external availability timestamps must be timezone-aware")
        return value.astimezone(timezone.utc)

    @field_validator("value")
    @classmethod
    def _finite_value(cls, value: float | None) -> float | None:
        if value is not None and not isfinite(value):
            raise ValueError("value must be finite when present")
        return value

    @model_validator(mode="after")
    def _temporal_and_role_contract(self) -> "BitemporalExternalFeature":
        if self.reference_start > self.reference_end:
            raise ValueError("reference_start must be on or before reference_end")
        if self.ingested_at.date() < self.release_date:
            raise ValueError("ingested_at cannot precede the public release_date")
        if self.available_at is None:
            raise ValueError("available_at is required")
        if self.available_at.date() < self.release_date:
            raise ValueError("available_at cannot precede the public release_date")
        if self.ingested_at < self.available_at:
            raise ValueError("ingested_at cannot precede available_at")
        if self.geography_type != self.geo_type or self.geography_id != self.geo_id:
            raise ValueError("canonical and legacy geography identifiers must agree")
        if self.scope_id != self.scope_or_trade_id:
            raise ValueError("canonical and legacy scope identifiers must agree")
        if self.source_vintage != self.vintage:
            raise ValueError("canonical and legacy source vintages must agree")
        if self.value is None:
            if self.missing_reason is None:
                raise ValueError("a missing observation requires missing_reason")
            if self.training_eligible:
                raise ValueError("a missing observation cannot be training eligible")
        else:
            if self.missing_reason is not None:
                raise ValueError("a present observation cannot have missing_reason")
            if not self.unit:
                raise ValueError("a present observation requires unit")
        if (
            self.source_role in PROHIBITED_TRAINING_ROLES
            and self.training_eligible
        ):
            raise ValueError(
                f"source role {self.source_role.value!r} is never training eligible"
            )
        return self

    @property
    def natural_key(self) -> tuple[object, ...]:
        """Identity of one released version; value is deliberately excluded."""
        return (
            self.source_id,
            self.series_id,
            self.mechanism.value,
            self.geo_type,
            self.geo_id,
            self.scope_or_trade_id,
            self.reference_start,
            self.reference_end,
            self.release_date,
            self.vintage,
        )

    @property
    def query_key(self) -> tuple[str, ...]:
        """Fields identifying a series/location/scope before revision choice."""
        return (
            self.source_id,
            self.series_id,
            self.mechanism.value,
            self.geo_type,
            self.geo_id,
            self.scope_or_trade_id,
        )


class ExternalFeatureStore(BaseModel):
    """Validated immutable snapshot with deterministic revision handling."""

    model_config = ConfigDict(frozen=True)

    schema_version: Literal["external-feature-bitemporal.v1"] = (
        BITEMPORAL_SCHEMA_VERSION
    )
    observations: tuple[BitemporalExternalFeature, ...]

    @model_validator(mode="after")
    def _reject_conflicting_natural_keys(self) -> "ExternalFeatureStore":
        seen: dict[tuple[object, ...], BitemporalExternalFeature] = {}
        for observation in self.observations:
            previous = seen.get(observation.natural_key)
            if previous is not None:
                kind = "duplicate" if previous == observation else "conflicting"
                raise ValueError(
                    f"{kind} observations share a bitemporal natural key: "
                    f"{observation.natural_key}"
                )
            seen[observation.natural_key] = observation
        return self

    @property
    def snapshot_id(self) -> str:
        payload = [
            item.model_dump(mode="json")
            for item in sorted(self.observations, key=_observation_sort_key)
        ]
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return sha256(canonical.encode("utf-8")).hexdigest()[:16]


class HistoricalAsOfSelection(BaseModel):
    """Selected observation or explicit missingness for one as-of query."""

    model_config = ConfigDict(frozen=True)

    query_key: tuple[str, ...]
    observation: BitemporalExternalFeature | None = None
    missing_reason: MissingReason | None = None

    @model_validator(mode="after")
    def _result_contract(self) -> "HistoricalAsOfSelection":
        if self.observation is None and self.missing_reason is None:
            raise ValueError("an unresolved as-of selection requires missing_reason")
        if self.observation is not None:
            if self.observation.value is None:
                if self.missing_reason != self.observation.missing_reason:
                    raise ValueError(
                        "a selected missing observation must preserve its missing_reason"
                    )
            elif self.missing_reason is not None:
                raise ValueError("a present selected observation cannot be missing")
        return self


class HistoricalAsOfArtifact(BaseModel):
    """Artifact that can only represent release-date-safe historical joins."""

    model_config = ConfigDict(frozen=True)

    schema_version: Literal["historical-as-of-join.v1"] = (
        HISTORICAL_AS_OF_SCHEMA_VERSION
    )
    join_mode: Literal["historical_as_of"] = JoinMode.HISTORICAL_AS_OF.value
    feature_contract_version: str = EXTERNAL_FEATURE_CONTRACT_VERSION
    source_snapshot_id: str = Field(..., min_length=1)
    prediction_timestamp: datetime
    generated_at: datetime
    selections: tuple[HistoricalAsOfSelection, ...]

    @field_validator("prediction_timestamp", "generated_at")
    @classmethod
    def _timezone_required(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("artifact timestamps must be timezone-aware")
        return value.astimezone(timezone.utc)


class RestatementIndexSelection(BaseModel):
    """One approved source/base index pair used in a restatement."""

    model_config = ConfigDict(frozen=True)

    source_observation: BitemporalExternalFeature
    target_observation: BitemporalExternalFeature

    @model_validator(mode="after")
    def _compatible_series(self) -> "RestatementIndexSelection":
        source = self.source_observation
        target = self.target_observation
        if source.query_key != target.query_key:
            raise ValueError("restatement source and target must use one series")
        if source.value is None or target.value is None:
            raise ValueError("restatement indexes cannot be missing")
        if source.value <= 0 or target.value <= 0:
            raise ValueError("restatement indexes must be positive")
        if source.revision_status not in {
            RevisionStatus.REVISED,
            RevisionStatus.FINAL,
        }:
            raise ValueError("source restatement index must be revised or final")
        if target.revision_status not in {
            RevisionStatus.REVISED,
            RevisionStatus.FINAL,
        }:
            raise ValueError("target restatement index must be revised or final")
        return self


class CurrentDollarRestatementArtifact(BaseModel):
    """Current-dollar transformation metadata; never an as-of artifact."""

    model_config = ConfigDict(frozen=True)

    schema_version: Literal["current-dollar-restatement.v1"] = (
        CURRENT_DOLLAR_RESTATEMENT_SCHEMA_VERSION
    )
    join_mode: Literal["current_dollar_restatement"] = (
        JoinMode.CURRENT_DOLLAR_RESTATEMENT.value
    )
    feature_contract_version: str = EXTERNAL_FEATURE_CONTRACT_VERSION
    source_snapshot_id: str = Field(..., min_length=1)
    restatement_base_period: str = Field(..., min_length=1)
    index_vintage: str = Field(..., min_length=1)
    restatement_generated_at: datetime
    labor_share_assumption: float = Field(..., ge=0.0, le=1.0)
    material_share_assumption: float = Field(..., ge=0.0, le=1.0)
    transformation_formula_version: str = Field(..., min_length=1)
    selections: tuple[RestatementIndexSelection, ...]

    @field_validator("restatement_generated_at")
    @classmethod
    def _timezone_required(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("restatement_generated_at must be timezone-aware")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def _shares(self) -> "CurrentDollarRestatementArtifact":
        total = self.labor_share_assumption + self.material_share_assumption
        if total > 1.0 + 1e-9:
            raise ValueError("labor and material share assumptions cannot exceed 1")
        mechanisms = [
            selection.source_observation.mechanism
            for selection in self.selections
        ]
        if len(mechanisms) != len(set(mechanisms)):
            raise ValueError("a restatement can contain only one series per mechanism")
        if (
            self.labor_share_assumption > 0
            and Mechanism.LABOR_PRICE not in mechanisms
        ):
            raise ValueError("positive labor share requires a labor-price index")
        if (
            self.material_share_assumption > 0
            and Mechanism.MATERIAL_PRICE not in mechanisms
        ):
            raise ValueError("positive material share requires a material-price index")
        return self


def historical_as_of_selection(
    store: ExternalFeatureStore,
    query_key: tuple[str, ...],
    *,
    prediction_timestamp: datetime,
) -> HistoricalAsOfSelection:
    """Select the latest observation publicly released by prediction time."""
    timestamp = _utc_timestamp(prediction_timestamp, "prediction_timestamp")
    candidates = [
        item
        for item in store.observations
        if item.query_key == query_key and item.available_at <= timestamp
    ]
    if not candidates:
        return HistoricalAsOfSelection(
            query_key=query_key,
            missing_reason=MissingReason.UNAVAILABLE_AS_OF,
        )
    selected = max(candidates, key=_revision_selection_key)
    if selected.value is None:
        return HistoricalAsOfSelection(
            query_key=query_key,
            observation=selected,
            missing_reason=selected.missing_reason,
        )
    return HistoricalAsOfSelection(query_key=query_key, observation=selected)


def build_historical_as_of_artifact(
    store: ExternalFeatureStore,
    query_keys: Iterable[tuple[str, ...]],
    *,
    prediction_timestamp: datetime,
    generated_at: datetime,
) -> HistoricalAsOfArtifact:
    """Build a deterministic as-of artifact from explicit timestamps."""
    unique_keys = tuple(sorted(set(query_keys)))
    selections = tuple(
        historical_as_of_selection(
            store, key, prediction_timestamp=prediction_timestamp
        )
        for key in unique_keys
    )
    return HistoricalAsOfArtifact(
        source_snapshot_id=store.snapshot_id,
        prediction_timestamp=prediction_timestamp,
        generated_at=generated_at,
        selections=selections,
    )


def select_restatement_index(
    store: ExternalFeatureStore,
    query_key: tuple[str, ...],
    *,
    reference_date: date,
    restatement_generated_at: datetime,
) -> BitemporalExternalFeature:
    """Select the latest approved revised/final index for one reference date."""
    generated_at = _utc_timestamp(
        restatement_generated_at, "restatement_generated_at"
    )
    candidates = [
        item
        for item in store.observations
        if item.query_key == query_key
        and item.reference_start <= reference_date <= item.reference_end
        and item.available_at <= generated_at
        and item.value is not None
        and item.revision_status
        in {RevisionStatus.REVISED, RevisionStatus.FINAL}
        and item.mechanism in {Mechanism.LABOR_PRICE, Mechanism.MATERIAL_PRICE}
    ]
    if not candidates:
        raise ValueError(
            "no approved revised/final restatement index is available for "
            f"{query_key} at {reference_date.isoformat()}"
        )
    return max(candidates, key=_revision_selection_key)


def build_current_dollar_restatement_artifact(
    store: ExternalFeatureStore,
    requests: Iterable[tuple[tuple[str, ...], date, date]],
    *,
    restatement_base_period: str,
    restatement_generated_at: datetime,
    labor_share_assumption: float,
    material_share_assumption: float,
    transformation_formula_version: str = "weighted-index-share.v1",
) -> CurrentDollarRestatementArtifact:
    """Build a restatement artifact from explicit series/source/target dates."""
    selections: list[RestatementIndexSelection] = []
    for query_key, source_date, target_date in sorted(
        requests, key=lambda item: (item[0], item[1], item[2])
    ):
        source = select_restatement_index(
            store,
            query_key,
            reference_date=source_date,
            restatement_generated_at=restatement_generated_at,
        )
        target = select_restatement_index(
            store,
            query_key,
            reference_date=target_date,
            restatement_generated_at=restatement_generated_at,
        )
        selections.append(
            RestatementIndexSelection(
                source_observation=source,
                target_observation=target,
            )
        )
    if not selections:
        raise ValueError("at least one restatement index request is required")
    vintages = sorted(
        {
            observation.vintage
            for selection in selections
            for observation in (
                selection.source_observation,
                selection.target_observation,
            )
        }
    )
    return CurrentDollarRestatementArtifact(
        source_snapshot_id=store.snapshot_id,
        restatement_base_period=restatement_base_period,
        index_vintage=";".join(vintages),
        restatement_generated_at=restatement_generated_at,
        labor_share_assumption=labor_share_assumption,
        material_share_assumption=material_share_assumption,
        transformation_formula_version=transformation_formula_version,
        selections=tuple(selections),
    )


def restate_amount(
    amount: float,
    artifact: CurrentDollarRestatementArtifact,
) -> float:
    """Apply the declared weighted index formula to a historical amount."""
    if not isfinite(float(amount)) or amount < 0:
        raise ValueError("amount must be finite and nonnegative")
    labor_factor = 1.0
    material_factor = 1.0
    for selection in artifact.selections:
        mechanism = selection.source_observation.mechanism
        factor = (
            float(selection.target_observation.value)
            / float(selection.source_observation.value)
        )
        if mechanism == Mechanism.LABOR_PRICE:
            labor_factor = factor
        elif mechanism == Mechanism.MATERIAL_PRICE:
            material_factor = factor
    unchanged_share = (
        1.0
        - artifact.labor_share_assumption
        - artifact.material_share_assumption
    )
    combined = (
        artifact.labor_share_assumption * labor_factor
        + artifact.material_share_assumption * material_factor
        + unchanged_share
    )
    return float(amount) * combined


def write_join_artifact(
    artifact: HistoricalAsOfArtifact | CurrentDollarRestatementArtifact,
    path: str | Path,
) -> Path:
    """Write a mode-specific artifact and reject misleading filenames."""
    target = Path(path)
    required_token = (
        "historical_as_of"
        if isinstance(artifact, HistoricalAsOfArtifact)
        else "current_dollar_restatement"
    )
    if required_token not in target.stem:
        raise ValueError(
            f"{artifact.join_mode} artifacts require {required_token!r} in filename"
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        artifact.model_dump_json(indent=2), encoding="utf-8"
    )
    return target


def _utc_timestamp(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(timezone.utc)


def _revision_selection_key(
    item: BitemporalExternalFeature,
) -> tuple[object, ...]:
    revision_rank = {
        RevisionStatus.UNKNOWN: 0,
        RevisionStatus.PRELIMINARY: 1,
        RevisionStatus.REVISED: 2,
        RevisionStatus.FINAL: 3,
    }
    return (
        item.release_date,
        revision_rank[item.revision_status],
        item.vintage,
        item.ingested_at,
        item.reference_end,
        item.reference_start,
    )


def _observation_sort_key(item: BitemporalExternalFeature) -> tuple[str, ...]:
    return tuple(str(value) for value in (*item.natural_key, item.ingested_at))
