"""Disabled-by-default, tenant-scoped spending personalization research.

This module never changes a governed baseline, market effect, model, release,
or historical estimate.  It can produce a private research candidate from
compatible reviewed outcomes and a privacy-safe aggregate evaluation packet.
The production-applied factor is always exactly 1.0.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import hmac
import json
import math
from secrets import token_bytes
from typing import Literal, Mapping, Protocol, Sequence

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


PERSONALIZATION_VERSION = "account-spending-personalization.v1"
PERSONALIZATION_POLICY_VERSION = "account-personalization-policy.v1"
PERSONALIZATION_ELIGIBILITY_VERSION = (
    "same-account-reviewed-final-paid-personalization.v1"
)
PERSONALIZATION_SPLIT_VERSION = "account-connected-entities-future.v1"
PERSONALIZATION_EVALUATION_VERSION = "account-personalization-evaluation.v1"
PERSONALIZATION_EXPORT_VERSION = "account-personalization-research-export.v1"
ELIGIBLE_SOURCE_ROLE = "reviewed_operational_outcome"
_FACTOR_QUANTUM = Decimal("0.000000000001")
_CENT = Decimal("0.01")
_TENANT_READ_RECEIPT_KEY = token_bytes(32)
_COHORT_REGISTRY_RECEIPT_KEY = token_bytes(32)


class TenantBoundaryError(ValueError):
    """Raised without identifier values when a tenant-scoped read is violated."""


class TenantScopedOutcomeReader(Protocol):
    """Storage boundary that requires tenant filtering in the source query."""

    def read_tenant_outcomes(
        self, *, authenticated_tenant_id: str
    ) -> pd.DataFrame:
        """Read only rows authorized for the exact authenticated tenant."""


class PersonalizationCohortRegistryReader(Protocol):
    """Authority boundary that enumerates the complete eligible account universe."""

    def read_complete_eligible_account_enumeration(
        self, *, evaluation_as_of: date
    ) -> "PersonalizationCohortEnumeration":
        """Read every eligible account and its evaluation status at one as-of."""


class PersonalizationPolicy(BaseModel):
    """Versioned support, shrinkage, cap, recency, and stability policy."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["account-personalization-policy.v1"] = (
        PERSONALIZATION_POLICY_VERSION
    )
    minimum_independent_projects: int = Field(default=20, ge=1)
    minimum_independent_properties: int = Field(default=20, ge=1)
    minimum_independent_scopes: int = Field(default=5, ge=1)
    minimum_independent_markets: int = Field(default=2, ge=1)
    minimum_date_coverage_days: int = Field(default=180, ge=1)
    maximum_history_age_days: int = Field(default=365, ge=1)
    prior_equivalent_projects: Decimal = Field(default=Decimal("20"), gt=0)
    factor_floor: Decimal = Field(default=Decimal("0.8"), gt=0)
    factor_cap: Decimal = Field(default=Decimal("1.2"), gt=1)
    maximum_market_concentration: Decimal = Field(
        default=Decimal("0.8"), gt=0, le=1
    )
    maximum_property_project_concentration: Decimal = Field(
        default=Decimal("0.2"), gt=0, le=1
    )
    maximum_residual_mad: Decimal = Field(default=Decimal("0.2"), ge=0)
    minimum_direction_stability: Decimal = Field(
        default=Decimal("0.75"), ge=0, le=1
    )
    central_error_must_improve: bool = True
    p95_must_not_degrade: bool = True
    underestimation_must_not_degrade: bool = True
    minimum_prediction_coverage: Decimal = Field(
        default=Decimal("0.95"), gt=0, le=1
    )

    @model_validator(mode="after")
    def validate_factor_bounds(self) -> "PersonalizationPolicy":
        if self.factor_floor >= 1 or self.factor_cap <= 1:
            raise ValueError("personalization factor bounds must contain 1.0")
        return self


DEFAULT_PERSONALIZATION_POLICY = PersonalizationPolicy()


def personalization_policy_sha256(policy: PersonalizationPolicy) -> str:
    """Return the canonical identity of every governed policy parameter."""

    return sha256(
        json.dumps(
            policy.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


DEFAULT_PERSONALIZATION_POLICY_SHA256 = personalization_policy_sha256(
    DEFAULT_PERSONALIZATION_POLICY
)


class PersonalizationCompatibilityContext(BaseModel):
    """Exact private source and accepted serving versions required by history."""

    model_config = ConfigDict(str_strip_whitespace=True, frozen=True, extra="forbid")

    source_version: str = Field(min_length=1)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    model_version: str = Field(min_length=1)
    model_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    policy_version: str = Field(min_length=1)
    policy_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    personalization_policy_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    mapping_version: str = Field(min_length=1)
    mapping_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    normalization_version: str = Field(min_length=1)
    normalization_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    geography_version: str = Field(min_length=1)
    geography_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    market_effect_version: str = Field(min_length=1)
    market_effect_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    market_effect_factor: Decimal = Field(gt=0)
    market_effect_status: Literal["NOT_READY", "PROMOTED"]
    release_version: str = Field(min_length=1)
    release_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    evaluation_as_of: date
    currency: str = Field(min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        normalized = value.upper()
        if not normalized.isalpha():
            raise ValueError("currency must be a three-letter alphabetic code")
        return normalized

    @model_validator(mode="after")
    def validate_market_effect(self) -> "PersonalizationCompatibilityContext":
        if (
            self.market_effect_status == "NOT_READY"
            and self.market_effect_factor != Decimal("1.0")
        ):
            raise ValueError("a NOT_READY market effect must have identity factor 1.0")
        return self


class AccountPersonalizationResult(BaseModel):
    """Private factor research result whose applied factor remains identity."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["account-spending-personalization.v1"] = (
        PERSONALIZATION_VERSION
    )
    status: Literal["DISABLED_INSUFFICIENT", "RESEARCH_CANDIDATE"]
    candidate_factor: Decimal = Field(gt=0)
    estimated_factor: Decimal | None = Field(default=None, gt=0)
    raw_factor: Decimal | None = Field(default=None, gt=0)
    applied_factor: Literal[Decimal("1.0")] = Decimal("1.0")
    credibility_weight: Decimal = Field(ge=0, le=1)
    uncertainty_mad: Decimal = Field(ge=0)
    direction_stability: Decimal | None = Field(default=None, ge=0, le=1)
    cap_applied: bool
    support: dict[str, int]
    date_coverage: dict[str, object]
    method: Literal["median_project_scope_residual_empirical_shrinkage"] = (
        "median_project_scope_residual_empirical_shrinkage"
    )
    numerator: Literal["normalized_original_scope_final_paid"] = (
        "normalized_original_scope_final_paid"
    )
    denominator: Literal["compatible_market_adjusted_governed_baseline"] = (
        "compatible_market_adjusted_governed_baseline"
    )
    weighting: Literal["equal_independent_outcome_units"] = (
        "equal_independent_outcome_units"
    )
    reason_codes: tuple[str, ...]
    tenant_binding_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    training_inputs_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    compatibility: PersonalizationCompatibilityContext
    policy: PersonalizationPolicy
    feature_enabled_by_default: Literal[False] = False
    production_enabled: Literal[False] = False
    automatic_retraining_allowed: Literal[False] = False
    baseline_or_market_mutation_allowed: Literal[False] = False

    @model_validator(mode="after")
    def validate_disabled_boundary(self) -> "AccountPersonalizationResult":
        if self.applied_factor != Decimal("1.0"):
            raise ValueError("personalization may not apply a production factor")
        if (
            personalization_policy_sha256(self.policy)
            != DEFAULT_PERSONALIZATION_POLICY_SHA256
            or self.compatibility.personalization_policy_sha256
            != DEFAULT_PERSONALIZATION_POLICY_SHA256
        ):
            raise ValueError(
                "personalization policy parameters require a new governed version"
            )
        if self.status == "DISABLED_INSUFFICIENT":
            if self.candidate_factor != Decimal("1.0"):
                raise ValueError("insufficient personalization must return identity")
            if (
                self.estimated_factor is not None
                or self.raw_factor is not None
                or not self.reason_codes
            ):
                raise ValueError("insufficient personalization requires reasons only")
        elif self.estimated_factor is None or self.raw_factor is None or self.reason_codes:
            raise ValueError("research candidate must be calculated without blockers")
        else:
            projects = self.support.get("independent_projects")
            if not isinstance(projects, int) or projects < 1:
                raise ValueError("research candidate lacks independent project support")
            expected_credibility = (
                Decimal(projects)
                / (Decimal(projects) + self.policy.prior_equivalent_projects)
            ).quantize(_FACTOR_QUANTUM, rounding=ROUND_HALF_UP)
            expected_calculated = (
                Decimal("1")
                + expected_credibility * (self.raw_factor - Decimal("1"))
            ).quantize(_FACTOR_QUANTUM, rounding=ROUND_HALF_UP)
            expected_factor = min(
                max(expected_calculated, self.policy.factor_floor),
                self.policy.factor_cap,
            )
            if self.credibility_weight != expected_credibility:
                raise ValueError("research candidate credibility is not reproducible")
            if self.estimated_factor != expected_factor:
                raise ValueError("research candidate estimate is not reproducible")
            if self.candidate_factor != expected_factor:
                raise ValueError("research candidate factor is not reproducible")
            if self.cap_applied != (expected_factor != expected_calculated):
                raise ValueError("research candidate cap status is not reproducible")
        return self


def personalization_result_sha256(result: AccountPersonalizationResult) -> str:
    """Hash a fully revalidated private result for research-access binding."""

    validated = AccountPersonalizationResult.model_validate(
        result.model_dump(mode="python")
    )
    return sha256(
        json.dumps(
            validated.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


class PersonalizationResearchAuthorization(BaseModel):
    """Assertion emitted by an external authenticated application boundary."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["account-personalization-research-access.v1"] = (
        "account-personalization-research-access.v1"
    )
    decision: Literal["research_view_authorized"] = "research_view_authorized"
    tenant_binding_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    result_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    issued_on: date
    expires_on: date
    external_authentication_assertion_id: str = Field(min_length=1)
    authorization_source: Literal["authenticated_application_access_control"] = (
        "authenticated_application_access_control"
    )
    hash_is_external_authentication: Literal[False] = False
    production_enabled: Literal[False] = False

    @model_validator(mode="after")
    def validate_dates(self) -> "PersonalizationResearchAuthorization":
        if self.expires_on < self.issued_on:
            raise ValueError("research authorization expires before issuance")
        return self


class PersonalizationBaselineEnvelope(BaseModel):
    """Amounts and market state parsed directly from accepted response bytes."""

    model_config = ConfigDict(frozen=True, extra="allow")

    personalization_baseline_binding_version: Literal[
        "account-personalization-baseline-binding.v1"
    ]
    governed_baseline_amount: Decimal = Field(ge=0)
    market_adjusted_baseline_amount: Decimal = Field(ge=0)
    market_effect_version: str = Field(min_length=1)
    market_effect_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    market_effect_status: Literal["NOT_READY", "PROMOTED"]
    market_effect_factor: Decimal = Field(gt=0)
    model_version: str = Field(min_length=1)
    model_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    release_version: str = Field(min_length=1)
    release_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class PersonalizationCohortMember(BaseModel):
    """Private complete-registry member; bindings are stripped from output."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tenant_binding_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: Literal["CANDIDATE_EVALUATED", "DISABLED_INSUFFICIENT"]
    eligible_future_projects: int = Field(ge=0)
    evaluation_membership_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    evaluation_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_evaluation_binding(self) -> "PersonalizationCohortMember":
        if (
            self.status == "CANDIDATE_EVALUATED"
            and (
                self.evaluation_membership_sha256 is None
                or self.evaluation_sha256 is None
            )
        ):
            raise ValueError("candidate cohort member lacks evaluation binding")
        if (
            self.status == "DISABLED_INSUFFICIENT"
            and (
                self.evaluation_membership_sha256 is not None
                or self.evaluation_sha256 is not None
            )
        ):
            raise ValueError("disabled cohort member cannot carry an evaluation")
        return self


class PersonalizationCohortEnumeration(BaseModel):
    """Unsealed complete enumeration returned by the authoritative source adapter."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["account-personalization-cohort-enumeration.v1"] = (
        "account-personalization-cohort-enumeration.v1"
    )
    evaluation_as_of: date
    authority_source_version: str = Field(min_length=1)
    authority_source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    authority_query_assertion_id: str = Field(min_length=1)
    complete_eligible_account_enumeration: Literal[True] = True
    members: tuple[PersonalizationCohortMember, ...]
    production_enabled: Literal[False] = False


class PersonalizationCohortRegistry(BaseModel):
    """Process-sealed registry accepted by aggregate cohort evaluation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["account-personalization-cohort-registry.v1"] = (
        "account-personalization-cohort-registry.v1"
    )
    evaluation_as_of: date
    authority_source_version: str = Field(min_length=1)
    authority_source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    authority_query_assertion_id: str = Field(min_length=1)
    complete_eligible_account_enumeration: Literal[True] = True
    members: tuple[PersonalizationCohortMember, ...]
    registry_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    authority_receipt: str = Field(pattern=r"^[0-9a-f]{64}$")
    production_enabled: Literal[False] = False


class PersonalizationView(BaseModel):
    """Side-by-side research view; it never contains private account identity."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["account-personalization-view.v1"] = (
        "account-personalization-view.v1"
    )
    status: Literal[
        "DISABLED_DEFAULT", "DISABLED_INSUFFICIENT", "RESEARCH_CANDIDATE"
    ]
    governed_baseline_amount: Decimal = Field(ge=0)
    market_adjusted_baseline_amount: Decimal = Field(ge=0)
    personalized_candidate_amount: Decimal | None = Field(default=None, ge=0)
    candidate_factor: Decimal = Field(gt=0)
    baseline_response_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    baseline_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    baseline_replaced: Literal[False] = False
    support: dict[str, int]
    date_coverage: dict[str, object]
    uncertainty_mad: Decimal
    factor_method: str
    factor_version: str
    reason_codes: tuple[str, ...]
    research_mode_authorized: bool
    production_enabled: Literal[False] = False


_REQUIRED_COLUMNS = {
    "record_id",
    "tenant_id",
    "property_id",
    "project_id",
    "immutable_estimate_id",
    "document_id",
    "outcome_id",
    "scope_id",
    "variant",
    "action",
    "unit",
    "grain",
    "component",
    "currency",
    "amount_basis",
    "finish_tier",
    "market_id",
    "baseline_scope_id",
    "baseline_variant",
    "baseline_action",
    "baseline_unit",
    "baseline_grain",
    "baseline_component",
    "baseline_currency",
    "baseline_finish_tier",
    "baseline_market_id",
    "governed_baseline_amount",
    "market_adjusted_baseline_amount",
    "final_paid_amount",
    "normalized_final_paid_amount",
    "effective_date",
    "baseline_effective_date",
    "truth_stage",
    "completion_status",
    "review_disposition",
    "anomaly_decision",
    "is_synthetic",
    "is_censored",
    "scope_growth_amount",
    "quantity_growth_amount",
    "source_role",
    "lifecycle_stage",
    "normalization_already_applied",
    "source_version",
    "source_sha256",
    "model_version",
    "model_sha256",
    "policy_version",
    "policy_sha256",
    "personalization_policy_sha256",
    "mapping_version",
    "mapping_sha256",
    "normalization_version",
    "normalization_sha256",
    "geography_version",
    "geography_sha256",
    "market_effect_version",
    "market_effect_sha256",
    "baseline_market_effect_factor",
    "market_effect_status",
    "release_version",
    "release_sha256",
}
_ENTITY_COLUMNS = (
    "property_id",
    "project_id",
    "immutable_estimate_id",
    "document_id",
    "outcome_id",
)
_UNIT_KEY = (
    "tenant_id",
    "property_id",
    "project_id",
    "scope_id",
    "component",
)
_BINDING_COLUMNS = tuple(
    sorted(
        _REQUIRED_COLUMNS.union(
            {"eligible", "residual_ratio", "personalization_residual_basis"}
        )
    )
)
_REASON_ORDER = (
    "not_final_paid",
    "not_completed",
    "not_verified",
    "anomaly_not_cleared",
    "synthetic_outcome",
    "censored_outcome",
    "scope_or_quantity_growth",
    "ineligible_source_role",
    "incompatible_lifecycle_stage",
    "incompatible_amount_basis",
    "incompatible_grain",
    "incompatible_component",
    "missing_scope_compatibility",
    "incompatible_scope_binding",
    "incompatible_finish_tier",
    "incompatible_market_identity",
    "incompatible_currency",
    "normalization_not_applied",
    "incompatible_source_version",
    "incompatible_source_sha256",
    "incompatible_model_version",
    "incompatible_model_sha256",
    "incompatible_policy_version",
    "incompatible_policy_sha256",
    "incompatible_personalization_policy_sha256",
    "incompatible_mapping_version",
    "incompatible_mapping_sha256",
    "incompatible_normalization_version",
    "incompatible_normalization_sha256",
    "incompatible_geography_version",
    "incompatible_geography_sha256",
    "incompatible_market_effect_version",
    "incompatible_market_effect_sha256",
    "incompatible_market_effect_factor",
    "incompatible_market_effect_status",
    "incompatible_release_version",
    "incompatible_release_sha256",
    "invalid_amount",
    "incompatible_market_baseline",
    "invalid_effective_date",
    "incompatible_effective_time",
    "missing_identity",
    "duplicate_document",
    "duplicate_outcome",
)


def _tenant_binding(tenant_id: str) -> str:
    return sha256(("account-personalization.v1|" + tenant_id).encode()).hexdigest()


def _revalidate_context(
    context: PersonalizationCompatibilityContext,
) -> PersonalizationCompatibilityContext:
    """Run validation even when a caller used Pydantic's unchecked model_copy."""

    validated = PersonalizationCompatibilityContext.model_validate(
        context.model_dump(mode="python")
    )
    if (
        validated.personalization_policy_sha256
        != DEFAULT_PERSONALIZATION_POLICY_SHA256
    ):
        raise ValueError("personalization policy hash is not governed for v1")
    return validated


def _revalidate_policy(policy: PersonalizationPolicy) -> PersonalizationPolicy:
    """Require the immutable, hash-bound parameters accepted for policy v1."""

    validated = PersonalizationPolicy.model_validate(policy.model_dump(mode="python"))
    if personalization_policy_sha256(validated) != DEFAULT_PERSONALIZATION_POLICY_SHA256:
        raise ValueError("personalization policy parameters require a new governed version")
    return validated


def _context_sha256(context: PersonalizationCompatibilityContext) -> str:
    return sha256(
        json.dumps(
            context.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


def _tenant_read_receipt(
    *, tenant_binding_sha256: str, inputs_sha256: str, context_sha256: str
) -> str:
    """Mint a process-local capability proving the storage adapter was used."""

    message = "|".join(
        (tenant_binding_sha256, inputs_sha256, context_sha256)
    ).encode()
    return hmac.new(_TENANT_READ_RECEIPT_KEY, message, sha256).hexdigest()


def _strict_boolean_series(series: pd.Series) -> pd.Series:
    def parse(value: object) -> bool | None:
        if isinstance(value, (bool, np.bool_)):
            return bool(value)
        if isinstance(value, (int, np.integer)) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().casefold()
            if normalized in {"true", "1", "yes"}:
                return True
            if normalized in {"false", "0", "no"}:
                return False
        return None

    return pd.Series((parse(value) for value in series), index=series.index, dtype=object)


def _require_actual_boolean_eligibility(
    frame: pd.DataFrame, *, require_all: bool
) -> pd.Series:
    if "eligible" not in frame:
        raise ValueError("qualified account outcomes require an eligible column")
    values = frame["eligible"]
    if values.isna().any() or not values.map(
        lambda value: isinstance(value, (bool, np.bool_))
    ).all():
        raise ValueError("account eligibility must contain actual boolean values")
    normalized = values.astype(bool)
    if require_all and not normalized.all():
        raise ValueError("account input must contain only eligible outcomes")
    return normalized


def qualify_account_outcomes(
    frame: pd.DataFrame,
    *,
    authenticated_tenant_id: str,
    context: PersonalizationCompatibilityContext,
) -> pd.DataFrame:
    """Fail closed at the tenant boundary, then qualify reviewed paid history."""

    tenant = str(authenticated_tenant_id).strip()
    if not tenant:
        raise TenantBoundaryError("authenticated tenant scope is required")
    context = _revalidate_context(context)
    if "tenant_id" not in frame:
        raise TenantBoundaryError("tenant-scoped outcome read is invalid")
    tenant_values = frame["tenant_id"].fillna("").astype(str).str.strip()
    if not tenant_values.eq(tenant).all():
        raise TenantBoundaryError("tenant-scoped outcome read crossed its boundary")
    missing = _REQUIRED_COLUMNS.difference(frame.columns)
    if missing:
        raise ValueError(f"account outcomes are missing columns: {sorted(missing)}")
    result = frame.copy().reset_index(drop=True)
    if result["record_id"].astype(str).duplicated().any():
        raise ValueError("account outcome record_id values must be unique")
    reason_sets: list[set[str]] = [set() for _ in range(len(result))]

    def mark(mask: pd.Series, reason: str) -> None:
        for index in result.index[mask.fillna(False)]:
            reason_sets[int(index)].add(reason)

    def text(column: str) -> pd.Series:
        return result[column].fillna("").astype(str).str.strip()

    mark(~text("truth_stage").eq("final_paid"), "not_final_paid")
    mark(~text("completion_status").eq("completed"), "not_completed")
    mark(~text("review_disposition").eq("verified"), "not_verified")
    mark(~text("anomaly_decision").eq("verify"), "anomaly_not_cleared")
    synthetic = _strict_boolean_series(result["is_synthetic"])
    censored = _strict_boolean_series(result["is_censored"])
    normalized = _strict_boolean_series(result["normalization_already_applied"])
    mark(synthetic.isna() | synthetic.eq(True), "synthetic_outcome")
    mark(censored.isna() | censored.eq(True), "censored_outcome")
    mark(normalized.isna() | normalized.eq(False), "normalization_not_applied")
    growth = (
        pd.to_numeric(result["scope_growth_amount"], errors="coerce").fillna(math.inf)
        != 0
    ) | (
        pd.to_numeric(result["quantity_growth_amount"], errors="coerce").fillna(
            math.inf
        )
        != 0
    )
    mark(growth, "scope_or_quantity_growth")
    mark(~text("source_role").eq(ELIGIBLE_SOURCE_ROLE), "ineligible_source_role")
    mark(~text("lifecycle_stage").eq("final_outcome"), "incompatible_lifecycle_stage")
    mark(~text("amount_basis").eq("original_scope_line"), "incompatible_amount_basis")
    mark(~text("grain").eq("scope_line"), "incompatible_grain")
    mark(~text("component").eq("all_in"), "incompatible_component")
    missing_scope = pd.Series(False, index=result.index)
    for column in ("scope_id", "variant", "action", "unit"):
        missing_scope |= text(column).eq("")
    mark(missing_scope, "missing_scope_compatibility")
    scope_pairs = (
        ("scope_id", "baseline_scope_id"),
        ("variant", "baseline_variant"),
        ("action", "baseline_action"),
        ("unit", "baseline_unit"),
    )
    scope_mismatch = pd.Series(False, index=result.index)
    for observed, baseline in scope_pairs:
        scope_mismatch |= ~text(observed).eq(text(baseline))
    mark(scope_mismatch, "incompatible_scope_binding")
    mark(~text("grain").eq(text("baseline_grain")), "incompatible_grain")
    mark(~text("component").eq(text("baseline_component")), "incompatible_component")
    mark(~text("finish_tier").eq(text("baseline_finish_tier")), "incompatible_finish_tier")
    mark(~text("market_id").eq(text("baseline_market_id")), "incompatible_market_identity")
    mark(
        ~text("currency").str.upper().eq(text("baseline_currency").str.upper()),
        "incompatible_currency",
    )
    mark(~text("currency").str.upper().eq(context.currency), "incompatible_currency")
    version_fields = {
        "source_version": context.source_version,
        "source_sha256": context.source_sha256,
        "model_version": context.model_version,
        "model_sha256": context.model_sha256,
        "policy_version": context.policy_version,
        "policy_sha256": context.policy_sha256,
        "personalization_policy_sha256": context.personalization_policy_sha256,
        "mapping_version": context.mapping_version,
        "mapping_sha256": context.mapping_sha256,
        "normalization_version": context.normalization_version,
        "normalization_sha256": context.normalization_sha256,
        "geography_version": context.geography_version,
        "geography_sha256": context.geography_sha256,
        "market_effect_version": context.market_effect_version,
        "market_effect_sha256": context.market_effect_sha256,
        "market_effect_status": context.market_effect_status,
        "release_version": context.release_version,
        "release_sha256": context.release_sha256,
    }
    for field, expected in version_fields.items():
        mark(~text(field).eq(str(expected)), f"incompatible_{field}")
    governed = pd.to_numeric(result["governed_baseline_amount"], errors="coerce")
    market = pd.to_numeric(result["market_adjusted_baseline_amount"], errors="coerce")
    final_paid = pd.to_numeric(result["final_paid_amount"], errors="coerce")
    normalized_final_paid = pd.to_numeric(
        result["normalized_final_paid_amount"], errors="coerce"
    )
    baseline_market_factor = pd.to_numeric(
        result["baseline_market_effect_factor"], errors="coerce"
    )
    invalid_amount = (
        ~np.isfinite(governed)
        | ~np.isfinite(market)
        | ~np.isfinite(final_paid)
        | ~np.isfinite(normalized_final_paid)
        | ~np.isfinite(baseline_market_factor)
        | governed.le(0)
        | market.le(0)
        | final_paid.le(0)
        | normalized_final_paid.le(0)
        | baseline_market_factor.le(0)
    )
    mark(invalid_amount, "invalid_amount")
    mark(
        ~baseline_market_factor.eq(float(context.market_effect_factor)),
        "incompatible_market_effect_factor",
    )
    expected_market = governed.map(
        lambda value: (
            Decimal(str(value)) * context.market_effect_factor
        ).quantize(_CENT, rounding=ROUND_HALF_UP)
        if np.isfinite(value)
        else None
    )
    actual_market = market.map(
        lambda value: Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)
        if np.isfinite(value)
        else None
    )
    mark(~actual_market.eq(expected_market), "incompatible_market_baseline")
    if context.market_effect_status == "NOT_READY":
        mark(
            ~governed.eq(market) | ~baseline_market_factor.eq(1.0),
            "incompatible_market_baseline",
        )
    dates = pd.to_datetime(result["effective_date"], errors="coerce").dt.date
    baseline_dates = pd.to_datetime(
        result["baseline_effective_date"], errors="coerce"
    ).dt.date
    mark(dates.isna() | baseline_dates.isna(), "invalid_effective_date")
    mark(
        baseline_dates.gt(dates)
        | dates.gt(context.evaluation_as_of)
        | baseline_dates.gt(context.evaluation_as_of),
        "incompatible_effective_time",
    )
    result["effective_date"] = dates
    result["baseline_effective_date"] = baseline_dates
    missing_identity = pd.Series(False, index=result.index)
    for column in ("tenant_id", *_ENTITY_COLUMNS):
        missing_identity |= text(column).eq("")
    mark(missing_identity, "missing_identity")
    mark(text("document_id").duplicated(keep="first"), "duplicate_document")
    mark(text("outcome_id").duplicated(keep="first"), "duplicate_outcome")
    result["reason_codes"] = [
        tuple(reason for reason in _REASON_ORDER if reason in reasons)
        for reasons in reason_sets
    ]
    result["eligible"] = pd.Series(
        (not reasons for reasons in result["reason_codes"]), dtype=object
    )
    result["residual_ratio"] = pd.Series(
        (
            Decimal(str(actual)) / Decimal(str(baseline))
            if eligible
            else None
            for actual, baseline, eligible in zip(
                normalized_final_paid, market, result["eligible"], strict=True
            )
        ),
        dtype=object,
    )
    result["personalization_residual_basis"] = (
        "normalized_original_scope_final_paid_over_compatible_market_baseline"
    )
    result.attrs["compatibility"] = context.model_dump(mode="json")
    result.attrs["authenticated_tenant_scope"] = tenant
    result.attrs["tenant_binding_sha256"] = _tenant_binding(tenant)
    result.attrs["eligibility_version"] = PERSONALIZATION_ELIGIBILITY_VERSION
    result.attrs["qualification_inputs_sha256"] = _raw_inputs_sha256(result)
    result.attrs["qualification_context_sha256"] = _context_sha256(context)
    return result


def read_and_qualify_account_outcomes(
    reader: TenantScopedOutcomeReader,
    *,
    authenticated_tenant_id: str,
    context: PersonalizationCompatibilityContext,
) -> pd.DataFrame:
    """Issue a tenant-scoped read before any qualification, join, or caching."""

    tenant = str(authenticated_tenant_id).strip()
    if not tenant:
        raise TenantBoundaryError("authenticated tenant scope is required")
    frame = reader.read_tenant_outcomes(authenticated_tenant_id=tenant)
    if not isinstance(frame, pd.DataFrame):
        raise TenantBoundaryError("tenant-scoped outcome reader returned invalid data")
    qualified = qualify_account_outcomes(
        frame,
        authenticated_tenant_id=tenant,
        context=context,
    )
    qualified.attrs["tenant_scoped_read_receipt"] = _tenant_read_receipt(
        tenant_binding_sha256=str(qualified.attrs["tenant_binding_sha256"]),
        inputs_sha256=str(qualified.attrs["qualification_inputs_sha256"]),
        context_sha256=str(qualified.attrs["qualification_context_sha256"]),
    )
    return qualified


def _independent_units(eligible: pd.DataFrame) -> pd.DataFrame:
    records: list[dict[str, object]] = []
    for key, group in eligible.groupby(list(_UNIT_KEY), sort=True, dropna=False):
        markets = tuple(sorted(group["market_id"].astype(str).unique()))
        if len(markets) != 1:
            raise ValueError("one personalization outcome unit cannot span markets")
        ratios = sorted(Decimal(str(value)) for value in group["residual_ratio"])
        dates = pd.to_datetime(group["effective_date"], errors="raise").dt.date
        record = dict(zip(_UNIT_KEY, key))
        record.update(
            {
                "market_id": markets[0],
                "effective_date": max(dates),
                "residual_ratio": _decimal_median(ratios),
            }
        )
        records.append(record)
    return pd.DataFrame(
        records,
        columns=[*_UNIT_KEY, "market_id", "effective_date", "residual_ratio"],
    )


def fit_account_personalization(
    qualified: pd.DataFrame,
    *,
    context: PersonalizationCompatibilityContext | None = None,
    policy: PersonalizationPolicy = DEFAULT_PERSONALIZATION_POLICY,
) -> AccountPersonalizationResult:
    """Fit one transparent private account candidate; never apply it."""

    policy = _revalidate_policy(policy)
    recorded_context = PersonalizationCompatibilityContext.model_validate(
        qualified.attrs.get("compatibility", {})
    )
    recorded_context = _revalidate_context(recorded_context)
    bound_context = _revalidate_context(context or recorded_context)
    if bound_context != recorded_context:
        raise ValueError("personalization fit context differs from qualified inputs")
    tenant_values = qualified["tenant_id"].fillna("").astype(str).str.strip().unique()
    tenant = str(qualified.attrs.get("authenticated_tenant_scope") or "").strip()
    if (
        not tenant
        or (len(tenant_values) == 1 and tenant_values[0] != tenant)
        or len(tenant_values) > 1
    ):
        raise TenantBoundaryError("personalization fit crossed a tenant boundary")
    qualified = _requalify_verified_rows(
        qualified,
        authenticated_tenant_id=tenant,
        context=bound_context,
        require_all_eligible=False,
    )
    eligibility = _require_actual_boolean_eligibility(qualified, require_all=False)
    eligible = qualified.loc[eligibility].copy()
    tenant_bindings = {
        _tenant_binding(str(value).strip()) for value in eligible["tenant_id"].unique()
    }
    if len(tenant_bindings) > 1:
        raise TenantBoundaryError("personalization fit crossed a tenant boundary")
    tenant_binding = (
        next(iter(tenant_bindings))
        if tenant_bindings
        else str(qualified.attrs.get("tenant_binding_sha256") or "")
    )
    if len(tenant_binding) != 64:
        raise TenantBoundaryError("personalization fit lacks tenant binding")
    units = _independent_units(eligible)
    support = {
        "eligible_rows": int(len(eligible)),
        "independent_outcome_units": int(len(units)),
        "independent_projects": int(eligible["project_id"].nunique()),
        "independent_properties": int(eligible["property_id"].nunique()),
        "independent_scopes": int(eligible["scope_id"].nunique()),
        "independent_markets": int(units["market_id"].nunique()),
    }
    dates = sorted(units["effective_date"].dropna())
    coverage_days = (dates[-1] - dates[0]).days + 1 if dates else 0
    date_coverage: dict[str, object] = {
        "first": dates[0].isoformat() if dates else None,
        "last": dates[-1].isoformat() if dates else None,
        "calendar_days": coverage_days,
        "age_days": (
            (bound_context.evaluation_as_of - dates[-1]).days if dates else None
        ),
    }
    reasons: list[str] = []
    thresholds = {
        "independent_projects": policy.minimum_independent_projects,
        "independent_properties": policy.minimum_independent_properties,
        "independent_scopes": policy.minimum_independent_scopes,
        "independent_markets": policy.minimum_independent_markets,
    }
    for field, minimum in thresholds.items():
        if support[field] < minimum:
            reasons.append(f"insufficient_{field}")
    if coverage_days < policy.minimum_date_coverage_days:
        reasons.append("insufficient_date_coverage")
    if not dates:
        reasons.append("no_qualifying_reviewed_outcomes")
    else:
        age_days = (bound_context.evaluation_as_of - dates[-1]).days
        if age_days < 0 or age_days > policy.maximum_history_age_days:
            reasons.append("stale_history")
    project_market = eligible.loc[:, [
        "tenant_id", "property_id", "project_id", "market_id"
    ]].drop_duplicates()
    if not project_market.empty:
        if project_market.groupby(["tenant_id", "project_id"])["market_id"].nunique().max() > 1:
            raise ValueError("one independent project cannot span markets")
        market_concentration = Decimal(
            str(project_market["market_id"].value_counts(normalize=True).max())
        )
        property_concentration = Decimal(
            str(project_market["property_id"].value_counts(normalize=True).max())
        )
        if market_concentration > policy.maximum_market_concentration:
            reasons.append("excessive_market_concentration")
        if property_concentration > policy.maximum_property_project_concentration:
            reasons.append("excessive_property_concentration")
    ratios = [Decimal(str(value)) for value in units["residual_ratio"]]
    raw_factor: Decimal | None = _decimal_median(sorted(ratios)) if ratios else None
    mad = (
        _decimal_median(sorted(abs(value - raw_factor) for value in ratios))
        if raw_factor is not None
        else Decimal("0")
    )
    if mad > policy.maximum_residual_mad:
        reasons.append("excessive_uncertainty")
    project_ratios = (
        units.groupby(["tenant_id", "project_id"], sort=True)["residual_ratio"]
        .apply(lambda values: _decimal_median(sorted(Decimal(str(v)) for v in values)))
        .tolist()
        if not units.empty
        else []
    )
    direction_stability: Decimal | None = None
    if raw_factor is not None:
        raw_direction = _direction(raw_factor)
        if raw_direction == 0:
            direction_stability = Decimal("1")
        elif project_ratios:
            matching = sum(_direction(value) == raw_direction for value in project_ratios)
            direction_stability = (
                Decimal(matching) / Decimal(len(project_ratios))
            ).quantize(_FACTOR_QUANTUM, rounding=ROUND_HALF_UP)
            if direction_stability < policy.minimum_direction_stability:
                reasons.append("unstable_direction")
    if raw_factor is None:
        reasons.append("missing_residuals")
    credibility = (
        Decimal(support["independent_projects"])
        / (Decimal(support["independent_projects"]) + policy.prior_equivalent_projects)
        if support["independent_projects"]
        else Decimal("0")
    ).quantize(_FACTOR_QUANTUM, rounding=ROUND_HALF_UP)
    calculated = (
        Decimal("1") + credibility * (raw_factor - Decimal("1"))
        if raw_factor is not None
        else Decimal("1")
    ).quantize(_FACTOR_QUANTUM, rounding=ROUND_HALF_UP)
    capped = min(max(calculated, policy.factor_floor), policy.factor_cap)
    cap_applied = capped != calculated
    reasons = list(dict.fromkeys(reasons))
    ready = not reasons
    return AccountPersonalizationResult(
        status="RESEARCH_CANDIDATE" if ready else "DISABLED_INSUFFICIENT",
        candidate_factor=(capped if ready else Decimal("1.0")),
        estimated_factor=(capped if ready else None),
        raw_factor=(raw_factor if ready else None),
        credibility_weight=credibility,
        uncertainty_mad=mad.quantize(_FACTOR_QUANTUM, rounding=ROUND_HALF_UP),
        direction_stability=direction_stability,
        cap_applied=cap_applied if ready else False,
        support=support,
        date_coverage=date_coverage,
        reason_codes=tuple(reasons),
        tenant_binding_sha256=tenant_binding,
        training_inputs_sha256=_membership_sha256(eligible),
        compatibility=bound_context,
        policy=policy,
    )


def assign_personalization_future_split(
    eligible: pd.DataFrame, *, future_cutoff: date
) -> pd.DataFrame:
    """Assign strict future roles while closing every reusable entity identity."""

    if "eligible" in eligible:
        _require_actual_boolean_eligibility(eligible, require_all=True)
    missing = set(_ENTITY_COLUMNS).union({"record_id", "effective_date"}).difference(
        eligible.columns
    )
    if missing:
        raise ValueError(f"personalization split is missing columns: {sorted(missing)}")
    result = eligible.copy().reset_index(drop=True)
    parent = list(range(len(result)))

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[max(left_root, right_root)] = min(left_root, right_root)

    for column in _ENTITY_COLUMNS:
        first: dict[str, int] = {}
        for index, value in enumerate(result[column].astype(str)):
            if not value.strip():
                raise ValueError("personalization split identity cannot be blank")
            if value in first:
                union(index, first[value])
            else:
                first[value] = index
    groups: dict[int, list[int]] = {}
    for index in range(len(result)):
        groups.setdefault(find(index), []).append(index)
    group_ids = {
        root: sha256(
            "|".join(sorted(str(result.loc[i, "record_id"]) for i in indexes)).encode()
        ).hexdigest()
        for root, indexes in groups.items()
    }
    result["connected_group_id"] = [group_ids[find(index)] for index in range(len(result))]
    dates = pd.to_datetime(result["effective_date"], errors="raise").dt.date
    result["future_role"] = np.where(dates < future_cutoff, "train", "test")
    for _, group in result.groupby("connected_group_id", sort=False):
        if set(result.loc[group.index, "future_role"]) == {"train", "test"}:
            result.loc[group.index, "future_role"] = "excluded_entity_leakage"
    _assert_identity_closed(
        result.loc[result["future_role"].isin({"train", "test"})], "future_role"
    )
    result.attrs["split_policy_version"] = PERSONALIZATION_SPLIT_VERSION
    result.attrs["future_cutoff"] = future_cutoff.isoformat()
    return result


def evaluate_account_personalization(
    test_rows: pd.DataFrame,
    result: AccountPersonalizationResult,
    *,
    training_rows: pd.DataFrame,
    authenticated_tenant_id: str,
) -> dict[str, object]:
    """Evaluate identical future rows without exposing the private account."""

    result = AccountPersonalizationResult.model_validate(
        result.model_dump(mode="python")
    )
    if result.status != "RESEARCH_CANDIDATE":
        raise ValueError("personalization evaluation requires a research candidate")
    training_context = PersonalizationCompatibilityContext.model_validate(
        training_rows.attrs.get("compatibility", {})
    )
    training_context = _revalidate_context(training_context)
    if training_context != result.compatibility:
        raise ValueError("personalization evaluation training context does not match fit")
    future_context = PersonalizationCompatibilityContext.model_validate(
        test_rows.attrs.get("compatibility", {})
    )
    future_context = _revalidate_context(future_context)
    result_fields = result.compatibility.model_dump()
    future_fields = future_context.model_dump()
    for field in result_fields:
        if field == "evaluation_as_of":
            continue
        if future_fields[field] != result_fields[field]:
            raise ValueError(
                "personalization future compatibility differs from fit: " + field
            )
    if future_context.evaluation_as_of < result.compatibility.evaluation_as_of:
        raise ValueError("personalization future evaluation as-of precedes fit")
    tenant = str(authenticated_tenant_id).strip()
    if _tenant_binding(tenant) != result.tenant_binding_sha256:
        raise TenantBoundaryError("personalization evaluation tenant binding is invalid")
    training_rows = _requalify_verified_rows(
        training_rows,
        authenticated_tenant_id=tenant,
        context=training_context,
        require_all_eligible=False,
    )
    test_rows = _requalify_verified_rows(
        test_rows,
        authenticated_tenant_id=tenant,
        context=future_context,
        require_all_eligible=True,
    )
    training_eligibility = _require_actual_boolean_eligibility(
        training_rows, require_all=False
    )
    eligible_training = training_rows.loc[training_eligibility].copy()
    if _membership_sha256(eligible_training) != result.training_inputs_sha256:
        raise ValueError("personalization evaluation training inputs do not match fit")
    reproduced = fit_account_personalization(
        training_rows,
        context=training_context,
        policy=result.policy,
    )
    if reproduced != result:
        raise ValueError("personalization evaluation result does not reproduce from training")
    leakage: list[str] = []
    for field in _ENTITY_COLUMNS:
        if set(eligible_training[field].astype(str)).intersection(
            test_rows[field].astype(str)
        ):
            leakage.append(field)
    if leakage:
        raise ValueError("personalization evaluation entity leakage: " + ", ".join(leakage))
    train_dates = pd.to_datetime(eligible_training["effective_date"], errors="raise")
    test_dates = pd.to_datetime(test_rows["effective_date"], errors="raise")
    if not train_dates.empty and not test_dates.empty and test_dates.min() <= train_dates.max():
        raise ValueError("personalization evaluation is not a strict future holdout")
    actual = pd.to_numeric(
        test_rows["normalized_final_paid_amount"], errors="coerce"
    )
    baseline = pd.to_numeric(
        test_rows["market_adjusted_baseline_amount"], errors="coerce"
    )
    candidate = baseline * float(result.candidate_factor)
    baseline_metrics = _metrics(actual, baseline)
    candidate_metrics = _metrics(actual, candidate)
    criteria = {
        "central_error_improved": (
            candidate_metrics["mae"] < baseline_metrics["mae"]
            if result.policy.central_error_must_improve
            else True
        ),
        "p95_non_degraded": (
            candidate_metrics["p95_absolute_error"]
            <= baseline_metrics["p95_absolute_error"]
            if result.policy.p95_must_not_degrade
            else True
        ),
        "no_missing_predictions": candidate_metrics["missingness_rate"] == 0,
        "prediction_coverage_acceptable": (
            Decimal(str(1.0 - candidate_metrics["abstention_rate"]))
            >= result.policy.minimum_prediction_coverage
        ),
        "underestimation_non_degraded": (
            candidate_metrics["underestimation_rate"]
            <= baseline_metrics["underestimation_rate"]
            if result.policy.underestimation_must_not_degrade
            else True
        ),
        "future_entity_disjoint": True,
    }
    future_periods: dict[str, dict[str, object]] = {}
    period_values = test_dates.dt.to_period("Q").astype(str)
    for period in sorted(period_values.unique()):
        mask = period_values.eq(period)
        period_baseline = _metrics(actual.loc[mask], baseline.loc[mask])
        period_candidate = _metrics(actual.loc[mask], candidate.loc[mask])
        future_periods[period] = {
            "eligible_rows": int(mask.sum()),
            "baseline": period_baseline,
            "personalized_candidate": period_candidate,
            "central_error_non_degraded": (
                period_candidate["mae"] <= period_baseline["mae"]
            ),
            "p95_non_degraded": (
                period_candidate["p95_absolute_error"]
                <= period_baseline["p95_absolute_error"]
            ),
        }
    criteria["stable_across_future_periods"] = all(
        bool(period["central_error_non_degraded"])
        and bool(period["p95_non_degraded"])
        for period in future_periods.values()
    ) and bool(future_periods)
    band = _support_band(result.support["independent_projects"])
    evaluation_membership_sha256 = sha256(
        json.dumps(
            {
                "split_version": PERSONALIZATION_SPLIT_VERSION,
                "tenant_binding_sha256": result.tenant_binding_sha256,
                "training_inputs_sha256": result.training_inputs_sha256,
                "future_inputs_sha256": _membership_sha256(test_rows),
                "fit_evaluation_as_of": result.compatibility.evaluation_as_of.isoformat(),
                "future_evaluation_as_of": future_context.evaluation_as_of.isoformat(),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    evaluation: dict[str, object] = {
        "evaluation_version": PERSONALIZATION_EVALUATION_VERSION,
        "identical_eligible_rows": int(len(test_rows)),
        "account_count": 1,
        "independent_training_projects": result.support["independent_projects"],
        "independent_future_projects": int(test_rows["project_id"].nunique()),
        "split_proof": {
            "training_inputs_match_fit": True,
            "eligibility_recomputed_from_bound_inputs": True,
            "entity_fields_disjoint": list(_ENTITY_COLUMNS),
            "strict_future_holdout": True,
            "evaluation_membership_sha256": evaluation_membership_sha256,
        },
        "metrics": {
            "baseline": baseline_metrics,
            "personalized_candidate": candidate_metrics,
        },
        "support_bands": {
            band: {
                "account_count": 1,
                "eligible_rows": int(len(test_rows)),
                "independent_training_projects": result.support[
                    "independent_projects"
                ],
                "independent_future_projects": int(test_rows["project_id"].nunique()),
                "baseline": baseline_metrics,
                "personalized_candidate": candidate_metrics,
            }
        },
        "future_periods": future_periods,
        "criteria": criteria,
        "reviewer_ready": all(criteria.values()),
        "factor_stability": {
            "direction_stability": float(result.direction_stability or 0),
            "uncertainty_mad": float(result.uncertainty_mad),
            "cap_applied": result.cap_applied,
            "cap_frequency": 1.0 if result.cap_applied else 0.0,
        },
        "private_tenant_binding_sha256": result.tenant_binding_sha256,
        "evaluation_membership_sha256": evaluation_membership_sha256,
        "private_membership_binding_present": True,
        "private_account_identifiers_included": False,
        "production_enabled": False,
    }
    evaluation["evaluation_sha256"] = _packet_sha256(evaluation)
    return evaluation


def personalization_off_response_bytes(baseline_response_bytes: bytes) -> bytes:
    """Return the accepted baseline object unchanged when personalization is off."""

    if not isinstance(baseline_response_bytes, bytes):
        raise TypeError("baseline response must be bytes")
    return baseline_response_bytes


def read_and_bind_personalization_cohort_registry(
    reader: PersonalizationCohortRegistryReader,
    *,
    evaluation_as_of: date,
) -> PersonalizationCohortRegistry:
    """Mint a receipt only after one authoritative complete-universe read."""

    raw = reader.read_complete_eligible_account_enumeration(
        evaluation_as_of=evaluation_as_of
    )
    enumeration = PersonalizationCohortEnumeration.model_validate(
        raw.model_dump(mode="python")
    )
    if enumeration.evaluation_as_of != evaluation_as_of:
        raise ValueError("personalization cohort enumeration as-of is invalid")
    _validate_cohort_members(enumeration.members)
    registry_sha256 = _cohort_registry_sha256(
        evaluation_as_of=enumeration.evaluation_as_of,
        authority_source_version=enumeration.authority_source_version,
        authority_source_sha256=enumeration.authority_source_sha256,
        authority_query_assertion_id=enumeration.authority_query_assertion_id,
        members=enumeration.members,
    )
    authority_receipt = hmac.new(
        _COHORT_REGISTRY_RECEIPT_KEY,
        registry_sha256.encode(),
        sha256,
    ).hexdigest()
    return PersonalizationCohortRegistry(
        evaluation_as_of=enumeration.evaluation_as_of,
        authority_source_version=enumeration.authority_source_version,
        authority_source_sha256=enumeration.authority_source_sha256,
        authority_query_assertion_id=enumeration.authority_query_assertion_id,
        members=enumeration.members,
        registry_sha256=registry_sha256,
        authority_receipt=authority_receipt,
    )


def build_personalization_cohort_packet(
    evaluations: Sequence[Mapping[str, object]],
    *,
    registry: PersonalizationCohortRegistry,
    policy: PersonalizationPolicy = DEFAULT_PERSONALIZATION_POLICY,
) -> dict[str, object]:
    """Aggregate the exact private registry without exposing its bindings."""

    policy = _revalidate_policy(policy)
    registry = PersonalizationCohortRegistry.model_validate(
        registry.model_dump(mode="python")
    )
    members = list(registry.members)
    _validate_cohort_members(members)
    expected_registry_sha256 = _cohort_registry_sha256(
        evaluation_as_of=registry.evaluation_as_of,
        authority_source_version=registry.authority_source_version,
        authority_source_sha256=registry.authority_source_sha256,
        authority_query_assertion_id=registry.authority_query_assertion_id,
        members=registry.members,
    )
    expected_receipt = hmac.new(
        _COHORT_REGISTRY_RECEIPT_KEY,
        expected_registry_sha256.encode(),
        sha256,
    ).hexdigest()
    if registry.registry_sha256 != expected_registry_sha256 or not hmac.compare_digest(
        registry.authority_receipt, expected_receipt
    ):
        raise ValueError("personalization cohort registry is not authority-bound")
    candidate_members = {
        str(member.evaluation_membership_sha256): member
        for member in members
        if member.status == "CANDIDATE_EVALUATED"
    }
    if len(candidate_members) != sum(
        member.status == "CANDIDATE_EVALUATED" for member in members
    ):
        raise ValueError("personalization cohort registry duplicates membership")
    eligible_account_count = len(members)
    candidate_account_count = len(candidate_members)
    disabled_account_count = sum(
        member.status == "DISABLED_INSUFFICIENT" for member in members
    )
    eligible_future_project_count = sum(
        member.eligible_future_projects for member in members
    )
    evaluated_future_projects = 0
    evaluated_rows = 0
    evaluated_memberships: set[str] = set()
    evaluated_tenants: set[str] = set()
    evaluation_records: list[tuple[Mapping[str, object], int]] = []
    band_records: dict[str, list[tuple[Mapping[str, object], int]]] = {}
    candidate_packets_ready = True
    for evaluation in evaluations:
        evaluation_sha256 = evaluation.get("evaluation_sha256")
        if not isinstance(evaluation_sha256, str):
            raise ValueError("personalization evaluation lacks its content binding")
        unhashed = dict(evaluation)
        unhashed.pop("evaluation_sha256", None)
        if _packet_sha256(unhashed) != evaluation_sha256:
            raise ValueError("personalization evaluation changed after evaluation")
        membership = evaluation.get("evaluation_membership_sha256")
        tenant_binding = evaluation.get("private_tenant_binding_sha256")
        if not isinstance(membership, str) or membership not in candidate_members:
            raise ValueError("personalization evaluation is absent from the cohort registry")
        member = candidate_members[membership]
        if tenant_binding != member.tenant_binding_sha256:
            raise ValueError("personalization evaluation account binding is invalid")
        if evaluation_sha256 != member.evaluation_sha256:
            raise ValueError("personalization evaluation content is not registry-bound")
        if membership in evaluated_memberships or str(tenant_binding) in evaluated_tenants:
            raise ValueError("personalization cohort contains a duplicate evaluation")
        evaluated_memberships.add(membership)
        evaluated_tenants.add(str(tenant_binding))
        if evaluation.get("account_count") != 1:
            raise ValueError("each private personalization evaluation must cover one account")
        if evaluation.get("private_account_identifiers_included") is not False:
            raise ValueError("personalization cohort input is not privacy-safe")
        if evaluation.get("private_membership_binding_present") is not True:
            raise ValueError("personalization evaluation lacks its private binding")
        projects = int(evaluation.get("independent_future_projects", -1))
        rows = int(evaluation.get("identical_eligible_rows", -1))
        if projects < 0 or rows < 0:
            raise ValueError("personalization evaluation support is invalid")
        if projects != member.eligible_future_projects:
            raise ValueError("personalization future support differs from its registry")
        evaluated_future_projects += projects
        evaluated_rows += rows
        metrics = evaluation.get("metrics")
        if not isinstance(metrics, Mapping):
            raise ValueError("personalization evaluation lacks metrics")
        evaluation_records.append((metrics, rows))
        candidate_packets_ready = candidate_packets_ready and bool(
            evaluation.get("reviewer_ready")
        )
        raw_bands = evaluation.get("support_bands")
        if not isinstance(raw_bands, Mapping):
            raise ValueError("personalization evaluation lacks support bands")
        for band, raw in raw_bands.items():
            if not isinstance(raw, Mapping):
                raise ValueError("personalization support-band result is invalid")
            band_rows = int(raw.get("eligible_rows", -1))
            if raw.get("account_count") != 1 or band_rows < 0:
                raise ValueError("personalization support-band support is invalid")
            band_records.setdefault(str(band), []).append((raw, band_rows))
    if evaluated_memberships != set(candidate_members):
        raise ValueError("personalization cohort registry omits candidate evaluations")
    account_coverage = (
        Decimal(candidate_account_count) / Decimal(eligible_account_count)
        if eligible_account_count
        else Decimal("0")
    ).quantize(_FACTOR_QUANTUM, rounding=ROUND_HALF_UP)
    project_coverage = (
        Decimal(evaluated_future_projects) / Decimal(eligible_future_project_count)
        if eligible_future_project_count
        else Decimal("0")
    ).quantize(_FACTOR_QUANTUM, rounding=ROUND_HALF_UP)
    account_weighted = _aggregate_metric_layers(evaluation_records, row_weighted=False)
    row_weighted = _aggregate_metric_layers(evaluation_records, row_weighted=True)
    support_bands: dict[str, dict[str, object]] = {}
    for band, records in sorted(band_records.items()):
        support_bands[band] = {
            "account_count": len(records),
            "eligible_rows": sum(weight for _, weight in records),
            "independent_training_projects": sum(
                int(record.get("independent_training_projects", 0))
                for record, _ in records
            ),
            "independent_future_projects": sum(
                int(record.get("independent_future_projects", 0))
                for record, _ in records
            ),
            **_aggregate_metric_layers(records, row_weighted=True),
        }
    aggregate_baseline = row_weighted.get("baseline", {})
    aggregate_candidate = row_weighted.get("personalized_candidate", {})
    metric_criteria = {
        "central_error_improved": (
            aggregate_candidate.get("mae", math.inf)
            < aggregate_baseline.get("mae", math.inf)
        ),
        "p95_non_degraded": (
            aggregate_candidate.get("p95_absolute_error", math.inf)
            <= aggregate_baseline.get("p95_absolute_error", math.inf)
        ),
        "underestimation_non_degraded": (
            aggregate_candidate.get("underestimation_rate", math.inf)
            <= aggregate_baseline.get("underestimation_rate", math.inf)
        ),
        "prediction_coverage_acceptable": (
            Decimal(
                str(1.0 - aggregate_candidate.get("abstention_rate", 1.0))
            )
            >= policy.minimum_prediction_coverage
        ),
    }
    criteria = {
        "complete_account_registry": True,
        "candidate_evaluations_reviewer_ready": (
            candidate_packets_ready and bool(evaluations)
        ),
        "account_coverage_acceptable": (
            account_coverage >= policy.minimum_prediction_coverage
        ),
        "future_project_coverage_acceptable": (
            project_coverage >= policy.minimum_prediction_coverage
        ),
        "all_support_bands_reported": bool(support_bands),
        "aggregate_metrics_acceptable": all(metric_criteria.values()),
    }
    return {
        "packet_version": "account-personalization-cohort-packet.v1",
        "evaluation_as_of": registry.evaluation_as_of.isoformat(),
        "authority_source_version": registry.authority_source_version,
        "authority_source_sha256": registry.authority_source_sha256,
        "complete_eligible_account_enumeration": True,
        "eligible_account_count": eligible_account_count,
        "candidate_account_count": candidate_account_count,
        "disabled_account_count": disabled_account_count,
        "eligible_future_project_count": eligible_future_project_count,
        "evaluated_future_project_count": evaluated_future_projects,
        "evaluated_future_row_count": evaluated_rows,
        "candidate_account_coverage": float(account_coverage),
        "candidate_future_project_coverage": float(project_coverage),
        "metrics": {
            "account_weighted": account_weighted,
            "row_weighted": row_weighted,
        },
        "metric_criteria": metric_criteria,
        "support_bands": support_bands,
        "criteria": criteria,
        "reviewer_ready": all(criteria.values()),
        "private_registry_bindings_included": False,
        "private_account_identifiers_included": False,
        "production_enabled": False,
    }


def build_personalization_view(
    *,
    baseline_response_bytes: bytes,
    baseline_fingerprint: str,
    result: AccountPersonalizationResult,
    authenticated_tenant_id: str,
    research_authorization: PersonalizationResearchAuthorization | None = None,
    qualified_training_rows: pd.DataFrame | None = None,
    proposed_factor: Decimal | None = None,
) -> PersonalizationView:
    """Parse the bound baseline and optionally build an authorized candidate view."""

    if proposed_factor is not None:
        raise ValueError("proposed personalization factors are forbidden")
    if not isinstance(baseline_response_bytes, bytes):
        raise TypeError("baseline response must be bytes")
    result = AccountPersonalizationResult.model_validate(
        result.model_dump(mode="python")
    )
    response_sha256 = sha256(baseline_response_bytes).hexdigest()
    if response_sha256 != baseline_fingerprint:
        raise ValueError("baseline response bytes do not match their fingerprint")
    try:
        envelope = PersonalizationBaselineEnvelope.model_validate_json(
            baseline_response_bytes
        )
    except ValueError as exc:
        raise ValueError("baseline response lacks its personalization binding") from exc
    compatibility = result.compatibility
    exact_bindings = {
        "market_effect_version": compatibility.market_effect_version,
        "market_effect_sha256": compatibility.market_effect_sha256,
        "market_effect_status": compatibility.market_effect_status,
        "market_effect_factor": compatibility.market_effect_factor,
        "model_version": compatibility.model_version,
        "model_sha256": compatibility.model_sha256,
        "release_version": compatibility.release_version,
        "release_sha256": compatibility.release_sha256,
    }
    for field, expected in exact_bindings.items():
        if getattr(envelope, field) != expected:
            raise ValueError("baseline response compatibility differs: " + field)
    governed = envelope.governed_baseline_amount.quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    market = envelope.market_adjusted_baseline_amount.quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    expected_market = (governed * envelope.market_effect_factor).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    if market != expected_market:
        raise ValueError("baseline response market amount is not reproducible")
    if envelope.market_effect_status == "NOT_READY" and market != governed:
        raise ValueError("NOT_READY baseline response must preserve the governed amount")
    tenant = str(authenticated_tenant_id).strip()
    if _tenant_binding(tenant) != result.tenant_binding_sha256:
        raise TenantBoundaryError("personalization view tenant binding is invalid")
    research_mode_authorized = research_authorization is not None
    if research_authorization is None:
        status = "DISABLED_DEFAULT"
        factor = Decimal("1.0")
        candidate = None
        reasons = ("feature_disabled_by_default", *result.reason_codes)
    else:
        authorization = PersonalizationResearchAuthorization.model_validate(
            research_authorization.model_dump(mode="python")
        )
        if authorization.tenant_binding_sha256 != result.tenant_binding_sha256:
            raise TenantBoundaryError("research authorization tenant binding is invalid")
        if authorization.result_sha256 != personalization_result_sha256(result):
            raise ValueError("research authorization result binding is invalid")
        if not (
            authorization.issued_on
            <= compatibility.evaluation_as_of
            <= authorization.expires_on
        ):
            raise ValueError("research authorization is not valid for the evaluation date")
        if qualified_training_rows is None:
            raise ValueError("authorized research view requires qualified training rows")
        reproduced = fit_account_personalization(
            qualified_training_rows,
            context=compatibility,
            policy=result.policy,
        )
        if reproduced != result:
            raise ValueError("research view result does not reproduce from training")
        if result.status != "RESEARCH_CANDIDATE":
            status = "DISABLED_INSUFFICIENT"
            factor = Decimal("1.0")
            candidate = None
            reasons = result.reason_codes
        else:
            status = "RESEARCH_CANDIDATE"
            factor = result.candidate_factor
            candidate = (market * factor).quantize(_CENT, rounding=ROUND_HALF_UP)
            reasons = ()
    return PersonalizationView(
        status=status,
        governed_baseline_amount=governed,
        market_adjusted_baseline_amount=market,
        personalized_candidate_amount=candidate,
        candidate_factor=factor,
        baseline_response_sha256=response_sha256,
        baseline_fingerprint=baseline_fingerprint,
        support=result.support,
        date_coverage=result.date_coverage,
        uncertainty_mad=result.uncertainty_mad,
        factor_method=result.method,
        factor_version=result.version,
        reason_codes=tuple(dict.fromkeys(reasons)),
        research_mode_authorized=research_mode_authorized,
    )


def personalization_research_export_bytes(view: PersonalizationView) -> bytes:
    """Serialize a side-by-side, account-free research comparison."""

    payload = view.model_dump(mode="json")
    payload["export_version"] = PERSONALIZATION_EXPORT_VERSION
    payload["baseline_replaced"] = False
    payload["note"] = (
        "Personalization is a separate research candidate; the governed and "
        "market-adjusted baselines remain immutable."
    )
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def _membership_sha256(frame: pd.DataFrame) -> str:
    missing = set(_BINDING_COLUMNS).difference(frame.columns)
    if missing:
        raise ValueError(
            f"personalization membership binding is missing columns: {sorted(missing)}"
        )
    if frame["record_id"].astype(str).duplicated().any():
        raise ValueError("personalization membership requires unique record IDs")

    rows = [
        {column: _canonical_value(row[column]) for column in _BINDING_COLUMNS}
        for _, row in frame.sort_values("record_id", kind="stable").iterrows()
    ]
    return sha256(
        json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _raw_inputs_sha256(frame: pd.DataFrame) -> str:
    """Bind every qualification input value in a deterministic record order."""

    missing = _REQUIRED_COLUMNS.difference(frame.columns)
    if missing:
        raise ValueError(
            f"personalization qualification binding is missing columns: {sorted(missing)}"
        )
    if frame["record_id"].astype(str).duplicated().any():
        raise ValueError("personalization qualification requires unique record IDs")
    columns = tuple(sorted(_REQUIRED_COLUMNS))
    rows = [
        {column: _canonical_value(row[column]) for column in columns}
        for _, row in frame.sort_values("record_id", kind="stable").iterrows()
    ]
    return sha256(
        json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _canonical_value(value: object) -> object:
    """Preserve scalar type distinctions in row and packet bindings."""

    if value is None or pd.isna(value):
        return {"type": "null"}
    if isinstance(value, (bool, np.bool_)):
        return {"type": "bool", "value": bool(value)}
    if isinstance(value, (int, np.integer)):
        return {"type": "int", "value": int(value)}
    if isinstance(value, (float, np.floating)):
        return {"type": "float", "value": float(value).hex()}
    if isinstance(value, Decimal):
        return {"type": "decimal", "value": str(value)}
    if isinstance(value, date):
        return {"type": "date", "value": value.isoformat()}
    return {"type": "text", "value": str(value)}


def _packet_sha256(packet: Mapping[str, object]) -> str:
    """Bind a JSON-compatible evaluation packet without external authority claims."""

    return sha256(
        json.dumps(
            packet,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()


def _validate_cohort_members(
    members: Sequence[PersonalizationCohortMember],
) -> None:
    """Require one unique authoritative status record per private account."""

    validated = [
        PersonalizationCohortMember.model_validate(member.model_dump(mode="python"))
        for member in members
    ]
    tenant_bindings = [member.tenant_binding_sha256 for member in validated]
    if len(set(tenant_bindings)) != len(tenant_bindings):
        raise ValueError("personalization cohort registry duplicates an account")
    memberships = [
        member.evaluation_membership_sha256
        for member in validated
        if member.evaluation_membership_sha256 is not None
    ]
    evaluation_bindings = [
        member.evaluation_sha256
        for member in validated
        if member.evaluation_sha256 is not None
    ]
    if len(set(memberships)) != len(memberships):
        raise ValueError("personalization cohort registry duplicates membership")
    if len(set(evaluation_bindings)) != len(evaluation_bindings):
        raise ValueError("personalization cohort registry duplicates evaluation content")


def _cohort_registry_sha256(
    *,
    evaluation_as_of: date,
    authority_source_version: str,
    authority_source_sha256: str,
    authority_query_assertion_id: str,
    members: Sequence[PersonalizationCohortMember],
) -> str:
    """Bind the authority identity, as-of, and complete account enumeration."""

    ordered_members = sorted(members, key=lambda member: member.tenant_binding_sha256)
    return _packet_sha256(
        {
            "version": "account-personalization-cohort-registry.v1",
            "evaluation_as_of": evaluation_as_of.isoformat(),
            "authority_source_version": authority_source_version,
            "authority_source_sha256": authority_source_sha256,
            "authority_query_assertion_id": authority_query_assertion_id,
            "complete_eligible_account_enumeration": True,
            "members": [
                member.model_dump(mode="json") for member in ordered_members
            ],
            "production_enabled": False,
        }
    )


def _aggregate_metric_layers(
    records: Sequence[tuple[Mapping[str, object], int]],
    *,
    row_weighted: bool,
) -> dict[str, dict[str, float]]:
    """Aggregate both baseline and candidate metrics without dropping evidence."""

    if not records:
        return {}
    output: dict[str, dict[str, float]] = {}
    for layer in ("baseline", "personalized_candidate"):
        weighted_values: dict[str, list[tuple[float, int]]] = {}
        expected_keys: set[str] | None = None
        for record, rows in records:
            raw_metrics = record.get(layer)
            if not isinstance(raw_metrics, Mapping):
                raise ValueError("personalization metric layer is invalid")
            keys = {str(key) for key in raw_metrics}
            if expected_keys is None:
                expected_keys = keys
            elif keys != expected_keys:
                raise ValueError("personalization metric fields differ across accounts")
            weight = rows if row_weighted else 1
            if weight <= 0:
                raise ValueError("personalization metric aggregation requires support")
            for key, raw_value in raw_metrics.items():
                if isinstance(raw_value, bool) or not isinstance(
                    raw_value, (int, float)
                ):
                    raise ValueError("personalization metric value is invalid")
                value = float(raw_value)
                if not math.isfinite(value):
                    raise ValueError("personalization metric value is not finite")
                weighted_values.setdefault(str(key), []).append((value, weight))
        output[layer] = {
            key: sum(value * weight for value, weight in values)
            / sum(weight for _, weight in values)
            for key, values in sorted(weighted_values.items())
        }
    return output


def _require_verified_qualification(frame: pd.DataFrame) -> None:
    """Reject direct qualification, stale slices, and mutation after source read."""

    recorded = frame.attrs.get("qualification_inputs_sha256")
    if not isinstance(recorded, str) or recorded != _raw_inputs_sha256(frame):
        raise ValueError("tenant-scoped qualification inputs changed after source read")
    context = _revalidate_context(
        PersonalizationCompatibilityContext.model_validate(
            frame.attrs.get("compatibility", {})
        )
    )
    context_binding = frame.attrs.get("qualification_context_sha256")
    if context_binding != _context_sha256(context):
        raise ValueError("tenant-scoped qualification context changed after source read")
    tenant_binding = frame.attrs.get("tenant_binding_sha256")
    tenant_scope = str(frame.attrs.get("authenticated_tenant_scope") or "").strip()
    if not tenant_scope or tenant_binding != _tenant_binding(tenant_scope):
        raise TenantBoundaryError("tenant-scoped qualification binding is invalid")
    expected_receipt = _tenant_read_receipt(
        tenant_binding_sha256=str(tenant_binding),
        inputs_sha256=recorded,
        context_sha256=str(context_binding),
    )
    receipt = frame.attrs.get("tenant_scoped_read_receipt")
    if not isinstance(receipt, str) or not hmac.compare_digest(
        receipt, expected_receipt
    ):
        raise TenantBoundaryError(
            "personalization requires a verified tenant-scoped source read"
        )


def _requalify_verified_rows(
    frame: pd.DataFrame,
    *,
    authenticated_tenant_id: str,
    context: PersonalizationCompatibilityContext,
    require_all_eligible: bool,
) -> pd.DataFrame:
    """Verify its digest and derive eligibility again from bound raw inputs."""

    _require_verified_qualification(frame)
    requalified = qualify_account_outcomes(
        frame.loc[:, sorted(_REQUIRED_COLUMNS)].copy(),
        authenticated_tenant_id=authenticated_tenant_id,
        context=context,
    )
    eligibility = _require_actual_boolean_eligibility(
        requalified, require_all=require_all_eligible
    )
    recorded_eligibility = _require_actual_boolean_eligibility(
        frame, require_all=require_all_eligible
    )
    if not eligibility.equals(recorded_eligibility):
        raise ValueError("personalization eligibility changed after qualification")
    if _membership_sha256(requalified) != _membership_sha256(frame):
        raise ValueError("personalization qualified values changed after qualification")
    requalified.attrs["tenant_scoped_read_receipt"] = _tenant_read_receipt(
        tenant_binding_sha256=str(requalified.attrs["tenant_binding_sha256"]),
        inputs_sha256=str(requalified.attrs["qualification_inputs_sha256"]),
        context_sha256=str(requalified.attrs["qualification_context_sha256"]),
    )
    return requalified


def _decimal_median(values: list[Decimal]) -> Decimal:
    if not values:
        raise ValueError("median requires values")
    middle = len(values) // 2
    if len(values) % 2:
        return values[middle]
    return (values[middle - 1] + values[middle]) / Decimal("2")


def _direction(value: Decimal) -> int:
    if value == Decimal("1"):
        return 0
    return 1 if value > 1 else -1


def _metrics(actual: pd.Series, prediction: pd.Series) -> dict[str, float]:
    valid = actual.notna() & prediction.notna()
    missingness = 1.0 - float(valid.mean()) if len(actual) else 1.0
    if not valid.any():
        return {
            "mae": math.nan,
            "weighted_mae": math.nan,
            "signed_error": math.nan,
            "underestimation_rate": math.nan,
            "p90_absolute_error": math.nan,
            "p95_absolute_error": math.nan,
            "missingness_rate": missingness,
            "abstention_rate": missingness,
        }
    observed = actual.loc[valid].astype(float).to_numpy()
    predicted = prediction.loc[valid].astype(float).to_numpy()
    error = predicted - observed
    absolute = np.abs(error)
    return {
        "mae": float(np.mean(absolute)),
        "weighted_mae": float(
            np.average(absolute, weights=np.maximum(observed, 1e-9))
        ),
        "signed_error": float(np.mean(error)),
        "underestimation_rate": float(np.mean(error < 0)),
        "p90_absolute_error": float(np.quantile(absolute, 0.90)),
        "p95_absolute_error": float(np.quantile(absolute, 0.95)),
        "missingness_rate": missingness,
        "abstention_rate": missingness,
    }


def _support_band(projects: int) -> str:
    if projects < 20:
        return "below_20"
    if projects < 50:
        return "20_to_49"
    return "50_plus"


def _assert_identity_closed(frame: pd.DataFrame, role_column: str) -> None:
    for column in _ENTITY_COLUMNS:
        if not frame.empty and frame.groupby(column)[role_column].nunique().max() > 1:
            raise AssertionError(f"{column} leaked across {role_column}")


__all__ = [
    "AccountPersonalizationResult",
    "DEFAULT_PERSONALIZATION_POLICY",
    "DEFAULT_PERSONALIZATION_POLICY_SHA256",
    "PERSONALIZATION_ELIGIBILITY_VERSION",
    "PERSONALIZATION_EVALUATION_VERSION",
    "PERSONALIZATION_POLICY_VERSION",
    "PERSONALIZATION_SPLIT_VERSION",
    "PERSONALIZATION_VERSION",
    "PersonalizationCompatibilityContext",
    "PersonalizationCohortEnumeration",
    "PersonalizationCohortMember",
    "PersonalizationCohortRegistry",
    "PersonalizationCohortRegistryReader",
    "PersonalizationBaselineEnvelope",
    "PersonalizationPolicy",
    "PersonalizationResearchAuthorization",
    "PersonalizationView",
    "TenantBoundaryError",
    "TenantScopedOutcomeReader",
    "assign_personalization_future_split",
    "build_personalization_view",
    "build_personalization_cohort_packet",
    "evaluate_account_personalization",
    "fit_account_personalization",
    "personalization_off_response_bytes",
    "personalization_policy_sha256",
    "personalization_research_export_bytes",
    "personalization_result_sha256",
    "qualify_account_outcomes",
    "read_and_bind_personalization_cohort_registry",
    "read_and_qualify_account_outcomes",
]
