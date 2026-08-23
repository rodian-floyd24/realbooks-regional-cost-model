"""Fail-closed geographic production-readiness assessment.

The assessment is deliberately read-only.  It summarizes versioned evidence and
can at most report ``READY_FOR_RECORDED_HUMAN_REVIEW``.  It never edits a release,
promotes a model, authorizes a database write, or turns a legacy zone status into
production authority.

Tracked aggregate inputs are sufficient to produce an honest clean-clone result.
An optional local preflight can add row-level, target-compatible metro counts and
public-bundle checks.  Missing local inputs remain explicit ``NOT_EVALUABLE``
blockers rather than being treated as zero or as a pass.
"""

from __future__ import annotations

from collections import defaultdict
import csv
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from realbooks_cost_model.evaluation.prospective_pilot import (
    PRELIMINARY_MIN_DAYS,
    PRELIMINARY_MIN_OUTCOMES,
    PRELIMINARY_MIN_PROPERTIES,
    PRELIMINARY_MIN_TIER_OUTCOMES,
)
from realbooks_cost_model.evaluation.statistical_validation import (
    DEFAULT_BOOTSTRAP,
    DEFAULT_K,
    DEFAULT_MIN_SUPPORT,
    DEFAULT_SEED,
    DEFAULT_SPLITS,
    DEFAULT_TEST_SIZE,
    MIN_EVAL_OBS,
    MIN_MAE_IMPROVEMENT_PCT,
    MIN_PCT_SPLITS_IMPROVED,
    MIN_TRAIN_SUPPORT,
    STATUS_PENDING_REVIEW,
)
from realbooks_cost_model.geo.normalization import (
    normalize_florida_metro,
    normalize_geo_name,
    normalize_state,
)
from realbooks_cost_model.geo.promotion_policy import (
    MIN_DISTINCT_METROS,
    MIN_REAL_ROWS_PER_METRO,
)


ASSESSMENT_SCHEMA_VERSION = "geographic-production-readiness-assessment.v1"
READINESS_POLICY_VERSION = "geographic-production-readiness.v1"
TARGET_PRODUCT_ID = "unified_pricing_calculator"

NOT_READY = "NOT_READY"
READY_FOR_RECORDED_HUMAN_REVIEW = "READY_FOR_RECORDED_HUMAN_REVIEW"

PASS = "PASS"
FAIL = "FAIL"
NOT_EVALUABLE = "NOT_EVALUABLE"
MANUAL_REQUIRED = "MANUAL_REQUIRED"

REQUIRED_CANDIDATE_SPLITS = frozenset(
    {
        "property_held_out",
        "future_time",
        "zip_held_out_diagnostic",
        "leave_one_metro_out",
        "leave_one_source_out",
    }
)
REQUIRED_PRIVATE_EXCLUSIONS = frozenset(
    {
        "canonical_row_evidence",
        "row_disposition_ledger",
        "production_identifiers",
        "addresses_and_property_identity",
        "vendor_identity",
        "credentials",
    }
)


@dataclass(frozen=True)
class ReadinessPaths:
    """Repository-relative inputs consumed by the read-only assessment."""

    root: Path
    release_manifest: Path
    prospective_report: Path
    canonical_evidence: Path
    candidate_evaluation: Path
    public_bundle_manifest: Path
    serving_parity: Path
    rollback_plan: Path
    human_decision: Path

    @classmethod
    def from_root(cls, root: Path) -> "ReadinessPaths":
        root = root.resolve()
        return cls(
            root=root,
            release_manifest=root
            / "data/manifests/unified_pricing_release.v2.json",
            prospective_report=root / "reports/prospective_performance.json",
            canonical_evidence=root
            / "data/processed/pricing/canonical_pricing_evidence.v1.csv",
            candidate_evaluation=root
            / "reports/geographic_candidate_evaluation.v1.json",
            public_bundle_manifest=root
            / "artifacts/public/unified_pricing_calculator_bundle.v2.manifest.json",
            serving_parity=root
            / "reports/geographic_serving_parity.v1.json",
            rollback_plan=root
            / "data/manifests/geographic_pricing_rollback.v1.json",
            human_decision=root
            / "data/manifests/geographic_pricing_promotion_decision.v1.json",
        )


@dataclass(frozen=True)
class JsonInput:
    payload: Mapping[str, Any] | None
    status: str
    sha256: str | None
    error: str | None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _path_label(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.name


def _read_json(path: Path) -> JsonInput:
    if not path.is_file():
        return JsonInput(None, "missing", None, "file is missing")
    digest = _sha256(path)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return JsonInput(None, "invalid", digest, f"invalid JSON: {exc}")
    if not isinstance(value, Mapping):
        return JsonInput(None, "invalid", digest, "top-level JSON must be an object")
    return JsonInput(value, "available", digest, None)


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float = float("nan")) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _is_true(value: Any) -> bool:
    return value is True or str(value).strip().casefold() in {"true", "1", "yes"}


def _is_sha256(value: Any) -> bool:
    text = str(value or "")
    return len(text) == 64 and all(char in "0123456789abcdef" for char in text)


def _gate(
    gate_id: str,
    status: str,
    requirement: str,
    current: Mapping[str, Any],
    *,
    blocker_code: str,
    message: str,
    machine_required: bool = True,
) -> dict[str, Any]:
    return {
        "gate_id": gate_id,
        "status": status,
        "machine_required": machine_required,
        "requirement": requirement,
        "current": dict(current),
        "blocker_code": None if status == PASS else blocker_code,
        "message": message,
    }


def _release_integrity_gate(release_input: JsonInput) -> dict[str, Any]:
    release = release_input.payload
    requirement = (
        "A versioned unified release must reconcile source, evidence, disposition, "
        "and admission counts while keeping geographic prediction, accuracy claims, "
        "and production database writes disabled during readiness assessment."
    )
    if release is None:
        return _gate(
            "release_integrity_and_closed_boundary",
            NOT_EVALUABLE,
            requirement,
            {"input_status": release_input.status, "error": release_input.error},
            blocker_code="release_manifest_unavailable",
            message="The unified release manifest is unavailable or invalid.",
        )

    population = release.get("population")
    architecture = release.get("architecture")
    checks: dict[str, bool] = {
        "schema_is_v2": release.get("schema_version")
        == "unified-pricing-release-manifest.v2",
        "population_present": isinstance(population, Mapping),
        "architecture_present": isinstance(architecture, Mapping),
    }
    if isinstance(population, Mapping):
        source_counts = population.get("source_record_counts")
        evidence_counts = population.get("evidence_record_counts")
        disposition_counts = population.get("disposition_counts")
        checks["source_counts_reconcile"] = isinstance(source_counts, Mapping) and sum(
            _as_int(value) for value in source_counts.values()
        ) == _as_int(population.get("source_record_count"))
        checks["evidence_counts_reconcile"] = isinstance(
            evidence_counts, Mapping
        ) and sum(_as_int(value) for value in evidence_counts.values()) == _as_int(
            population.get("evidence_record_count")
        )
        checks["dispositions_reconcile"] = isinstance(
            disposition_counts, Mapping
        ) and sum(_as_int(value) for value in disposition_counts.values()) == _as_int(
            population.get("evidence_record_count")
        )
    if isinstance(architecture, Mapping):
        checks.update(
            {
                "geography_still_disabled": architecture.get(
                    "geography_is_prediction_feature"
                )
                is False,
                "accuracy_claim_still_disabled": architecture.get("accuracy_claim")
                is False,
                "production_writes_still_disabled": architecture.get(
                    "production_database_writes_authorized"
                )
                is False,
            }
        )
    passed = bool(checks) and all(checks.values())
    return _gate(
        "release_integrity_and_closed_boundary",
        PASS if passed else FAIL,
        requirement,
        {
            "release_sha256": release_input.sha256,
            "effective_at": release.get("effective_at"),
            "checks": checks,
        },
        blocker_code="release_integrity_or_boundary_failed",
        message=(
            "The tracked release reconciles and its production boundary remains closed."
            if passed
            else "The tracked release is internally inconsistent or an unsafe boundary changed."
        ),
    )


def _mapping_gate(release_input: JsonInput) -> dict[str, Any]:
    requirement = (
        "Every in-scope Insurance item family must have a reviewed approval, or the "
        "release must provide a narrower versioned production-required denominator. "
        "With only aggregate counts, unresolved/quarantined families fail closed."
    )
    release = release_input.payload
    governance = release.get("source_governance") if release else None
    insurance = governance.get("insurance_2026_q2") if isinstance(governance, Mapping) else None
    if not isinstance(insurance, Mapping):
        return _gate(
            "scope_mapping_approvals",
            NOT_EVALUABLE,
            requirement,
            {"input_status": release_input.status},
            blocker_code="mapping_approval_counts_unavailable",
            message="The release does not expose governed mapping approval counts.",
        )
    total = _as_int(insurance.get("scope_mapping_family_count"))
    approved = _as_int(insurance.get("scope_mapping_approved_family_count"))
    quarantined = _as_int(insurance.get("scope_mapping_quarantined_family_count"))
    nested_cohort = insurance.get("production_scope_mapping_cohort")
    if not isinstance(nested_cohort, Mapping):
        nested_cohort = None
    explicit_required = (
        nested_cohort.get("family_count")
        if nested_cohort is not None
        else insurance.get("production_required_family_count")
    )
    explicit_approved = (
        nested_cohort.get("approved_family_count")
        if nested_cohort is not None
        else insurance.get("production_required_approved_family_count")
    )
    explicit_human_approved = (
        nested_cohort.get("human_reviewed_approved_family_count")
        if nested_cohort is not None
        else insurance.get(
            "production_required_human_reviewed_approved_family_count"
        )
    )
    explicit_approvals_human_reviewed = (
        nested_cohort.get("approvals_are_human_reviewed") is True
        if nested_cohort is not None
        else insurance.get("production_required_approvals_are_human_reviewed")
        is True
    )
    explicit_quarantined = (
        nested_cohort.get("quarantined_family_count")
        if nested_cohort is not None
        else insurance.get("production_required_quarantined_family_count")
    )
    if explicit_required is not None and (
        explicit_approved is not None or explicit_human_approved is not None
    ):
        denominator = _as_int(explicit_required)
        if explicit_human_approved is not None:
            numerator: int | None = _as_int(explicit_human_approved)
            human_review_basis = "explicit_human_reviewed_approved_count"
        elif explicit_approvals_human_reviewed and explicit_approved is not None:
            numerator = _as_int(explicit_approved)
            human_review_basis = "cohort_declares_all_approvals_human_reviewed"
        else:
            numerator = None
            human_review_basis = "human_review_not_explicit"
        gate_quarantined = (
            _as_int(explicit_quarantined)
            if explicit_quarantined is not None
            else None
        )
        basis = "versioned_production_required_scope"
        cohort_id = (
            nested_cohort.get("cohort_id") if nested_cohort is not None else None
        )
    else:
        denominator = total
        global_human_approved = insurance.get(
            "scope_mapping_human_reviewed_approved_family_count"
        )
        if global_human_approved is not None:
            numerator = _as_int(global_human_approved)
            human_review_basis = "explicit_human_reviewed_approved_count"
        elif insurance.get("scope_mapping_approvals_are_human_reviewed") is True:
            numerator = approved
            human_review_basis = "manifest_declares_all_approvals_human_reviewed"
        else:
            numerator = None
            human_review_basis = "human_review_not_explicit"
        gate_quarantined = quarantined
        basis = "all_item_families_fail_closed_without_scoped_denominator"
        cohort_id = None
    passed = (
        denominator > 0
        and numerator is not None
        and numerator == denominator
        and gate_quarantined == 0
    )
    return _gate(
        "scope_mapping_approvals",
        PASS if passed else FAIL,
        requirement,
        {
            "approved_family_count": approved,
            "item_family_count": total,
            "quarantined_family_count": quarantined,
            "gate_numerator": numerator,
            "gate_denominator": denominator,
            "gate_quarantined_family_count": gate_quarantined,
            "human_review_basis": human_review_basis,
            "denominator_basis": basis,
            "production_cohort_id": cohort_id,
        },
        blocker_code="scope_mapping_approvals_incomplete",
        message=(
            "All governed in-scope mapping families are approved."
            if passed
            else f"The manifest reports {approved} generic approvals, but the explicit "
            f"human-reviewed numerator is "
            f"{numerator if numerator is not None else 'not reported'} of {denominator}; "
            f"the in-scope quarantine count is {gate_quarantined!r}."
        ),
    )


def _realbooks_admission_gate(release_input: JsonInput) -> dict[str, Any]:
    requirement = (
        "At least one governed RealBooks row must be estimator-admitted and the "
        "source population must be verified at the production point in time. This "
        "is only an admission prerequisite; prospective outcome thresholds remain separate."
    )
    release = release_input.payload
    population = release.get("population") if release else None
    governance = release.get("source_governance") if release else None
    counts = (
        population.get("estimator_eligible_counts_by_source")
        if isinstance(population, Mapping)
        else None
    )
    realbooks = governance.get("realbooks") if isinstance(governance, Mapping) else None
    if not isinstance(counts, Mapping) or not isinstance(realbooks, Mapping):
        return _gate(
            "realbooks_admission",
            NOT_EVALUABLE,
            requirement,
            {"input_status": release_input.status},
            blocker_code="realbooks_admission_unavailable",
            message="RealBooks admission or point-in-time verification metadata is unavailable.",
        )
    admitted = _as_int(counts.get("realbooks"))
    verified = realbooks.get("production_point_in_time_verified") is True
    passed = admitted > 0 and verified
    return _gate(
        "realbooks_admission",
        PASS if passed else FAIL,
        requirement,
        {
            "estimator_admitted_rows": admitted,
            "production_point_in_time_verified": verified,
            "source_role": realbooks.get("role"),
        },
        blocker_code="no_governed_realbooks_admissions",
        message=(
            "Governed RealBooks admission and point-in-time identity are available."
            if passed
            else f"RealBooks has {admitted} estimator-admitted rows and production "
            f"point-in-time verification is {verified}."
        ),
    )


def _prospective_gate(
    prospective_input: JsonInput,
    candidate_input: JsonInput,
) -> dict[str, Any]:
    requirement = (
        f"For the unified calculator target: >= {PRELIMINARY_MIN_OUTCOMES} eligible "
        f"finalized outcomes, >= {PRELIMINARY_MIN_PROPERTIES} unique properties, "
        f">= {PRELIMINARY_MIN_DAYS} calendar days, and >= "
        f"{PRELIMINARY_MIN_TIER_OUTCOMES} outcomes in an independently reviewed tier."
    )
    payload = prospective_input.payload
    if payload is None:
        return _gate(
            "prospective_outcomes",
            NOT_EVALUABLE,
            requirement,
            {"input_status": prospective_input.status, "error": prospective_input.error},
            blocker_code="prospective_report_unavailable",
            message="The prospective outcome report is unavailable or invalid.",
        )
    outcomes = _as_int(payload.get("eligible_completed_outcomes"))
    properties = _as_int(payload.get("unique_properties"))
    days = _as_int(payload.get("observation_days"))
    target = payload.get("target_product_id")
    pilot_baseline_id = payload.get("pilot_baseline_id")
    candidate = candidate_input.payload
    candidate_hash = candidate.get("candidate_sha256") if candidate else None
    prospective_candidate_hash = payload.get("candidate_sha256")
    preliminary = payload.get("review_gates", {}).get(
        "preliminary_prospective_review", {}
    )
    tiers = (
        preliminary.get("independently_reviewable_tiers", [])
        if isinstance(preliminary, Mapping)
        else []
    )
    target_matches = target == TARGET_PRODUCT_ID
    candidate_matches = (
        candidate_hash is not None and prospective_candidate_hash == candidate_hash
    )
    passed = (
        target_matches
        and candidate_matches
        and outcomes >= PRELIMINARY_MIN_OUTCOMES
        and properties >= PRELIMINARY_MIN_PROPERTIES
        and days >= PRELIMINARY_MIN_DAYS
        and bool(tiers)
    )
    return _gate(
        "prospective_outcomes",
        PASS if passed else FAIL,
        requirement,
        {
            "target_product_id": target,
            "pilot_baseline_id": pilot_baseline_id,
            "target_matches_unified_calculator": target_matches,
            "candidate_evaluation_status": candidate_input.status,
            "candidate_sha256_matches": candidate_matches,
            "prospective_candidate_sha256": prospective_candidate_hash,
            "eligible_finalized_outcomes": outcomes,
            "unique_properties": properties,
            "observation_days": days,
            "independently_reviewable_tiers": sorted(str(item) for item in tiers),
            "thresholds": {
                "minimum_outcomes": PRELIMINARY_MIN_OUTCOMES,
                "minimum_properties": PRELIMINARY_MIN_PROPERTIES,
                "minimum_days": PRELIMINARY_MIN_DAYS,
                "minimum_tier_outcomes": PRELIMINARY_MIN_TIER_OUTCOMES,
            },
        },
        blocker_code="prospective_outcome_gate_not_met",
        message=(
            "The unified target clears the preliminary prospective review counts."
            if passed
            else f"The prospective report has {outcomes} eligible outcomes across "
            f"{properties} properties and {days} days; its target is {target!r} "
            f"and pilot baseline is {pilot_baseline_id!r}."
        ),
    )


def _required_partitions(release: Mapping[str, Any] | None) -> list[str]:
    architecture = release.get("architecture") if release else None
    if not isinstance(architecture, Mapping):
        return []
    policies = release.get("head_serving_policies") if release else None
    if isinstance(policies, Mapping):
        product_roles = {
            "all_in_unit_cost_predictive",
            "job_scope_planning_prior",
        }
        product_partitions = [
            str(partition)
            for partition, policy in policies.items()
            if isinstance(policy, Mapping)
            and str(policy.get("head_role")) in product_roles
        ]
    else:
        # Older assessment fixtures/releases remain readable, but this legacy
        # field is not used by the current serving boundary.
        product_partitions = list(
            architecture.get("streamlit_served_partitions", [])
        )
    values = product_partitions + list(
        architecture.get("component_breakdown_partitions", [])
    )
    return sorted(dict.fromkeys(str(value) for value in values if str(value)))


def _normalize_assessment_metro(value: Any, state: Any) -> str | None:
    """Normalize a metro without imposing a Florida-only eligibility filter.

    The repo's Florida helper is used only for rows explicitly identified as
    Florida, where it safely collapses ``, FL`` aliases. Other US and non-US
    metro labels receive generic whitespace/null normalization and remain fully
    eligible for the multi-market count.
    """

    if normalize_state(state) == "FL":
        return normalize_florida_metro(value)
    return normalize_geo_name(value)


def _multi_metro_gate(
    release_input: JsonInput,
    canonical_path: Path,
    *,
    include_local: bool,
) -> dict[str, Any]:
    requirement = (
        f"Each calculator partition under review must have real, estimator-compatible "
        f"geographic evidence in >= {MIN_DISTINCT_METROS} metros with >= "
        f"{MIN_REAL_ROWS_PER_METRO} distinct source observations per metro."
    )
    release = release_input.payload
    population = release.get("population") if release else None
    aggregate_counts = (
        population.get("eligible_for_geographic_effect_counts_by_source", {})
        if isinstance(population, Mapping)
        else {}
    )
    partitions = _required_partitions(release)
    if not include_local:
        return _gate(
            "target_compatible_multi_metro_support",
            NOT_EVALUABLE,
            requirement,
            {
                "mode": "tracked_aggregate",
                "eligible_for_geographic_effect_by_source": aggregate_counts,
                "required_partitions": partitions,
                "reason": "tracked aggregate lacks partition-by-metro distinct observation counts",
            },
            blocker_code="compatible_multi_metro_support_not_proven",
            message=(
                "Tracked aggregates do not prove target-compatible support in two metros; "
                "run the optional local preflight when authorized evidence is available."
            ),
        )
    if not canonical_path.is_file():
        return _gate(
            "target_compatible_multi_metro_support",
            NOT_EVALUABLE,
            requirement,
            {
                "mode": "local_preflight",
                "eligible_for_geographic_effect_by_source": aggregate_counts,
                "required_partitions": partitions,
                "canonical_evidence_status": "missing",
            },
            blocker_code="local_canonical_evidence_unavailable",
            message="Local canonical evidence is missing; compatible metro support is not assumed.",
        )
    if not partitions:
        return _gate(
            "target_compatible_multi_metro_support",
            NOT_EVALUABLE,
            requirement,
            {"mode": "local_preflight", "required_partitions": []},
            blocker_code="served_partitions_unavailable",
            message="The release does not declare calculator partitions.",
        )

    required_columns = {
        "evidence_record_id",
        "source_record_id",
        "source_system",
        "compatibility_partition",
        "metro_area",
        "eligible_for_geographic_effect",
        "estimator_eligible",
        "compatibility_status",
    }
    all_geo_ids: dict[str, set[tuple[str, str]]] = defaultdict(set)
    compatible_ids: dict[str, dict[str, set[tuple[str, str]]]] = {
        partition: defaultdict(set) for partition in partitions
    }
    try:
        with canonical_path.open(newline="", encoding="utf-8-sig") as stream:
            reader = csv.DictReader(stream)
            missing = required_columns.difference(reader.fieldnames or [])
            if missing:
                raise ValueError(f"missing columns: {sorted(missing)}")
            for row in reader:
                if not _is_true(row.get("eligible_for_geographic_effect")):
                    continue
                metro = _normalize_assessment_metro(
                    row.get("metro_area"), row.get("state")
                )
                if metro is None:
                    continue
                source_id = str(row.get("source_record_id") or "").strip()
                if not source_id:
                    source_id = str(row.get("evidence_record_id") or "").strip()
                identity = (str(row.get("source_system") or ""), source_id)
                all_geo_ids[metro].add(identity)
                partition = str(row.get("compatibility_partition") or "")
                if (
                    partition in compatible_ids
                    and _is_true(row.get("estimator_eligible"))
                    and str(row.get("compatibility_status")) == "compatible"
                ):
                    compatible_ids[partition][metro].add(identity)
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        return _gate(
            "target_compatible_multi_metro_support",
            NOT_EVALUABLE,
            requirement,
            {
                "mode": "local_preflight",
                "canonical_evidence_status": "invalid",
                "error": str(exc),
            },
            blocker_code="local_canonical_evidence_invalid",
            message="Local canonical evidence could not be assessed safely.",
        )

    counts_by_partition = {
        partition: {
            metro: len(ids)
            for metro, ids in sorted(metros.items())
        }
        for partition, metros in compatible_ids.items()
    }
    qualified_by_partition = {
        partition: sorted(
            metro
            for metro, count in counts.items()
            if count >= MIN_REAL_ROWS_PER_METRO
        )
        for partition, counts in counts_by_partition.items()
    }
    partitions_meeting = sorted(
        partition
        for partition, metros in qualified_by_partition.items()
        if len(metros) >= MIN_DISTINCT_METROS
    )
    passed = len(partitions_meeting) == len(partitions)
    compatible_count = sum(
        len(ids)
        for partition_counts in compatible_ids.values()
        for ids in partition_counts.values()
    )
    return _gate(
        "target_compatible_multi_metro_support",
        PASS if passed else FAIL,
        requirement,
        {
            "mode": "local_preflight",
            "canonical_evidence_sha256": _sha256(canonical_path),
            "eligible_for_geographic_effect_by_source": aggregate_counts,
            "all_geographic_eligible_metro_counts": {
                metro: len(ids) for metro, ids in sorted(all_geo_ids.items())
            },
            "compatible_distinct_observation_count": compatible_count,
            "compatible_metro_counts_by_partition": counts_by_partition,
            "qualified_metros_by_partition": qualified_by_partition,
            "required_partitions": partitions,
            "partitions_meeting_gate": partitions_meeting,
            "thresholds": {
                "minimum_distinct_metros": MIN_DISTINCT_METROS,
                "minimum_real_rows_per_metro": MIN_REAL_ROWS_PER_METRO,
            },
        },
        blocker_code="compatible_multi_metro_support_insufficient",
        message=(
            "Every required calculator partition clears the binding multi-metro precondition."
            if passed
            else f"Only {len(partitions_meeting)} of {len(partitions)} calculator partitions "
            f"clear the multi-metro precondition; {compatible_count} compatible "
            "partition/observation records were found."
        ),
    )


def _head_evaluation_gate(release_input: JsonInput) -> dict[str, Any]:
    requirement = (
        f"Every served or displayed component head must have supervised evaluation, "
        f">= {MIN_EVAL_OBS} truth rows, >= {MIN_MAE_IMPROVEMENT_PCT:.0f}% MAE lift, "
        "and an internal-candidate decision before geographic production review."
    )
    release = release_input.payload
    partitions = _required_partitions(release)
    model = release.get("model") if release else None
    results = model.get("head_results") if isinstance(model, Mapping) else None
    if not partitions or not isinstance(results, Mapping):
        return _gate(
            "calculator_head_evaluation",
            NOT_EVALUABLE,
            requirement,
            {"required_partitions": partitions},
            blocker_code="head_evaluations_unavailable",
            message="Required calculator head evaluations are unavailable.",
        )
    head_status: dict[str, dict[str, Any]] = {}
    for partition in partitions:
        result = results.get(partition)
        if not isinstance(result, Mapping):
            head_status[partition] = {"ready": False, "reason": "missing_head_result"}
            continue
        decision_value = result.get("promotion_decision")
        decision = (
            decision_value.get("decision")
            if isinstance(decision_value, Mapping)
            else None
        )
        truth_rows = _as_int(result.get("evaluation_truth_rows"))
        improvement = _as_float(result.get("mae_relative_improvement"))
        ready = (
            result.get("evaluation_status") == "evaluated"
            and truth_rows >= MIN_EVAL_OBS
            and improvement >= MIN_MAE_IMPROVEMENT_PCT / 100.0
            and decision == "internal_candidate"
        )
        head_status[partition] = {
            "ready": ready,
            "evaluation_status": result.get("evaluation_status"),
            "evaluation_truth_rows": truth_rows,
            "mae_relative_improvement": (
                None if improvement != improvement else improvement
            ),
            "decision": decision,
        }
    non_ready = sorted(
        partition for partition, result in head_status.items() if not result["ready"]
    )
    return _gate(
        "calculator_head_evaluation",
        PASS if not non_ready else FAIL,
        requirement,
        {"heads": head_status, "non_ready_heads": non_ready},
        blocker_code="calculator_heads_not_promoted",
        message=(
            "All required calculator heads clear the internal evidence gate."
            if not non_ready
            else f"Non-ready calculator heads: {', '.join(non_ready)}."
        ),
    )


def _candidate_evaluation_gate(
    candidate_input: JsonInput,
    required_partitions: Sequence[str],
) -> dict[str, Any]:
    requirement = (
        "A unified-target geographic candidate must clear the unchanged repeated-split "
        "statistical bar, property and future-time hard splits, leave-one-metro/source "
        "diagnostics, request-time and fold-safe construction, and tail/calibration checks."
    )
    payload = candidate_input.payload
    if payload is None:
        return _gate(
            "geographic_candidate_evaluation",
            NOT_EVALUABLE,
            requirement,
            {"input_status": candidate_input.status, "error": candidate_input.error},
            blocker_code="geographic_candidate_evaluation_unavailable",
            message="No governed unified-target geographic candidate evaluation is available.",
        )
    protocol = payload.get("protocol")
    statistical = payload.get("statistical_bar")
    hard = payload.get("hard_split_results")
    feature = payload.get("feature_governance")
    if not all(isinstance(value, Mapping) for value in (protocol, statistical, hard, feature)):
        return _gate(
            "geographic_candidate_evaluation",
            FAIL,
            requirement,
            {"schema_version": payload.get("schema_version")},
            blocker_code="geographic_candidate_evaluation_incomplete",
            message="The geographic candidate evaluation omits required governed sections.",
        )

    assert isinstance(protocol, Mapping)
    assert isinstance(statistical, Mapping)
    assert isinstance(hard, Mapping)
    assert isinstance(feature, Mapping)
    splits = {str(value) for value in protocol.get("splits_present", [])}
    evaluated_partitions = {
        str(value) for value in payload.get("target_partitions", [])
    }
    property_result = hard.get("property_held_out")
    future_result = hard.get("future_time")

    def hard_split_passes(value: Any) -> bool:
        return (
            isinstance(value, Mapping)
            and _as_float(value.get("mae_improvement_pct"), 0.0) > 0.0
            and value.get("tail_risk_regression") is False
            and value.get("calibration_regression") is False
        )

    checks = {
        "schema": payload.get("schema_version")
        == "geographic-candidate-evaluation.v1",
        "unified_target": payload.get("target_product_id") == TARGET_PRODUCT_ID,
        "all_calculator_partitions_evaluated": set(required_partitions).issubset(
            evaluated_partitions
        ),
        "candidate_hash": _is_sha256(payload.get("candidate_sha256")),
        "pending_review_only": payload.get("validation_status")
        == STATUS_PENDING_REVIEW,
        "random_row_not_primary": protocol.get("random_row_primary") is False,
        "all_required_splits": REQUIRED_CANDIDATE_SPLITS.issubset(splits),
        "fixed_split_count": _as_int(protocol.get("n_splits")) == DEFAULT_SPLITS,
        "fixed_test_size": _as_float(protocol.get("test_size"))
        == DEFAULT_TEST_SIZE,
        "fixed_seed": _as_int(protocol.get("seed"), -1) == DEFAULT_SEED,
        "fixed_min_support": _as_int(protocol.get("min_support"), -1)
        == DEFAULT_MIN_SUPPORT,
        "fixed_credibility_k": _as_int(protocol.get("credibility_k"), -1)
        == DEFAULT_K,
        "fixed_bootstrap": _as_int(protocol.get("bootstrap_resamples"), -1)
        == DEFAULT_BOOTSTRAP,
        "minimum_eval_observations": _as_int(statistical.get("eval_observations"))
        >= MIN_EVAL_OBS,
        "minimum_training_support": _as_float(
            statistical.get("average_training_support"), 0.0
        )
        >= MIN_TRAIN_SUPPORT,
        "minimum_mae_lift": _as_float(
            statistical.get("mae_improvement_pct"), 0.0
        )
        >= MIN_MAE_IMPROVEMENT_PCT,
        "minimum_splits_improved": _as_float(
            statistical.get("pct_splits_improved"), 0.0
        )
        >= MIN_PCT_SPLITS_IMPROVED,
        "bootstrap_ci_strictly_positive": _as_float(
            statistical.get("bootstrap_95_ci_low"), 0.0
        )
        > 0.0,
        "property_hard_split": hard_split_passes(property_result),
        "future_hard_split": hard_split_passes(future_result),
        "request_time_features": feature.get("request_time_features_only") is True,
        "fold_safe_construction": feature.get("fold_safe_construction") is True,
        "historical_as_of": feature.get("historical_as_of") is True,
        "source_missingness_reported": feature.get("source_missingness_reported")
        is True,
        "source_window_sensitivity": feature.get("source_window_sensitivity_reported")
        is True,
        "revision_vintage_sensitivity": feature.get(
            "revision_vintage_sensitivity_reported"
        )
        is True,
    }
    passed = all(checks.values())
    return _gate(
        "geographic_candidate_evaluation",
        PASS if passed else FAIL,
        requirement,
        {
            "candidate_id": payload.get("candidate_id"),
            "candidate_sha256": payload.get("candidate_sha256"),
            "checks": checks,
            "failed_checks": sorted(name for name, value in checks.items() if not value),
            "binding_thresholds": {
                "minimum_eval_observations": MIN_EVAL_OBS,
                "minimum_training_support": MIN_TRAIN_SUPPORT,
                "minimum_mae_improvement_pct": MIN_MAE_IMPROVEMENT_PCT,
                "minimum_pct_splits_improved": MIN_PCT_SPLITS_IMPROVED,
                "bootstrap_ci_low_must_be_strictly_positive": True,
            },
        },
        blocker_code="geographic_candidate_does_not_clear_protocol",
        message=(
            "The candidate clears the machine-checkable research criteria only."
            if passed
            else "The candidate does not clear every binding research criterion."
        ),
    )


def _privacy_gate(
    release_input: JsonInput,
    public_bundle_input: JsonInput,
    *,
    include_local: bool,
) -> dict[str, Any]:
    requirement = (
        "Private row/model artifacts must remain non-public, and a local public bundle "
        "manifest must prove that private rows/identifiers are excluded and that its "
        "source release hash matches exactly."
    )
    release = release_input.payload
    artifacts = release.get("artifacts") if release else None
    architecture = release.get("architecture") if release else None
    private_checks = {
        "canonical_marked_private": False,
        "model_marked_private": False,
        "private_artifacts_untracked": False,
        "production_writes_disabled": False,
    }
    if isinstance(artifacts, Mapping):
        canonical = artifacts.get("canonical_evidence", {})
        model = artifacts.get("model", {})
        if isinstance(canonical, Mapping) and isinstance(model, Mapping):
            private_checks["canonical_marked_private"] = canonical.get(
                "contains_or_may_reproduce_private_row_values"
            ) is True
            private_checks["model_marked_private"] = model.get(
                "contains_or_may_reproduce_private_row_values"
            ) is True
            private_checks["private_artifacts_untracked"] = (
                canonical.get("tracked_in_git") is False
                and model.get("tracked_in_git") is False
            )
    if isinstance(architecture, Mapping):
        private_checks["production_writes_disabled"] = architecture.get(
            "production_database_writes_authorized"
        ) is False

    if not include_local:
        return _gate(
            "privacy_and_public_bundle_boundary",
            NOT_EVALUABLE,
            requirement,
            {
                "mode": "tracked_aggregate",
                "private_boundary_checks": private_checks,
                "public_bundle_manifest_status": "local_preflight_not_requested",
            },
            blocker_code="public_bundle_privacy_not_locally_verified",
            message=(
                "The tracked release keeps private artifacts closed, but clean-clone "
                "metadata cannot prove the local public bundle contents."
            ),
        )
    bundle = public_bundle_input.payload
    if bundle is None:
        return _gate(
            "privacy_and_public_bundle_boundary",
            NOT_EVALUABLE,
            requirement,
            {
                "mode": "local_preflight",
                "private_boundary_checks": private_checks,
                "public_bundle_manifest_status": public_bundle_input.status,
                "error": public_bundle_input.error,
            },
            blocker_code="public_bundle_manifest_unavailable",
            message="The local public bundle manifest is unavailable or invalid.",
        )
    bundle_record = bundle.get("bundle")
    publication = bundle.get("publication")
    exclusions = set(str(value) for value in bundle.get("excluded_private_artifacts", []))
    bundle_checks = {
        "contains_no_private_rows": isinstance(bundle_record, Mapping)
        and bundle_record.get("contains_private_row_records") is False,
        "public_distribution_authorized": isinstance(publication, Mapping)
        and publication.get("public_distribution_authorized") is True,
        "required_private_exclusions": REQUIRED_PRIVATE_EXCLUSIONS.issubset(exclusions),
        "source_release_hash_matches": isinstance(bundle_record, Mapping)
        and bundle_record.get("source_release_manifest_sha256") == release_input.sha256,
    }
    passed = all(private_checks.values()) and all(bundle_checks.values())
    return _gate(
        "privacy_and_public_bundle_boundary",
        PASS if passed else FAIL,
        requirement,
        {
            "mode": "local_preflight",
            "private_boundary_checks": private_checks,
            "public_bundle_checks": bundle_checks,
            "public_bundle_manifest_sha256": public_bundle_input.sha256,
        },
        blocker_code="privacy_or_public_bundle_boundary_failed",
        message=(
            "Private artifacts remain closed and the public bundle boundary verifies."
            if passed
            else "The private/public artifact boundary does not verify completely."
        ),
    )


def _parity_gate(
    release_input: JsonInput,
    candidate_input: JsonInput,
    parity_input: JsonInput,
    required_partitions: Sequence[str],
) -> dict[str, Any]:
    requirement = (
        "The candidate's frozen offline transform and serving transform must agree to "
        "the cent, with zero mismatches across every calculator partition and at least "
        "the binding number of distinct metros."
    )
    candidate = candidate_input.payload
    parity = parity_input.payload
    if candidate is None or parity is None:
        return _gate(
            "offline_to_serving_parity",
            NOT_EVALUABLE,
            requirement,
            {
                "candidate_evaluation_status": candidate_input.status,
                "parity_report_status": parity_input.status,
                "parity_error": parity_input.error,
            },
            blocker_code="offline_serving_parity_unavailable",
            message="A matching geographic candidate and parity report are required.",
        )
    covered = {str(value) for value in parity.get("partitions_covered", [])}
    checks = {
        "schema": parity.get("schema_version") == "geographic-serving-parity.v1",
        "candidate_hash_matches": parity.get("candidate_sha256")
        == candidate.get("candidate_sha256"),
        "release_hash_matches": parity.get("source_release_sha256")
        == release_input.sha256,
        "reported_pass": parity.get("passed") is True,
        "nonempty_request_set": _as_int(parity.get("request_count")) > 0,
        "zero_mismatches": _as_int(parity.get("mismatch_count"), -1) == 0,
        "cent_exact": _as_float(parity.get("max_abs_difference"), 1.0) <= 0.01,
        "all_partitions_covered": set(required_partitions).issubset(covered),
        "multi_metro_coverage": _as_int(parity.get("distinct_metro_count"))
        >= MIN_DISTINCT_METROS,
        "fallback_paths_covered": bool(parity.get("fallback_levels_covered")),
    }
    passed = all(checks.values())
    return _gate(
        "offline_to_serving_parity",
        PASS if passed else FAIL,
        requirement,
        {"checks": checks, "failed_checks": sorted(k for k, v in checks.items() if not v)},
        blocker_code="offline_serving_parity_failed",
        message=(
            "Offline and serving transforms are cent-exact on the governed parity set."
            if passed
            else "Offline-to-serving equivalence is absent or failed."
        ),
    )


def _rollback_gate(
    release_input: JsonInput,
    candidate_input: JsonInput,
    rollback_input: JsonInput,
) -> dict[str, Any]:
    requirement = (
        "A versioned rollback record must bind the candidate and current fallback "
        "release hashes, verify the rollback target, and record tested kill-switch and "
        "dry-run behavior."
    )
    candidate = candidate_input.payload
    rollback = rollback_input.payload
    if candidate is None or rollback is None:
        return _gate(
            "rollback_preparedness",
            NOT_EVALUABLE,
            requirement,
            {
                "candidate_evaluation_status": candidate_input.status,
                "rollback_plan_status": rollback_input.status,
                "rollback_error": rollback_input.error,
            },
            blocker_code="rollback_plan_unavailable",
            message="No candidate-bound rollback record is available.",
        )
    checks = {
        "schema": rollback.get("schema_version") == "geographic-pricing-rollback.v1",
        "candidate_hash_matches": rollback.get("candidate_sha256")
        == candidate.get("candidate_sha256"),
        "fallback_release_hash_matches": rollback.get("fallback_release_sha256")
        == release_input.sha256,
        "rollback_target_verified": rollback.get("rollback_target_verified") is True,
        "kill_switch_tested": rollback.get("kill_switch_tested") is True,
        "rollback_dry_run_passed": rollback.get("rollback_dry_run_passed") is True,
        "assessment_cannot_mutate_release": rollback.get(
            "assessment_mutates_release"
        )
        is False,
    }
    passed = all(checks.values())
    return _gate(
        "rollback_preparedness",
        PASS if passed else FAIL,
        requirement,
        {"checks": checks, "failed_checks": sorted(k for k, v in checks.items() if not v)},
        blocker_code="rollback_preparedness_failed",
        message=(
            "A candidate-bound rollback record verifies."
            if passed
            else "The rollback record does not satisfy every fail-safe prerequisite."
        ),
    )


def _human_decision_gate(
    release_input: JsonInput,
    candidate_input: JsonInput,
    human_input: JsonInput,
) -> dict[str, Any]:
    requirement = (
        "A separately authored human decision must bind this policy, candidate, and "
        "fallback release and may approve only a later release-review step."
    )
    candidate = candidate_input.payload
    decision = human_input.payload
    if decision is None:
        return _gate(
            "recorded_human_decision",
            MANUAL_REQUIRED,
            requirement,
            {"decision_status": human_input.status, "error": human_input.error},
            blocker_code="recorded_human_decision_missing",
            message="No recorded human geographic promotion decision exists.",
            machine_required=False,
        )
    checks = {
        "schema": decision.get("schema_version")
        == "geographic-pricing-promotion-decision.v1",
        "policy_matches": decision.get("readiness_policy_version")
        == READINESS_POLICY_VERSION,
        "candidate_available": candidate is not None,
        "candidate_hash_matches": candidate is not None
        and decision.get("candidate_sha256") == candidate.get("candidate_sha256"),
        "fallback_release_hash_matches": decision.get("fallback_release_sha256")
        == release_input.sha256,
        "decision_is_review_only": decision.get("decision")
        == "approved_for_release_review",
        "approver_recorded": bool(str(decision.get("approver") or "").strip()),
        "recorded_at_present": bool(str(decision.get("recorded_at") or "").strip()),
        "does_not_authorize_database_writes": decision.get(
            "production_database_writes_authorized"
        )
        is False,
    }
    passed = all(checks.values())
    return _gate(
        "recorded_human_decision",
        PASS if passed else FAIL,
        requirement,
        {"checks": checks, "failed_checks": sorted(k for k, v in checks.items() if not v)},
        blocker_code="recorded_human_decision_invalid",
        message=(
            "A separate human decision approves only a later release-review step."
            if passed
            else "The human decision record is incomplete, mismatched, or over-authorizing."
        ),
        machine_required=False,
    )


def assess_geographic_production_readiness(
    paths: ReadinessPaths,
    *,
    include_local: bool = False,
) -> dict[str, Any]:
    """Build a deterministic, aggregate-only readiness assessment.

    ``include_local`` reads authorized local canonical evidence and the public
    bundle manifest when present.  No input is ever written or modified.
    """

    release_input = _read_json(paths.release_manifest)
    prospective_input = _read_json(paths.prospective_report)
    candidate_input = _read_json(paths.candidate_evaluation)
    parity_input = _read_json(paths.serving_parity)
    rollback_input = _read_json(paths.rollback_plan)
    human_input = _read_json(paths.human_decision)
    public_bundle_input = (
        _read_json(paths.public_bundle_manifest)
        if include_local
        else JsonInput(None, "not_requested", None, None)
    )

    gates = [
        _release_integrity_gate(release_input),
        _mapping_gate(release_input),
        _realbooks_admission_gate(release_input),
        _prospective_gate(prospective_input, candidate_input),
        _multi_metro_gate(
            release_input,
            paths.canonical_evidence,
            include_local=include_local,
        ),
        _head_evaluation_gate(release_input),
        _candidate_evaluation_gate(
            candidate_input, _required_partitions(release_input.payload)
        ),
        _privacy_gate(
            release_input,
            public_bundle_input,
            include_local=include_local,
        ),
        _parity_gate(
            release_input,
            candidate_input,
            parity_input,
            _required_partitions(release_input.payload),
        ),
        _rollback_gate(release_input, candidate_input, rollback_input),
        _human_decision_gate(release_input, candidate_input, human_input),
    ]
    machine_ready = all(
        gate["status"] == PASS for gate in gates if gate["machine_required"]
    )
    human_recorded = next(
        gate for gate in gates if gate["gate_id"] == "recorded_human_decision"
    )["status"] == PASS
    status = READY_FOR_RECORDED_HUMAN_REVIEW if machine_ready else NOT_READY
    blockers = [
        {
            "gate_id": gate["gate_id"],
            "code": gate["blocker_code"],
            "status": gate["status"],
            "message": gate["message"],
        }
        for gate in gates
        if gate["status"] != PASS
    ]
    legacy_unified_gates_pass = machine_ready and human_recorded

    input_records = []
    for name, path, loaded in (
        ("release_manifest", paths.release_manifest, release_input),
        ("prospective_report", paths.prospective_report, prospective_input),
        ("candidate_evaluation", paths.candidate_evaluation, candidate_input),
        ("serving_parity", paths.serving_parity, parity_input),
        ("rollback_plan", paths.rollback_plan, rollback_input),
        ("human_decision", paths.human_decision, human_input),
        ("public_bundle_manifest", paths.public_bundle_manifest, public_bundle_input),
    ):
        input_records.append(
            {
                "name": name,
                "path": _path_label(path, paths.root),
                "status": loaded.status,
                "sha256": loaded.sha256,
            }
        )
    canonical_status = (
        "available" if include_local and paths.canonical_evidence.is_file() else "missing"
        if include_local
        else "not_requested"
    )
    input_records.append(
        {
            "name": "canonical_evidence",
            "path": _path_label(paths.canonical_evidence, paths.root),
            "status": canonical_status,
            "sha256": (
                _sha256(paths.canonical_evidence)
                if canonical_status == "available"
                else None
            ),
        }
    )

    return {
        "schema_version": ASSESSMENT_SCHEMA_VERSION,
        "policy_version": READINESS_POLICY_VERSION,
        "target_product_id": TARGET_PRODUCT_ID,
        "assessment_mode": "local_preflight" if include_local else "tracked_aggregate",
        "effective_at": (
            release_input.payload.get("effective_at")
            if release_input.payload is not None
            else None
        ),
        "status": status,
        "machine_gates_pass": machine_ready,
        "human_decision_recorded": human_recorded,
        "automatic_promotion": False,
        "production_promotion_authorized": False,
        "production_database_writes_authorized": False,
        "release_mutated_by_assessment": False,
        "status_semantic": (
            "Even READY_FOR_RECORDED_HUMAN_REVIEW is evidence for a controlled "
            "review only; a separately versioned release change remains required."
        ),
        "binding_policy_sources": [
            "docs/EVALUATION_PROTOCOL.md",
            "docs/GEOGRAPHY_EXTERNAL_EXPERIMENT_PROTOCOL.md",
            "docs/adr/0012-positive-billing-estimator-and-zero-weight-geography.md",
            "docs/adr/0014-evidence-tier-serving-global-abstention-and-prospective-pilot-governance.md",
            "docs/adr/0015-bitemporal-external-features-and-geography-identity.md",
            "src/realbooks_cost_model/geo/promotion_policy.py",
        ],
        "inputs": sorted(input_records, key=lambda item: item["name"]),
        "gates": gates,
        "blockers": blockers,
        "legacy_zone_policy": {
            "legacy_module": "realbooks_cost_model.geo.zone_promotion_policy",
            "canonical_validated_literal_is_sufficient": False,
            "unified_machine_and_human_gates_pass": legacy_unified_gates_pass,
            "eligible_for_diagnostic_human_review": legacy_unified_gates_pass,
            "accepted_as_authoritative_for_release": False,
            "automatic_release_effect": False,
            "explanation": (
                "A legacy canonical_validated result is always diagnostic and "
                "non-authoritative in this assessor. Passing every unified machine gate "
                "and the separate human-decision gate can make it reviewable, but cannot "
                "turn the legacy literal into release authority or change a release."
            ),
        },
    }


def render_json(assessment: Mapping[str, Any]) -> str:
    """Render byte-stable JSON without a generation timestamp."""

    return json.dumps(assessment, indent=2, sort_keys=True) + "\n"


def render_markdown(assessment: Mapping[str, Any]) -> str:
    """Render a deterministic, stakeholder-safe readiness report."""

    lines = [
        "# Geographic Production Readiness Assessment",
        "",
        f"- Status: **{assessment['status']}**",
        f"- Mode: `{assessment['assessment_mode']}`",
        f"- Policy: `{assessment['policy_version']}`",
        "- Automatic promotion: **False**",
        "- Production promotion authorized: **False**",
        "- Release/database mutation: **False**",
        "",
        str(assessment["status_semantic"]),
        "",
        "## Gates",
        "",
        "| Gate | Status | Current result |",
        "|---|---|---|",
    ]
    for gate in assessment["gates"]:
        message = str(gate["message"]).replace("|", "\\|")
        lines.append(f"| `{gate['gate_id']}` | **{gate['status']}** | {message} |")
    lines.extend(["", "## Blockers", ""])
    blockers = assessment.get("blockers", [])
    if blockers:
        for blocker in blockers:
            lines.append(
                f"- `{blocker['code']}` ({blocker['status']}): {blocker['message']}"
            )
    else:
        lines.append("- No machine blocker was found; recorded review and a new release remain separate.")
    lines.extend(
        [
            "",
            "## Legacy zone-policy boundary",
            "",
            str(assessment["legacy_zone_policy"]["explanation"]),
            "",
        ]
    )
    return "\n".join(lines)
