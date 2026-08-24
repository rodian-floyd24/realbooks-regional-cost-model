"""Auditable, additive time and market normalization records.

Normalization v2 never mutates canonical nominal evidence.  It emits a frozen
record containing the raw amount, independently reproducible Decimal factors,
separate time and market-time candidates, bitemporal lineage, and explicit
abstention reasons.  A candidate record is not a production promotion.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import StrEnum
from pathlib import Path
from typing import Any, Iterable, Literal, Mapping

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from realbooks_cost_model.external.bitemporal import (
    BitemporalExternalFeature,
    ExternalFeatureStore,
    Mechanism,
    RevisionStatus,
)


NORMALIZATION_SCHEMA_VERSION = "pricing-normalization.v2"
NORMALIZATION_METHOD_VERSION = "decimal-time-market-normalization.v2"
CALCULATION_PRECISION = "decimal_unrounded"
MARKET_IDENTITY_FACTOR = Decimal("1")
NORMALIZATION_CONTRACT_VERSION = "pricing-normalization-contract.v2"
DEFAULT_NORMALIZATION_CONTRACT_PATH = (
    Path(__file__).resolve().parents[3]
    / "data/contracts/training/pricing_normalization.v2.json"
)
INSURANCE_EFFECTIVE_FROM = date(2026, 4, 1)
INSURANCE_EFFECTIVE_TO = date(2026, 6, 30)
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_ISO_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")


class AmountBasis(StrEnum):
    """Financial grain of the nominal amount."""

    UNIT_COST = "unit_cost"
    SCOPE_JOB_COST = "scope_job_cost"
    TRANSACTION_TOTAL = "transaction_total"
    LINE_ITEM_TOTAL = "line_item_total"
    SYSTEM_ALLOWANCE = "system_allowance"
    CREW_HOURLY_RATE = "crew_hourly_rate"
    MANHOURS_PER_UNIT = "manhours_per_unit"
    UNKNOWN = "unknown"


class ComponentKind(StrEnum):
    """Financial component represented by an amount or index."""

    LABOR = "labor"
    MATERIAL = "material"
    EQUIPMENT = "equipment"
    ALL_IN = "all_in"
    UNKNOWN = "unknown"


class NormalizationStatus(StrEnum):
    """Disposition of one additive normalization record."""

    CANDIDATE = "candidate_not_promoted"
    NO_ADJUSTMENT = "documented_no_adjustment"
    INELIGIBLE = "ineligible"


class TemporalEvidenceStatus(StrEnum):
    """Disposition of temporal evidence independent of the overall record."""

    APPLIED = "candidate_applied"
    DOCUMENTED_REFERENCE = "documented_reference_factor_one"
    UNAVAILABLE = "unavailable"
    BLOCKED = "ineligible_or_blocked"


class MarketEvidenceStatus(StrEnum):
    """Disposition of market evidence independent of market identity."""

    CANDIDATE_APPLIED = "candidate_applied_not_promoted"
    IDENTITY_ONLY = "identity_only_no_price_effect"
    UNAVAILABLE = "unavailable"
    BLOCKED = "ineligible_or_blocked"


class MarketFactorAuthorizationStatus(StrEnum):
    """Governed, non-serving authorization state for market-factor evidence."""

    AUTHORIZED_CANDIDATE = "authorized_candidate_not_promoted"


class PriceEffectiveInterval(BaseModel):
    """Source-price interval, deliberately separate from audit timestamps."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    effective_from: date
    effective_to: date
    resolution: str = Field(min_length=1)

    @model_validator(mode="after")
    def _ordered(self) -> "PriceEffectiveInterval":
        if self.effective_to < self.effective_from:
            raise ValueError("price effective interval is reversed")
        return self


class MarketAllocationV2(BaseModel):
    """One retained cross-boundary allocation for a source market."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    market_id: str = Field(min_length=1)
    allocation: Decimal = Field(ge=0, le=1)


class GeographyLineageV2(BaseModel):
    """Hash-bound publication lineage for one geography definition."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    publisher: str = Field(min_length=1)
    publication_vintage: str = Field(min_length=1)
    publication_as_of: datetime
    artifact_sha256: str
    valid_through: datetime | None = None

    @field_validator("publication_as_of")
    @classmethod
    def _aware_timestamp(cls, value: datetime) -> datetime:
        return _aware_utc(value, "geography publication_as_of")

    @field_validator("valid_through")
    @classmethod
    def _aware_valid_through(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _aware_utc(value, "geography valid_through")

    @field_validator("artifact_sha256")
    @classmethod
    def _valid_hash(cls, value: str) -> str:
        return _sha256(value, "geography artifact_sha256")

    @model_validator(mode="after")
    def _validity_window(self) -> "GeographyLineageV2":
        if self.valid_through is not None and self.valid_through < self.publication_as_of:
            raise ValueError("geography valid_through predates publication")
        return self


class MarketIdentityV2(BaseModel):
    """Resolved source-market identity; identity alone never changes price."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    market_id: str = Field(min_length=1)
    market_level: str = Field(min_length=1)
    resolution_method: str = Field(min_length=1)
    confidence: Decimal = Field(ge=0, le=1)
    allocations: tuple[MarketAllocationV2, ...] = ()
    geography_lineage: GeographyLineageV2

    @model_validator(mode="after")
    def _allocation_contract(self) -> "MarketIdentityV2":
        identifiers = [item.market_id for item in self.allocations]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("market allocations cannot repeat a market_id")
        if self.allocations:
            total = sum((item.allocation for item in self.allocations), Decimal("0"))
            if abs(total - Decimal("1")) > Decimal("0.000001"):
                raise ValueError("market allocations must sum to one")
        return self


class NormalizationAnchorV2(BaseModel):
    """Explicit target market and period for candidate normalization."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    market_id: str = Field(min_length=1)
    period: str = Field(min_length=1)
    effective_from: date
    effective_to: date
    geography_lineage: GeographyLineageV2

    @model_validator(mode="after")
    def _ordered(self) -> "NormalizationAnchorV2":
        if self.effective_to < self.effective_from:
            raise ValueError("normalization anchor interval is reversed")
        return self


class IndexObservationV2(BaseModel):
    """One publication-vintage-bound price-index observation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_id: str = Field(min_length=1)
    publisher: str = Field(min_length=1)
    publication_vintage: str = Field(min_length=1)
    publication_as_of: datetime
    period: str = Field(min_length=1)
    period_effective_from: date
    period_effective_to: date
    value: Decimal = Field(gt=0)
    component_kind: ComponentKind
    price_basis: str = Field(min_length=1)
    revision_policy: str = Field(min_length=1)
    artifact_sha256: str

    @field_validator("publication_as_of")
    @classmethod
    def _aware_timestamp(cls, value: datetime) -> datetime:
        return _aware_utc(value, "publication_as_of")

    @field_validator("artifact_sha256")
    @classmethod
    def _valid_hash(cls, value: str) -> str:
        return _sha256(value, "artifact_sha256")

    @model_validator(mode="after")
    def _ordered_period(self) -> "IndexObservationV2":
        if self.period_effective_to < self.period_effective_from:
            raise ValueError("index observation effective interval is reversed")
        return self


class TemporalIndexEvidenceV2(BaseModel):
    """Compatible source/target observations from one temporal series."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: IndexObservationV2
    target: IndexObservationV2
    valid_through: datetime | None = None

    @field_validator("valid_through")
    @classmethod
    def _aware_valid_through(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _aware_utc(value, "valid_through")

    @model_validator(mode="after")
    def _same_series(self) -> "TemporalIndexEvidenceV2":
        fields = ("series_id", "publisher", "component_kind", "price_basis")
        for field in fields:
            if getattr(self.source, field) != getattr(self.target, field):
                raise ValueError(f"temporal observations disagree on {field}")
        if (
            self.source.period == self.target.period
            and (
                self.source.value != self.target.value
                or self.source.period_effective_from
                != self.target.period_effective_from
                or self.source.period_effective_to != self.target.period_effective_to
            )
        ):
            raise ValueError(
                "same-period observations must have identical intervals and values"
            )
        latest_publication = max(
            self.source.publication_as_of, self.target.publication_as_of
        )
        if self.valid_through is not None and self.valid_through < latest_publication:
            raise ValueError("temporal valid_through predates publication")
        return self


class MarketFactorEvidenceV2(BaseModel):
    """Separate candidate evidence for a market price effect."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_id: str = Field(min_length=1)
    series_version: str = Field(min_length=1)
    publisher: str = Field(min_length=1)
    publication_vintage: str = Field(min_length=1)
    publication_as_of: datetime
    revision_policy: str = Field(min_length=1)
    valid_through: datetime | None = None
    component_kind: ComponentKind
    price_basis: str = Field(min_length=1)
    source_market_id: str = Field(min_length=1)
    target_market_id: str = Field(min_length=1)
    source_factor: Decimal = Field(gt=0)
    target_factor: Decimal = Field(gt=0)
    evidence_status: MarketFactorAuthorizationStatus
    artifact_sha256: str

    @field_validator("publication_as_of")
    @classmethod
    def _aware_timestamp(cls, value: datetime) -> datetime:
        return _aware_utc(value, "market publication_as_of")

    @field_validator("valid_through")
    @classmethod
    def _aware_valid_through(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _aware_utc(value, "market valid_through")

    @field_validator("artifact_sha256")
    @classmethod
    def _valid_hash(cls, value: str) -> str:
        return _sha256(value, "artifact_sha256")

    @model_validator(mode="after")
    def _validity_window(self) -> "MarketFactorEvidenceV2":
        if self.valid_through is not None and self.valid_through < self.publication_as_of:
            raise ValueError("market valid_through predates publication")
        return self


class NormalizationInputV2(BaseModel):
    """Validated input to the additive normalization calculation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    input_record_id: str = Field(min_length=1)
    source_system: str = Field(min_length=1)
    raw_nominal_value: Decimal | None = Field(..., ge=0)
    currency: str
    amount_basis: AmountBasis
    component_kind: ComponentKind
    price_basis: str = Field(min_length=1)
    price_effective: PriceEffectiveInterval | None
    ingested_at: datetime | None = None
    exported_at: datetime | None = None
    observed_at: datetime | None = None
    source_market: MarketIdentityV2 | None = None
    anchor: NormalizationAnchorV2
    temporal_evidence: TemporalIndexEvidenceV2 | None = None
    market_evidence: MarketFactorEvidenceV2 | None = None
    as_of: datetime
    already_time_normalized: bool = False
    already_market_normalized: bool = False
    adjustment_dependencies: tuple[str, ...] = ()
    disposition_reason_codes: tuple[str, ...] = ()
    source_artifact_sha256: str
    upstream_artifact_sha256: str | None = None

    @field_validator("currency")
    @classmethod
    def _iso_currency(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not _ISO_CURRENCY_PATTERN.fullmatch(normalized):
            raise ValueError("currency must be a three-letter ISO code")
        return normalized

    @field_validator("price_basis")
    @classmethod
    def _normalized_price_basis(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("price_basis cannot be blank")
        return normalized

    @field_validator("input_record_id", "source_system")
    @classmethod
    def _privacy_safe_id(cls, value: str) -> str:
        stripped = value.strip()
        if any(token in stripped for token in ("/", "\\", "..", "@")):
            raise ValueError("lineage identifiers must be privacy-safe opaque values")
        return stripped

    @field_validator("as_of", "ingested_at", "exported_at", "observed_at")
    @classmethod
    def _aware_timestamps(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _aware_utc(value, "normalization timestamp")

    @field_validator("source_artifact_sha256", "upstream_artifact_sha256")
    @classmethod
    def _valid_hashes(cls, value: str | None) -> str | None:
        return None if value is None else _sha256(value, "artifact SHA-256")

    @field_validator("adjustment_dependencies", "disposition_reason_codes")
    @classmethod
    def _ordered_unique_values(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not item.strip() for item in value):
            raise ValueError("reason and dependency identifiers cannot be blank")
        return tuple(sorted(set(value)))

    @field_validator("adjustment_dependencies")
    @classmethod
    def _privacy_safe_dependencies(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(any(token in item for token in ("/", "\\", "..", "@")) for item in value):
            raise ValueError("adjustment dependencies must be privacy-safe opaque values")
        return value

    @model_validator(mode="after")
    def _adjustment_lineage(self) -> "NormalizationInputV2":
        if (
            self.already_time_normalized or self.already_market_normalized
        ) and not self.adjustment_dependencies:
            raise ValueError(
                "already-normalized inputs require adjustment dependency lineage"
            )
        return self


class NormalizationRecordV2(BaseModel):
    """Frozen canonical result; raw and normalized values are never conflated."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["pricing-normalization.v2"] = NORMALIZATION_SCHEMA_VERSION
    method_version: Literal["decimal-time-market-normalization.v2"] = (
        NORMALIZATION_METHOD_VERSION
    )
    input_record_id: str
    source_system: str
    raw_nominal_value: Decimal | None
    currency: str
    amount_basis: AmountBasis
    component_kind: ComponentKind
    price_basis: str
    price_effective: PriceEffectiveInterval | None
    ingested_at: datetime | None
    exported_at: datetime | None
    observed_at: datetime | None
    source_market: MarketIdentityV2 | None
    anchor: NormalizationAnchorV2
    temporal_evidence: TemporalIndexEvidenceV2 | None
    market_evidence: MarketFactorEvidenceV2 | None
    temporal_evidence_status: TemporalEvidenceStatus
    market_evidence_status: MarketEvidenceStatus
    temporal_factor: Decimal | None
    market_factor: Decimal | None
    time_normalized_value: Decimal | None
    market_time_normalized_value: Decimal | None
    calculation_precision: Literal["decimal_unrounded"] = CALCULATION_PRECISION
    status: NormalizationStatus
    reason_codes: tuple[str, ...]
    adjustment_dependencies: tuple[str, ...]
    source_artifact_sha256: str
    upstream_artifact_sha256: str | None
    as_of: datetime
    promotion_status: Literal["not_promoted"] = "not_promoted"
    record_sha256: str

    @field_validator("record_sha256", "source_artifact_sha256")
    @classmethod
    def _valid_required_hashes(cls, value: str) -> str:
        return _sha256(value, "record hash")

    @model_validator(mode="after")
    def _formula_integrity(self) -> "NormalizationRecordV2":
        if self.raw_nominal_value is None:
            if self.time_normalized_value is not None or (
                self.market_time_normalized_value is not None
            ):
                raise ValueError("missing nominal value cannot produce normalized values")
            return self
        if self.temporal_factor is None:
            if self.time_normalized_value is not None:
                raise ValueError("time-normalized value requires a temporal factor")
        elif self.time_normalized_value != (
            self.raw_nominal_value * self.temporal_factor
        ):
            raise ValueError("time-normalized value violates the declared formula")
        if self.temporal_evidence is not None and self.temporal_factor is not None:
            expected = (
                self.temporal_evidence.target.value
                / self.temporal_evidence.source.value
            )
            if self.temporal_factor != expected:
                raise ValueError("temporal factor violates target/source")
        if self.market_evidence is not None and self.market_factor is not None:
            expected = (
                self.market_evidence.target_factor
                / self.market_evidence.source_factor
            )
            if self.market_factor != expected:
                raise ValueError("market factor violates target/source")
        if self.market_time_normalized_value is not None:
            if self.time_normalized_value is None or self.market_factor is None:
                raise ValueError("market-time value requires both preceding factors")
            if self.market_time_normalized_value != (
                self.time_normalized_value * self.market_factor
            ):
                raise ValueError("market-time value violates the declared formula")
        return self


class TemporalEvidenceResolutionV2(BaseModel):
    """Bitemporal evidence or one deterministic unavailability reason."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence: TemporalIndexEvidenceV2 | None = None
    reason_code: str | None = None

    @model_validator(mode="after")
    def _exclusive_result(self) -> "TemporalEvidenceResolutionV2":
        if (self.evidence is None) == (self.reason_code is None):
            raise ValueError("resolution requires exactly one of evidence or reason_code")
        return self


class TemporalSeriesSemanticsV2(BaseModel):
    """Governed meaning of one explicitly authorized temporal series."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: str
    series_id: str
    publisher: str
    mechanism: Mechanism
    component_kind: ComponentKind
    price_basis: str
    temporal_eligible: Literal[True] = True


TEMPORAL_SERIES_SEMANTICS_V2: tuple[TemporalSeriesSemanticsV2, ...] = (
    TemporalSeriesSemanticsV2(
        source_id="bls_ppi",
        series_id="WPU081",
        publisher="U.S. Bureau of Labor Statistics",
        mechanism=Mechanism.MATERIAL_PRICE,
        component_kind=ComponentKind.MATERIAL,
        price_basis="construction_material_input",
    ),
)


def normalize_v2(request: NormalizationInputV2) -> NormalizationRecordV2:
    """Return a deterministic additive normalization-v2 record.

    Factors use target/source.  No calculation value is display-rounded, and
    market identity alone is recorded as a neutral informational factor only
    when a source market is actually resolved.
    """

    reasons = list(request.disposition_reason_codes)
    temporal_factor: Decimal | None = None
    market_factor: Decimal | None = None
    time_value: Decimal | None = None
    combined_value: Decimal | None = None
    temporal_status = TemporalEvidenceStatus.UNAVAILABLE
    market_status = MarketEvidenceStatus.UNAVAILABLE

    if request.raw_nominal_value is None:
        reasons.append("missing_raw_nominal_value")
    if request.price_effective is None:
        reasons.append("missing_price_effective_time")
    if request.component_kind is ComponentKind.UNKNOWN:
        reasons.append("unknown_component_kind")
    if request.amount_basis is AmountBasis.UNKNOWN:
        reasons.append("unknown_amount_basis")
    if request.price_basis.casefold() == "unknown":
        reasons.append("unknown_price_basis")
    if request.source_market is None:
        reasons.append("missing_source_market_identity")

    temporal = request.temporal_evidence
    temporal_blocked = bool(request.disposition_reason_codes) or any(
        (
            request.raw_nominal_value is None,
            request.price_effective is None,
            request.component_kind is ComponentKind.UNKNOWN,
            request.amount_basis is AmountBasis.UNKNOWN,
            request.price_basis.casefold() == "unknown",
        )
    )
    if request.already_time_normalized:
        reasons.append("already_time_normalized_no_double_adjustment")
        temporal_blocked = True
    if temporal is not None:
        if temporal.source.publication_as_of > request.as_of:
            reasons.append("source_index_future_vintage")
            temporal_blocked = True
        if temporal.target.publication_as_of > request.as_of:
            reasons.append("target_index_future_vintage")
            temporal_blocked = True
        if temporal.valid_through is not None and request.as_of > temporal.valid_through:
            reasons.append("temporal_evidence_stale")
            temporal_blocked = True
        if temporal.source.component_kind is not request.component_kind:
            reasons.append("temporal_component_mismatch")
            temporal_blocked = True
        if temporal.source.price_basis != request.price_basis:
            reasons.append("temporal_price_basis_mismatch")
            temporal_blocked = True
        if request.price_effective is not None and not (
            temporal.source.period_effective_from
            <= request.price_effective.effective_from
            <= request.price_effective.effective_to
            <= temporal.source.period_effective_to
        ):
            reasons.append("source_effective_time_index_period_mismatch")
            temporal_blocked = True
        if not (
            request.anchor.effective_from
            <= temporal.target.period_effective_from
            <= temporal.target.period_effective_to
            <= request.anchor.effective_to
        ):
            reasons.append("target_index_anchor_period_mismatch")
            temporal_blocked = True
        if not temporal_blocked:
            temporal_factor = temporal.target.value / temporal.source.value
            assert request.raw_nominal_value is not None
            time_value = request.raw_nominal_value * temporal_factor
            temporal_status = TemporalEvidenceStatus.APPLIED
            if temporal.source.period == temporal.target.period:
                reasons.append("same_period_documented_factor_one")
    elif _insurance_documented_reference(request):
        temporal_factor = Decimal("1")
        assert request.raw_nominal_value is not None
        time_value = request.raw_nominal_value
        temporal_status = TemporalEvidenceStatus.DOCUMENTED_REFERENCE
        reasons.append("insurance_q2_2026_documented_reference_factor_one")
    else:
        reasons.append("temporal_index_evidence_unavailable")
    if temporal_blocked:
        temporal_status = TemporalEvidenceStatus.BLOCKED

    market = request.market_evidence
    geography_blocked = False
    geography_lineages = (("anchor", request.anchor.geography_lineage),)
    if request.source_market is not None:
        geography_lineages += (("source_market", request.source_market.geography_lineage),)
    for role, lineage in geography_lineages:
        if lineage.publication_as_of > request.as_of:
            reasons.append(f"{role}_geography_future_vintage")
            geography_blocked = True
        if lineage.valid_through is not None and request.as_of > lineage.valid_through:
            reasons.append(f"{role}_geography_stale")
            geography_blocked = True

    if geography_blocked:
        market_status = MarketEvidenceStatus.BLOCKED
    elif request.already_market_normalized:
        reasons.append("already_market_normalized_no_double_adjustment")
        market_status = MarketEvidenceStatus.BLOCKED
    elif request.source_market is not None and market is None:
        market_factor = MARKET_IDENTITY_FACTOR
        market_status = MarketEvidenceStatus.IDENTITY_ONLY
        reasons.append("market_identity_only_no_price_effect")
    elif market is not None:
        market_blocked = False
        if market.publication_as_of > request.as_of:
            reasons.append("market_evidence_future_vintage")
            market_blocked = True
        if market.valid_through is not None and request.as_of > market.valid_through:
            reasons.append("market_evidence_stale")
            market_blocked = True
        if request.source_market is None:
            market_blocked = True
        elif market.source_market_id != request.source_market.market_id:
            reasons.append("market_source_identity_mismatch")
            market_blocked = True
        if market.target_market_id != request.anchor.market_id:
            reasons.append("market_anchor_identity_mismatch")
            market_blocked = True
        if market.component_kind is not request.component_kind:
            reasons.append("market_component_mismatch")
            market_blocked = True
        if market.price_basis != request.price_basis:
            reasons.append("market_price_basis_mismatch")
            market_blocked = True
        if not market_blocked:
            market_factor = market.target_factor / market.source_factor
            market_status = MarketEvidenceStatus.CANDIDATE_APPLIED
        else:
            market_status = MarketEvidenceStatus.BLOCKED

    if (
        time_value is not None
        and market_factor is not None
        and market_status is MarketEvidenceStatus.CANDIDATE_APPLIED
    ):
        combined_value = time_value * market_factor

    if temporal_factor is None or market_status is MarketEvidenceStatus.BLOCKED:
        status = NormalizationStatus.INELIGIBLE
    elif market is not None and combined_value is not None:
        status = NormalizationStatus.CANDIDATE
    elif temporal_factor == Decimal("1"):
        status = NormalizationStatus.NO_ADJUSTMENT
    else:
        status = NormalizationStatus.CANDIDATE

    record = NormalizationRecordV2(
        input_record_id=request.input_record_id,
        source_system=request.source_system,
        raw_nominal_value=request.raw_nominal_value,
        currency=request.currency,
        amount_basis=request.amount_basis,
        component_kind=request.component_kind,
        price_basis=request.price_basis,
        price_effective=request.price_effective,
        ingested_at=request.ingested_at,
        exported_at=request.exported_at,
        observed_at=request.observed_at,
        source_market=request.source_market,
        anchor=request.anchor,
        temporal_evidence=temporal,
        market_evidence=market,
        temporal_evidence_status=temporal_status,
        market_evidence_status=market_status,
        temporal_factor=temporal_factor,
        market_factor=market_factor,
        time_normalized_value=time_value,
        market_time_normalized_value=combined_value,
        status=status,
        reason_codes=tuple(sorted(set(reasons))),
        adjustment_dependencies=request.adjustment_dependencies,
        source_artifact_sha256=request.source_artifact_sha256,
        upstream_artifact_sha256=request.upstream_artifact_sha256,
        as_of=request.as_of,
        record_sha256="0" * 64,
    )
    digest_payload = record.model_dump(mode="json", exclude={"record_sha256"})
    digest = hashlib.sha256(
        json.dumps(
            digest_payload,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    final = record.model_copy(update={"record_sha256": digest})
    validate_normalization_record_integrity(final)
    return final


def display_currency(value: Decimal, *, currency: str) -> str:
    """Round one final display value to the currency's minor unit."""

    normalized = currency.strip().upper()
    if normalized != "USD":
        raise ValueError("display rounding is currently governed only for USD")
    return format(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


def validate_normalization_record_integrity(
    record: NormalizationRecordV2 | Mapping[str, Any],
) -> NormalizationRecordV2:
    """Revalidate formulas and the canonical content hash after deserialization."""

    validated = NormalizationRecordV2.model_validate(
        record.model_dump(mode="json")
        if isinstance(record, NormalizationRecordV2)
        else record
    )
    payload = validated.model_dump(mode="json", exclude={"record_sha256"})
    expected = hashlib.sha256(
        json.dumps(
            payload,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    if validated.record_sha256 != expected:
        raise ValueError("normalization-v2 record SHA-256 does not match its content")
    return validated


def validate_normalization_v2_contract(
    path: str | Path = DEFAULT_NORMALIZATION_CONTRACT_PATH,
) -> Mapping[str, Any]:
    """Validate the tracked machine contract against the Pydantic record."""

    contract_path = Path(path)
    try:
        payload = json.loads(contract_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"normalization-v2 contract is unreadable: {contract_path}") from exc
    if not isinstance(payload, dict):
        raise ValueError("normalization-v2 contract root must be an object")
    if payload.get("contract_version") != NORMALIZATION_CONTRACT_VERSION:
        raise ValueError("unsupported normalization-v2 contract version")
    if payload.get("record_schema_version") != NORMALIZATION_SCHEMA_VERSION:
        raise ValueError("normalization-v2 record schema version mismatch")
    if payload.get("method_version") != NORMALIZATION_METHOD_VERSION:
        raise ValueError("normalization-v2 method version mismatch")
    declared = tuple(payload.get("record_field_order", ()))
    actual = tuple(NormalizationRecordV2.model_fields)
    if declared != actual:
        raise ValueError("normalization-v2 contract field order differs from implementation")
    if payload.get("factor_formula") != "target_value / source_value":
        raise ValueError("normalization-v2 contract has an unsafe factor formula")
    if payload.get("raw_nominal_mutation_allowed") is not False:
        raise ValueError("normalization-v2 contract must prohibit raw nominal mutation")
    if payload.get("automatic_production_promotion_allowed") is not False:
        raise ValueError("normalization-v2 contract must prohibit automatic promotion")
    return payload


def normalization_input_from_canonical_record(
    row: Mapping[str, Any],
    *,
    anchor: NormalizationAnchorV2,
    as_of: datetime,
    temporal_evidence: TemporalIndexEvidenceV2 | None = None,
    source_market: MarketIdentityV2 | None = None,
    market_evidence: MarketFactorEvidenceV2 | None = None,
    ingested_at: datetime | None = None,
    exported_at: datetime | None = None,
    observed_at: datetime | None = None,
    snapshot_as_of: datetime | None = None,
) -> NormalizationInputV2:
    """Map canonical evidence v1 into an additive source-policy disposition.

    The mapper is deliberately source-specific.  It never treats a filename,
    export timestamp, snapshot timestamp, or current date as a source-price
    effective time.
    """

    source = _text_or_none(row.get("source_system")) or ""
    record_id = _text_or_none(row.get("evidence_record_id")) or ""
    raw = _optional_decimal(row.get("raw_target_value"))
    target_kind = _text_or_none(row.get("target_kind")) or ""
    partition = _text_or_none(row.get("compatibility_partition")) or ""
    amount_basis = _amount_basis(target_kind, partition)
    component = _component_kind(
        target_kind, _text_or_none(row.get("cost_inclusion")) or ""
    )
    price_basis = _text_or_none(row.get("pricing_basis")) or "unknown"
    reasons: list[str] = []
    dependencies: list[str] = []
    effective: PriceEffectiveInterval | None = None
    already_time_normalized = False

    if source == "insurance_2026_q2":
        effective = _parse_price_effective(row.get("effective_period"))
        if effective is None:
            reasons.append("insurance_effective_interval_missing_or_ambiguous")
        elif not _inside_insurance_window(effective):
            reasons.append("insurance_outside_documented_effective_interval")
    elif source == "faster_freedom":
        # The catalog effective/build and CPI target periods do not prove when
        # the workbook's nominal prices were effective.  The legacy CPI result
        # remains immutable lineage but is not reusable as normalization v2.
        reasons.extend(
            (
                "faster_freedom_source_price_effective_time_unverified",
                "faster_freedom_cpi_u_all_items_not_construction_compatible",
                "legacy_adjustment_not_reused_by_normalization_v2",
            )
        )
        dependencies.append("faster-freedom-stl-cpi-adjustment.v1")
        already_time_normalized = (
            _text_or_none(row.get("price_adjustment_status")) or ""
        ).casefold() in {
            "approved",
            "applied_and_approved",
            "cpi_adjusted_approved",
        }
    elif source == "k5":
        effective = _parse_price_effective(row.get("effective_period"))
        if temporal_evidence is None:
            reasons.append("k5_no_vintage_safe_compatible_index")
        if amount_basis in {AmountBasis.TRANSACTION_TOTAL, AmountBasis.LINE_ITEM_TOTAL}:
            quantity = _optional_decimal(row.get("quantity"))
            unit = _text_or_none(row.get("normalized_unit"))
            if quantity is None or quantity <= 0 or not unit:
                reasons.append("unit_cost_not_derived_without_quantity_and_unit")
    elif source == "realbooks":
        allowance_effective = row.get("allowance_effective_period")
        effective = _parse_price_effective(allowance_effective)
        if effective is None:
            reasons.append("realbooks_allowance_effective_time_missing")
        if snapshot_as_of is not None or _text_or_none(
            row.get("effective_period")
        ) is not None:
            reasons.append("snapshot_time_rejected_as_price_effective_time")
        if temporal_evidence is None:
            reasons.append("realbooks_no_allowance_compatible_temporal_index")
        amount_basis = AmountBasis.SYSTEM_ALLOWANCE
    else:
        effective = _parse_price_effective(row.get("effective_period"))

    if component is ComponentKind.UNKNOWN:
        reasons.append("source_component_kind_unresolved")
    if price_basis == "unknown":
        reasons.append("source_price_basis_unresolved")

    return NormalizationInputV2(
        input_record_id=record_id,
        source_system=source,
        raw_nominal_value=raw,
        currency=_text_or_none(row.get("currency")) or "",
        amount_basis=amount_basis,
        component_kind=component,
        price_basis=price_basis,
        price_effective=effective,
        ingested_at=ingested_at,
        exported_at=exported_at,
        observed_at=observed_at,
        source_market=source_market,
        anchor=anchor,
        temporal_evidence=temporal_evidence,
        market_evidence=market_evidence,
        as_of=as_of,
        already_time_normalized=already_time_normalized,
        adjustment_dependencies=tuple(dependencies),
        disposition_reason_codes=tuple(reasons),
        source_artifact_sha256=(
            _text_or_none(row.get("source_artifact_sha256")) or ""
        ),
        upstream_artifact_sha256=(
            _text_or_none(row.get("upstream_source_artifact_sha256"))
        ),
    )


def build_normalization_records_v2(
    rows: Iterable[Mapping[str, Any]],
    *,
    anchor: NormalizationAnchorV2,
    as_of: datetime,
    temporal_evidence_by_record: Mapping[str, TemporalIndexEvidenceV2] | None = None,
    source_market_by_record: Mapping[str, MarketIdentityV2] | None = None,
    market_evidence_by_record: Mapping[str, MarketFactorEvidenceV2] | None = None,
) -> tuple[NormalizationRecordV2, ...]:
    """Build deterministic additive records without mutating canonical rows."""

    source_rows = [dict(row) for row in rows]
    identifiers = [str(row.get("evidence_record_id") or "").strip() for row in source_rows]
    if any(not identifier for identifier in identifiers):
        raise ValueError("every canonical row requires evidence_record_id")
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("canonical evidence_record_id values must be unique")
    temporal = dict(temporal_evidence_by_record or {})
    markets = dict(source_market_by_record or {})
    market_evidence = dict(market_evidence_by_record or {})
    known = set(identifiers)
    for name, mapping in (
        ("temporal_evidence_by_record", temporal),
        ("source_market_by_record", markets),
        ("market_evidence_by_record", market_evidence),
    ):
        extras = sorted(set(mapping) - known)
        if extras:
            raise ValueError(f"{name} contains unknown record identifiers: {extras}")

    results = []
    for row in sorted(source_rows, key=lambda item: str(item["evidence_record_id"])):
        record_id = str(row["evidence_record_id"])
        request = normalization_input_from_canonical_record(
            row,
            anchor=anchor,
            as_of=as_of,
            temporal_evidence=temporal.get(record_id),
            source_market=markets.get(record_id),
            market_evidence=market_evidence.get(record_id),
        )
        results.append(normalize_v2(request))
    return tuple(results)


def resolve_temporal_evidence_as_of(
    store: ExternalFeatureStore,
    query_key: tuple[str, ...],
    *,
    source_date: date,
    target_date: date,
    as_of: datetime,
    component_kind: ComponentKind,
    price_basis: str,
    publisher: str,
    maximum_target_age_days: int | None = None,
) -> TemporalEvidenceResolutionV2:
    """Resolve revised/final index observations without future-vintage leakage."""

    timestamp = _aware_utc(as_of, "as_of")
    if maximum_target_age_days is not None and maximum_target_age_days < 0:
        raise ValueError("maximum_target_age_days cannot be negative")
    source = _select_index_as_of(
        store, query_key, reference_date=source_date, as_of=timestamp
    )
    if source is None:
        return TemporalEvidenceResolutionV2(reason_code="source_index_unavailable_as_of")
    target = _select_index_as_of(
        store, query_key, reference_date=target_date, as_of=timestamp
    )
    if target is None:
        return TemporalEvidenceResolutionV2(reason_code="target_index_unavailable_as_of")
    if maximum_target_age_days is not None and (
        timestamp.date() - target.reference_end
    ) > timedelta(days=maximum_target_age_days):
        return TemporalEvidenceResolutionV2(reason_code="target_index_stale_as_of")

    semantics, semantics_reason = _temporal_series_semantics(source)
    if semantics is None:
        assert semantics_reason is not None
        return TemporalEvidenceResolutionV2(reason_code=semantics_reason)
    if publisher != semantics.publisher:
        return TemporalEvidenceResolutionV2(
            reason_code="temporal_series_publisher_mismatch"
        )
    if component_kind is not semantics.component_kind:
        return TemporalEvidenceResolutionV2(
            reason_code="temporal_series_component_mismatch"
        )
    if price_basis != semantics.price_basis:
        return TemporalEvidenceResolutionV2(
            reason_code="temporal_series_price_basis_mismatch"
        )
    if source.mechanism is not semantics.mechanism:
        return TemporalEvidenceResolutionV2(
            reason_code="temporal_series_mechanism_mismatch"
        )
    if target.mechanism is not source.mechanism:
        return TemporalEvidenceResolutionV2(reason_code="index_mechanism_changed")
    if target.source_id != semantics.source_id or target.series_id != semantics.series_id:
        return TemporalEvidenceResolutionV2(
            reason_code="temporal_series_identity_changed"
        )

    return TemporalEvidenceResolutionV2(
        evidence=TemporalIndexEvidenceV2(
            source=_index_observation(
                source,
                component_kind=semantics.component_kind,
                price_basis=semantics.price_basis,
                publisher=semantics.publisher,
            ),
            target=_index_observation(
                target,
                component_kind=semantics.component_kind,
                price_basis=semantics.price_basis,
                publisher=semantics.publisher,
            ),
        )
    )


def _select_index_as_of(
    store: ExternalFeatureStore,
    query_key: tuple[str, ...],
    *,
    reference_date: date,
    as_of: datetime,
) -> BitemporalExternalFeature | None:
    candidates = [
        item
        for item in store.observations
        if item.query_key == query_key
        and item.reference_start <= reference_date <= item.reference_end
        and item.available_at is not None
        and item.available_at <= as_of
        and item.value is not None
        and item.value > 0
        and item.revision_status in {RevisionStatus.REVISED, RevisionStatus.FINAL}
        and item.source_role.value == "temporal_index"
    ]
    if not candidates:
        return None
    revision_rank = {RevisionStatus.REVISED: 0, RevisionStatus.FINAL: 1}
    return max(
        candidates,
        key=lambda item: (
            item.available_at,
            revision_rank[item.revision_status],
            item.vintage,
            item.ingested_at,
        ),
    )


def _temporal_series_semantics(
    item: BitemporalExternalFeature,
) -> tuple[TemporalSeriesSemanticsV2 | None, str | None]:
    source_id = item.source_id.casefold()
    series_id = item.series_id.upper()
    if "oews" in source_id:
        return None, "oews_pooled_estimate_not_temporal_escalation"
    if "cpi" in source_id or series_id.startswith(("CU", "CPI")):
        return None, "cpi_u_all_items_not_construction_compatible"
    for semantics in TEMPORAL_SERIES_SEMANTICS_V2:
        if item.source_id == semantics.source_id and item.series_id == semantics.series_id:
            return semantics, None
    return None, "temporal_series_semantics_unregistered"


def _index_observation(
    item: BitemporalExternalFeature,
    *,
    component_kind: ComponentKind,
    price_basis: str,
    publisher: str,
) -> IndexObservationV2:
    assert item.available_at is not None and item.value is not None
    return IndexObservationV2(
        series_id=item.series_id,
        publisher=publisher,
        publication_vintage=item.source_vintage or item.vintage,
        publication_as_of=item.available_at,
        period=(
            item.reference_start.isoformat()
            if item.reference_start == item.reference_end
            else f"{item.reference_start.isoformat()}/{item.reference_end.isoformat()}"
        ),
        period_effective_from=item.reference_start,
        period_effective_to=item.reference_end,
        value=Decimal(str(item.value)),
        component_kind=component_kind,
        price_basis=price_basis,
        revision_policy="latest_revised_or_final_available_as_of",
        artifact_sha256=item.raw_snapshot_checksum,
    )


def _insurance_documented_reference(request: NormalizationInputV2) -> bool:
    return (
        request.source_system == "insurance_2026_q2"
        and request.price_effective is not None
        and _inside_insurance_window(request.price_effective)
        and request.anchor.effective_from == INSURANCE_EFFECTIVE_FROM
        and request.anchor.effective_to == INSURANCE_EFFECTIVE_TO
        and not request.disposition_reason_codes
        and not request.already_time_normalized
        and request.raw_nominal_value is not None
        and request.amount_basis is not AmountBasis.UNKNOWN
        and request.component_kind is not ComponentKind.UNKNOWN
        and request.price_basis.casefold() != "unknown"
    )


def _inside_insurance_window(value: PriceEffectiveInterval) -> bool:
    return (
        value.effective_from >= INSURANCE_EFFECTIVE_FROM
        and value.effective_to <= INSURANCE_EFFECTIVE_TO
    )


def _parse_price_effective(value: Any) -> PriceEffectiveInterval | None:
    text_value = "" if value is None else str(value).strip()
    if not text_value:
        return None
    if text_value == "2026-Q2":
        return PriceEffectiveInterval(
            effective_from=INSURANCE_EFFECTIVE_FROM,
            effective_to=INSURANCE_EFFECTIVE_TO,
            resolution="source_documented_quarter",
        )
    if "/" in text_value:
        start_text, end_text = text_value.split("/", maxsplit=1)
        try:
            start, end = date.fromisoformat(start_text), date.fromisoformat(end_text)
        except ValueError:
            return None
        return PriceEffectiveInterval(
            effective_from=start,
            effective_to=end,
            resolution="source_documented_interval",
        )
    try:
        if re.fullmatch(r"\d{4}-\d{2}", text_value):
            # A month token describes a period but does not prove that the raw
            # source price was effective then. Source-specific policy decides
            # whether it may be used.
            start = date.fromisoformat(f"{text_value}-01")
            next_month = (
                date(start.year + 1, 1, 1)
                if start.month == 12
                else date(start.year, start.month + 1, 1)
            )
            return PriceEffectiveInterval(
                effective_from=start,
                effective_to=next_month - timedelta(days=1),
                resolution="source_documented_month",
            )
        point = date.fromisoformat(text_value)
    except ValueError:
        return None
    return PriceEffectiveInterval(
        effective_from=point,
        effective_to=point,
        resolution="source_documented_date",
    )


def _amount_basis(target_kind: str, partition: str) -> AmountBasis:
    mapping = {
        "unit_cost": AmountBasis.UNIT_COST,
        "adjustment_unit_cost": AmountBasis.UNIT_COST,
        "material_unit_cost": AmountBasis.UNIT_COST,
        "labor_unit_cost": AmountBasis.UNIT_COST,
        "equipment_unit_cost": AmountBasis.UNIT_COST,
        "embedded_crew_rate": AmountBasis.CREW_HOURLY_RATE,
        "manhours_per_unit": AmountBasis.MANHOURS_PER_UNIT,
        "transaction_total": AmountBasis.TRANSACTION_TOTAL,
        "line_item_total": AmountBasis.LINE_ITEM_TOTAL,
        "system_allowance": AmountBasis.SYSTEM_ALLOWANCE,
    }
    if partition == "scope_job_cost":
        return AmountBasis.SCOPE_JOB_COST
    return mapping.get(target_kind, AmountBasis.UNKNOWN)


def _component_kind(target_kind: str, cost_inclusion: str) -> ComponentKind:
    if target_kind == "labor_unit_cost" or target_kind == "embedded_crew_rate":
        return ComponentKind.LABOR
    if target_kind == "material_unit_cost":
        return ComponentKind.MATERIAL
    if target_kind == "equipment_unit_cost":
        return ComponentKind.EQUIPMENT
    if "all_in" in cost_inclusion.casefold() or target_kind in {
        "transaction_total",
        "line_item_total",
        "system_allowance",
    }:
        return ComponentKind.ALL_IN
    return ComponentKind.UNKNOWN


def _decimal(value: Any, field_name: str) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be decimal, not boolean")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a decimal") from exc
    if not parsed.is_finite():
        raise ValueError(f"{field_name} must be finite")
    return parsed


def _optional_decimal(value: Any) -> Decimal | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return _decimal(value, "optional decimal")
    except ValueError:
        return None


def _text_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.casefold() in {"nan", "nat", "none", "<na>"}:
        return None
    return text


def _aware_utc(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(timezone.utc)


def _sha256(value: str, field_name: str) -> str:
    normalized = value.strip().casefold()
    if not _SHA256_PATTERN.fullmatch(normalized):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
    return normalized


__all__ = [
    "AmountBasis",
    "CALCULATION_PRECISION",
    "ComponentKind",
    "DEFAULT_NORMALIZATION_CONTRACT_PATH",
    "IndexObservationV2",
    "GeographyLineageV2",
    "MARKET_IDENTITY_FACTOR",
    "MarketAllocationV2",
    "MarketFactorEvidenceV2",
    "MarketFactorAuthorizationStatus",
    "MarketIdentityV2",
    "MarketEvidenceStatus",
    "NORMALIZATION_METHOD_VERSION",
    "NORMALIZATION_CONTRACT_VERSION",
    "NORMALIZATION_SCHEMA_VERSION",
    "NormalizationAnchorV2",
    "NormalizationInputV2",
    "NormalizationRecordV2",
    "NormalizationStatus",
    "PriceEffectiveInterval",
    "TemporalEvidenceResolutionV2",
    "TemporalSeriesSemanticsV2",
    "TEMPORAL_SERIES_SEMANTICS_V2",
    "TemporalEvidenceStatus",
    "TemporalIndexEvidenceV2",
    "display_currency",
    "build_normalization_records_v2",
    "normalization_input_from_canonical_record",
    "normalize_v2",
    "resolve_temporal_evidence_as_of",
    "validate_normalization_v2_contract",
    "validate_normalization_record_integrity",
]
