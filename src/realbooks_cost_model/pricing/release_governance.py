"""Validation for the procedural unified-pricing governance policy.

The policy defines release procedure and authorization boundaries. Current
population, head decisions, and artifact fingerprints remain authoritative in
the release manifest so this file cannot become a competing release ledger.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Mapping


GOVERNANCE_POLICY_SCHEMA_VERSION = "unified-pricing-governance-policy.v1"
GOVERNANCE_POLICY_VERSION = "unified-pricing-governance.2026-08-23.v2"
FIT_SUPPORT_POLICY_VERSION = "unified-pricing-fit-support.v1"
GOVERNANCE_POLICY_RELATIVE_PATH = (
    "data/policies/unified_pricing_governance.v1.json"
)
_REQUIRED_SECTIONS = frozenset(
    {
        "schema_version",
        "policy_version",
        "effective_at",
        "authority_boundary",
        "category_quorum",
        "head_promotion",
        "tunable_parameters",
        "reviewer_roles",
        "decision_binding",
        "rollback",
        "execution_lanes",
    }
)
EXPECTED_TUNABLE_PARAMETERS: tuple[dict[str, Any], ...] = (
    {
        "name": "contingency_rate",
        "current_value": "0.10",
        "version": "unified-pricing-allowance.v6",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "state_adjustment",
        "current_value": "florida-rebased-state-multipliers.v1",
        "version": "state-multiplier-governance.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "evaluation_fraction",
        "current_value": "0.20",
        "version": "cross-source-leakage-group-hash-split.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "minimum_fit_rows",
        "current_value": "2",
        "version": FIT_SUPPORT_POLICY_VERSION,
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "minimum_fit_independent_leakage_groups",
        "current_value": "2",
        "version": FIT_SUPPORT_POLICY_VERSION,
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "supervised_target_source_mass_factor",
        "current_value": "1.00",
        "version": "source-family-credibility-weighting.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "calibration_target_source_mass_factor",
        "current_value": "0.50",
        "version": "source-family-credibility-weighting.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "prior_anchor_source_mass_factor",
        "current_value": "0.25",
        "version": "source-family-credibility-weighting.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "source_family_weighting_rule",
        "current_value": (
            "normalize_by_source_then_equal_family_mass_then_equal_row_share"
        ),
        "version": "source-family-credibility-weighting.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "evaluation_truth_use",
        "current_value": "supervised_target_only",
        "version": "unified-pricing-evidence-holdout.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "minimum_training_families_for_internal_candidate",
        "current_value": "100",
        "version": "unified-pricing-head-readiness.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "minimum_holdout_families_for_internal_candidate",
        "current_value": "30",
        "version": "unified-pricing-head-readiness.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "minimum_holdout_leakage_groups_for_internal_candidate",
        "current_value": "30",
        "version": "unified-pricing-head-readiness.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "minimum_identical_holdout_coverage",
        "current_value": "0.80",
        "version": "unified-pricing-head-readiness.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "maximum_internal_candidate_underestimation_rate",
        "current_value": "0.60",
        "version": "unified-pricing-head-readiness.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "important_segment_minimum_rows",
        "current_value": "20",
        "version": "unified-pricing-head-readiness.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "maximum_important_scope_relative_mae_regression",
        "current_value": "0.25",
        "version": "unified-pricing-head-readiness.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
    {
        "name": "required_internal_candidate_metric_direction",
        "current_value": (
            "positive_mae_and_weighted_mae_improvement_and_p90_p95_not_worse"
        ),
        "version": "unified-pricing-head-readiness.v1",
        "production_change_requires_review": True,
        "automatic_change_allowed": False,
    },
)
_EXPECTED_GOVERNANCE_POLICY: dict[str, Any] = {
    "schema_version": GOVERNANCE_POLICY_SCHEMA_VERSION,
    "policy_version": GOVERNANCE_POLICY_VERSION,
    "effective_at": "2026-08-23",
    "authority_boundary": (
        "procedural_rules_only_current_release_facts_remain_in_the_hash_bound_release_manifest"
    ),
    "category_quorum": {
        "minimum_distinct_human_reviewers": 1,
        "all_in_scope_families_require_deterministic_disposition": True,
        "rule_approved_mappings_are_not_human_approved": True,
        "unreviewed_or_unknown_mapping_fails_closed": True,
        "production_use_requires_versioned_hash_bound_review_decision": True,
        "category_evidence_quorum_status": (
            "defined_by_versioned_independent_identifier_policy"
        ),
        "evidence_quorum_policy_path": (
            "data/reference/pricing_evidence_quorum_policy.v1.json"
        ),
        "evidence_quorum_policy_version": (
            "pricing-evidence-quorum-policy.2026-08.v1"
        ),
        "evidence_units": (
            "independent_source_families_properties_projects_and_markets_not_rows"
        ),
        "governed_uses": [
            "display_only",
            "planning_prior",
            "internal_candidate",
            "production_promotion_review",
        ],
        "quorum_is_automatic_approval": False,
        "category_addition_without_defined_evidence_quorum_allowed": False,
        "category_addition_rule": (
            "validate_the_requested_use_against_the_bound_policy_then_require_"
            "separate_governed_approval"
        ),
    },
    "head_promotion": {
        "required_record_schema": "unified-pricing-production-promotion.v1",
        "required_decision": "production_promoted",
        "requires_human_reviewer": True,
        "requires_version_binding": True,
        "requires_artifact_hash_binding": True,
        "automatic_promotion_allowed": False,
        "eligible_or_internal_candidate_is_not_production_promotion": True,
        "external_signature_or_attestation_required_for_authentication_claim": True,
    },
    "tunable_parameters": list(EXPECTED_TUNABLE_PARAMETERS),
    "reviewer_roles": {
        "pricing_governance_reviewer": [
            "approve_or_reject_hash_bound_head_promotion",
            "approve_or_reject_hash_bound_rollback",
        ],
        "scope_mapping_reviewer": [
            "approve_quarantine_or_reject_scope_mapping",
        ],
        "release_operator": [
            "execute_already_authorized_release",
            "cannot_create_approval",
        ],
        "independent_code_reviewer": [
            "review_checkpoint_correctness",
            "cannot_approve_pricing_or_release",
        ],
    },
    "decision_binding": {
        "required_artifacts": ["model", "evaluation"],
        "conditional_artifacts": [
            "canonical_evidence",
            "dispositions",
            "state_adjustment",
        ],
        "required_versions": [
            "release_version",
            "evaluation_version",
            "compatibility_partition",
        ],
        "missing_required_binding_fails_closed": True,
        "hash_validation_is_authentication": False,
    },
    "rollback": {
        "automatic_fallback_to_previous_release": False,
        "stale_or_mismatched_release_fails_closed": True,
        "requires_reviewer_approved_versioned_hash_bound_record": True,
        "incident_actions_never_rewrite_historical_decisions": True,
    },
    "execution_lanes": {
        "ordinary_ci": {
            "may_validate_tracked_release_without_private_inputs": True,
            "may_publish_or_promote": False,
            "missing_authorized_release_inputs_result": "BLOCKED",
        },
        "authorized_release": {
            "requires_authorized_private_inputs": True,
            "requires_independent_publication_authorization": True,
            "requires_deployment_manifest_trust_anchor": True,
            "may_create_human_decision": False,
        },
    },
}


def sha256_bytes(payload: bytes) -> str:
    """Return the lowercase SHA-256 digest of exact policy bytes."""

    return hashlib.sha256(payload).hexdigest()


def validate_governance_policy(policy: Mapping[str, Any]) -> None:
    """Reject incomplete or authority-expanding release procedures."""

    if set(policy) != _REQUIRED_SECTIONS or policy != _EXPECTED_GOVERNANCE_POLICY:
        raise ValueError(
            "governance policy differs from the closed, versioned procedure"
        )


def _decimal(value: object, *, name: str) -> Decimal:
    """Parse one governed numeric value without accepting booleans or NaN."""

    if isinstance(value, bool):
        raise ValueError(f"governed training parameter {name} is invalid")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"governed training parameter {name} is invalid") from exc
    if not parsed.is_finite():
        raise ValueError(f"governed training parameter {name} is invalid")
    return parsed


def governed_training_controls(
    *,
    evaluation_fraction: float,
    min_fit_rows: int,
    min_fit_leakage_groups: int,
    evidence_use_source_mass: Mapping[str, float],
    weighting_policy_version: str,
    split_policy_version: str,
    evaluation_policy_version: str,
    head_readiness_policy_version: str,
    minimum_training_families: int,
    minimum_holdout_families: int,
    minimum_holdout_leakage_groups: int,
    minimum_identical_holdout_coverage: float,
    maximum_underestimation_rate: float,
    important_segment_minimum_rows: int,
    maximum_important_scope_relative_mae_regression: float,
    required_metric_direction: str,
) -> dict[str, Any]:
    """Validate and serialize the closed release-training control surface."""

    actual = {
        "evaluation_fraction": _decimal(
            evaluation_fraction, name="evaluation_fraction"
        ),
        "minimum_fit_rows": _decimal(min_fit_rows, name="minimum_fit_rows"),
        "minimum_fit_independent_leakage_groups": _decimal(
            min_fit_leakage_groups,
            name="minimum_fit_independent_leakage_groups",
        ),
        "minimum_training_families_for_internal_candidate": _decimal(
            minimum_training_families,
            name="minimum_training_families_for_internal_candidate",
        ),
        "minimum_holdout_families_for_internal_candidate": _decimal(
            minimum_holdout_families,
            name="minimum_holdout_families_for_internal_candidate",
        ),
        "minimum_holdout_leakage_groups_for_internal_candidate": _decimal(
            minimum_holdout_leakage_groups,
            name="minimum_holdout_leakage_groups_for_internal_candidate",
        ),
        "minimum_identical_holdout_coverage": _decimal(
            minimum_identical_holdout_coverage,
            name="minimum_identical_holdout_coverage",
        ),
        "maximum_internal_candidate_underestimation_rate": _decimal(
            maximum_underestimation_rate,
            name="maximum_internal_candidate_underestimation_rate",
        ),
        "important_segment_minimum_rows": _decimal(
            important_segment_minimum_rows,
            name="important_segment_minimum_rows",
        ),
        "maximum_important_scope_relative_mae_regression": _decimal(
            maximum_important_scope_relative_mae_regression,
            name="maximum_important_scope_relative_mae_regression",
        ),
    }
    expected_numeric = {
        record["name"]: Decimal(record["current_value"])
        for record in EXPECTED_TUNABLE_PARAMETERS
        if record["name"] in actual
    }
    if actual != expected_numeric:
        raise ValueError(
            "release training parameters differ from the closed governance policy"
        )
    expected_versions = {
        "weighting": "source-family-credibility-weighting.v1",
        "split": "cross-source-leakage-group-hash-split.v1",
        "evaluation": "unified-pricing-evidence-holdout.v1",
        "head_readiness": "unified-pricing-head-readiness.v1",
        "fit_support": FIT_SUPPORT_POLICY_VERSION,
    }
    actual_versions = {
        "weighting": weighting_policy_version,
        "split": split_policy_version,
        "evaluation": evaluation_policy_version,
        "head_readiness": head_readiness_policy_version,
        "fit_support": FIT_SUPPORT_POLICY_VERSION,
    }
    if actual_versions != expected_versions:
        raise ValueError(
            "release training policy versions differ from closed governance"
        )
    expected_mass = {
        "supervised_target": Decimal("1.00"),
        "calibration_target": Decimal("0.50"),
        "prior_anchor": Decimal("0.25"),
    }
    actual_mass = {
        str(key): _decimal(value, name=f"{key}_source_mass_factor")
        for key, value in evidence_use_source_mass.items()
    }
    if actual_mass != expected_mass:
        raise ValueError(
            "release weighting factors differ from the closed governance policy"
        )
    expected_direction = (
        "positive_mae_and_weighted_mae_improvement_and_p90_p95_not_worse"
    )
    if required_metric_direction != expected_direction:
        raise ValueError(
            "release readiness direction differs from the closed governance policy"
        )
    return {
        "governance_policy_version": GOVERNANCE_POLICY_VERSION,
        "fit_support_policy_version": FIT_SUPPORT_POLICY_VERSION,
        "policy_versions": actual_versions,
        "evaluation_fraction": float(actual["evaluation_fraction"]),
        "minimum_fit_rows": int(actual["minimum_fit_rows"]),
        "minimum_fit_independent_leakage_groups": int(
            actual["minimum_fit_independent_leakage_groups"]
        ),
        "source_mass_factors": {
            key: float(value) for key, value in expected_mass.items()
        },
        "readiness": {
            "minimum_training_families": int(
                actual["minimum_training_families_for_internal_candidate"]
            ),
            "minimum_holdout_families": int(
                actual["minimum_holdout_families_for_internal_candidate"]
            ),
            "minimum_holdout_leakage_groups": int(
                actual[
                    "minimum_holdout_leakage_groups_for_internal_candidate"
                ]
            ),
            "minimum_identical_holdout_coverage": float(
                actual["minimum_identical_holdout_coverage"]
            ),
            "maximum_underestimation_rate": float(
                actual["maximum_internal_candidate_underestimation_rate"]
            ),
            "important_segment_minimum_rows": int(
                actual["important_segment_minimum_rows"]
            ),
            "maximum_important_scope_relative_mae_regression": float(
                actual["maximum_important_scope_relative_mae_regression"]
            ),
            "required_metric_direction": required_metric_direction,
        },
        "automatic_change_allowed": False,
    }


def load_governance_policy(path: Path) -> tuple[dict[str, Any], bytes]:
    """Read and validate one policy from the exact bytes used for hashing."""

    try:
        payload = path.read_bytes()
        decoded = json.loads(payload.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("governance policy is unreadable") from exc
    if not isinstance(decoded, dict):
        raise ValueError("governance policy root must be an object")
    validate_governance_policy(decoded)
    return decoded, payload
