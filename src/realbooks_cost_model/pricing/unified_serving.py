"""Governed serving adapter for the unified pricing-estimator artifact.

This is deliberately UI-neutral.  It validates a calculator request, routes it
to the correct compatibility head, extends a per-unit estimate by quantity,
and returns the support and lineage needed to explain or abstain from a price.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Mapping

import pandas as pd

from realbooks_cost_model.training.unified_pricing import (
    MODEL_ARTIFACT_VERSION,
    MONETARY_PARTITIONS,
    PARTITION_TARGET_KINDS,
    UnifiedPricingEstimator,
    UnifiedPricingSafetyError,
)


_CENT = Decimal("0.01")
_NONCURRENCY_INCREMENT = Decimal("0.0001")
_NATIVE_TOTAL_PARTITIONS = frozenset(
    {"historical_transaction_total", "historical_line_item_total"}
)

GOVERNED_RECOMMENDATION = "governed_recommendation"
INTERNAL_RESEARCH = "internal_research"
SERVING_MODES = frozenset({GOVERNED_RECOMMENDATION, INTERNAL_RESEARCH})
HEAD_SERVING_POLICY_VERSION = "unified-pricing-head-serving-policy.v2"
SERVING_RESPONSE_VERSION = "unified-pricing-serving-response.v2"
NO_PRODUCTION_HEADS_PROMOTED = "no_production_heads_promoted"
HEAD_SPECIFIC_PRODUCTION_PROMOTIONS = "head_specific_production_promotions"
PUBLIC_POLICY_ARTIFACT_KEYS = frozenset(
    {
        "model",
        "evaluation",
        "canonical_evidence",
        "dispositions",
        "state_adjustment",
    }
)
_HASH_REQUIREMENTS = frozenset({"required", "optional", "not_applicable"})
_HEAD_CLASSES = frozenset(
    {"eligible", "diagnostic", "experimental", "prior_only", "rejected"}
)
_PROMOTION_FIELDS = frozenset(
    {
        "decision",
        "decision_id",
        "reviewer_id",
        "reviewed_at",
        "compatibility_partition",
        "evaluation_version",
        "release_version",
        "artifact_hashes",
    }
)
_HEAD_POLICY_FIELDS = frozenset(
    {
        "schema_version",
        "compatibility_partition",
        "head_role",
        "classification",
        "evaluation_decision",
        "decision_reason_codes",
        "production_blockers",
        "evaluation_version",
        "release_version",
        "artifact_hash_bindings",
        "production_promotion",
    }
)
_PUBLIC_SOURCE_LINEAGE_FIELDS = frozenset(
    {
        "price_adjustment_versions",
        "scope_bridge_versions",
        "scope_catalog_versions",
        "source_artifact_sha256s",
        "source_versions",
        "upstream_source_artifact_sha256s",
    }
)
_PUBLIC_SOURCE_HASH_FIELDS = frozenset(
    {"source_artifact_sha256s", "upstream_source_artifact_sha256s"}
)
PUBLIC_SOURCE_DISPLAY_NAMES = {
    "faster_freedom": "Faster Freedom CPI prior",
    "insurance_2026_q2": "Insurance Q2 costbook",
    "k5": "K5 historical billing",
    "realbooks": "RealBooks system allowance",
}
PUBLIC_DECISION_REASON_CODES = frozenset(
    {
        "adequate_internal_grouped_holdout_support",
        "artifact_only_legacy_research_interface",
        "beats_train_only_baseline_on_mae_weighted_mae_and_tail_metrics",
        "dominant_source_supplies_at_least_95_percent_of_families",
        "insufficient_holdout_families_for_eligibility",
        "insufficient_holdout_leakage_groups_for_eligibility",
        "insufficient_independent_leakage_group_support",
        "insufficient_training_families_for_eligibility",
        "internal_candidate_only_not_a_production_or_accuracy_claim",
        "mae_does_not_beat_train_only_baseline",
        "no_admitted_evidence",
        "no_valid_supervised_holdout",
        "p90_absolute_error_worse_than_train_only_baseline",
        "p95_absolute_error_worse_than_train_only_baseline",
        "prior_anchor_not_outcome_truth",
        "prior_only_head",
        "severe_mae_regression_on_important_scope",
        "single_source_head",
        "weighted_mae_does_not_beat_train_only_baseline",
        "missing_head_serving_policy",
    }
)
PUBLIC_PRODUCTION_BLOCKER_CODES = frozenset(
    {
        "missing_head_specific_release_evaluation_evidence",
        "no_final_paid_rehab_outcome_truth",
        "no_geographic_validation_in_this_evaluation",
        "no_prospective_parity_or_rollback_evidence",
        "no_recorded_human_production_promotion_decision",
        "missing_head_serving_policy",
    }
)


def _dependencies(
    *,
    canonical_evidence: str,
    dispositions: str,
    state_adjustment: str,
) -> dict[str, str]:
    return {
        "model": "required",
        "evaluation": "required",
        "canonical_evidence": canonical_evidence,
        "dispositions": dispositions,
        "state_adjustment": state_adjustment,
    }


# This is the single authoritative registry used by release construction,
# validation, local loading, public loading, and serving tests.  Product and
# all monetary heads remain geography neutral; the state benchmark is a
# separately displayed UI research overlay, never a governed head dependency.
# Diagnostic canonical/disposition lineage is retained when present but is not
# a runtime dependency of the research-only prediction.
HEAD_ARTIFACT_DEPENDENCIES: Mapping[str, Mapping[str, str]] = {
    "base_unit_cost": _dependencies(
        canonical_evidence="required",
        dispositions="required",
        state_adjustment="not_applicable",
    ),
    "scope_job_cost": _dependencies(
        canonical_evidence="required",
        dispositions="required",
        state_adjustment="not_applicable",
    ),
    "labor_unit_cost": _dependencies(
        canonical_evidence="required",
        dispositions="required",
        state_adjustment="not_applicable",
    ),
    "material_unit_cost": _dependencies(
        canonical_evidence="required",
        dispositions="required",
        state_adjustment="not_applicable",
    ),
    "equipment_unit_cost": _dependencies(
        canonical_evidence="required",
        dispositions="required",
        state_adjustment="not_applicable",
    ),
    **{
        partition: _dependencies(
            canonical_evidence="optional",
            dispositions="optional",
            state_adjustment="not_applicable",
        )
        for partition in (
            "adjustment_unit_cost",
            "crew_hourly_rate",
            "crew_manhours_per_unit",
            "historical_line_item_total",
            "historical_transaction_total",
            "system_allowance_calibration",
        )
    },
}


@dataclass(frozen=True)
class UnifiedPricingRequest:
    """One target- and unit-explicit calculator pricing request."""

    compatibility_partition: str
    target_kind: str
    normalized_unit: str
    quantity: Decimal | int | float | str
    currency: str = "USD"
    canonical_scope_key: str | None = None
    source_scope_key: str | None = None
    scope_namespace: str | None = None
    source_system: str | None = None
    category_normalized: str | None = None
    work_action: str | None = None
    finish_tier: str | None = None
    material_class: str | None = None
    crew_code: str | None = None
    crew_trade: str | None = None


@dataclass(frozen=True)
class ValidatedPolicyEligibility:
    """Typed result of validating one head policy for one serving mode."""

    schema_version: str
    head_policy_version: str
    serving_mode: str
    selected_head: str
    head_role: str
    head_class: str
    evaluation_decision: str
    promotion_decision: str
    promotion_decision_id: str | None
    production_promoted: bool
    governed_eligible: bool
    research_only: bool
    release_version: str
    evaluation_version: str
    artifact_hashes: Mapping[str, str]
    policy_fingerprint: str
    release_manifest_sha256: str | None = None


@dataclass(frozen=True)
class UnifiedPricingResponse:
    """A supported estimate or an explicit governed abstention."""

    status: str
    unit_estimate: Decimal | None
    quantity: Decimal | None
    extended_estimate: Decimal | None
    value_unit: str | None
    currency: str | None
    fallback_level: str
    support_count: int
    source_count: int
    evidence_sources_used: tuple[str, ...]
    abstention_reason: str | None
    lineage: Mapping[str, Any]
    serving_mode: str = GOVERNED_RECOMMENDATION
    trust_label: str = "Unavailable"
    contract_version: str = SERVING_RESPONSE_VERSION
    policy_eligibility: ValidatedPolicyEligibility | None = None
    calculation_fingerprint: str = ""
    family_count: int = 0


@dataclass(frozen=True)
class _ResolvedHeadPolicy:
    """Validated, privacy-safe serving facts for one compatibility head."""

    compatibility_partition: str
    head_role: str
    classification: str
    evaluation_decision: str
    reason_codes: tuple[str, ...]
    production_blockers: tuple[str, ...]
    evaluation_version: str
    release_version: str
    artifact_hashes: Mapping[str, str]
    promotion_decision: str
    promotion_decision_id: str | None
    production_promoted: bool
    validation_error: str | None

    @property
    def trust_label(self) -> str:
        if self.production_promoted:
            return "Recommended allowance"
        if self.classification == "prior_only":
            return "Planning prior"
        if self.classification == "diagnostic":
            return "Descriptive benchmark"
        if self.classification in {"eligible", "experimental", "rejected"}:
            return "Candidate estimate"
        return "Unavailable"

    def eligibility(self, serving_mode: str) -> ValidatedPolicyEligibility:
        payload = {
            "head_policy_version": HEAD_SERVING_POLICY_VERSION,
            "serving_mode": serving_mode,
            "selected_head": self.compatibility_partition,
            "head_role": self.head_role,
            "head_class": self.classification,
            "evaluation_decision": self.evaluation_decision,
            "promotion_decision": self.promotion_decision,
            "promotion_decision_id": self.promotion_decision_id,
            "production_promoted": self.production_promoted,
            "release_version": self.release_version,
            "evaluation_version": self.evaluation_version,
            "artifact_hashes": dict(self.artifact_hashes),
        }
        fingerprint = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return ValidatedPolicyEligibility(
            schema_version=SERVING_RESPONSE_VERSION,
            head_policy_version=HEAD_SERVING_POLICY_VERSION,
            serving_mode=serving_mode,
            selected_head=self.compatibility_partition,
            head_role=self.head_role,
            head_class=self.classification,
            evaluation_decision=self.evaluation_decision,
            promotion_decision=self.promotion_decision,
            promotion_decision_id=self.promotion_decision_id,
            production_promoted=self.production_promoted,
            governed_eligible=(
                serving_mode == GOVERNED_RECOMMENDATION
                and self.production_promoted
                and self.validation_error is None
            ),
            research_only=(
                serving_mode == INTERNAL_RESEARCH and not self.production_promoted
            ),
            release_version=self.release_version,
            evaluation_version=self.evaluation_version,
            artifact_hashes=dict(self.artifact_hashes),
            policy_fingerprint=fingerprint,
        )


def _text(value: object) -> str:
    return "" if value is None else str(value).strip()


def _quantity(value: object) -> Decimal | None:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() and parsed > 0 else None


def _string_tuple(value: object) -> tuple[str, ...] | None:
    """Return a stable tuple for a JSON string array, or ``None`` if malformed."""

    if not isinstance(value, list) or any(not _text(item) for item in value):
        return None
    return tuple(dict.fromkeys(_text(item) for item in value))


def _valid_sha256(value: object) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{64}", _text(value).casefold()))


def _timezone_aware_timestamp(value: object) -> bool:
    try:
        parsed = datetime.fromisoformat(_text(value).replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def _public_source_display_name(value: object) -> str | None:
    """Resolve only explicitly approved public source display names."""

    text = _text(value).casefold()
    direct = PUBLIC_SOURCE_DISPLAY_NAMES.get(text)
    if direct is not None:
        return direct
    return next(
        (
            display
            for display in PUBLIC_SOURCE_DISPLAY_NAMES.values()
            if display.casefold() == text
        ),
        None,
    )


def _public_source_lineage(value: object) -> dict[str, dict[str, Any]]:
    """Allowlist aggregate source lineage and exclude row/private identity fields."""

    if not isinstance(value, Mapping):
        return {}
    public: dict[str, dict[str, Any]] = {}
    for raw_source, raw_record in value.items():
        source = _public_source_display_name(raw_source)
        if not source or not isinstance(raw_record, Mapping):
            continue
        record: dict[str, list[str]] = {}
        for field in _PUBLIC_SOURCE_LINEAGE_FIELDS:
            raw_values = raw_record.get(field)
            if not isinstance(raw_values, list):
                continue
            values: list[str] = []
            for raw_value in raw_values:
                item = _text(raw_value)
                if field in _PUBLIC_SOURCE_HASH_FIELDS:
                    if _valid_sha256(item):
                        values.append(item.casefold())
                elif re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", item):
                    values.append(item)
            record[field] = sorted(set(values))
        public[source] = record
    return public


def _missing_policy(partition: str) -> _ResolvedHeadPolicy:
    return _ResolvedHeadPolicy(
        compatibility_partition=partition,
        head_role="unknown",
        classification="unknown",
        evaluation_decision="missing",
        reason_codes=("missing_head_serving_policy",),
        production_blockers=("missing_head_serving_policy",),
        evaluation_version="",
        release_version="",
        artifact_hashes={},
        promotion_decision="missing",
        promotion_decision_id=None,
        production_promoted=False,
        validation_error="missing_head_serving_policy",
    )


def _resolve_head_policy(
    partition: str,
    raw_policy: object,
) -> _ResolvedHeadPolicy:
    """Validate one versioned, reviewer-approved, hash-bound policy record.

    Hash binding detects missing, stale, inconsistent, and dependency-tampered
    records.  It is not an authenticity proof against a coherent rewrite of a
    manifest and all of its hashes; that requires an external signature or
    attestation.
    """

    if not isinstance(raw_policy, Mapping):
        return _missing_policy(partition)
    head = _text(raw_policy.get("compatibility_partition")).casefold()
    head_role = _text(raw_policy.get("head_role"))
    classification = _text(raw_policy.get("classification")).casefold()
    evaluation_decision = _text(raw_policy.get("evaluation_decision")).casefold()
    evaluation_version = _text(raw_policy.get("evaluation_version"))
    release_version = _text(raw_policy.get("release_version"))
    reason_codes = _string_tuple(raw_policy.get("decision_reason_codes"))
    blockers = _string_tuple(raw_policy.get("production_blockers"))
    errors: list[str] = []
    if set(str(key) for key in raw_policy).difference(_HEAD_POLICY_FIELDS):
        errors.append("non_allowlisted_head_serving_policy_field")
    if raw_policy.get("schema_version") != HEAD_SERVING_POLICY_VERSION:
        errors.append("unsupported_head_serving_policy_schema")
    if head != partition:
        errors.append("head_serving_policy_partition_mismatch")
    if not head_role:
        errors.append("missing_head_role")
    if classification not in _HEAD_CLASSES:
        errors.append("invalid_head_classification")
    if not evaluation_decision:
        errors.append("missing_evaluation_decision")
    if not evaluation_version:
        errors.append("missing_evaluation_version")
    if not release_version:
        errors.append("missing_release_version")
    if reason_codes is None:
        errors.append("invalid_decision_reason_codes")
        reason_codes = ()
    elif any(code not in PUBLIC_DECISION_REASON_CODES for code in reason_codes):
        errors.append("non_allowlisted_decision_reason_code")
    if blockers is None:
        errors.append("invalid_production_blockers")
        blockers = ()
    elif any(code not in PUBLIC_PRODUCTION_BLOCKER_CODES for code in blockers):
        errors.append("non_allowlisted_production_blocker_code")

    raw_bindings = raw_policy.get("artifact_hash_bindings")
    artifact_hashes: dict[str, str] = {}
    requirements: dict[str, str] = {}
    if not isinstance(raw_bindings, Mapping):
        errors.append("missing_artifact_hash_bindings")
        raw_bindings = {}
    unknown_hashes = set(str(key) for key in raw_bindings).difference(
        PUBLIC_POLICY_ARTIFACT_KEYS
    )
    if unknown_hashes:
        errors.append("non_allowlisted_artifact_hash_binding")
    expected_requirements = HEAD_ARTIFACT_DEPENDENCIES.get(partition)
    legacy_research_policy = (
        evaluation_decision == "artifact_only_research"
        and classification in {"experimental", "prior_only"}
    )
    if expected_requirements is None:
        errors.append("missing_head_artifact_dependency_registry")
        expected_requirements = {}
    for name in sorted(PUBLIC_POLICY_ARTIFACT_KEYS):
        binding = raw_bindings.get(name)
        if not isinstance(binding, Mapping):
            errors.append(f"missing_{name}_hash_requirement")
            continue
        requirement = _text(binding.get("requirement")).casefold()
        digest = _text(binding.get("sha256")).casefold()
        requirements[name] = requirement
        if requirement not in _HASH_REQUIREMENTS:
            errors.append(f"invalid_{name}_hash_requirement")
            continue
        expected = expected_requirements.get(name)
        if legacy_research_policy:
            expected = "not_applicable"
        if requirement != expected:
            errors.append(f"inconsistent_{name}_hash_requirement")
        if requirement == "not_applicable":
            if digest:
                errors.append(f"not_applicable_{name}_hash_must_be_empty")
            continue
        if digest:
            if not _valid_sha256(digest):
                errors.append(f"invalid_{name}_sha256")
            else:
                artifact_hashes[name] = digest
        elif requirement == "required":
            errors.append(f"missing_required_{name}_sha256")

    promotion = raw_policy.get("production_promotion")
    promotion_decision = "not_promoted"
    promotion_decision_id: str | None = None
    production_promoted = False
    if promotion is not None:
        if not isinstance(promotion, Mapping):
            errors.append("malformed_production_promotion")
        else:
            if set(str(key) for key in promotion).difference(_PROMOTION_FIELDS):
                errors.append("non_allowlisted_production_promotion_field")
            promotion_decision = _text(promotion.get("decision")).casefold()
            if promotion_decision != "production_promoted":
                errors.append("invalid_production_promotion_decision")
            for field in ("decision_id", "reviewer_id"):
                identifier = _text(promotion.get(field))
                if not identifier:
                    errors.append(f"missing_production_promotion_{field}")
                elif not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{2,127}", identifier):
                    errors.append(f"invalid_production_promotion_{field}")
                elif field == "decision_id":
                    promotion_decision_id = identifier
            if not _timezone_aware_timestamp(promotion.get("reviewed_at")):
                errors.append("invalid_production_promotion_reviewed_at")
            if _text(promotion.get("compatibility_partition")).casefold() != partition:
                errors.append("production_promotion_partition_mismatch")
            if _text(promotion.get("evaluation_version")) != evaluation_version:
                errors.append("stale_production_promotion_evaluation_version")
            if _text(promotion.get("release_version")) != release_version:
                errors.append("stale_production_promotion_release_version")
            promoted_hashes = promotion.get("artifact_hashes")
            if not isinstance(promoted_hashes, Mapping):
                errors.append("missing_production_promotion_artifact_hashes")
                promoted_hashes = {}
            if set(str(key) for key in promoted_hashes).difference(
                PUBLIC_POLICY_ARTIFACT_KEYS
            ):
                errors.append("non_allowlisted_production_promotion_artifact_hash")
            for name, requirement in requirements.items():
                promoted = _text(promoted_hashes.get(name)).casefold()
                current = artifact_hashes.get(name, "")
                if requirement == "required" and not promoted:
                    errors.append(f"missing_bound_{name}_sha256")
                if requirement in {"required", "optional"} and promoted:
                    if promoted != current:
                        errors.append(f"tampered_or_stale_{name}_sha256")
                if requirement == "not_applicable" and promoted:
                    errors.append(f"unexpected_not_applicable_{name}_sha256")
            if classification != "eligible":
                errors.append("production_promotion_requires_eligible_head")
            if evaluation_decision != "internal_candidate":
                errors.append("production_promotion_requires_internal_candidate")
            if blockers:
                errors.append("production_promotion_has_unresolved_blockers")
            production_promoted = not errors

    return _ResolvedHeadPolicy(
        compatibility_partition=partition,
        head_role=head_role or "unknown",
        classification=classification or "unknown",
        evaluation_decision=evaluation_decision or "missing",
        reason_codes=reason_codes,
        production_blockers=blockers,
        evaluation_version=evaluation_version,
        release_version=release_version,
        artifact_hashes=artifact_hashes,
        promotion_decision=promotion_decision,
        promotion_decision_id=promotion_decision_id,
        production_promoted=production_promoted,
        validation_error=errors[0] if errors else None,
    )


def build_head_serving_policies(
    evaluation: Mapping[str, Any],
    *,
    release_version: str,
    artifact_hashes: Mapping[str, str | None],
    production_promotions: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Build privacy-safe serving policy from unchanged head-evaluation evidence.

    This function copies only aggregate classifications, public reason codes,
    blockers, versions, and allowlisted artifact hashes.  It does not promote a
    head automatically; production decisions must be supplied separately.
    """

    evaluation_version = _text(evaluation.get("head_evaluation_report_version"))
    heads = evaluation.get("heads")
    decisions = evaluation.get("head_promotion_decisions")
    if not evaluation_version or not isinstance(heads, Mapping) or not isinstance(
        decisions, Mapping
    ):
        raise UnifiedPricingSafetyError(
            "evaluation artifact lacks head-specific serving evidence"
        )
    if not release_version:
        raise UnifiedPricingSafetyError("release version is required for serving policy")
    unknown_hashes = set(str(key) for key in artifact_hashes).difference(
        PUBLIC_POLICY_ARTIFACT_KEYS
    )
    if unknown_hashes:
        raise UnifiedPricingSafetyError(
            "serving policy received a non-allowlisted artifact hash"
        )
    promotions = production_promotions or {}
    result: dict[str, dict[str, Any]] = {}
    for raw_partition, raw_head in sorted(heads.items()):
        partition = _text(raw_partition).casefold()
        if not partition or not isinstance(raw_head, Mapping):
            raise UnifiedPricingSafetyError("evaluation artifact has malformed head")
        readiness = raw_head.get("readiness")
        decision = raw_head.get("promotion_decision")
        indexed_decision = decisions.get(partition)
        if not isinstance(readiness, Mapping) or not isinstance(decision, Mapping):
            raise UnifiedPricingSafetyError(
                f"evaluation head {partition!r} lacks readiness or decision evidence"
            )
        if decision != indexed_decision:
            raise UnifiedPricingSafetyError(
                f"evaluation head {partition!r} decision evidence is inconsistent"
            )
        requirements = HEAD_ARTIFACT_DEPENDENCIES.get(partition)
        if requirements is None:
            raise UnifiedPricingSafetyError(
                f"head {partition!r} lacks an artifact dependency registry entry"
            )
        bindings: dict[str, dict[str, str | None]] = {}
        for name in sorted(PUBLIC_POLICY_ARTIFACT_KEYS):
            requirement = requirements[name]
            digest = _text(artifact_hashes.get(name)).casefold()
            if requirement == "required" and not _valid_sha256(digest):
                raise UnifiedPricingSafetyError(
                    f"head {partition!r} lacks required current {name} hash"
                )
            if digest and not _valid_sha256(digest):
                raise UnifiedPricingSafetyError(
                    f"head {partition!r} has malformed current {name} hash"
                )
            bindings[name] = {
                "requirement": requirement,
                "sha256": digest if requirement != "not_applicable" and digest else None,
            }
        result[partition] = {
            "schema_version": HEAD_SERVING_POLICY_VERSION,
            "compatibility_partition": partition,
            "head_role": readiness.get("head_role"),
            "classification": readiness.get("classification"),
            "evaluation_decision": decision.get("decision"),
            "decision_reason_codes": list(decision.get("reason_codes", [])),
            "production_blockers": list(
                readiness.get("production_blockers", [])
            ),
            "evaluation_version": evaluation_version,
            "release_version": release_version,
            "artifact_hash_bindings": {
                name: dict(binding) for name, binding in bindings.items()
            },
            "production_promotion": (
                dict(promotions[partition]) if partition in promotions else None
            ),
        }
    return result


def validate_head_serving_policies(
    policies: Mapping[str, Mapping[str, Any]],
) -> None:
    """Reject malformed, inconsistent, or non-allowlisted serving policy records."""

    if not policies:
        raise UnifiedPricingSafetyError("head serving policies are missing")
    for raw_partition, raw_policy in policies.items():
        partition = _text(raw_partition).casefold()
        resolved = _resolve_head_policy(partition, raw_policy)
        if resolved.validation_error:
            raise UnifiedPricingSafetyError(
                f"head serving policy {partition!r} is invalid: "
                f"{resolved.validation_error}"
            )


def production_promotion_summary(
    policies: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Return the aggregate promotion summary implied by validated head records."""

    validate_head_serving_policies(policies)
    promoted = sorted(
        partition
        for partition, policy in policies.items()
        if _resolve_head_policy(_text(partition).casefold(), policy).production_promoted
    )
    return {
        "status": (
            HEAD_SPECIFIC_PRODUCTION_PROMOTIONS
            if promoted
            else NO_PRODUCTION_HEADS_PROMOTED
        ),
        "production_promoted_heads": promoted,
    }


def validate_release_promotion_summary(
    architecture: Mapping[str, Any],
    policies: Mapping[str, Mapping[str, Any]],
) -> None:
    """Reject aggregate/head promotion contradictions in a release record."""

    if architecture.get("production_promotion_summary") != production_promotion_summary(
        policies
    ):
        raise UnifiedPricingSafetyError(
            "release aggregate promotion summary contradicts head decisions"
        )


class UnifiedPricingServingAdapter:
    """Serve a verified unified model artifact without silent fallback changes."""

    def __init__(
        self,
        artifact: Mapping[str, Any],
        *,
        head_policies: Mapping[str, Mapping[str, Any]] | None = None,
        serving_mode: str = GOVERNED_RECOMMENDATION,
    ) -> None:
        if artifact.get("schema_version") != MODEL_ARTIFACT_VERSION:
            raise UnifiedPricingSafetyError(
                f"unsupported model artifact schema: {artifact.get('schema_version')!r}"
            )
        if serving_mode not in SERVING_MODES:
            raise UnifiedPricingSafetyError(f"unsupported serving mode: {serving_mode!r}")
        self.artifact = dict(artifact)
        self.estimator = UnifiedPricingEstimator.from_artifact(artifact)
        self.head_policies = dict(head_policies or {})
        self.serving_mode = serving_mode

    @classmethod
    def for_internal_research(
        cls,
        artifact: Mapping[str, Any],
    ) -> "UnifiedPricingServingAdapter":
        """Create an explicit artifact-only legacy research adapter.

        This compatibility path cannot make a production or accuracy claim
        because no release/evaluation decision is present. Every serialized
        head is therefore labeled an experimental candidate with explicit
        blockers. Governed recommendation remains unavailable.
        """

        heads = artifact.get("heads")
        if not isinstance(heads, Mapping):
            raise UnifiedPricingSafetyError("research artifact has no estimator heads")
        roles = {
            "base_unit_cost": "all_in_unit_cost_predictive",
            "scope_job_cost": "job_scope_planning_prior",
            "labor_unit_cost": "explanatory_component",
            "material_unit_cost": "explanatory_component",
            "equipment_unit_cost": "explanatory_component",
        }
        policies = {
            _text(partition).casefold(): {
                "schema_version": HEAD_SERVING_POLICY_VERSION,
                "compatibility_partition": _text(partition).casefold(),
                "head_role": roles.get(
                    _text(partition).casefold(), "artifact_only_research_diagnostic"
                ),
                "classification": (
                    "prior_only"
                    if _text(partition).casefold() == "scope_job_cost"
                    else "experimental"
                ),
                "evaluation_decision": "artifact_only_research",
                "decision_reason_codes": [
                    "artifact_only_legacy_research_interface"
                ],
                "production_blockers": [
                    "missing_head_specific_release_evaluation_evidence",
                    "no_recorded_human_production_promotion_decision",
                ],
                "evaluation_version": "artifact-only-internal-research.v1",
                "release_version": "legacy-artifact-only-research.v1",
                "artifact_hash_bindings": {
                    name: {"requirement": "not_applicable", "sha256": None}
                    for name in PUBLIC_POLICY_ARTIFACT_KEYS
                },
                "production_promotion": None,
            }
            for partition in heads
        }
        return cls(
            artifact,
            head_policies=policies,
            serving_mode=INTERNAL_RESEARCH,
        )

    @classmethod
    def from_artifact_path(
        cls,
        path: str | Path,
        *,
        head_policies: Mapping[str, Mapping[str, Any]] | None = None,
        serving_mode: str = GOVERNED_RECOMMENDATION,
    ) -> "UnifiedPricingServingAdapter":
        artifact_path = Path(path)
        if not artifact_path.is_file():
            raise FileNotFoundError(f"unified pricing model artifact is missing: {artifact_path}")
        payload = json.loads(artifact_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise UnifiedPricingSafetyError("unified pricing model artifact must be an object")
        return cls(
            payload,
            head_policies=head_policies,
            serving_mode=serving_mode,
        )

    def _policy(self, partition: str) -> _ResolvedHeadPolicy:
        return _resolve_head_policy(partition, self.head_policies.get(partition))

    def _lineage(
        self,
        partition: str,
        *,
        request: UnifiedPricingRequest,
        fallback_level: str,
        evidence_sources_used: tuple[str, ...] = (),
        policy: _ResolvedHeadPolicy | None = None,
        serving_mode: str | None = None,
    ) -> dict[str, Any]:
        resolved_policy = policy or self._policy(partition)
        mode = serving_mode or self.serving_mode
        head = self.artifact.get("heads", {}).get(partition, {})
        source_lineage = _public_source_lineage(head.get("source_lineage"))
        source_mass = {
            display_name: mass
            for source, mass in head.get("source_mass", {}).items()
            if (display_name := _public_source_display_name(source)) is not None
        }
        return {
            "model_version": self.artifact.get("model_version"),
            "model_artifact_schema": self.artifact.get("schema_version"),
            "canonical_evidence_contract_version": self.artifact.get(
                "canonical_evidence_contract_version"
            ),
            "evidence_frame_sha256": self.artifact.get("evidence_frame_sha256"),
            "compatibility_partition": partition,
            "selected_head": partition,
            "head_role": resolved_policy.head_role,
            "head_class": resolved_policy.classification,
            "promotion_decision": resolved_policy.promotion_decision,
            "evaluation_decision": resolved_policy.evaluation_decision,
            "decision_reason_codes": list(resolved_policy.reason_codes),
            "evaluation_version": resolved_policy.evaluation_version,
            "release_version": resolved_policy.release_version,
            "artifact_hashes": dict(resolved_policy.artifact_hashes),
            "production_blockers": list(resolved_policy.production_blockers),
            "policy_validation_error": resolved_policy.validation_error,
            "serving_mode": mode,
            "trust_label": resolved_policy.trust_label,
            "matching_hierarchy": fallback_level,
            "evidence_sources_used": list(evidence_sources_used),
            "weighting_policy_version": self.artifact.get("weighting_policy_version"),
            "head_prediction_features": self.artifact.get(
                "head_prediction_features", {}
            ).get(partition, []),
            "crew_conditioning": {
                "crew_code": _text(request.crew_code) or None,
                "crew_trade": _text(request.crew_trade) or None,
                "requested": bool(
                    _text(request.crew_code) or _text(request.crew_trade)
                ),
                "applied_by_fallback": fallback_level.startswith("crew_"),
            },
            "source_mass": source_mass,
            "source_lineage": source_lineage,
        }

    def _abstain(
        self,
        request: UnifiedPricingRequest,
        reason: str,
        *,
        quantity: Decimal | None = None,
        fallback_level: str = "abstain",
        support_count: int = 0,
        family_count: int = 0,
        source_count: int = 0,
        policy: _ResolvedHeadPolicy | None = None,
        serving_mode: str | None = None,
    ) -> UnifiedPricingResponse:
        partition = _text(request.compatibility_partition).casefold()
        resolved_policy = policy or self._policy(partition)
        mode = serving_mode or self.serving_mode
        return UnifiedPricingResponse(
            status="abstained",
            unit_estimate=None,
            quantity=quantity,
            extended_estimate=None,
            value_unit=None,
            currency=None,
            fallback_level=fallback_level,
            support_count=support_count,
            family_count=family_count,
            source_count=source_count,
            evidence_sources_used=(),
            abstention_reason=reason,
            lineage=self._lineage(
                partition,
                request=request,
                fallback_level=fallback_level,
                policy=resolved_policy,
                serving_mode=mode,
            ),
            serving_mode=mode,
            trust_label=resolved_policy.trust_label,
            policy_eligibility=resolved_policy.eligibility(mode),
        )

    def estimate(
        self,
        request: UnifiedPricingRequest,
        *,
        serving_mode: str | None = None,
    ) -> UnifiedPricingResponse:
        """Return a quantity-extended estimate or a reasoned abstention."""

        mode = serving_mode or self.serving_mode
        if mode not in SERVING_MODES:
            raise UnifiedPricingSafetyError(f"unsupported serving mode: {mode!r}")
        partition = _text(request.compatibility_partition).casefold()
        target_kind = _text(request.target_kind).casefold()
        unit = _text(request.normalized_unit).casefold()
        quantity = _quantity(request.quantity)
        if quantity is None:
            return self._abstain(request, "invalid_quantity", serving_mode=mode)
        if partition not in PARTITION_TARGET_KINDS:
            return self._abstain(
                request,
                "unknown_compatibility_partition",
                quantity=quantity,
                serving_mode=mode,
            )
        if target_kind not in PARTITION_TARGET_KINDS[partition]:
            return self._abstain(
                request,
                "target_partition_mismatch",
                quantity=quantity,
                serving_mode=mode,
            )
        if not unit:
            return self._abstain(
                request,
                "missing_normalized_unit",
                quantity=quantity,
                serving_mode=mode,
            )
        if partition in MONETARY_PARTITIONS and _text(request.currency).upper() != "USD":
            return self._abstain(
                request,
                "unsupported_currency",
                quantity=quantity,
                serving_mode=mode,
            )
        if partition == "crew_hourly_rate":
            return self._abstain(
                request,
                "quantity_extension_not_defined_for_crew_hourly_rate",
                quantity=quantity,
                serving_mode=mode,
            )
        if partition in _NATIVE_TOTAL_PARTITIONS and quantity != Decimal("1"):
            return self._abstain(
                request,
                "native_total_quantity_must_equal_one",
                quantity=quantity,
                serving_mode=mode,
            )
        if not (
            _text(request.canonical_scope_key)
            or _text(request.source_scope_key)
            or _text(request.category_normalized)
        ):
            return self._abstain(
                request,
                "missing_controlled_scope_or_category",
                quantity=quantity,
                serving_mode=mode,
            )
        if _text(request.source_scope_key) and not _text(request.scope_namespace):
            return self._abstain(
                request,
                "missing_scope_namespace",
                quantity=quantity,
                serving_mode=mode,
            )

        policy = self._policy(partition)
        if policy.validation_error:
            return self._abstain(
                request,
                "invalid_production_promotion_evidence",
                quantity=quantity,
                policy=policy,
                serving_mode=mode,
            )
        if mode == GOVERNED_RECOMMENDATION and not policy.production_promoted:
            return self._abstain(
                request,
                "head_not_production_promoted",
                quantity=quantity,
                policy=policy,
                serving_mode=mode,
            )

        prediction_request = pd.DataFrame(
            [
                {
                    "compatibility_partition": partition,
                    "target_kind": target_kind,
                    "normalized_unit": unit,
                    "canonical_scope_key": request.canonical_scope_key,
                    "source_scope_key": request.source_scope_key,
                    "scope_namespace": request.scope_namespace,
                    "source_system": request.source_system,
                    "category_normalized": request.category_normalized,
                    "work_action": request.work_action,
                    "finish_tier": request.finish_tier,
                    "material_class": request.material_class,
                    "crew_code": request.crew_code,
                    "crew_trade": request.crew_trade,
                }
            ]
        )
        prediction = self.estimator.predict(prediction_request).iloc[0]
        fallback_level = str(prediction["fallback_level"])
        support_count = int(prediction["support_count"])
        family_count = int(prediction["family_count"])
        source_count = int(prediction["source_count"])
        raw_sources = prediction.get("source_systems", [])
        if not isinstance(raw_sources, (list, tuple, set, frozenset)):
            return self._abstain(
                request,
                "cell_source_lineage_unavailable",
                quantity=quantity,
                fallback_level=fallback_level,
                support_count=support_count,
                family_count=family_count,
                source_count=source_count,
                policy=policy,
                serving_mode=mode,
            )
        internal_sources_used = tuple(
            sorted({_text(source) for source in raw_sources if _text(source)})
        )
        if len(internal_sources_used) != source_count:
            return self._abstain(
                request,
                "cell_source_lineage_mismatch",
                quantity=quantity,
                fallback_level=fallback_level,
                support_count=support_count,
                family_count=family_count,
                source_count=source_count,
                policy=policy,
                serving_mode=mode,
            )
        public_sources = tuple(
            _public_source_display_name(source) for source in internal_sources_used
        )
        if any(source is None for source in public_sources):
            return self._abstain(
                request,
                "cell_source_lineage_not_public",
                quantity=quantity,
                fallback_level=fallback_level,
                support_count=support_count,
                family_count=family_count,
                source_count=source_count,
                policy=policy,
                serving_mode=mode,
            )
        evidence_sources_used = tuple(str(source) for source in public_sources)
        reason = _text(prediction["abstention_reason"])
        if pd.isna(prediction["prediction"]):
            return self._abstain(
                request,
                reason or "model_abstained",
                quantity=quantity,
                fallback_level=fallback_level,
                support_count=support_count,
                family_count=family_count,
                source_count=source_count,
                policy=policy,
                serving_mode=mode,
            )

        raw_unit_estimate = Decimal(str(float(prediction["prediction"])))
        if partition in MONETARY_PARTITIONS:
            unit_estimate = raw_unit_estimate.quantize(_CENT, rounding=ROUND_HALF_UP)
            extended = (raw_unit_estimate * quantity).quantize(
                _CENT, rounding=ROUND_HALF_UP
            )
            currency: str | None = "USD"
            value_unit = f"USD/{unit}"
        else:
            unit_estimate = raw_unit_estimate.quantize(
                _NONCURRENCY_INCREMENT, rounding=ROUND_HALF_UP
            )
            extended = (raw_unit_estimate * quantity).quantize(
                _NONCURRENCY_INCREMENT, rounding=ROUND_HALF_UP
            )
            currency = None
            value_unit = f"hour/{unit}"
        return UnifiedPricingResponse(
            status="estimated",
            unit_estimate=unit_estimate,
            quantity=quantity,
            extended_estimate=extended,
            value_unit=value_unit,
            currency=currency,
            fallback_level=fallback_level,
            support_count=support_count,
            family_count=family_count,
            source_count=source_count,
            evidence_sources_used=evidence_sources_used,
            abstention_reason=None,
            lineage=self._lineage(
                partition,
                request=request,
                fallback_level=fallback_level,
                evidence_sources_used=evidence_sources_used,
                policy=policy,
                serving_mode=mode,
            ),
            serving_mode=mode,
            trust_label=policy.trust_label,
            policy_eligibility=policy.eligibility(mode),
        )


__all__ = [
    "UnifiedPricingRequest",
    "UnifiedPricingResponse",
    "UnifiedPricingServingAdapter",
    "GOVERNED_RECOMMENDATION",
    "HEAD_ARTIFACT_DEPENDENCIES",
    "HEAD_SERVING_POLICY_VERSION",
    "INTERNAL_RESEARCH",
    "PUBLIC_SOURCE_DISPLAY_NAMES",
    "PUBLIC_POLICY_ARTIFACT_KEYS",
    "SERVING_RESPONSE_VERSION",
    "SERVING_MODES",
    "ValidatedPolicyEligibility",
    "build_head_serving_policies",
    "production_promotion_summary",
    "validate_head_serving_policies",
    "validate_release_promotion_summary",
]
