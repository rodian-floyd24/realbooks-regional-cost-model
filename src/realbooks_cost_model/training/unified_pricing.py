"""One governed estimator over the canonical source-aware pricing table.

The canonical table contains evidence from every application/source.  This
module does not create an application-specific model for each source.  It
creates one estimator artifact with target-aware heads for compatibility
partitions that cannot be pooled without changing financial meaning or unit
grain.  Source identity is used for governance, weighting, and diagnostics;
it is intentionally not a prediction feature.

The estimator is deliberately explainable: each head is a hierarchy of
source-balanced weighted medians, and every fallback level retains
``normalized_unit``.  Consequently a square-foot price can never silently
fall back to an ``each`` or transaction-total price.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import re
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from realbooks_cost_model.pricing.release_governance import (
    FIT_SUPPORT_POLICY_VERSION,
    governed_training_controls,
)


CANONICAL_EVIDENCE_CONTRACT_VERSION = "canonical-pricing-evidence.v1"
UNIFIED_MODEL_VERSION = "unified-source-aware-pricing-hierarchy.v2"
WEIGHTING_POLICY_VERSION = "source-family-credibility-weighting.v1"
SPLIT_POLICY_VERSION = "cross-source-leakage-group-hash-split.v1"
EVALUATION_POLICY_VERSION = "unified-pricing-evidence-holdout.v1"
MODEL_ARTIFACT_VERSION = "unified-pricing-estimator-artifact.v1"
EVALUATION_ARTIFACT_VERSION = "unified-pricing-evaluation-artifact.v1"
HEAD_EVALUATION_REPORT_VERSION = "unified-pricing-head-evaluation.v1"
HEAD_READINESS_POLICY_VERSION = "unified-pricing-head-readiness.v1"
DEFAULT_EVALUATION_FRACTION = 0.20
DEFAULT_MIN_FIT_ROWS = 2
DEFAULT_MIN_FIT_LEAKAGE_GROUPS = 2
READINESS_REQUIRED_METRIC_DIRECTION = (
    "positive_mae_and_weighted_mae_improvement_and_p90_p95_not_worse"
)

MIN_ELIGIBLE_TRAINING_FAMILIES = 100
MIN_ELIGIBLE_HOLDOUT_FAMILIES = 30
MIN_ELIGIBLE_HOLDOUT_LEAKAGE_GROUPS = 30
MIN_IDENTICAL_HOLDOUT_COVERAGE = 0.80
MAX_ELIGIBLE_UNDERESTIMATION_RATE = 0.60
IMPORTANT_SEGMENT_MIN_ROWS = 20
MAX_IMPORTANT_SCOPE_RELATIVE_MAE_REGRESSION = 0.25


class UnifiedPricingSafetyError(ValueError):
    """Raised when canonical evidence would violate a training firewall."""


REQUIRED_COLUMNS = frozenset(
    {
        "contract_version",
        "evidence_record_id",
        "source_record_id",
        "source_system",
        "source_version",
        "source_role",
        "authority",
        "financial_stage",
        "target_kind",
        "target_value",
        "price_adjustment_status",
        "price_adjustment_version",
        "scope_bridge_status",
        "scope_bridge_version",
        "scope_bridge_method",
        "currency",
        "scope_id",
        "scope_namespace",
        "scope_catalog_version",
        "source_scope_key",
        "canonical_scope_key",
        "native_scope_status",
        "category_normalized",
        "description_normalized",
        "work_action",
        "adjustment_semantic",
        "raw_unit",
        "normalized_unit",
        "quantity",
        "finish_tier",
        "material_class",
        "crew_code",
        "crew_trade",
        "country",
        "state",
        "county",
        "zip_code",
        "metro_area",
        "region_id",
        "geography_precision",
        "eligible_for_geographic_effect",
        "evidence_family_id",
        "leakage_group_id",
        "identity_conflict_group_id",
        "estimator_use",
        "training_eligible",
        "evaluation_eligible",
        "estimator_eligible",
        "compatibility_status",
        "compatibility_partition",
        "reason_codes",
        "effective_period",
        "source_artifact_sha256",
        "upstream_source_artifact_sha256",
        "source_locator",
        "raw_disposition",
    }
)


PARTITION_TARGET_KINDS: Mapping[str, frozenset[str]] = {
    "base_unit_cost": frozenset({"unit_cost"}),
    "scope_job_cost": frozenset({"unit_cost"}),
    "adjustment_unit_cost": frozenset({"adjustment_unit_cost"}),
    "material_unit_cost": frozenset({"material_unit_cost"}),
    "labor_unit_cost": frozenset({"labor_unit_cost"}),
    "equipment_unit_cost": frozenset({"equipment_unit_cost"}),
    "crew_manhours_per_unit": frozenset({"manhours_per_unit"}),
    "crew_hourly_rate": frozenset({"embedded_crew_rate"}),
    "historical_transaction_total": frozenset({"transaction_total"}),
    "historical_line_item_total": frozenset({"line_item_total"}),
    "system_allowance_calibration": frozenset({"system_allowance"}),
}

HEAD_ROLES: Mapping[str, str] = {
    "base_unit_cost": "all_in_unit_cost_predictive",
    "scope_job_cost": "job_scope_planning_prior",
    "adjustment_unit_cost": "adjustment_diagnostic",
    "material_unit_cost": "explanatory_component",
    "labor_unit_cost": "explanatory_component",
    "equipment_unit_cost": "explanatory_component",
    "crew_manhours_per_unit": "labor_productivity_diagnostic",
    "crew_hourly_rate": "labor_rate_diagnostic",
    "historical_transaction_total": "historical_billing_total",
    "historical_line_item_total": "historical_billing_line_item",
    "system_allowance_calibration": "system_allowance_calibration",
}

MONETARY_PARTITIONS = frozenset(
    {
        "base_unit_cost",
        "scope_job_cost",
        "adjustment_unit_cost",
        "material_unit_cost",
        "labor_unit_cost",
        "equipment_unit_cost",
        "crew_hourly_rate",
        "historical_transaction_total",
        "historical_line_item_total",
        "system_allowance_calibration",
    }
)
NONNEGATIVE_PARTITIONS = frozenset(
    {"material_unit_cost", "labor_unit_cost", "equipment_unit_cost"}
)
ALLOWED_ESTIMATOR_USES = frozenset(
    {"supervised_target", "calibration_target", "prior_anchor"}
)
EVIDENCE_USE_SOURCE_MASS: Mapping[str, float] = {
    "supervised_target": 1.0,
    "calibration_target": 0.50,
    "prior_anchor": 0.25,
}

_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_SYNTHETIC_PATTERN = re.compile(r"synthetic", flags=re.IGNORECASE)
_MISSING_KEY = "<missing>"


def _is_missing(value: object) -> bool:
    if value is None or value is pd.NA:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _text(value: object) -> str:
    if _is_missing(value):
        return ""
    return str(value).strip()


def _key_text(value: object) -> str:
    text = _text(value)
    return text.casefold() if text else _MISSING_KEY


def _boolean_series(values: pd.Series, *, field: str) -> pd.Series:
    """Parse the canonical strict boolean vocabulary without truthy coercion."""

    if pd.api.types.is_bool_dtype(values):
        return values.fillna(False).astype(bool)
    normalized = values.astype("string").str.strip().str.casefold()
    unknown = normalized.notna() & ~normalized.isin({"true", "false", "1", "0"})
    if unknown.any():
        examples = sorted(normalized.loc[unknown].dropna().unique().tolist())[:5]
        raise UnifiedPricingSafetyError(f"{field} has non-boolean values: {examples}")
    return normalized.isin({"true", "1"})


def _require_columns(frame: pd.DataFrame) -> None:
    missing = REQUIRED_COLUMNS.difference(frame.columns)
    if missing:
        raise UnifiedPricingSafetyError(
            f"canonical pricing evidence is missing columns: {sorted(missing)}"
        )


def stable_frame_sha256(frame: pd.DataFrame) -> str:
    """Return an order-stable logical fingerprint of a canonical table."""

    _require_columns(frame)
    ordered = frame.copy()
    ordered = ordered.loc[:, sorted(ordered.columns)]
    ordered = ordered.sort_values("evidence_record_id", kind="mergesort")
    payload = ordered.fillna("").astype(str).to_csv(index=False, lineterminator="\n")
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class EvidenceAdmission:
    """Governed admitted evidence and an explicit disposition for every row."""

    admitted: pd.DataFrame
    dispositions: pd.DataFrame


DISPOSITION_LEDGER_COLUMNS: tuple[str, ...] = (
    "evidence_record_id",
    "source_system",
    "source_role",
    "compatibility_partition",
    "target_kind",
    "estimator_use",
    "governed_disposition",
    "governed_reason_codes",
    "upstream_reason_codes",
)


def disposition_ledger_logical_sha256(frame: pd.DataFrame) -> str:
    """Fingerprint every disposition identity/status/reason independent of row order."""

    missing = set(DISPOSITION_LEDGER_COLUMNS).difference(frame.columns)
    if missing:
        raise UnifiedPricingSafetyError(
            f"disposition ledger is missing columns: {sorted(missing)}"
        )
    ordered = frame.loc[:, list(DISPOSITION_LEDGER_COLUMNS)].copy()
    ids = ordered["evidence_record_id"].astype("string")
    if ids.isna().any() or ids.str.strip().eq("").any() or ids.duplicated().any():
        raise UnifiedPricingSafetyError(
            "disposition ledger evidence_record_id must be populated and unique"
        )
    ordered = ordered.fillna("").astype(str).sort_values(
        "evidence_record_id", kind="mergesort"
    )
    payload = ordered.to_csv(index=False, lineterminator="\n").encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def govern_canonical_evidence(frame: pd.DataFrame) -> EvidenceAdmission:
    """Validate and disposition canonical rows for unified-estimator fitting.

    Upstream eligibility is never silently broadened.  Rows marked compatible
    can still fail local model-safety gates (for example, a missing source hash
    or unit).  Such rows remain in the disposition table with deterministic
    reason codes.
    """

    _require_columns(frame)
    working = frame.copy().reset_index(drop=True)
    evidence_ids = working["evidence_record_id"].astype("string")
    if evidence_ids.isna().any() or evidence_ids.str.strip().eq("").any():
        raise UnifiedPricingSafetyError("evidence_record_id cannot be missing")
    duplicate_ids = evidence_ids[evidence_ids.duplicated(keep=False)]
    if not duplicate_ids.empty:
        examples = sorted(duplicate_ids.unique().tolist())[:5]
        raise UnifiedPricingSafetyError(
            f"evidence_record_id must be unique; duplicates include {examples}"
        )

    for field in (
        "training_eligible",
        "evaluation_eligible",
        "estimator_eligible",
        "eligible_for_geographic_effect",
    ):
        working[field] = _boolean_series(working[field], field=field)
    numeric_target = pd.to_numeric(working["target_value"], errors="coerce")

    dispositions: list[dict[str, object]] = []
    admitted_indexes: list[int] = []
    for index, row in working.iterrows():
        reasons: list[str] = []
        compatibility = _text(row["compatibility_status"]).casefold()
        estimator_use = _text(row["estimator_use"]).casefold()
        partition = _text(row["compatibility_partition"]).casefold()
        target_kind = _text(row["target_kind"]).casefold()
        source_system = _text(row["source_system"])
        source_role = _text(row["source_role"])

        if _text(row["contract_version"]) != CANONICAL_EVIDENCE_CONTRACT_VERSION:
            reasons.append("unsupported_contract_version")

        if compatibility != "compatible":
            reasons.append(
                "compatibility_not_compatible"
                if compatibility
                else "missing_compatibility_status"
            )
        if not bool(row["estimator_eligible"]):
            reasons.append("estimator_ineligible")
        if estimator_use not in ALLOWED_ESTIMATOR_USES:
            reasons.append("estimator_use_excluded")
        elif estimator_use == "supervised_target" and not bool(row["training_eligible"]):
            reasons.append("supervised_target_not_training_eligible")
        elif estimator_use == "prior_anchor":
            adjustment_status = _text(row["price_adjustment_status"]).casefold()
            if adjustment_status not in {
                "approved",
                "applied_and_approved",
                "cpi_adjusted_approved",
                "current_no_adjustment_required",
            }:
                reasons.append("prior_anchor_price_adjustment_not_approved")
            if not _text(row["price_adjustment_version"]):
                reasons.append("prior_anchor_price_adjustment_version_required")
            if _text(row["native_scope_status"]).casefold() != "approved":
                reasons.append("prior_anchor_native_scope_not_approved")
        if _SYNTHETIC_PATTERN.search(f"{source_system} {source_role}"):
            reasons.append("synthetic_evidence_forbidden")
        if not source_system:
            reasons.append("missing_source_system")
        if not _text(row["source_record_id"]):
            reasons.append("missing_source_record_id")
        if not source_role:
            reasons.append("missing_source_role")
        if not _text(row["source_version"]):
            reasons.append("missing_source_version")
        if not _text(row["authority"]):
            reasons.append("missing_authority")
        if not _text(row["financial_stage"]):
            reasons.append("missing_financial_stage")
        if not _text(row["effective_period"]):
            reasons.append("missing_effective_period")
        if not _text(row["source_locator"]):
            reasons.append("missing_source_locator")

        allowed_targets = PARTITION_TARGET_KINDS.get(partition)
        if allowed_targets is None:
            reasons.append("unknown_compatibility_partition")
        elif target_kind not in allowed_targets:
            reasons.append("target_partition_mismatch")

        adjustment_semantic = _text(row["adjustment_semantic"]).casefold()
        if partition in {"base_unit_cost", "scope_job_cost"} and adjustment_semantic in {
            "deduction",
            "credit",
            "deduction_or_credit",
            "negative_adjustment",
        }:
            reasons.append("adjustment_forbidden_from_positive_base_cost")
        if source_system.casefold() == "k5" and partition not in {
            "historical_transaction_total",
            "historical_line_item_total",
        }:
            reasons.append("k5_non_native_target_forbidden")
        if source_system.casefold() == "realbooks":
            if partition != "system_allowance_calibration" or target_kind != "system_allowance":
                reasons.append("realbooks_non_allowance_target_forbidden")
            if estimator_use != "calibration_target":
                reasons.append("realbooks_must_remain_calibration_target")
            if _text(row["financial_stage"]).casefold() != "system_allowance":
                reasons.append("realbooks_financial_stage_must_be_system_allowance")
            if _text(row["scope_bridge_status"]).casefold() != "governed_approved":
                reasons.append("realbooks_governed_scope_mapping_required")
            if not _text(row["canonical_scope_key"]):
                reasons.append("realbooks_canonical_scope_key_required")

        value = numeric_target.iloc[index]
        if not np.isfinite(value):
            reasons.append("missing_or_nonfinite_target")
        elif partition == "adjustment_unit_cost":
            if adjustment_semantic not in {
                "deduction",
                "credit",
                "deduction_or_credit",
                "negative_adjustment",
            }:
                reasons.append("adjustment_target_requires_explicit_semantic")
            if value >= 0:
                reasons.append("adjustment_target_must_be_negative")
        elif partition in NONNEGATIVE_PARTITIONS:
            if value < 0:
                reasons.append("negative_target_not_compatible")
        elif value <= 0:
            reasons.append("nonpositive_target_not_compatible")

        if partition in MONETARY_PARTITIONS and _text(row["currency"]).upper() != "USD":
            reasons.append("unsupported_currency")
        if not _text(row["normalized_unit"]):
            reasons.append("missing_normalized_unit")
        source_scope_key = _text(row["source_scope_key"])
        canonical_scope_key = _text(row["canonical_scope_key"])
        if _text(row["scope_id"]) and not source_scope_key:
            reasons.append("missing_namespaced_source_scope_key")
        if source_scope_key and not _text(row["scope_namespace"]):
            reasons.append("missing_scope_namespace")
        if source_scope_key and not _text(row["scope_catalog_version"]):
            reasons.append("missing_scope_catalog_version")
        if canonical_scope_key and _text(row["scope_bridge_status"]).casefold() not in {
            "approved",
            "governed_approved",
        }:
            reasons.append("canonical_scope_key_without_approved_bridge")
        if canonical_scope_key and not _text(row["scope_bridge_version"]):
            reasons.append("canonical_scope_bridge_version_required")
        if canonical_scope_key and not _text(row["scope_bridge_method"]):
            reasons.append("canonical_scope_bridge_method_required")
        if not (source_scope_key or canonical_scope_key or _text(row["category_normalized"])):
            reasons.append("missing_controlled_scope_or_category")
        if not _text(row["evidence_family_id"]):
            reasons.append("missing_evidence_family_id")
        if not _text(row["leakage_group_id"]):
            reasons.append("missing_leakage_group_id")
        if _text(row["identity_conflict_group_id"]):
            reasons.append("unresolved_identity_conflict")
        source_hash = _text(row["source_artifact_sha256"]).casefold()
        if not _SHA256_PATTERN.fullmatch(source_hash):
            reasons.append("invalid_source_artifact_sha256")
        upstream_hash = _text(row["upstream_source_artifact_sha256"]).casefold()
        if upstream_hash and not _SHA256_PATTERN.fullmatch(upstream_hash):
            reasons.append("invalid_upstream_source_artifact_sha256")

        reasons = sorted(set(reasons))
        disposition = "admitted" if not reasons else "excluded"
        if not reasons:
            admitted_indexes.append(index)
        dispositions.append(
            {
                "evidence_record_id": _text(row["evidence_record_id"]),
                "source_system": source_system,
                "source_role": source_role,
                "compatibility_partition": partition,
                "target_kind": target_kind,
                "estimator_use": estimator_use,
                "governed_disposition": disposition,
                "governed_reason_codes": ";".join(reasons),
                "upstream_reason_codes": _text(row["reason_codes"]),
            }
        )

    admitted = working.loc[admitted_indexes].copy().reset_index(drop=True)
    if not admitted.empty:
        admitted["target_value"] = pd.to_numeric(
            admitted["target_value"], errors="raise"
        ).astype(float)
        admitted = _add_governed_model_keys(admitted)
    return EvidenceAdmission(
        admitted=admitted,
        dispositions=pd.DataFrame(dispositions),
    )


def _add_governed_model_keys(frame: pd.DataFrame) -> pd.DataFrame:
    """Derive model keys without treating equal raw labels as shared identity."""

    result = frame.copy()
    result["governed_scope_key"] = [
        _text(canonical) or _text(source) or _MISSING_KEY
        for canonical, source in zip(
            result["canonical_scope_key"], result["source_scope_key"], strict=True
        )
    ]
    result["governed_category_key"] = [
        f"{_text(namespace) or _text(source)}::{_key_text(category)}"
        if _text(category)
        else _MISSING_KEY
        for namespace, source, category in zip(
            result["scope_namespace"],
            result["source_system"],
            result["category_normalized"],
            strict=True,
        )
    ]
    result["governed_namespace_key"] = [
        _text(namespace) or _text(source) or _MISSING_KEY
        for namespace, source in zip(
            result["scope_namespace"], result["source_system"], strict=True
        )
    ]
    return result


def _add_request_model_keys(frame: pd.DataFrame) -> pd.DataFrame:
    """Apply the same namespace firewall to prediction requests."""

    if {
        "governed_scope_key",
        "governed_category_key",
        "governed_namespace_key",
    }.issubset(frame.columns):
        return frame
    result = frame.copy()
    for column in (
        "canonical_scope_key",
        "source_scope_key",
        "scope_namespace",
        "source_system",
        "category_normalized",
    ):
        if column not in result:
            result[column] = pd.NA
    return _add_governed_model_keys(result)


def source_family_credibility_weights(frame: pd.DataFrame) -> pd.Series:
    """Balance source mass, evidence families, and governed evidence use.

    Each source receives mass based on its governed evidence use, not row
    volume.  Families divide that source mass equally, and repeated rows divide
    their family's mass.  A cloned row therefore cannot increase either its
    family or source influence.
    """

    required = {
        "source_system",
        "evidence_family_id",
        "estimator_use",
        "compatibility_partition",
    }
    missing = required.difference(frame.columns)
    if missing:
        raise UnifiedPricingSafetyError(f"weighting frame missing columns: {sorted(missing)}")
    if frame.empty:
        raise UnifiedPricingSafetyError("cannot weight an empty frame")
    if frame[list(required)].isna().any().any():
        raise UnifiedPricingSafetyError("weighting identifiers cannot be missing")
    if frame["compatibility_partition"].nunique() != 1:
        raise UnifiedPricingSafetyError("weights must be computed within one compatibility partition")

    source_use_counts = frame.groupby("source_system", dropna=False)["estimator_use"].nunique()
    ambiguous = source_use_counts.loc[source_use_counts.gt(1)]
    if not ambiguous.empty:
        raise UnifiedPricingSafetyError(
            "a source has multiple estimator_use values in one partition: "
            f"{sorted(str(value) for value in ambiguous.index)[:5]}"
        )
    source_uses = (
        frame.groupby("source_system", dropna=False)["estimator_use"].first().astype(str)
    )
    unknown_uses = sorted(set(source_uses).difference(EVIDENCE_USE_SOURCE_MASS))
    if unknown_uses:
        raise UnifiedPricingSafetyError(f"unsupported estimator_use values: {unknown_uses}")
    raw_source_mass = source_uses.map(EVIDENCE_USE_SOURCE_MASS).astype(float)
    source_mass = raw_source_mass / raw_source_mass.sum()

    families_per_source = frame.groupby("source_system")["evidence_family_id"].transform(
        "nunique"
    )
    rows_per_family = frame.groupby(["source_system", "evidence_family_id"])[
        "evidence_family_id"
    ].transform("size")
    row_source_mass = frame["source_system"].map(source_mass)
    weights = row_source_mass / families_per_source / rows_per_family
    weights = weights.astype(float)
    if not math.isclose(float(weights.sum()), 1.0, rel_tol=1e-12, abs_tol=1e-12):
        raise UnifiedPricingSafetyError("source/family weights do not sum to one")
    return pd.Series(weights.to_numpy(), index=frame.index, dtype=float)


def assign_leakage_safe_partitions(
    frame: pd.DataFrame,
    *,
    evaluation_fraction: float = DEFAULT_EVALUATION_FRACTION,
) -> pd.DataFrame:
    """Assign cross-source families to deterministic training/evaluation sets."""

    if not 0 < evaluation_fraction < 1:
        raise ValueError("evaluation_fraction must be between 0 and 1")
    required = {"leakage_group_id", "evidence_family_id"}
    missing = required.difference(frame.columns)
    if missing:
        raise UnifiedPricingSafetyError(f"split frame missing columns: {sorted(missing)}")
    if frame.empty:
        raise UnifiedPricingSafetyError("cannot split an empty evidence frame")
    if frame[list(required)].isna().any().any():
        raise UnifiedPricingSafetyError("split family identifiers cannot be missing")

    cutoff = int(round(evaluation_fraction * 10_000))

    def partition(group_id: object) -> str:
        payload = f"{SPLIT_POLICY_VERSION}|{_text(group_id)}"
        bucket = int(hashlib.sha256(payload.encode("utf-8")).hexdigest()[:8], 16) % 10_000
        return "evaluation" if bucket < cutoff else "training"

    result = frame.copy()
    result["model_partition"] = result["leakage_group_id"].map(partition)
    assert_no_family_leakage(result)
    return result


def assert_no_family_leakage(frame: pd.DataFrame) -> None:
    """Fail if the contract's conservative leakage group crosses partitions.

    ``evidence_family_id`` controls source/family weighting.  It is not always
    a split key: for K5, for example, a broad service family legitimately
    occurs at many independently held-out properties.  The canonical adapter
    is responsible for making ``leakage_group_id`` the source-appropriate
    duplicate, assembly, document, project, or property grouping firewall.
    """

    required = {"leakage_group_id", "evidence_family_id", "model_partition"}
    missing = required.difference(frame.columns)
    if missing:
        raise UnifiedPricingSafetyError(f"leakage audit missing columns: {sorted(missing)}")
    counts = frame.groupby("leakage_group_id", dropna=False)["model_partition"].nunique()
    leaking = counts.loc[counts.gt(1)]
    if not leaking.empty:
        raise UnifiedPricingSafetyError(
            f"leakage_group_id leakage detected in {len(leaking)} groups"
        )


def _source_split_policy(source_system: str) -> dict[str, object]:
    """Return the governed split semantics for a canonical evidence source."""

    normalized = source_system.strip().casefold()
    if "insurance" in normalized:
        return {
            "split_key_semantic": "duplicate_or_assembly_family",
            "weighting_family_partition_overlap_allowed": False,
            "explanation": (
                "Insurance evidence_family_id is the governed duplicate/assembly "
                "family and must remain wholly in one train/evaluation partition."
            ),
        }
    if "faster_freedom" in normalized:
        return {
            "split_key_semantic": "native_scope_family",
            "weighting_family_partition_overlap_allowed": False,
            "explanation": (
                "Faster Freedom evidence_family_id is the governed native-scope "
                "family and must remain wholly in one train/evaluation partition."
            ),
        }
    if normalized == "k5" or normalized.startswith("k5_"):
        return {
            "split_key_semantic": "property_id",
            "weighting_family_partition_overlap_allowed": True,
            "explanation": (
                "K5 evidence_family_id is a category/subcategory weighting family "
                "that may recur across held-out properties; the property_id-derived "
                "leakage_group_id is the governed split firewall."
            ),
        }
    if "realbooks" in normalized:
        return {
            "split_key_semantic": "project_uid_or_governed_property_identity",
            "weighting_family_partition_overlap_allowed": True,
            "explanation": (
                "A RealBooks scope family may recur across independent projects; "
                "the project UID (or governed property identity supplied by the "
                "canonical export) in leakage_group_id is the split firewall."
            ),
        }
    return {
        "split_key_semantic": "canonical_leakage_group_id",
        "weighting_family_partition_overlap_allowed": True,
        "explanation": (
            "The canonical leakage_group_id is the governed split firewall; "
            "evidence_family_id remains a weighting family."
        ),
    }


def audit_source_split_overlap(
    frame: pd.DataFrame,
    *,
    all_sources: Iterable[str] = (),
) -> dict[str, dict[str, object]]:
    """Audit source-specific weighting-family and leakage-group overlap.

    No ``leakage_group_id`` may cross the train/evaluation boundary. Insurance
    duplicate/assembly families and Faster Freedom native-scope families have
    the additional invariant that their weighting families also may not cross.
    K5 and RealBooks use property/project identities as the stronger split key,
    so their broader weighting families may occur in both partitions without
    constituting leakage.
    """

    required = {
        "source_system",
        "evidence_family_id",
        "leakage_group_id",
        "model_partition",
    }
    missing = required.difference(frame.columns)
    if missing:
        raise UnifiedPricingSafetyError(
            f"source overlap audit missing columns: {sorted(missing)}"
        )

    source_names = {
        _text(value)
        for value in frame["source_system"]
        if _text(value)
    }
    source_names.update(_text(value) for value in all_sources if _text(value))
    result: dict[str, dict[str, object]] = {}
    for source in sorted(source_names):
        group = frame.loc[frame["source_system"].astype(str).eq(source)]
        policy = _source_split_policy(source)
        family_partition_counts = group.groupby(
            "evidence_family_id", dropna=False
        )["model_partition"].nunique()
        leakage_partition_counts = group.groupby(
            "leakage_group_id", dropna=False
        )["model_partition"].nunique()
        family_overlap_count = int(family_partition_counts.gt(1).sum())
        leakage_overlap_count = int(leakage_partition_counts.gt(1).sum())
        if leakage_overlap_count:
            raise UnifiedPricingSafetyError(
                f"{source} has {leakage_overlap_count} leakage groups crossing partitions"
            )
        if (
            not policy["weighting_family_partition_overlap_allowed"]
            and family_overlap_count
        ):
            raise UnifiedPricingSafetyError(
                f"{source} has {family_overlap_count} governed evidence families "
                "crossing partitions"
            )
        result[source] = {
            "admitted_row_count": int(len(group)),
            "weighting_family_count": int(group["evidence_family_id"].nunique()),
            "leakage_group_count": int(group["leakage_group_id"].nunique()),
            "weighting_family_partition_overlap_count": family_overlap_count,
            "leakage_group_partition_overlap_count": leakage_overlap_count,
            "split_key_semantic": policy["split_key_semantic"],
            "weighting_family_partition_overlap_allowed": policy[
                "weighting_family_partition_overlap_allowed"
            ],
            "status": "passed" if len(group) else "not_applicable_no_admitted_rows",
            "explanation": policy["explanation"],
        }
    return result


def _weighted_median(values: pd.Series, weights: pd.Series) -> float:
    order = np.argsort(values.to_numpy(dtype=float), kind="mergesort")
    ordered_values = values.to_numpy(dtype=float)[order]
    ordered_weights = weights.to_numpy(dtype=float)[order]
    midpoint = ordered_weights.sum() / 2.0
    position = int(np.searchsorted(np.cumsum(ordered_weights), midpoint, side="left"))
    return float(ordered_values[min(position, len(ordered_values) - 1)])


@dataclass(frozen=True)
class CellEstimate:
    value: float
    row_count: int
    family_count: int
    source_count: int
    source_systems: tuple[str, ...]


HIERARCHY_LEVELS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "scope_action_unit_tier_material",
        ("governed_scope_key", "work_action", "normalized_unit", "finish_tier", "material_class"),
    ),
    ("scope_action_unit_tier", ("governed_scope_key", "work_action", "normalized_unit", "finish_tier")),
    ("scope_action_unit", ("governed_scope_key", "work_action", "normalized_unit")),
    ("scope_unit", ("governed_scope_key", "normalized_unit")),
    ("category_action_unit", ("governed_category_key", "work_action", "normalized_unit")),
    ("category_unit", ("governed_category_key", "normalized_unit")),
    (
        "namespace_action_unit",
        ("governed_namespace_key", "work_action", "normalized_unit"),
    ),
    ("namespace_unit", ("governed_namespace_key", "normalized_unit")),
)

CREW_RATE_HIERARCHY_LEVELS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "crew_scope_action_unit_tier_material",
        (
            "crew_code",
            "crew_trade",
            "governed_scope_key",
            "work_action",
            "normalized_unit",
            "finish_tier",
            "material_class",
        ),
    ),
    *HIERARCHY_LEVELS,
)

BASELINE_LEVELS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("category_unit", ("governed_category_key", "normalized_unit")),
    ("namespace_unit", ("governed_namespace_key", "normalized_unit")),
)


class PricingPartitionHead:
    """One grain-preserving hierarchy inside the unified estimator."""

    hierarchy_levels = HIERARCHY_LEVELS

    def __init__(self, compatibility_partition: str) -> None:
        if compatibility_partition not in PARTITION_TARGET_KINDS:
            raise UnifiedPricingSafetyError(
                f"unknown compatibility partition: {compatibility_partition!r}"
            )
        self.compatibility_partition = compatibility_partition
        if (
            compatibility_partition == "crew_hourly_rate"
            and self.hierarchy_levels is HIERARCHY_LEVELS
        ):
            self.hierarchy_levels = CREW_RATE_HIERARCHY_LEVELS
        self.tables: list[
            tuple[str, tuple[str, ...], dict[tuple[str, ...], CellEstimate]]
        ] = []
        self.known_units: set[str] = set()
        self.fit_row_count = 0
        self.fit_family_count = 0
        self.fit_leakage_group_count = 0
        self.fit_source_count = 0
        self.source_mass: dict[str, float] = {}
        self.source_artifact_sha256s: dict[str, list[str]] = {}
        self.source_lineage: dict[str, dict[str, list[str]]] = {}

    def fit(self, frame: pd.DataFrame) -> "PricingPartitionHead":
        if frame.empty:
            raise UnifiedPricingSafetyError("cannot fit an empty compatibility head")
        partitions = set(frame["compatibility_partition"].astype(str).unique())
        if partitions != {self.compatibility_partition}:
            raise UnifiedPricingSafetyError(
                f"head {self.compatibility_partition!r} received partitions {sorted(partitions)}"
            )
        weights = source_family_credibility_weights(frame)
        working = frame.copy()
        working["__target"] = pd.to_numeric(working["target_value"], errors="raise")
        working["__weight"] = weights
        self.known_units = {_key_text(value) for value in working["normalized_unit"]}
        self.fit_row_count = int(len(working))
        self.fit_family_count = int(working["evidence_family_id"].nunique())
        self.fit_leakage_group_count = int(working["leakage_group_id"].nunique())
        self.fit_source_count = int(working["source_system"].nunique())
        self.source_mass = {
            str(source): float(mass)
            for source, mass in weights.groupby(working["source_system"]).sum().sort_index().items()
        }
        self.source_artifact_sha256s = {
            str(source): sorted(group["source_artifact_sha256"].astype(str).unique().tolist())
            for source, group in working.groupby("source_system", sort=True)
        }
        lineage_columns = {
            "source_versions": "source_version",
            "source_artifact_sha256s": "source_artifact_sha256",
            "upstream_source_artifact_sha256s": "upstream_source_artifact_sha256",
            "price_adjustment_versions": "price_adjustment_version",
            "scope_catalog_versions": "scope_catalog_version",
            "scope_bridge_versions": "scope_bridge_version",
        }
        self.source_lineage = {}
        for source, group in working.groupby("source_system", sort=True):
            self.source_lineage[str(source)] = {
                label: sorted(
                    {
                        _text(value)
                        for value in group[column]
                        if _text(value)
                    }
                )
                for label, column in lineage_columns.items()
            }

        self.tables = []
        for name, columns in self.hierarchy_levels:
            keyed = working.copy()
            key_columns: list[str] = []
            for index, column in enumerate(columns):
                key_column = f"__key_{index}"
                keyed[key_column] = keyed[column].map(_key_text)
                key_columns.append(key_column)
            table: dict[tuple[str, ...], CellEstimate] = {}
            for raw_key, group in keyed.groupby(key_columns, sort=True, dropna=False):
                key = raw_key if isinstance(raw_key, tuple) else (raw_key,)
                normalized_key = tuple(str(value) for value in key)
                table[normalized_key] = CellEstimate(
                    value=_weighted_median(group["__target"], group["__weight"]),
                    row_count=int(len(group)),
                    family_count=int(group["evidence_family_id"].nunique()),
                    source_count=int(group["source_system"].nunique()),
                    source_systems=tuple(
                        sorted(group["source_system"].astype(str).unique().tolist())
                    ),
                )
            self.tables.append((name, columns, table))
        return self

    def predict(self, frame: pd.DataFrame) -> pd.DataFrame:
        frame = _add_request_model_keys(frame)
        rows: list[dict[str, object]] = []
        for _, row in frame.iterrows():
            partition = _text(row.get("compatibility_partition")).casefold()
            target_kind = _text(row.get("target_kind")).casefold()
            unit = _key_text(row.get("normalized_unit"))
            if partition != self.compatibility_partition:
                rows.append(
                    {
                        "prediction": np.nan,
                        "fallback_level": "abstain",
                        "support_count": 0,
                        "family_count": 0,
                        "source_count": 0,
                        "source_systems": [],
                        "abstention_reason": "compatibility_partition_mismatch",
                    }
                )
                continue
            if target_kind not in PARTITION_TARGET_KINDS[self.compatibility_partition]:
                rows.append(
                    {
                        "prediction": np.nan,
                        "fallback_level": "abstain",
                        "support_count": 0,
                        "family_count": 0,
                        "source_count": 0,
                        "source_systems": [],
                        "abstention_reason": "target_partition_mismatch",
                    }
                )
                continue
            if unit == _MISSING_KEY:
                rows.append(
                    {
                        "prediction": np.nan,
                        "fallback_level": "abstain",
                        "support_count": 0,
                        "family_count": 0,
                        "source_count": 0,
                        "source_systems": [],
                        "abstention_reason": "missing_normalized_unit",
                    }
                )
                continue
            if unit not in self.known_units:
                rows.append(
                    {
                        "prediction": np.nan,
                        "fallback_level": "abstain",
                        "support_count": 0,
                        "family_count": 0,
                        "source_count": 0,
                        "source_systems": [],
                        "abstention_reason": "unseen_normalized_unit",
                    }
                )
                continue

            selected: CellEstimate | None = None
            selected_level = "abstain"
            for name, columns, table in self.tables:
                key = tuple(_key_text(row.get(column)) for column in columns)
                if key in table:
                    selected = table[key]
                    selected_level = name
                    break
            if selected is None:  # Defensive: the unit level should always resolve.
                rows.append(
                    {
                        "prediction": np.nan,
                        "fallback_level": "abstain",
                        "support_count": 0,
                        "family_count": 0,
                        "source_count": 0,
                        "source_systems": [],
                        "abstention_reason": "no_unit_preserving_fallback",
                    }
                )
            else:
                rows.append(
                    {
                        "prediction": selected.value,
                        "fallback_level": selected_level,
                        "support_count": selected.row_count,
                        "family_count": selected.family_count,
                        "source_count": selected.source_count,
                        "source_systems": list(selected.source_systems),
                        "abstention_reason": "",
                    }
                )
        return pd.DataFrame(rows, index=frame.index)

    def to_artifact(self) -> dict[str, object]:
        levels: list[dict[str, object]] = []
        for name, columns, table in self.tables:
            cells: list[dict[str, object]] = []
            for key in sorted(table):
                cell = table[key]
                cells.append(
                    {
                        "key": {column: value for column, value in zip(columns, key, strict=True)},
                        "weighted_median": cell.value,
                        "row_count": cell.row_count,
                        "family_count": cell.family_count,
                        "source_count": cell.source_count,
                        "source_systems": list(cell.source_systems),
                    }
                )
            levels.append({"name": name, "columns": list(columns), "cells": cells})
        return {
            "compatibility_partition": self.compatibility_partition,
            "fit_row_count": self.fit_row_count,
            "fit_family_count": self.fit_family_count,
            "fit_leakage_group_count": self.fit_leakage_group_count,
            "fit_source_count": self.fit_source_count,
            "source_mass": self.source_mass,
            "source_artifact_sha256s": self.source_artifact_sha256s,
            "source_lineage": self.source_lineage,
            "known_units": sorted(self.known_units),
            "lookup_levels": levels,
        }

    @classmethod
    def from_artifact(cls, payload: Mapping[str, Any]) -> "PricingPartitionHead":
        head = cls(str(payload["compatibility_partition"]))
        head.fit_row_count = int(payload["fit_row_count"])
        head.fit_family_count = int(payload["fit_family_count"])
        head.fit_leakage_group_count = int(
            payload.get("fit_leakage_group_count", payload["fit_family_count"])
        )
        head.fit_source_count = int(payload["fit_source_count"])
        head.source_mass = {
            str(key): float(value) for key, value in dict(payload["source_mass"]).items()
        }
        head.source_artifact_sha256s = {
            str(key): [str(item) for item in value]
            for key, value in dict(payload["source_artifact_sha256s"]).items()
        }
        head.source_lineage = {
            str(source): {
                str(label): [str(item) for item in values]
                for label, values in dict(lineage).items()
            }
            for source, lineage in dict(payload.get("source_lineage", {})).items()
        }
        head.known_units = {str(value) for value in payload["known_units"]}
        tables: list[
            tuple[str, tuple[str, ...], dict[tuple[str, ...], CellEstimate]]
        ] = []
        for level in payload["lookup_levels"]:
            columns = tuple(str(value) for value in level["columns"])
            table: dict[tuple[str, ...], CellEstimate] = {}
            for raw_cell in level["cells"]:
                raw_key = raw_cell["key"]
                key = tuple(str(raw_key[column]) for column in columns)
                source_systems = tuple(
                    sorted(str(value) for value in raw_cell.get("source_systems", []))
                )
                source_count = int(raw_cell["source_count"])
                if len(source_systems) != source_count:
                    raise UnifiedPricingSafetyError(
                        "lookup-cell source lineage does not match source_count"
                    )
                table[key] = CellEstimate(
                    value=float(raw_cell["weighted_median"]),
                    row_count=int(raw_cell["row_count"]),
                    family_count=int(raw_cell["family_count"]),
                    source_count=source_count,
                    source_systems=source_systems,
                )
            tables.append((str(level["name"]), columns, table))
        head.tables = tables
        return head


class UnitCategoryMedianBaseline(PricingPartitionHead):
    """Train-only category/unit median with a namespace/unit fallback."""

    hierarchy_levels = BASELINE_LEVELS


class UnifiedPricingEstimator:
    """One estimator interface with compatibility-preserving internal heads."""

    def __init__(
        self,
        *,
        min_fit_rows: int = DEFAULT_MIN_FIT_ROWS,
        min_fit_leakage_groups: int = DEFAULT_MIN_FIT_LEAKAGE_GROUPS,
    ) -> None:
        if min_fit_rows < 1 or min_fit_leakage_groups < 1:
            raise ValueError("minimum fit support must be positive")
        self.min_fit_rows = int(min_fit_rows)
        self.min_fit_leakage_groups = int(min_fit_leakage_groups)
        self.heads: dict[str, PricingPartitionHead] = {}
        self.head_status: dict[str, dict[str, object]] = {}

    def fit_admitted(self, admitted: pd.DataFrame) -> "UnifiedPricingEstimator":
        """Fit every compatibility partition with adequate governed support."""

        if admitted.empty:
            raise UnifiedPricingSafetyError("no canonical evidence rows were admitted")
        self.heads = {}
        self.head_status = {}
        for partition, group in admitted.groupby("compatibility_partition", sort=True):
            name = str(partition)
            rows = int(len(group))
            families = int(group["evidence_family_id"].nunique())
            leakage_groups = int(group["leakage_group_id"].nunique())
            sources = int(group["source_system"].nunique())
            supervised_rows = int(group["estimator_use"].eq("supervised_target").sum())
            prior_rows = int(group["estimator_use"].eq("prior_anchor").sum())
            calibration_rows = int(group["estimator_use"].eq("calibration_target").sum())
            status: dict[str, object] = {
                "row_count": rows,
                "family_count": families,
                "leakage_group_count": leakage_groups,
                "source_count": sources,
                "supervised_rows": supervised_rows,
                "prior_anchor_rows": prior_rows,
                "calibration_rows": calibration_rows,
            }
            if (
                rows < self.min_fit_rows
                or leakage_groups < self.min_fit_leakage_groups
            ):
                status["status"] = "insufficient_support"
                status["reason"] = (
                    f"requires at least {self.min_fit_rows} rows and "
                    f"{self.min_fit_leakage_groups} independent leakage groups"
                )
            else:
                head = PricingPartitionHead(name).fit(group)
                self.heads[name] = head
                if supervised_rows:
                    status["status"] = "trained"
                elif calibration_rows:
                    status["status"] = "trained_calibration_only"
                else:
                    status["status"] = "trained_prior_only"
                status["source_mass"] = head.source_mass
            self.head_status[name] = status
        if not self.heads:
            raise UnifiedPricingSafetyError(
                "no compatibility partition met the minimum fit support"
            )
        return self

    def predict(self, requests: pd.DataFrame) -> pd.DataFrame:
        """Predict through the requested target partition or explicitly abstain."""

        required = {"compatibility_partition", "target_kind", "normalized_unit"}
        missing = required.difference(requests.columns)
        if missing:
            raise UnifiedPricingSafetyError(f"prediction requests missing columns: {sorted(missing)}")
        requests = _add_request_model_keys(requests)
        result = pd.DataFrame(
            {
                "prediction": np.nan,
                "fallback_level": "abstain",
                "support_count": 0,
                "family_count": 0,
                "source_count": 0,
                "abstention_reason": "unknown_compatibility_partition",
            },
            index=requests.index,
        )
        result["source_systems"] = [[] for _ in range(len(result))]
        partitions = requests["compatibility_partition"].astype("string").str.casefold()
        for partition, head in self.heads.items():
            mask = partitions.eq(partition)
            if mask.any():
                predicted = head.predict(requests.loc[mask])
                result.loc[mask, predicted.columns] = predicted
        return result

    def to_artifact(self, *, evidence_frame_sha256: str) -> dict[str, object]:
        return {
            "schema_version": MODEL_ARTIFACT_VERSION,
            "canonical_evidence_contract_version": CANONICAL_EVIDENCE_CONTRACT_VERSION,
            "model_version": UNIFIED_MODEL_VERSION,
            "weighting_policy_version": WEIGHTING_POLICY_VERSION,
            "split_policy_version": SPLIT_POLICY_VERSION,
            "fit_support_policy": {
                "version": FIT_SUPPORT_POLICY_VERSION,
                "minimum_rows": self.min_fit_rows,
                "minimum_independent_leakage_groups": (
                    self.min_fit_leakage_groups
                ),
            },
            "evidence_frame_sha256": evidence_frame_sha256,
            "prediction_features": sorted(
                {
                    column
                    for _, columns in CREW_RATE_HIERARCHY_LEVELS
                    for column in columns
                }
            ),
            "head_prediction_features": {
                partition: sorted(
                    {
                        column
                        for _, columns in (
                            CREW_RATE_HIERARCHY_LEVELS
                            if partition == "crew_hourly_rate"
                            else HIERARCHY_LEVELS
                        )
                        for column in columns
                    }
                )
                for partition in sorted(PARTITION_TARGET_KINDS)
            },
            "excluded_prediction_features": [
                "source_system",
                "source_role",
                "authority",
                "country",
                "state",
                "county",
                "zip_code",
                "metro_area",
                "region_id",
                "geography_precision",
            ],
            "source_identity_role": (
                "weighting_provenance_scope_namespace_firewall_and_segment_diagnostics; "
                "not_an_unconstrained_prediction_feature"
            ),
            "scope_identity_role": (
                "approved_canonical_scope_key_else_source_namespaced_scope_key; "
                "raw_scope_labels_never_pool_cross_namespace"
            ),
            "head_status": self.head_status,
            "heads": {
                partition: self.heads[partition].to_artifact()
                for partition in sorted(self.heads)
            },
        }

    @classmethod
    def from_artifact(cls, payload: Mapping[str, Any]) -> "UnifiedPricingEstimator":
        if payload.get("schema_version") != MODEL_ARTIFACT_VERSION:
            raise UnifiedPricingSafetyError("unsupported unified estimator artifact schema")
        if payload.get("model_version") != UNIFIED_MODEL_VERSION:
            raise UnifiedPricingSafetyError("unsupported unified estimator model version")
        fit_support = payload.get("fit_support_policy")
        if not isinstance(fit_support, Mapping) or fit_support.get(
            "version"
        ) != FIT_SUPPORT_POLICY_VERSION:
            raise UnifiedPricingSafetyError(
                "unsupported or missing fit-support policy"
            )
        try:
            estimator = cls(
                min_fit_rows=int(fit_support["minimum_rows"]),
                min_fit_leakage_groups=int(
                    fit_support["minimum_independent_leakage_groups"]
                ),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise UnifiedPricingSafetyError(
                "model artifact has invalid fit-support controls"
            ) from exc
        estimator.head_status = {
            str(key): dict(value) for key, value in dict(payload["head_status"]).items()
        }
        estimator.heads = {
            str(key): PricingPartitionHead.from_artifact(value)
            for key, value in dict(payload["heads"]).items()
        }
        return estimator


def regression_metrics(
    actual: Iterable[float],
    predicted: Iterable[float],
    *,
    weights: Iterable[float],
) -> dict[str, float | int]:
    """Compute the governed point-error metric set."""

    y = np.asarray(list(actual), dtype=float)
    p = np.asarray(list(predicted), dtype=float)
    w = np.asarray(list(weights), dtype=float)
    if len(y) == 0 or len(y) != len(p) or len(y) != len(w):
        raise ValueError("actual, predicted, and weights must be equal-length nonempty arrays")
    if not np.isfinite(y).all() or not np.isfinite(p).all():
        raise ValueError("metrics require finite actual and predicted values")
    if not np.isfinite(w).all() or np.any(w <= 0) or w.sum() <= 0:
        raise ValueError("metric weights must be finite and positive")
    signed_error = p - y
    error = np.abs(signed_error)
    return {
        "n": int(len(y)),
        "mae": float(error.mean()),
        "median_absolute_error": float(np.median(error)),
        "weighted_mae": float(np.average(error, weights=w)),
        "rmse": float(np.sqrt(np.mean(np.square(signed_error)))),
        "weighted_rmse": float(
            np.sqrt(np.average(np.square(signed_error), weights=w))
        ),
        "mean_error": float(signed_error.mean()),
        "weighted_mean_error": float(np.average(signed_error, weights=w)),
        "underestimation_rate": float(np.mean(p < y)),
        "p90_absolute_error": float(np.quantile(error, 0.90)),
        "p95_absolute_error": float(np.quantile(error, 0.95)),
        "p99_absolute_error": float(np.quantile(error, 0.99)),
        "max_absolute_error": float(error.max()),
    }


def _segmented_metrics(
    frame: pd.DataFrame,
    *,
    actual: pd.Series,
    predicted: pd.Series,
    weights: pd.Series,
) -> dict[str, dict[str, dict[str, float | int]]]:
    working = frame.copy()
    working["__actual"] = np.asarray(actual, dtype=float)
    working["__predicted"] = np.asarray(predicted, dtype=float)
    working["__weight"] = np.asarray(weights, dtype=float)
    working["cost_range"] = pd.cut(
        working["__actual"],
        bins=[-np.inf, 50, 250, 1000, 5000, np.inf],
        labels=["<=50", "50-250", "250-1000", "1000-5000", ">5000"],
        right=True,
    ).astype("string")
    dimensions = (
        "source_system",
        "source_role",
        "financial_stage",
        "target_kind",
        "scope_id",
        "governed_scope_key",
        "governed_namespace_key",
        "work_action",
        "normalized_unit",
        "cost_range",
    )
    result: dict[str, dict[str, dict[str, float | int]]] = {}
    for dimension in dimensions:
        labels = working[dimension].astype("string").fillna("<missing>")
        result[dimension] = {}
        for label in sorted(labels.unique().tolist()):
            mask = labels.eq(label).to_numpy()
            result[dimension][str(label)] = regression_metrics(
                working.loc[mask, "__actual"],
                working.loc[mask, "__predicted"],
                weights=working.loc[mask, "__weight"],
            )
    return result


def _relative_improvement(candidate: float, baseline: float) -> float | None:
    if baseline <= 0:
        return None
    return (baseline - candidate) / baseline


def _segment_comparison_summary(
    frame: pd.DataFrame,
    *,
    actual: pd.Series,
    predicted: pd.Series,
    baseline_predicted: pd.Series,
    weights: pd.Series,
) -> dict[str, dict[str, object]]:
    """Compare hierarchy and baseline stability on materially supported segments."""

    working = frame.copy()
    working["__actual"] = np.asarray(actual, dtype=float)
    working["__predicted"] = np.asarray(predicted, dtype=float)
    working["__baseline_predicted"] = np.asarray(baseline_predicted, dtype=float)
    working["__weight"] = np.asarray(weights, dtype=float)
    working["cost_range"] = pd.cut(
        working["__actual"],
        bins=[-np.inf, 50, 250, 1000, 5000, np.inf],
        labels=["<=50", "50-250", "250-1000", "1000-5000", ">5000"],
        right=True,
    ).astype("string")
    dimensions = (
        "source_system",
        "governed_namespace_key",
        "governed_scope_key",
        "work_action",
        "normalized_unit",
        "cost_range",
    )
    result: dict[str, dict[str, object]] = {}
    for dimension in dimensions:
        labels = working[dimension].astype("string").fillna("<missing>")
        segments: list[dict[str, object]] = []
        for label in sorted(labels.unique().tolist()):
            mask = labels.eq(label).to_numpy()
            count = int(mask.sum())
            metrics = regression_metrics(
                working.loc[mask, "__actual"],
                working.loc[mask, "__predicted"],
                weights=working.loc[mask, "__weight"],
            )
            baseline_metrics = regression_metrics(
                working.loc[mask, "__actual"],
                working.loc[mask, "__baseline_predicted"],
                weights=working.loc[mask, "__weight"],
            )
            improvement = _relative_improvement(
                float(metrics["mae"]), float(baseline_metrics["mae"])
            )
            segments.append(
                {
                    "segment": str(label),
                    "n": count,
                    "mae": float(metrics["mae"]),
                    "baseline_mae": float(baseline_metrics["mae"]),
                    "mae_relative_improvement": improvement,
                    "underestimation_rate": float(metrics["underestimation_rate"]),
                }
            )
        supported = [
            segment
            for segment in segments
            if int(segment["n"]) >= IMPORTANT_SEGMENT_MIN_ROWS
        ]
        improvements = [
            float(segment["mae_relative_improvement"])
            for segment in supported
            if segment["mae_relative_improvement"] is not None
        ]
        worst = sorted(
            supported,
            key=lambda segment: (
                float(segment["mae_relative_improvement"])
                if segment["mae_relative_improvement"] is not None
                else math.inf,
                str(segment["segment"]),
            ),
        )[:5]
        result[dimension] = {
            "segment_count": int(len(segments)),
            "important_segment_min_rows": IMPORTANT_SEGMENT_MIN_ROWS,
            "important_segment_count": int(len(supported)),
            "important_segments_improved": int(sum(value > 0 for value in improvements)),
            "important_segments_worsened": int(sum(value < 0 for value in improvements)),
            "important_segments_tied": int(sum(value == 0 for value in improvements)),
            "important_segment_improvement_rate": (
                float(sum(value > 0 for value in improvements) / len(improvements))
                if improvements
                else None
            ),
            "worst_important_segments": worst,
        }
    return result


def _head_support_audit(
    head_rows: pd.DataFrame,
    *,
    all_admitted: pd.DataFrame,
) -> dict[str, object]:
    """Summarize independent support, grain, provenance, and repeated derivatives."""

    if head_rows.empty:
        return {
            "admitted_rows": 0,
            "independent_evidence_families": 0,
            "independent_leakage_groups": 0,
            "unique_source_records": 0,
            "source_count": 0,
            "sources": {},
            "dominant_source_by_rows": None,
            "dominant_source_row_share": None,
            "dominant_source_by_families": None,
            "dominant_source_family_share": None,
            "scope_count": 0,
            "canonical_scope_count": 0,
            "category_count": 0,
            "action_count": 0,
            "unit_count": 0,
            "namespace_count": 0,
            "units": [],
            "actions": [],
            "financial_stages": [],
            "source_roles": [],
            "within_head_repeated_source_record_groups": 0,
            "within_head_repeated_source_record_extra_rows": 0,
            "max_rows_per_source_record": 0,
            "weighting_families_with_repeated_rows": 0,
            "source_records_also_represented_in_other_heads": 0,
            "cross_head_derivative_source_record_share": None,
            "other_partitions_sharing_source_records": [],
        }

    row_count = int(len(head_rows))
    family_count = int(head_rows["evidence_family_id"].nunique())
    source_support: dict[str, dict[str, float | int]] = {}
    for source, group in head_rows.groupby("source_system", sort=True):
        source_family_count = int(group["evidence_family_id"].nunique())
        source_support[str(source)] = {
            "rows": int(len(group)),
            "row_share": float(len(group) / row_count),
            "evidence_families": source_family_count,
            "family_share": float(source_family_count / family_count),
            "leakage_groups": int(group["leakage_group_id"].nunique()),
            "source_records": int(group["source_record_id"].nunique()),
        }
    dominant_rows = max(
        source_support,
        key=lambda source: (float(source_support[source]["row_share"]), source),
    )
    dominant_families = max(
        source_support,
        key=lambda source: (float(source_support[source]["family_share"]), source),
    )
    record_sizes = head_rows.groupby("source_record_id", dropna=False).size()
    family_sizes = head_rows.groupby("evidence_family_id", dropna=False).size()
    all_identities = all_admitted.assign(
        __source_identity=(
            all_admitted["source_system"].astype(str)
            + "\x1f"
            + all_admitted["source_record_id"].astype(str)
        )
    )
    head_identities = set(
        head_rows["source_system"].astype(str)
        + "\x1f"
        + head_rows["source_record_id"].astype(str)
    )
    cross_head_counts = all_identities.groupby("__source_identity")[
        "compatibility_partition"
    ].nunique()
    cross_head_identities = set(cross_head_counts.loc[cross_head_counts.gt(1)].index)
    shared_identities = head_identities.intersection(cross_head_identities)
    other_partitions = sorted(
        {
            str(partition)
            for partition in all_identities.loc[
                all_identities["__source_identity"].isin(shared_identities),
                "compatibility_partition",
            ]
            if str(partition) != str(head_rows["compatibility_partition"].iloc[0])
        }
    )

    def populated_count(column: str) -> int:
        values = head_rows[column].map(_text)
        return int(values.loc[values.ne("")].nunique())

    def populated_values(column: str) -> list[str]:
        return sorted({_text(value) for value in head_rows[column] if _text(value)})

    return {
        "admitted_rows": row_count,
        "independent_evidence_families": family_count,
        "independent_leakage_groups": int(head_rows["leakage_group_id"].nunique()),
        "unique_source_records": int(head_rows["source_record_id"].nunique()),
        "source_count": int(len(source_support)),
        "sources": source_support,
        "dominant_source_by_rows": dominant_rows,
        "dominant_source_row_share": float(source_support[dominant_rows]["row_share"]),
        "dominant_source_by_families": dominant_families,
        "dominant_source_family_share": float(
            source_support[dominant_families]["family_share"]
        ),
        "scope_count": populated_count("governed_scope_key"),
        "canonical_scope_count": populated_count("canonical_scope_key"),
        "category_count": populated_count("governed_category_key"),
        "action_count": populated_count("work_action"),
        "unit_count": populated_count("normalized_unit"),
        "namespace_count": populated_count("governed_namespace_key"),
        "units": populated_values("normalized_unit"),
        "actions": populated_values("work_action"),
        "financial_stages": populated_values("financial_stage"),
        "source_roles": populated_values("source_role"),
        "within_head_repeated_source_record_groups": int(record_sizes.gt(1).sum()),
        "within_head_repeated_source_record_extra_rows": int(
            (record_sizes.loc[record_sizes.gt(1)] - 1).sum()
        ),
        "max_rows_per_source_record": int(record_sizes.max()),
        "weighting_families_with_repeated_rows": int(family_sizes.gt(1).sum()),
        "source_records_also_represented_in_other_heads": int(
            len(shared_identities)
        ),
        "cross_head_derivative_source_record_share": float(
            len(shared_identities) / len(head_identities)
        ),
        "other_partitions_sharing_source_records": other_partitions,
    }


def _head_split_audit(head_rows: pd.DataFrame) -> dict[str, object]:
    if head_rows.empty:
        return {
            "leakage_group_partition_overlap_count": 0,
            "source_record_partition_overlap_count": 0,
            "evidence_record_partition_overlap_count": 0,
            "status": "not_applicable_no_admitted_rows",
        }
    leakage_overlap = int(
        head_rows.groupby("leakage_group_id")["model_partition"].nunique().gt(1).sum()
    )
    source_record_overlap = int(
        head_rows.groupby("source_record_id")["model_partition"].nunique().gt(1).sum()
    )
    evidence_record_overlap = int(
        head_rows.groupby("evidence_record_id")["model_partition"].nunique().gt(1).sum()
    )
    if leakage_overlap or source_record_overlap or evidence_record_overlap:
        raise UnifiedPricingSafetyError(
            "head-level leakage audit found an identity crossing train/evaluation"
        )
    return {
        "leakage_group_partition_overlap_count": leakage_overlap,
        "source_record_partition_overlap_count": source_record_overlap,
        "evidence_record_partition_overlap_count": evidence_record_overlap,
        "status": "passed",
    }


def _fitted_cell_dominance(head: PricingPartitionHead | None) -> dict[str, object]:
    if head is None:
        return {
            "total_lookup_cells": 0,
            "single_source_lookup_cells": 0,
            "single_source_lookup_cell_rate": None,
            "multi_source_lookup_cells": 0,
            "most_specific_level": None,
        }
    level_summaries: list[dict[str, object]] = []
    total = 0
    single = 0
    for name, _, table in head.tables:
        cells = list(table.values())
        level_single = int(sum(cell.source_count == 1 for cell in cells))
        total += len(cells)
        single += level_single
        level_summaries.append(
            {
                "level": name,
                "cell_count": int(len(cells)),
                "single_source_cell_count": level_single,
                "multi_source_cell_count": int(len(cells) - level_single),
                "single_source_cell_rate": (
                    float(level_single / len(cells)) if cells else None
                ),
            }
        )
    return {
        "total_lookup_cells": int(total),
        "single_source_lookup_cells": int(single),
        "single_source_lookup_cell_rate": float(single / total) if total else None,
        "multi_source_lookup_cells": int(total - single),
        "most_specific_level": level_summaries[0] if level_summaries else None,
        "levels": level_summaries,
    }


def _reason_counts(dispositions: pd.DataFrame) -> dict[str, int]:
    counts: dict[str, int] = {}
    excluded = dispositions.loc[dispositions["governed_disposition"].eq("excluded")]
    for raw in excluded["governed_reason_codes"]:
        for reason in str(raw).split(";"):
            if reason:
                counts[reason] = counts.get(reason, 0) + 1
    return {key: counts[key] for key in sorted(counts)}


def _head_readiness_classification(
    partition: str,
    evaluation: Mapping[str, object],
) -> dict[str, object]:
    """Classify one head without conflating internal evidence with production proof."""

    status = str(evaluation.get("status", "unknown"))
    support = dict(evaluation.get("support", {}))
    split_audit = dict(evaluation.get("split_integrity", {}))
    use_counts = dict(evaluation.get("training_estimator_use_counts", {}))
    base: dict[str, object] = {
        "compatibility_partition": partition,
        "policy_version": HEAD_READINESS_POLICY_VERSION,
        "head_role": HEAD_ROLES[partition],
        "production_promotion_eligible": False,
        "production_blockers": [
            "no_geographic_validation_in_this_evaluation",
            "no_prospective_parity_or_rollback_evidence",
            "no_recorded_human_production_promotion_decision",
        ],
    }
    source_roles = set(str(value) for value in support.get("source_roles", []))
    contains_final_paid_truth = any("final_paid" in role.casefold() for role in source_roles)
    base["contains_final_paid_rehab_outcome_truth"] = contains_final_paid_truth
    if not contains_final_paid_truth:
        cast_blockers = list(base["production_blockers"])
        cast_blockers.append("no_final_paid_rehab_outcome_truth")
        base["production_blockers"] = cast_blockers

    if status == "no_admitted_evidence":
        return {
            **base,
            "classification": "diagnostic",
            "internal_candidate_eligible": False,
            "reason_codes": ["no_admitted_evidence"],
        }
    if status == "no_supervised_evaluation_truth" and set(use_counts) == {
        "prior_anchor"
    }:
        return {
            **base,
            "classification": "prior_only",
            "internal_candidate_eligible": False,
            "reason_codes": ["prior_only_head", "prior_anchor_not_outcome_truth"],
        }
    if status == "no_supervised_evaluation_truth" and set(use_counts) == {
        "calibration_target"
    }:
        return {
            **base,
            "classification": "diagnostic",
            "internal_candidate_eligible": False,
            "reason_codes": [
                "calibration_only_head",
                "system_allowance_not_observed_outcome_truth",
            ],
        }
    if status != "evaluated":
        return {
            **base,
            "classification": "diagnostic",
            "internal_candidate_eligible": False,
            "reason_codes": [
                (
                    "insufficient_independent_leakage_group_support"
                    if status == "insufficient_training_support"
                    else "no_valid_supervised_holdout"
                )
            ],
        }

    comparison = dict(evaluation.get("comparison", {}))
    metrics = dict(evaluation.get("metrics", {}))
    baseline_metrics = dict(evaluation.get("baseline_metrics", {}))
    hard_failures: list[str] = []
    support_failures: list[str] = []

    mae_gain = comparison.get("mae_relative_improvement")
    weighted_gain = comparison.get("weighted_mae_relative_improvement")
    if not isinstance(mae_gain, (int, float)) or float(mae_gain) <= 0:
        hard_failures.append("mae_does_not_beat_train_only_baseline")
    if not isinstance(weighted_gain, (int, float)) or float(weighted_gain) <= 0:
        hard_failures.append("weighted_mae_does_not_beat_train_only_baseline")
    for metric_name in ("p90_absolute_error", "p95_absolute_error"):
        candidate = metrics.get(metric_name)
        baseline = baseline_metrics.get(metric_name)
        if (
            not isinstance(candidate, (int, float))
            or not isinstance(baseline, (int, float))
            or float(candidate) > float(baseline)
        ):
            hard_failures.append(f"{metric_name}_worse_than_train_only_baseline")
    underestimation = metrics.get("underestimation_rate")
    if (
        not isinstance(underestimation, (int, float))
        or float(underestimation) > MAX_ELIGIBLE_UNDERESTIMATION_RATE
    ):
        hard_failures.append("underestimation_rate_exceeds_internal_candidate_limit")

    if int(evaluation.get("training_families", 0)) < MIN_ELIGIBLE_TRAINING_FAMILIES:
        support_failures.append("insufficient_training_families_for_eligibility")
    if int(evaluation.get("evaluation_truth_families", 0)) < MIN_ELIGIBLE_HOLDOUT_FAMILIES:
        support_failures.append("insufficient_holdout_families_for_eligibility")
    if (
        int(evaluation.get("evaluation_truth_leakage_groups", 0))
        < MIN_ELIGIBLE_HOLDOUT_LEAKAGE_GROUPS
    ):
        support_failures.append("insufficient_holdout_leakage_groups_for_eligibility")
    coverage = evaluation.get("identical_holdout_comparison_coverage")
    if not isinstance(coverage, (int, float)) or float(coverage) < MIN_IDENTICAL_HOLDOUT_COVERAGE:
        support_failures.append("insufficient_identical_holdout_comparison_coverage")
    if int(split_audit.get("leakage_group_partition_overlap_count", 0)):
        hard_failures.append("leakage_group_partition_overlap")

    scope_stability = dict(
        dict(evaluation.get("segment_comparison_summary", {})).get(
            "governed_scope_key", {}
        )
    )
    severely_worse_scopes = [
        item
        for item in scope_stability.get("worst_important_segments", [])
        if isinstance(item.get("mae_relative_improvement"), (int, float))
        and float(item["mae_relative_improvement"])
        < -MAX_IMPORTANT_SCOPE_RELATIVE_MAE_REGRESSION
    ]
    if severely_worse_scopes:
        hard_failures.append("severe_mae_regression_on_important_scope")

    diagnostics = []
    if int(support.get("source_count", 0)) <= 1:
        diagnostics.append("single_source_head")
    if float(support.get("dominant_source_family_share") or 0.0) >= 0.95:
        diagnostics.append("dominant_source_supplies_at_least_95_percent_of_families")
    if int(support.get("within_head_repeated_source_record_extra_rows", 0)):
        diagnostics.append("repeated_source_record_derivatives_present")

    if hard_failures:
        classification = "rejected"
        eligible = False
        reasons = hard_failures + support_failures + diagnostics
    elif support_failures:
        classification = "diagnostic"
        eligible = False
        reasons = support_failures + diagnostics
    else:
        classification = "eligible"
        eligible = True
        reasons = [
            "beats_train_only_baseline_on_mae_weighted_mae_and_tail_metrics",
            "adequate_internal_grouped_holdout_support",
            *diagnostics,
            "internal_candidate_only_not_a_production_or_accuracy_claim",
        ]
    return {
        **base,
        "classification": classification,
        "internal_candidate_eligible": eligible,
        "reason_codes": list(dict.fromkeys(reasons)),
        "mae_relative_improvement": mae_gain,
        "weighted_mae_relative_improvement": weighted_gain,
    }


def _head_promotion_decision(
    partition: str,
    evaluation: Mapping[str, object],
) -> dict[str, object]:
    """Preserve the serving-facing decision while binding it to readiness."""

    readiness = dict(evaluation["readiness"])
    classification = str(readiness["classification"])
    status = str(evaluation.get("status", "unknown"))
    decision = "internal_candidate" if classification == "eligible" else "not_promoted"
    if status == "evaluated":
        return {
            "compatibility_partition": partition,
            "decision": decision,
            "basis": "head_readiness_policy_and_identical_grouped_holdout",
            "classification": classification,
            "reason_codes": list(readiness["reason_codes"]),
            "mae_relative_improvement": readiness.get("mae_relative_improvement"),
            "weighted_mae_relative_improvement": readiness.get(
                "weighted_mae_relative_improvement"
            ),
        }
    return {
        "compatibility_partition": partition,
        "decision": "not_promoted",
        "basis": status,
        "classification": classification,
        "reason_codes": list(readiness["reason_codes"]),
    }


@dataclass(frozen=True)
class UnifiedTrainingResult:
    estimator: UnifiedPricingEstimator
    model_artifact: dict[str, object]
    evaluation_artifact: dict[str, object]
    admitted: pd.DataFrame
    dispositions: pd.DataFrame


def build_release_training_controls(
    *,
    evaluation_fraction: float = DEFAULT_EVALUATION_FRACTION,
    min_fit_rows: int = DEFAULT_MIN_FIT_ROWS,
    min_fit_leakage_groups: int = DEFAULT_MIN_FIT_LEAKAGE_GROUPS,
) -> dict[str, Any]:
    """Return the validated controls for the governed release-training lane."""

    return governed_training_controls(
        evaluation_fraction=evaluation_fraction,
        min_fit_rows=min_fit_rows,
        min_fit_leakage_groups=min_fit_leakage_groups,
        evidence_use_source_mass=EVIDENCE_USE_SOURCE_MASS,
        weighting_policy_version=WEIGHTING_POLICY_VERSION,
        split_policy_version=SPLIT_POLICY_VERSION,
        evaluation_policy_version=EVALUATION_POLICY_VERSION,
        head_readiness_policy_version=HEAD_READINESS_POLICY_VERSION,
        minimum_training_families=MIN_ELIGIBLE_TRAINING_FAMILIES,
        minimum_holdout_families=MIN_ELIGIBLE_HOLDOUT_FAMILIES,
        minimum_holdout_leakage_groups=(
            MIN_ELIGIBLE_HOLDOUT_LEAKAGE_GROUPS
        ),
        minimum_identical_holdout_coverage=MIN_IDENTICAL_HOLDOUT_COVERAGE,
        maximum_underestimation_rate=MAX_ELIGIBLE_UNDERESTIMATION_RATE,
        important_segment_minimum_rows=IMPORTANT_SEGMENT_MIN_ROWS,
        maximum_important_scope_relative_mae_regression=(
            MAX_IMPORTANT_SCOPE_RELATIVE_MAE_REGRESSION
        ),
        required_metric_direction=READINESS_REQUIRED_METRIC_DIRECTION,
    )


def train_and_evaluate_unified_estimator(
    frame: pd.DataFrame,
    *,
    evaluation_fraction: float = DEFAULT_EVALUATION_FRACTION,
    evidence_frame_sha256: str | None = None,
    min_fit_rows: int = DEFAULT_MIN_FIT_ROWS,
    min_fit_leakage_groups: int = DEFAULT_MIN_FIT_LEAKAGE_GROUPS,
) -> UnifiedTrainingResult:
    """Fit and evaluate the estimator under the closed release control surface."""

    training_controls = build_release_training_controls(
        evaluation_fraction=evaluation_fraction,
        min_fit_rows=min_fit_rows,
        min_fit_leakage_groups=min_fit_leakage_groups,
    )

    admission = govern_canonical_evidence(frame)
    if admission.admitted.empty:
        raise UnifiedPricingSafetyError("no canonical evidence rows passed estimator governance")
    admitted = assign_leakage_safe_partitions(
        admission.admitted, evaluation_fraction=evaluation_fraction
    )
    fingerprint = evidence_frame_sha256 or stable_frame_sha256(frame)

    final_estimator = UnifiedPricingEstimator(
        min_fit_rows=min_fit_rows,
        min_fit_leakage_groups=min_fit_leakage_groups,
    ).fit_admitted(admitted)
    model_artifact = final_estimator.to_artifact(evidence_frame_sha256=fingerprint)
    model_artifact["training_governance_controls"] = training_controls

    evaluations: dict[str, dict[str, object]] = {}
    for partition_name in sorted(PARTITION_TARGET_KINDS):
        head_rows = admitted.loc[
            admitted["compatibility_partition"].astype(str).eq(partition_name)
        ].copy()
        training = head_rows.loc[head_rows["model_partition"].eq("training")].copy()
        truth = head_rows.loc[
            head_rows["model_partition"].eq("evaluation")
            & head_rows["evaluation_eligible"]
            & head_rows["estimator_use"].eq("supervised_target")
        ].copy()
        entry: dict[str, object] = {
            "training_rows": int(len(training)),
            "training_families": int(training["evidence_family_id"].nunique()),
            "training_leakage_groups": int(training["leakage_group_id"].nunique()),
            "evaluation_truth_rows": int(len(truth)),
            "evaluation_truth_families": int(truth["evidence_family_id"].nunique()),
            "evaluation_truth_leakage_groups": int(
                truth["leakage_group_id"].nunique()
            ),
            "training_sources": sorted(training["source_system"].astype(str).unique().tolist()),
            "evaluation_sources": sorted(truth["source_system"].astype(str).unique().tolist()),
            "training_estimator_use_counts": {
                str(key): int(value)
                for key, value in training["estimator_use"]
                .value_counts()
                .sort_index()
                .items()
            },
            "support": _head_support_audit(
                head_rows,
                all_admitted=admitted,
            ),
            "split_integrity": _head_split_audit(head_rows),
            "fitted_cell_source_dominance": _fitted_cell_dominance(
                final_estimator.heads.get(partition_name)
            ),
            "valid_supervised_holdout": False,
        }
        if head_rows.empty:
            entry["status"] = "no_admitted_evidence"
        elif (
            len(training) < min_fit_rows
            or training["leakage_group_id"].nunique() < min_fit_leakage_groups
        ):
            entry["status"] = "insufficient_training_support"
        elif truth.empty:
            entry["status"] = "no_supervised_evaluation_truth"
        else:
            evaluation_head = PricingPartitionHead(partition_name).fit(training)
            predictions = evaluation_head.predict(truth)
            baseline_head = UnitCategoryMedianBaseline(partition_name).fit(training)
            baseline_predictions = baseline_head.predict(truth)
            predictable = predictions["prediction"].notna()
            baseline_predictable = baseline_predictions["prediction"].notna()
            comparable = predictable & baseline_predictable
            entry["prediction_coverage"] = float(predictable.mean())
            entry["baseline_prediction_coverage"] = float(baseline_predictable.mean())
            entry["identical_holdout_comparison_coverage"] = float(comparable.mean())
            entry["abstention_reason_counts"] = {
                str(key): int(value)
                for key, value in predictions.loc[~predictable, "abstention_reason"]
                .value_counts()
                .sort_index()
                .items()
            }
            entry["baseline_abstention_reason_counts"] = {
                str(key): int(value)
                for key, value in baseline_predictions.loc[
                    ~baseline_predictable, "abstention_reason"
                ]
                .value_counts()
                .sort_index()
                .items()
            }
            if not comparable.any():
                entry["status"] = "no_identically_scored_holdout_rows"
            else:
                scored = truth.loc[comparable].copy()
                scored_predictions = predictions.loc[comparable, "prediction"].astype(float)
                scored_baseline = baseline_predictions.loc[
                    comparable, "prediction"
                ].astype(float)
                evaluation_weights = source_family_credibility_weights(scored)
                actual = scored["target_value"].astype(float)
                hierarchy_metrics = regression_metrics(
                    actual,
                    scored_predictions,
                    weights=evaluation_weights,
                )
                baseline_metrics = regression_metrics(
                    actual,
                    scored_baseline,
                    weights=evaluation_weights,
                )
                baseline_mae = float(baseline_metrics["mae"])
                baseline_weighted_mae = float(baseline_metrics["weighted_mae"])
                entry["status"] = "evaluated"
                entry["metrics"] = hierarchy_metrics
                entry["baseline_metrics"] = baseline_metrics
                entry["comparison"] = {
                    "holdout_rows": int(comparable.sum()),
                    "identical_grouped_holdout": True,
                    "mae_relative_improvement": (
                        (baseline_mae - float(hierarchy_metrics["mae"])) / baseline_mae
                        if baseline_mae > 0
                        else None
                    ),
                    "weighted_mae_relative_improvement": (
                        (
                            baseline_weighted_mae
                            - float(hierarchy_metrics["weighted_mae"])
                        )
                        / baseline_weighted_mae
                        if baseline_weighted_mae > 0
                        else None
                    ),
                }
                entry["segmented_metrics"] = _segmented_metrics(
                    scored,
                    actual=actual,
                    predicted=scored_predictions,
                    weights=evaluation_weights,
                )
                entry["segment_comparison_summary"] = _segment_comparison_summary(
                    scored,
                    actual=actual,
                    predicted=scored_predictions,
                    baseline_predicted=scored_baseline,
                    weights=evaluation_weights,
                )
                entry["valid_supervised_holdout"] = True
                entry["fallback_level_counts"] = {
                    str(key): int(value)
                    for key, value in predictions.loc[comparable, "fallback_level"]
                    .value_counts()
                    .sort_index()
                    .items()
                }
                entry["baseline_fallback_level_counts"] = {
                    str(key): int(value)
                    for key, value in baseline_predictions.loc[
                        comparable, "fallback_level"
                    ]
                    .value_counts()
                    .sort_index()
                    .items()
                }
                entry["models"] = {
                    "unified_hierarchy": {
                        "metrics": hierarchy_metrics,
                        "prediction_coverage": float(predictable.mean()),
                    },
                    "train_only_unit_category_median_baseline": {
                        "metrics": baseline_metrics,
                        "prediction_coverage": float(baseline_predictable.mean()),
                    },
                }
                if partition_name in {
                    "historical_transaction_total",
                    "historical_line_item_total",
                }:
                    entry["external_historical_comparison"] = {
                        "name": "frozen_positive_billing_estimator",
                        "status": "not_directly_compared",
                        "reason": (
                            "external historical reference only; it does not use this "
                            "identical leakage-group split and target-head evaluation"
                        ),
                    }
        entry["readiness"] = _head_readiness_classification(
            partition_name, entry
        )
        entry["promotion_decision"] = _head_promotion_decision(
            partition_name, entry
        )
        evaluations[partition_name] = entry

    assert_no_family_leakage(admitted)
    source_overlap_audit = audit_source_split_overlap(
        admitted,
        all_sources=admission.dispositions["source_system"].astype(str).tolist(),
    )
    disposition_counts = {
        str(key): int(value)
        for key, value in admission.dispositions["governed_disposition"]
        .value_counts()
        .sort_index()
        .items()
    }
    source_dispositions = (
        admission.dispositions.groupby(
            ["source_system", "governed_disposition"], dropna=False
        )
        .size()
        .unstack(fill_value=0)
    )
    evaluation_artifact: dict[str, object] = {
        "schema_version": EVALUATION_ARTIFACT_VERSION,
        "canonical_evidence_contract_version": CANONICAL_EVIDENCE_CONTRACT_VERSION,
        "model_version": UNIFIED_MODEL_VERSION,
        "evaluation_policy_version": EVALUATION_POLICY_VERSION,
        "split_policy_version": SPLIT_POLICY_VERSION,
        "weighting_policy_version": WEIGHTING_POLICY_VERSION,
        "head_evaluation_report_version": HEAD_EVALUATION_REPORT_VERSION,
        "training_governance_controls": training_controls,
        "head_readiness_policy": {
            "version": HEAD_READINESS_POLICY_VERSION,
            "classifications": ["eligible", "diagnostic", "prior_only", "rejected"],
            "eligible_semantic": (
                "eligible only as an internal candidate after an identical grouped "
                "holdout; never an automatic production promotion"
            ),
            "minimum_training_families": MIN_ELIGIBLE_TRAINING_FAMILIES,
            "minimum_holdout_families": MIN_ELIGIBLE_HOLDOUT_FAMILIES,
            "minimum_holdout_leakage_groups": MIN_ELIGIBLE_HOLDOUT_LEAKAGE_GROUPS,
            "minimum_identical_holdout_coverage": MIN_IDENTICAL_HOLDOUT_COVERAGE,
            "maximum_underestimation_rate": MAX_ELIGIBLE_UNDERESTIMATION_RATE,
            "important_segment_min_rows": IMPORTANT_SEGMENT_MIN_ROWS,
            "maximum_important_scope_relative_mae_regression": (
                MAX_IMPORTANT_SCOPE_RELATIVE_MAE_REGRESSION
            ),
            "required_metric_direction": (
                READINESS_REQUIRED_METRIC_DIRECTION
            ),
            "production_promotion_is_automatic": False,
        },
        "evidence_frame_sha256": fingerprint,
        "input_row_count": int(len(frame)),
        "admitted_row_count": int(len(admitted)),
        "disposition_counts": disposition_counts,
        "disposition_ledger": {
            "schema_version": "unified-pricing-disposition-ledger.v1",
            "logical_sha256": disposition_ledger_logical_sha256(
                admission.dispositions
            ),
            "row_count": int(len(admission.dispositions)),
            "admitted_row_count": int(
                admission.dispositions["governed_disposition"].eq("admitted").sum()
            ),
        },
        "exclusion_reason_counts": _reason_counts(admission.dispositions),
        "source_disposition_counts": {
            str(source): {
                str(disposition): int(count)
                for disposition, count in row.items()
            }
            for source, row in source_dispositions.sort_index().iterrows()
        },
        "split": {
            "evaluation_fraction": evaluation_fraction,
            "row_counts": {
                str(key): int(value)
                for key, value in admitted["model_partition"]
                .value_counts()
                .sort_index()
                .items()
            },
            "leakage_group_counts": {
                str(key): int(value)
                for key, value in admitted.groupby("model_partition")[
                    "leakage_group_id"
                ]
                .nunique()
                .sort_index()
                .items()
            },
            "leakage_group_overlap_count": 0,
            "weighting_family_partition_overlap_count": int(
                sum(
                    int(audit["weighting_family_partition_overlap_count"])
                    for audit in source_overlap_audit.values()
                )
            ),
            "weighting_family_is_split_key": False,
            "source_overlap_audit": source_overlap_audit,
        },
        "heads": evaluations,
        "head_classification_counts": {
            classification: int(
                sum(
                    entry["readiness"]["classification"] == classification
                    for entry in evaluations.values()
                )
            )
            for classification in ("diagnostic", "eligible", "prior_only", "rejected")
        },
        "head_promotion_decisions": {
            partition: entry["promotion_decision"]
            for partition, entry in sorted(evaluations.items())
        },
        "controls": {
            "one_estimator_artifact": True,
            "target_aware_heads": True,
            "cross_partition_pooling": False,
            "unit_preserving_fallbacks_only": True,
            "source_volume_balancing": True,
            "prior_anchors_evaluated_as_truth": False,
            "calibration_targets_evaluated_as_outcomes": False,
            "synthetic_rows_admitted": 0,
            "evaluation_rows_used_in_holdout_fit": False,
            "final_fit_uses_all_admitted_after_evaluation": True,
            "geographic_features": [],
            "raw_source_metadata_unconstrained_prediction_features": [],
            "governed_namespace_key_role": (
                "scope_identity_compatibility_firewall_and_fallback"
            ),
        },
        "promotion_decision": (
            "internal_candidate_only; evidence-holdout diagnostics are not contractor-bid, "
            "final-paid, geographic, or production-accuracy claims"
        ),
    }
    return UnifiedTrainingResult(
        estimator=final_estimator,
        model_artifact=model_artifact,
        evaluation_artifact=evaluation_artifact,
        admitted=admitted,
        dispositions=admission.dispositions,
    )


def artifact_json(payload: Mapping[str, object]) -> str:
    """Render a deterministic, strict JSON artifact."""

    return json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"


HEAD_EVALUATION_SUMMARY_COLUMNS: tuple[str, ...] = (
    "report_version",
    "evidence_frame_sha256",
    "compatibility_partition",
    "target_kinds",
    "head_role",
    "status",
    "classification",
    "internal_candidate_eligible",
    "production_promotion_eligible",
    "admitted_rows",
    "independent_evidence_families",
    "independent_leakage_groups",
    "unique_source_records",
    "scope_count",
    "canonical_scope_count",
    "category_count",
    "action_count",
    "unit_count",
    "sources",
    "dominant_source_by_families",
    "dominant_source_family_share",
    "within_head_repeated_source_record_extra_rows",
    "source_records_also_represented_in_other_heads",
    "cross_head_derivative_source_record_share",
    "other_partitions_sharing_source_records",
    "single_source_lookup_cell_rate",
    "training_rows",
    "training_families",
    "evaluation_truth_rows",
    "evaluation_truth_families",
    "evaluation_truth_leakage_groups",
    "valid_supervised_holdout",
    "identical_holdout_comparison_coverage",
    "mae",
    "baseline_mae",
    "mae_relative_improvement",
    "weighted_mae",
    "baseline_weighted_mae",
    "weighted_mae_relative_improvement",
    "rmse",
    "underestimation_rate",
    "p90_absolute_error",
    "baseline_p90_absolute_error",
    "p95_absolute_error",
    "baseline_p95_absolute_error",
    "important_scope_count",
    "important_scopes_worsened",
    "reason_codes",
    "production_blockers",
)


def head_evaluation_summary_frame(
    evaluation_artifact: Mapping[str, object],
) -> pd.DataFrame:
    """Return one deterministic, aggregate row per governed target head."""

    rows: list[dict[str, object]] = []
    for partition, raw_entry in sorted(
        dict(evaluation_artifact["heads"]).items()
    ):
        entry = dict(raw_entry)
        support = dict(entry.get("support", {}))
        readiness = dict(entry.get("readiness", {}))
        metrics = dict(entry.get("metrics", {}))
        baseline = dict(entry.get("baseline_metrics", {}))
        comparison = dict(entry.get("comparison", {}))
        dominance = dict(entry.get("fitted_cell_source_dominance", {}))
        scope_stability = dict(
            dict(entry.get("segment_comparison_summary", {})).get(
                "governed_scope_key", {}
            )
        )
        rows.append(
            {
                "report_version": evaluation_artifact.get(
                    "head_evaluation_report_version", HEAD_EVALUATION_REPORT_VERSION
                ),
                "evidence_frame_sha256": evaluation_artifact.get(
                    "evidence_frame_sha256"
                ),
                "compatibility_partition": partition,
                "target_kinds": ";".join(sorted(PARTITION_TARGET_KINDS[partition])),
                "head_role": readiness.get("head_role", HEAD_ROLES[partition]),
                "status": entry.get("status"),
                "classification": readiness.get("classification"),
                "internal_candidate_eligible": readiness.get(
                    "internal_candidate_eligible", False
                ),
                "production_promotion_eligible": readiness.get(
                    "production_promotion_eligible", False
                ),
                "admitted_rows": support.get("admitted_rows", 0),
                "independent_evidence_families": support.get(
                    "independent_evidence_families", 0
                ),
                "independent_leakage_groups": support.get(
                    "independent_leakage_groups", 0
                ),
                "unique_source_records": support.get("unique_source_records", 0),
                "scope_count": support.get("scope_count", 0),
                "canonical_scope_count": support.get("canonical_scope_count", 0),
                "category_count": support.get("category_count", 0),
                "action_count": support.get("action_count", 0),
                "unit_count": support.get("unit_count", 0),
                "sources": ";".join(sorted(dict(support.get("sources", {})))),
                "dominant_source_by_families": support.get(
                    "dominant_source_by_families"
                ),
                "dominant_source_family_share": support.get(
                    "dominant_source_family_share"
                ),
                "within_head_repeated_source_record_extra_rows": support.get(
                    "within_head_repeated_source_record_extra_rows", 0
                ),
                "source_records_also_represented_in_other_heads": support.get(
                    "source_records_also_represented_in_other_heads", 0
                ),
                "cross_head_derivative_source_record_share": support.get(
                    "cross_head_derivative_source_record_share"
                ),
                "other_partitions_sharing_source_records": ";".join(
                    support.get("other_partitions_sharing_source_records", [])
                ),
                "single_source_lookup_cell_rate": dominance.get(
                    "single_source_lookup_cell_rate"
                ),
                "training_rows": entry.get("training_rows", 0),
                "training_families": entry.get("training_families", 0),
                "evaluation_truth_rows": entry.get("evaluation_truth_rows", 0),
                "evaluation_truth_families": entry.get(
                    "evaluation_truth_families", 0
                ),
                "evaluation_truth_leakage_groups": entry.get(
                    "evaluation_truth_leakage_groups", 0
                ),
                "valid_supervised_holdout": entry.get(
                    "valid_supervised_holdout", False
                ),
                "identical_holdout_comparison_coverage": entry.get(
                    "identical_holdout_comparison_coverage"
                ),
                "mae": metrics.get("mae"),
                "baseline_mae": baseline.get("mae"),
                "mae_relative_improvement": comparison.get(
                    "mae_relative_improvement"
                ),
                "weighted_mae": metrics.get("weighted_mae"),
                "baseline_weighted_mae": baseline.get("weighted_mae"),
                "weighted_mae_relative_improvement": comparison.get(
                    "weighted_mae_relative_improvement"
                ),
                "rmse": metrics.get("rmse"),
                "underestimation_rate": metrics.get("underestimation_rate"),
                "p90_absolute_error": metrics.get("p90_absolute_error"),
                "baseline_p90_absolute_error": baseline.get(
                    "p90_absolute_error"
                ),
                "p95_absolute_error": metrics.get("p95_absolute_error"),
                "baseline_p95_absolute_error": baseline.get(
                    "p95_absolute_error"
                ),
                "important_scope_count": scope_stability.get(
                    "important_segment_count", 0
                ),
                "important_scopes_worsened": scope_stability.get(
                    "important_segments_worsened", 0
                ),
                "reason_codes": ";".join(readiness.get("reason_codes", [])),
                "production_blockers": ";".join(
                    readiness.get("production_blockers", [])
                ),
            }
        )
    return pd.DataFrame(rows, columns=HEAD_EVALUATION_SUMMARY_COLUMNS)


def _report_number(value: object, *, percent: bool = False) -> str:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return "—"
    if not math.isfinite(float(value)):
        return "—"
    if percent:
        return f"{float(value) * 100:.1f}%"
    return f"{float(value):,.2f}"


def render_head_evaluation_markdown(
    evaluation_artifact: Mapping[str, object],
) -> str:
    """Render the aggregate governed head evaluation as reviewable Markdown."""

    summary = head_evaluation_summary_frame(evaluation_artifact)
    lines = [
        "# Unified Pricing Head Evaluation",
        "",
        f"Report version: `{evaluation_artifact.get('head_evaluation_report_version')}`  ",
        f"Evidence SHA-256: `{evaluation_artifact.get('evidence_frame_sha256')}`  ",
        f"Input rows: {int(evaluation_artifact.get('input_row_count', 0)):,}  ",
        f"Admitted rows: {int(evaluation_artifact.get('admitted_row_count', 0)):,}",
        "",
        (
            "This is an internal, leakage-group holdout evaluation. `eligible` means "
            "eligible only for internal-candidate use under this policy; it does not "
            "mean geographically validated, final-paid validated, or production promoted."
        ),
        "",
        "## Head summary",
        "",
        "| Head | Class | Families | Holdout families | MAE | Baseline MAE | MAE gain | Under | Production |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summary.to_dict(orient="records"):
        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{row['compatibility_partition']}`",
                    str(row["classification"]),
                    f"{int(row['independent_evidence_families']):,}",
                    f"{int(row['evaluation_truth_families']):,}",
                    _report_number(row["mae"]),
                    _report_number(row["baseline_mae"]),
                    _report_number(row["mae_relative_improvement"], percent=True),
                    _report_number(row["underestimation_rate"], percent=True),
                    "yes" if row["production_promotion_eligible"] else "no",
                ]
            )
            + " |"
        )

    lines.extend(["", "## Per-head findings", ""])
    for partition, raw_entry in sorted(dict(evaluation_artifact["heads"]).items()):
        entry = dict(raw_entry)
        support = dict(entry["support"])
        readiness = dict(entry["readiness"])
        metrics = dict(entry.get("metrics", {}))
        baseline = dict(entry.get("baseline_metrics", {}))
        comparison = dict(entry.get("comparison", {}))
        dominance = dict(entry.get("fitted_cell_source_dominance", {}))
        scope_stability = dict(
            dict(entry.get("segment_comparison_summary", {})).get(
                "governed_scope_key", {}
            )
        )
        lines.extend(
            [
                f"### `{partition}` — {readiness['classification']}",
                "",
                (
                    f"Support: {int(support['admitted_rows']):,} rows, "
                    f"{int(support['independent_evidence_families']):,} evidence "
                    f"families, {int(support['independent_leakage_groups']):,} "
                    f"leakage groups, {int(support['scope_count']):,} scopes, "
                    f"{int(support['category_count']):,} categories, "
                    f"{int(support['action_count']):,} actions, and "
                    f"{int(support['unit_count']):,} units."
                ),
                (
                    "Sources: "
                    + (", ".join(sorted(dict(support["sources"]))) or "none")
                    + f". Dominant family source: "
                    f"{support.get('dominant_source_by_families') or 'none'} "
                    f"({_report_number(support.get('dominant_source_family_share'), percent=True)}); "
                    f"single-source fitted cells "
                    f"{_report_number(dominance.get('single_source_lookup_cell_rate'), percent=True)}"
                    + f". Repeated source-record derivative rows within this head: "
                    f"{int(support['within_head_repeated_source_record_extra_rows']):,}."
                ),
                (
                    "Cross-head derivatives: "
                    f"{int(support['source_records_also_represented_in_other_heads']):,} "
                    "source records also contribute a separately partitioned target "
                    f"({_report_number(support.get('cross_head_derivative_source_record_share'), percent=True)})."
                ),
                (
                    "Holdout: "
                    f"{int(entry['evaluation_truth_families']):,} supervised families / "
                    f"{int(entry['evaluation_truth_leakage_groups']):,} leakage groups; "
                    f"valid={str(bool(entry['valid_supervised_holdout'])).lower()}."
                ),
            ]
        )
        if entry.get("status") == "evaluated":
            lines.append(
                "Performance: "
                f"MAE {_report_number(metrics.get('mae'))} vs "
                f"{_report_number(baseline.get('mae'))} baseline "
                f"({_report_number(comparison.get('mae_relative_improvement'), percent=True)}); "
                f"p95 {_report_number(metrics.get('p95_absolute_error'))} vs "
                f"{_report_number(baseline.get('p95_absolute_error'))}; "
                f"underestimation {_report_number(metrics.get('underestimation_rate'), percent=True)}."
            )
            lines.append(
                "Scope stability: "
                f"{int(scope_stability.get('important_segment_count', 0)):,} important "
                f"scope segments, {int(scope_stability.get('important_segments_worsened', 0)):,} "
                "worse than baseline."
            )
            namespace_stability = dict(
                dict(entry.get("segment_comparison_summary", {})).get(
                    "governed_namespace_key", {}
                )
            )
            lines.append(
                "Namespace stability: "
                f"{int(namespace_stability.get('important_segment_count', 0)):,} important "
                f"namespace segments, {int(namespace_stability.get('important_segments_worsened', 0)):,} "
                "worse than baseline."
            )
        lines.extend(
            [
                "Decision reasons: " + ", ".join(readiness["reason_codes"]) + ".",
                "Production blockers: "
                + ", ".join(readiness["production_blockers"])
                + ".",
                "",
            ]
        )

    policy = dict(evaluation_artifact["head_readiness_policy"])
    lines.extend(
        [
            "## Policy boundary",
            "",
            (
                f"Eligibility requires at least {policy['minimum_training_families']} "
                f"training families, {policy['minimum_holdout_families']} holdout "
                f"families, {policy['minimum_holdout_leakage_groups']} holdout leakage "
                f"groups, {_report_number(policy['minimum_identical_holdout_coverage'], percent=True)} "
                "identical comparison coverage, improvement on MAE and weighted MAE, "
                "and no regression at p90 or p95."
            ),
            (
                "Component heads may support explanatory allocations even when their "
                "predictive classification is diagnostic or rejected. Job-scope priors "
                "remain priors until genuine observed outcomes support the same grain."
            ),
            "",
        ]
    )
    return "\n".join(lines)
