#!/usr/bin/env python3
"""Build and verify the privacy-safe unified-pricing release record.

The row-level canonical table, model, evaluation, and disposition artifacts can
contain or encode information derived from authorized private inputs.  They are
therefore local-only.  This generator publishes only aggregate counts, version
lineage, and cryptographic fingerprints.

Clean-clone verification deliberately does not require local artifacts::

    python scripts/build_unified_pricing_release.py --check

An authorized working copy can additionally verify every local artifact::

    python scripts/build_unified_pricing_release.py --local-preflight

The tracked manifest and report are rebuilt from local artifacts only through
the explicit ``--from-local`` mode.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import sys
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.pricing.unified_serving import (  # noqa: E402
    GOVERNED_RECOMMENDATION,
    HEAD_SERVING_POLICY_VERSION,
    INTERNAL_RESEARCH,
    build_head_serving_policies,
    production_promotion_summary,
    validate_head_serving_policies,
    validate_release_promotion_summary,
)
from realbooks_cost_model.pricing.release_governance import (  # noqa: E402
    GOVERNANCE_POLICY_RELATIVE_PATH,
    GOVERNANCE_POLICY_SCHEMA_VERSION,
    GOVERNANCE_POLICY_VERSION,
    load_governance_policy,
)
from realbooks_cost_model.pricing.scope_governance_v2 import (  # noqa: E402
    DEFAULT_SCOPE_DECISION_LEDGER_PATH,
    ScopeGovernanceError,
    trusted_scope_decision_set_sha256,
    validate_scope_state_ledger_binding_v2,
)
from realbooks_cost_model.training.unified_pricing import (  # noqa: E402
    build_release_training_controls,
)

MANIFEST_PATH = ROOT / "data/manifests/unified_pricing_release.v2.json"
REPORT_PATH = ROOT / "reports/unified_pricing_release.md"
GENERATOR_VERSION = "unified-pricing-release-builder.v2"
EFFECTIVE_AT = "2026-08-19"
RELEASE_VERSION = "unified-pricing-release.2026-08-19.v2"
CALCULATOR_VERSION = "unified-pricing-calculator.v9"
ALLOWANCE_CALCULATION_VERSION = "unified-pricing-allowance.v6"
PROJECT_CALCULATION_VERSION = "unified-pricing-project-calculation.v4"
PROJECT_NOTE_VERSION = "unified-pricing-project-note.v2"
PROJECT_OUTPUT_FINGERPRINT_VERSION = (
    "unified-pricing-project-output-fingerprint.v1"
)
GOVERNED_RELEASE_FINGERPRINT_VERSION = "governed-pricing-release-fingerprint.v2"
PROPERTY_PRICING_CONTRACT_VERSION = "property-pricing-contract-manifest.v1"
IDENTITY_CROSSWALK_VERSION = "prototype_static_subset"
CONTINGENCY_RATE = "0.10"
SERVING_ASSET_MODE_ENV = "REALBOOKS_PRICING_ASSET_MODE"
DEFAULT_SERVING_ASSET_MODE = "public_deployment"
LAUNCHER_PREFLIGHT_ATTESTATION_VERSION = (
    "unified-pricing-launcher-preflight-attestation.v1"
)
PUBLIC_LOOKUP_DISCLOSURE_POLICY_VERSION = (
    "public-pricing-lookup-disclosure.v1"
)
PUBLIC_LOOKUP_MINIMUM_ROW_COUNT = 3
PUBLIC_LOOKUP_MINIMUM_FAMILY_COUNT = 3
PUBLIC_LOOKUP_PUBLISHED_LEVELS = ["namespace_action_unit"]
PUBLIC_LOOKUP_COMPLEMENTARY_SUPPRESSION_POLICY = (
    "single_non_overlapping_hierarchy_level_only"
)
PUBLIC_CHOICE_DISCLOSURE_POLICY_VERSION = "public-pricing-choice-disclosure.v1"
PUBLIC_CHOICE_MINIMUM_ROW_COUNT = 3
PUBLIC_CHOICE_MINIMUM_FAMILY_COUNT = 3
PUBLIC_CHOICE_DESCRIPTION_POLICY = "omit_row_descriptions"
PUBLIC_CHOICE_IDENTIFIER_POLICY = "sha256_of_sanitized_public_projection"
PUBLIC_LOOKUP_VALUE_POLICY_VERSION = "public-pricing-value-coarsening.v1"
PUBLIC_LOOKUP_MONETARY_BUCKET_WIDTH = "5.00"
PUBLIC_LOOKUP_PRODUCTIVITY_BUCKET_WIDTH = "0.25"
STATE_MULTIPLIER_VERSION = "florida-rebased-state-multipliers.v1"
STATE_MULTIPLIER_PATH = (
    ROOT / "data/reference/florida_rebased_state_multipliers.v1.csv"
)
PROPERTY_PRICING_CONTRACT_PATH = (
    ROOT / "data/reference/property_pricing_contract.v1.json"
)
IDENTITY_CROSSWALK_PATH = (
    ROOT / "data/reference/k5_zip_county_cbsa_crosswalk.csv"
)
GEOGRAPHY_MARKET_CONTRACT_PATH = (
    ROOT / "data/contracts/governance/geography_market_challenger.v1.json"
)
GEOGRAPHY_MARKET_REPORT_PATH = (
    ROOT / "reports/geography_market_challenger.v1.json"
)
GEOGRAPHY_MARKET_CONTRACT_VERSION = "geography-market-governance.v1"
GEOGRAPHY_MARKET_REPORT_VERSION = "geography-market-challenger-report.v1"
ACCOUNT_PERSONALIZATION_CONTRACT_PATH = (
    ROOT / "data/contracts/governance/account_personalization_research.v1.json"
)
ACCOUNT_PERSONALIZATION_REPORT_PATH = (
    ROOT / "reports/account_personalization_research.v1.json"
)
ACCOUNT_PERSONALIZATION_CONTRACT_VERSION = "account-personalization-governance.v1"
ACCOUNT_PERSONALIZATION_REPORT_VERSION = (
    "account-personalization-research-report.v1"
)
GOVERNANCE_POLICY_PATH = ROOT / GOVERNANCE_POLICY_RELATIVE_PATH
SCOPE_GOVERNANCE_STATE_PATH = (
    ROOT / "data/manifests/scope_mapping_governance_state.v2.json"
)

CANONICAL_PATH = ROOT / "data/processed/pricing/canonical_pricing_evidence.v1.csv"
SUMMARY_PATH = (
    ROOT / "data/processed/pricing/canonical_pricing_evidence_summary.v1.json"
)
MODEL_PATH = ROOT / "artifacts/unified_pricing_estimator.v1.json"
EVALUATION_PATH = ROOT / "data/processed/pricing/unified_pricing_evaluation.v1.json"
DISPOSITIONS_PATH = (
    ROOT / "data/processed/pricing/unified_pricing_dispositions.v1.csv"
)
INSURANCE_SCOPE_MAPPING_PATH = (
    ROOT
    / "data/processed/insurance_costbook/insurance_2026_q2_job_scope_mapping.v1.csv"
)

EXPECTED_SOURCE_RECORD_COUNTS = {
    "faster_freedom": 56,
    "insurance_2026_q2": 11_649,
    "k5": 1_202,
    "realbooks": 613,
}
EXPECTED_EVIDENCE_RECORD_COUNTS = {
    "faster_freedom": 168,
    "insurance_2026_q2": 51_208,
    "k5": 1_202,
    "realbooks": 613,
}
EXPECTED_EVIDENCE_RECORD_COUNT = 53_191
EXPECTED_ESTIMATOR_ADMITTED_COUNT = 19_552
EXPECTED_TRAINED_HEAD_COUNT = 9

TRACKED_INPUTS: tuple[tuple[str, str], ...] = (
    (
        GOVERNANCE_POLICY_RELATIVE_PATH,
        GOVERNANCE_POLICY_VERSION,
    ),
    (
        "src/realbooks_cost_model/pricing/release_governance.py",
        GOVERNANCE_POLICY_SCHEMA_VERSION,
    ),
    (
        "docs/operations/UNIFIED_PRICING_RUNBOOK.md",
        "unified-pricing-operator-runbook.v1",
    ),
    (
        "scripts/preflight_unified_pricing_deployment.py",
        "unified-pricing-deployment-preflight.v1",
    ),
    (
        "scripts/stage_public_pricing_deployment.py",
        "public-pricing-deployment-stager.v1",
    ),
    (
        "scripts/run_unified_pricing_app.py",
        "unified-pricing-fail-closed-entrypoint.v1",
    ),
    (
        "scripts/check_unified_pricing_documentation.py",
        "unified-pricing-documentation-truth.v1",
    ),
    (
        "scripts/check_source_archive.py",
        "unified-pricing-portability-check.v1",
    ),
    (".github/workflows/ci.yml", "ordinary-ci.v1"),
    ("pyproject.toml", "python-project-dependencies.v1"),
    ("requirements.txt", "generated-python-requirements.v1"),
    (
        "data/manifests/unified_pricing_source_inputs.v1.json",
        "unified-pricing-source-inputs.v1",
    ),
    (
        "data/contracts/training/canonical_pricing_evidence.v1.json",
        "canonical-pricing-evidence.v1",
    ),
    (
        "data/contracts/training/unified_pricing_estimator.v1.json",
        "unified-pricing-estimator.v1",
    ),
    (
        "data/contracts/serving/public_pricing_calculator_bundle.v2.json",
        "public-pricing-calculator-bundle.v2",
    ),
    (
        "data/manifests/insurance_2026_q2_costbook_manifest.v1.json",
        "insurance-costbook-manifest.v1",
    ),
    (
        "data/reference/faster_freedom_scope_catalog_cpi_2026_06.v1.manifest.json",
        "faster-freedom-cpi-catalog-manifest.v1",
    ),
    (
        "data/manifests/realbooks_rehab_ingestion_manifest.v1.json",
        "realbooks_rehab_ingestion_manifest.v1",
    ),
    (
        "data/reference/realbooks_data_role_registry.v1.csv",
        "realbooks-data-role-registry.v1",
    ),
    (
        "data/crosswalks/realbooks_scope_to_rehab_property_crosswalk.v1.csv",
        "realbooks-scope-property-crosswalk.v1",
    ),
    (
        "data/reference/florida_rebased_state_multipliers.v1.csv",
        STATE_MULTIPLIER_VERSION,
    ),
    (
        "data/reference/calculator_presentation_taxonomy.v2.json",
        "realbooks-calculator-presentation.2026-08.v2",
    ),
    (
        "data/reference/pricing_evidence_quorum_policy.v1.json",
        "pricing-evidence-quorum-policy.2026-08.v1",
    ),
    (
        "data/contracts/governance/scope_mapping_governance.v2.json",
        "scope-mapping-governance-contract.v2",
    ),
    (
        "data/manifests/scope_mapping_governance_state.v2.json",
        "scope-mapping-governance-state.v2",
    ),
    (
        "data/contracts/governance/geography_market_challenger.v1.json",
        GEOGRAPHY_MARKET_CONTRACT_VERSION,
    ),
    (
        "reports/geography_market_challenger.v1.json",
        GEOGRAPHY_MARKET_REPORT_VERSION,
    ),
    (
        "scripts/build_geography_market_challenger_report.py",
        "geography-market-challenger-report-builder.v1",
    ),
    (
        "src/realbooks_cost_model/evaluation/geography_market_challenger.py",
        "geography-market-challenger.v1",
    ),
    (
        "src/realbooks_cost_model/geo/identity.py",
        "calculator-geography-identity.v2",
    ),
    (
        "docs/adr/0024-geography-identity-market-challenger.md",
        "adr-0024",
    ),
    (
        "data/contracts/governance/account_personalization_research.v1.json",
        ACCOUNT_PERSONALIZATION_CONTRACT_VERSION,
    ),
    (
        "reports/account_personalization_research.v1.json",
        ACCOUNT_PERSONALIZATION_REPORT_VERSION,
    ),
    (
        "scripts/build_account_personalization_report.py",
        "account-personalization-research-report-builder.v1",
    ),
    (
        "src/realbooks_cost_model/personalization/account_spending.py",
        "account-spending-personalization.v1",
    ),
    (
        "docs/adr/0025-governed-account-personalization-research.md",
        "adr-0025",
    ),
    (
        "src/realbooks_cost_model/pricing/regional_adjustment.py",
        "state-multiplier-governance.v1",
    ),
    (
        "src/realbooks_cost_model/pricing/property_estimator.py",
        "property-estimate.v4",
    ),
    (
        "src/realbooks_cost_model/pricing/canonical_evidence.py",
        "canonical-pricing-evidence-builder.v1",
    ),
    (
        "src/realbooks_cost_model/pricing/insurance_scope_mapping.py",
        "insurance-job-scope-crosswalk.v1",
    ),
    (
        "src/realbooks_cost_model/pricing/insurance_scope_review.py",
        "insurance-job-scope-review-decisions.v1",
    ),
    (
        "src/realbooks_cost_model/pricing/component_breakdown.py",
        "pricing-component-breakdown.v2",
    ),
    (
        "src/realbooks_cost_model/pricing/presentation_taxonomy.py",
        "calculator-presentation-taxonomy.v2",
    ),
    (
        "src/realbooks_cost_model/training/unified_pricing.py",
        "unified-source-aware-pricing-hierarchy.v2",
    ),
    (
        "src/realbooks_cost_model/pricing/unified_serving.py",
        "unified-pricing-serving-adapter.v2",
    ),
    (
        "scripts/build_canonical_pricing_evidence.py",
        "canonical-pricing-evidence-cli.v1",
    ),
    (
        "scripts/build_insurance_scope_mapping.py",
        "insurance-job-scope-crosswalk-cli.v1",
    ),
    (
        "scripts/train_unified_pricing_estimator.py",
        "unified-pricing-training-cli.v1",
    ),
    (
        "scripts/build_unified_pricing_release.py",
        GENERATOR_VERSION,
    ),
    (
        "scripts/build_public_pricing_calculator_bundle.py",
        "public-pricing-calculator-bundle-builder.v2",
    ),
    (
        "app/unified_pricing_calculator.py",
        CALCULATOR_VERSION,
    ),
    (
        "data/reference/property_pricing_contract.v1.json",
        PROPERTY_PRICING_CONTRACT_VERSION,
    ),
    (
        "data/reference/k5_zip_county_cbsa_crosswalk.csv",
        IDENTITY_CROSSWALK_VERSION,
    ),
)


class UnifiedPricingReleaseError(RuntimeError):
    """Raised when release evidence is missing, stale, or inconsistent."""


def sha256_file(path: Path) -> str:
    """Return a streaming SHA-256 digest."""

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _repo_path(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError as exc:
        raise UnifiedPricingReleaseError(
            f"release artifact must remain under repository root: {path}"
        ) from exc


def _json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise UnifiedPricingReleaseError(f"required artifact is missing: {_repo_path(path)}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise UnifiedPricingReleaseError(f"invalid JSON in {_repo_path(path)}") from exc
    if not isinstance(value, dict):
        raise UnifiedPricingReleaseError(f"expected JSON object: {_repo_path(path)}")
    return value


def _strict_bool(value: object, *, field: str) -> bool:
    normalized = str(value).strip().casefold()
    if normalized in {"true", "1"}:
        return True
    if normalized in {"false", "0"}:
        return False
    raise UnifiedPricingReleaseError(f"{field} has a non-boolean value")


def _csv_shape(path: Path) -> tuple[int, int]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise UnifiedPricingReleaseError(f"empty CSV: {_repo_path(path)}") from exc
        return sum(1 for _ in reader), len(header)


def _artifact_record(
    path: Path,
    *,
    schema_version: str,
    privacy_classification: str,
    contains_or_may_reproduce_private_row_values: bool,
) -> dict[str, Any]:
    rows: int | None = None
    columns: int | None = None
    if path.suffix.casefold() == ".csv":
        rows, columns = _csv_shape(path)
    return {
        "path": _repo_path(path),
        "sha256": sha256_file(path),
        "file_size": path.stat().st_size,
        "row_count": rows,
        "column_count": columns,
        "schema_version": schema_version,
        "tracked_in_git": False,
        "required_private_input": True,
        "privacy_classification": privacy_classification,
        "contains_or_may_reproduce_private_row_values": (
            contains_or_may_reproduce_private_row_values
        ),
    }


def _tracked_input_fingerprint() -> list[dict[str, str]]:
    _validate_scope_governance_state()
    result: list[dict[str, str]] = []
    for raw_path, version in TRACKED_INPUTS:
        path = ROOT / raw_path
        if not path.is_file():
            raise UnifiedPricingReleaseError(
                f"required tracked release input is missing: {raw_path}"
            )
        result.append(
            {"path": raw_path, "sha256": sha256_file(path), "version": version}
        )
    return result


def _validate_scope_governance_state() -> None:
    """Block release re-fingerprinting after any unintegrated v2 decision."""

    state = _json(SCOPE_GOVERNANCE_STATE_PATH)
    if state.get("schema_version") != "scope-mapping-governance-state.v2":
        raise UnifiedPricingReleaseError("scope governance state schema is unsupported")
    try:
        validate_scope_state_ledger_binding_v2(
            state,
            ledger_path=DEFAULT_SCOPE_DECISION_LEDGER_PATH,
            trusted_decision_set_sha256=(
                trusted_scope_decision_set_sha256()
            ),
        )
    except ScopeGovernanceError as exc:
        raise UnifiedPricingReleaseError(str(exc)) from exc
    ledger = state.get("decision_ledger")
    compiled = state.get("compiled_candidate")
    if not isinstance(ledger, Mapping) or not isinstance(compiled, Mapping):
        raise UnifiedPricingReleaseError("scope governance state is malformed")
    if compiled.get("automatic_rebuild_allowed") is not False or compiled.get(
        "automatic_production_promotion_allowed"
    ) is not False:
        raise UnifiedPricingReleaseError(
            "scope governance state cannot authorize automatic rebuild or promotion"
        )
    decision_count = ledger.get("decision_count")
    if not isinstance(decision_count, int) or decision_count < 0:
        raise UnifiedPricingReleaseError("scope governance decision count is invalid")
    if decision_count:
        raise UnifiedPricingReleaseError(
            "v2 scope decisions invalidate canonical/evaluation/release artifacts; "
            "materialize and validate the exact active crosswalk before release rebuild"
        )


def _insurance_scope_mapping_review_counts() -> dict[str, int | bool]:
    """Return privacy-safe approval counts from the exact local mapping artifact.

    Generic rule approvals and signed human decisions are deliberately counted
    separately.  Production-readiness checks must never infer human review from
    ``mapping_status=approved`` alone.
    """

    required = {
        "authorization_reference",
        "duplicate_family_id",
        "mapping_status",
        "reviewed_by",
    }
    with INSURANCE_SCOPE_MAPPING_PATH.open(
        newline="", encoding="utf-8-sig"
    ) as handle:
        reader = csv.DictReader(handle)
        missing = required.difference(reader.fieldnames or [])
        if missing:
            raise UnifiedPricingReleaseError(
                "Insurance scope mapping lacks review-governance columns: "
                f"{sorted(missing)}"
            )
        rows = list(reader)

    family_ids = [str(row["duplicate_family_id"]).strip() for row in rows]
    if any(not value for value in family_ids) or len(set(family_ids)) != len(rows):
        raise UnifiedPricingReleaseError(
            "Insurance scope mapping family identities are blank or duplicated"
        )

    statuses = Counter(str(row["mapping_status"]).strip().casefold() for row in rows)
    unsupported = set(statuses).difference({"approved", "quarantined", "unmatched"})
    if unsupported:
        raise UnifiedPricingReleaseError(
            f"Insurance scope mapping has unsupported statuses: {sorted(unsupported)}"
        )

    human_rows = []
    decision_references: set[str] = set()
    for row in rows:
        authorization = str(row["authorization_reference"]).strip()
        if not authorization.startswith("review_decision:"):
            continue
        if authorization == "review_decision:" or authorization in decision_references:
            raise UnifiedPricingReleaseError(
                "Insurance human-review decision references must be populated and unique"
            )
        decision_references.add(authorization)
        reviewer = str(row["reviewed_by"]).strip()
        if not reviewer or reviewer.casefold().startswith("automation:"):
            raise UnifiedPricingReleaseError(
                "Insurance human-review rows require a non-automation reviewer"
            )
        human_rows.append(row)

    human_approved = sum(
        str(row["mapping_status"]).strip().casefold() == "approved"
        for row in human_rows
    )
    approved = int(statuses.get("approved", 0))
    return {
        "scope_mapping_family_count": len(rows),
        "scope_mapping_approved_family_count": approved,
        "scope_mapping_quarantined_family_count": int(
            statuses.get("quarantined", 0)
        ),
        "scope_mapping_unmatched_family_count": int(statuses.get("unmatched", 0)),
        "scope_mapping_human_reviewed_decision_family_count": len(human_rows),
        "scope_mapping_human_reviewed_approved_family_count": human_approved,
        "scope_mapping_rule_approved_family_count": approved - human_approved,
        "scope_mapping_approvals_are_human_reviewed": (
            approved > 0 and approved == human_approved
        ),
    }


def _state_adjustment_record() -> dict[str, Any]:
    """Validate and fingerprint the governed 50-state post-model adjustment."""

    with STATE_MULTIPLIER_PATH.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    states = [str(row.get("state", "")).strip() for row in rows]
    if len(rows) != 50 or len(set(states)) != 50:
        raise UnifiedPricingReleaseError(
            "state adjustment must contain exactly 50 unique states"
        )
    if any(
        row.get("version") != STATE_MULTIPLIER_VERSION
        or row.get("validation_status") != "provisional_benchmark_adjustment"
        or row.get("cost_role") != "benchmark_prior"
        or str(row.get("eligible_for_training_truth", "")).casefold() != "false"
        for row in rows
    ):
        raise UnifiedPricingReleaseError(
            "state adjustment governance fields are invalid"
        )
    florida = next((row for row in rows if row.get("state") == "FL"), None)
    if florida is None or florida.get("multiplier") != "1.00000000":
        raise UnifiedPricingReleaseError(
            "state adjustment must retain Florida as the 1.00000000 baseline"
        )
    return {
        "path": _repo_path(STATE_MULTIPLIER_PATH),
        "version": STATE_MULTIPLIER_VERSION,
        "sha256": sha256_file(STATE_MULTIPLIER_PATH),
        "row_count": 50,
        "baseline_state": "FL",
        "baseline_multiplier": "1.00000000",
        "baseline_geography": "Sarasota County, Florida",
        "geography_level": "state",
        "validation_status": "provisional_benchmark_adjustment",
        "cost_role": "benchmark_prior",
        "eligible_for_training_truth": False,
        "applied_after_model_lookup": False,
        "model_prediction_feature": False,
        "county_or_zip_precision_claimed": False,
        "accuracy_claim": False,
    }


def _governance_policy_record() -> dict[str, str]:
    """Return the validated procedural policy bound into release truth."""

    try:
        policy, _ = load_governance_policy(GOVERNANCE_POLICY_PATH)
    except ValueError as exc:
        raise UnifiedPricingReleaseError(str(exc)) from exc
    return {
        "path": GOVERNANCE_POLICY_RELATIVE_PATH,
        "schema_version": GOVERNANCE_POLICY_SCHEMA_VERSION,
        "version": str(policy["policy_version"]),
        "sha256": sha256_file(GOVERNANCE_POLICY_PATH),
        "authority": (
            "procedural_rules_only_current_release_facts_remain_in_this_manifest"
        ),
    }


def _canonical_aggregates(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise UnifiedPricingReleaseError(f"required artifact is missing: {_repo_path(path)}")
    source_record_ids: dict[str, set[str]] = defaultdict(set)
    evidence_counts: Counter[str] = Counter()
    compatible_counts: Counter[str] = Counter()
    estimator_eligible_counts: Counter[str] = Counter()
    estimator_use_counts: Counter[str] = Counter()
    compatibility_status_counts: Counter[str] = Counter()
    geographic_eligible_counts: Counter[str] = Counter()
    source_artifact_hashes: dict[str, set[str]] = defaultdict(set)
    upstream_artifact_hashes: dict[str, set[str]] = defaultdict(set)
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {
            "source_system",
            "source_record_id",
            "crew_code",
            "crew_trade",
            "estimator_eligible",
            "eligible_for_geographic_effect",
            "estimator_use",
            "compatibility_status",
            "source_artifact_sha256",
            "upstream_source_artifact_sha256",
        }
        missing = required.difference(reader.fieldnames or ())
        if missing:
            raise UnifiedPricingReleaseError(
                f"canonical table is missing release fields: {sorted(missing)}"
            )
        for row in reader:
            source = str(row["source_system"]).strip()
            source_record_ids[source].add(str(row["source_record_id"]).strip())
            evidence_counts[source] += 1
            status = str(row["compatibility_status"]).strip()
            estimator_use = str(row["estimator_use"]).strip()
            compatibility_status_counts[status] += 1
            estimator_use_counts[estimator_use] += 1
            source_hash = str(row["source_artifact_sha256"] or "").strip()
            upstream_hash = str(
                row["upstream_source_artifact_sha256"] or ""
            ).strip()
            if source_hash:
                source_artifact_hashes[source].add(source_hash)
            if upstream_hash:
                upstream_artifact_hashes[source].add(upstream_hash)
            if status == "compatible":
                compatible_counts[source] += 1
            if _strict_bool(
                row["estimator_eligible"], field="canonical estimator_eligible"
            ):
                estimator_eligible_counts[source] += 1
            if _strict_bool(
                row["eligible_for_geographic_effect"],
                field="canonical eligible_for_geographic_effect",
            ):
                geographic_eligible_counts[source] += 1
    return {
        "source_record_counts": {
            key: len(value) for key, value in sorted(source_record_ids.items())
        },
        "evidence_record_counts": dict(sorted(evidence_counts.items())),
        "compatible_counts": dict(sorted(compatible_counts.items())),
        "estimator_eligible_counts": {
            source: int(estimator_eligible_counts.get(source, 0))
            for source in sorted(evidence_counts)
        },
        "eligible_for_geographic_effect_counts": {
            source: int(geographic_eligible_counts.get(source, 0))
            for source in sorted(evidence_counts)
        },
        "compatibility_status_counts": dict(
            sorted(compatibility_status_counts.items())
        ),
        "estimator_use_counts": dict(sorted(estimator_use_counts.items())),
        "evidence_record_count": int(sum(evidence_counts.values())),
        "source_artifact_sha256_values": {
            source: sorted(source_artifact_hashes.get(source, set()))
            for source in sorted(evidence_counts)
        },
        "upstream_source_artifact_sha256_values": {
            source: sorted(upstream_artifact_hashes.get(source, set()))
            for source in sorted(evidence_counts)
        },
    }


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


def _disposition_ledger(path: Path) -> dict[str, Any]:
    """Recompute the trainer's order-independent disposition ledger identity."""

    counts: Counter[str] = Counter()
    rows: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = set(DISPOSITION_LEDGER_COLUMNS).difference(
            reader.fieldnames or ()
        )
        if missing:
            raise UnifiedPricingReleaseError(
                f"unified dispositions lack ledger columns: {sorted(missing)}"
            )
        for row in reader:
            normalized = {
                column: str(row.get(column) or "")
                for column in DISPOSITION_LEDGER_COLUMNS
            }
            evidence_record_id = normalized["evidence_record_id"].strip()
            if not evidence_record_id or evidence_record_id in seen_ids:
                raise UnifiedPricingReleaseError(
                    "disposition ledger evidence_record_id must be populated and unique"
                )
            seen_ids.add(evidence_record_id)
            status = normalized["governed_disposition"].strip()
            counts[status] += 1
            rows.append(normalized)
    rows.sort(key=lambda row: row["evidence_record_id"])
    output = io.StringIO(newline="")
    writer = csv.DictWriter(
        output,
        fieldnames=list(DISPOSITION_LEDGER_COLUMNS),
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(rows)
    return {
        "schema_version": "unified-pricing-disposition-ledger.v1",
        "logical_sha256": hashlib.sha256(
            output.getvalue().encode("utf-8")
        ).hexdigest(),
        "row_count": len(rows),
        "admitted_row_count": int(counts.get("admitted", 0)),
        "counts": dict(sorted(counts.items())),
    }


def _head_summary(
    model: Mapping[str, Any], evaluation: Mapping[str, Any]
) -> dict[str, Any]:
    model_heads = model.get("heads")
    head_status = model.get("head_status")
    evaluation_heads = evaluation.get("heads")
    if not isinstance(model_heads, Mapping) or not isinstance(head_status, Mapping):
        raise UnifiedPricingReleaseError("model artifact has malformed head lineage")
    if not isinstance(evaluation_heads, Mapping):
        raise UnifiedPricingReleaseError("evaluation artifact has malformed heads")
    result: dict[str, Any] = {}
    for name in sorted(set(head_status) | set(evaluation_heads)):
        status = head_status.get(name, {})
        evaluated = evaluation_heads.get(name, {})
        if not isinstance(status, Mapping) or not isinstance(evaluated, Mapping):
            raise UnifiedPricingReleaseError(f"malformed estimator head: {name}")
        metrics = evaluated.get("metrics")
        baseline = evaluated.get("baseline_metrics")
        promotion = evaluated.get("promotion_decision")
        result[str(name)] = {
            "training_status": status.get("status", "not_trained"),
            "fit_row_count": status.get("row_count", 0),
            "supervised_row_count": status.get("supervised_rows", 0),
            "prior_anchor_row_count": status.get("prior_anchor_rows", 0),
            "calibration_row_count": status.get("calibration_rows", 0),
            "source_count": status.get("source_count", 0),
            "source_mass": status.get("source_mass", {}),
            "evaluation_status": evaluated.get("status"),
            "evaluation_truth_rows": evaluated.get("evaluation_truth_rows", 0),
            "prediction_coverage": evaluated.get("prediction_coverage"),
            "metrics": metrics if isinstance(metrics, Mapping) else None,
            "baseline_metrics": baseline if isinstance(baseline, Mapping) else None,
            "promotion_decision": (
                promotion if isinstance(promotion, Mapping) else None
            ),
            "mae_relative_improvement": (
                promotion.get("mae_relative_improvement")
                if isinstance(promotion, Mapping)
                else None
            ),
            "comparison": evaluated.get("comparison"),
            "external_historical_comparison": evaluated.get(
                "external_historical_comparison"
            ),
            "baseline_prediction_coverage": evaluated.get(
                "baseline_prediction_coverage"
            ),
        }
    return result


def _assert_expected_counts(aggregates: Mapping[str, Any]) -> None:
    if aggregates["source_record_counts"] != EXPECTED_SOURCE_RECORD_COUNTS:
        raise UnifiedPricingReleaseError(
            "canonical source-record counts do not match the governed four-source cohort"
        )
    if aggregates["evidence_record_counts"] != EXPECTED_EVIDENCE_RECORD_COUNTS:
        raise UnifiedPricingReleaseError(
            "canonical evidence-record counts do not match the governed target expansion"
        )
    if aggregates["evidence_record_count"] != EXPECTED_EVIDENCE_RECORD_COUNT:
        raise UnifiedPricingReleaseError(
            f"canonical evidence row count is not {EXPECTED_EVIDENCE_RECORD_COUNT:,}"
        )
    if aggregates["estimator_eligible_counts"].get("realbooks") != 0:
        raise UnifiedPricingReleaseError(
            "RealBooks rows cannot be released as estimator eligible without governed mappings"
        )
    for source in ("insurance_2026_q2", "faster_freedom", "realbooks"):
        if aggregates["eligible_for_geographic_effect_counts"].get(source, 0):
            raise UnifiedPricingReleaseError(
                f"{source} cannot supply a geographic effect in this release"
            )
    source_manifest = _json(
        ROOT / "data/manifests/unified_pricing_source_inputs.v1.json"
    )
    declared_sources = source_manifest.get("sources")
    if not isinstance(declared_sources, Mapping):
        raise UnifiedPricingReleaseError("source-input manifest lacks sources")
    for source in sorted(EXPECTED_SOURCE_RECORD_COUNTS):
        declaration = declared_sources.get(source)
        if not isinstance(declaration, Mapping):
            raise UnifiedPricingReleaseError(
                f"source-input manifest lacks {source}"
            )
        artifact = declaration.get("artifact")
        upstream = declaration.get("upstream")
        if not isinstance(artifact, Mapping) or not isinstance(upstream, Mapping):
            raise UnifiedPricingReleaseError(
                f"source-input lineage is malformed for {source}"
            )
        expected_source = [str(artifact.get("sha256", ""))]
        expected_upstream = (
            [str(upstream["sha256"])] if upstream.get("sha256") else []
        )
        actual_source = aggregates["source_artifact_sha256_values"][source]
        actual_upstream = aggregates[
            "upstream_source_artifact_sha256_values"
        ][source]
        if actual_source != expected_source:
            raise UnifiedPricingReleaseError(
                f"canonical source_artifact_sha256 does not match {source} input"
            )
        if actual_upstream != expected_upstream:
            raise UnifiedPricingReleaseError(
                f"canonical upstream_source_artifact_sha256 does not match {source} lineage"
            )


def _assert_cross_artifact_integrity(
    *,
    canonical_sha256: str,
    summary: Mapping[str, Any],
    model: Mapping[str, Any],
    evaluation: Mapping[str, Any],
    aggregates: Mapping[str, Any],
    disposition_ledger: Mapping[str, Any],
) -> None:
    dispositions = disposition_ledger["counts"]
    if summary.get("source_record_count") != sum(EXPECTED_SOURCE_RECORD_COUNTS.values()):
        raise UnifiedPricingReleaseError("canonical summary source count is stale")
    if summary.get("evidence_record_count") != EXPECTED_EVIDENCE_RECORD_COUNT:
        raise UnifiedPricingReleaseError("canonical summary evidence count is stale")
    if summary.get("source_record_counts") != EXPECTED_SOURCE_RECORD_COUNTS:
        raise UnifiedPricingReleaseError("canonical summary source breakdown is stale")
    if summary.get("evidence_record_counts_by_source") != EXPECTED_EVIDENCE_RECORD_COUNTS:
        raise UnifiedPricingReleaseError("canonical summary evidence breakdown is stale")
    if summary.get("compatibility_status_counts") != aggregates[
        "compatibility_status_counts"
    ]:
        raise UnifiedPricingReleaseError("canonical summary compatibility counts are stale")
    if summary.get("estimator_use_counts") != aggregates["estimator_use_counts"]:
        raise UnifiedPricingReleaseError("canonical summary estimator-use counts are stale")
    if summary.get("estimator_eligible_count") != EXPECTED_ESTIMATOR_ADMITTED_COUNT:
        raise UnifiedPricingReleaseError(
            "canonical estimator-eligible count is not "
            f"{EXPECTED_ESTIMATOR_ADMITTED_COUNT:,}"
        )
    mapping_summary = summary.get("insurance_scope_mapping")
    if not isinstance(mapping_summary, Mapping):
        raise UnifiedPricingReleaseError(
            "canonical summary lacks governed Insurance scope-mapping lineage"
        )
    source_manifest = _json(
        ROOT / "data/manifests/unified_pricing_source_inputs.v1.json"
    )
    mapping_contract = source_manifest["sources"]["insurance_2026_q2"][
        "governed_job_scope_crosswalk"
    ]
    expected_mapping = {
        "schema_version": mapping_contract["schema_version"],
        "sha256": mapping_contract["sha256"],
        "item_family_count": mapping_contract["row_count"],
        "source_row_count": mapping_contract["source_row_count"],
        "approved_mapping_count": mapping_contract["approved_mapping_count"],
        "quarantined_mapping_count": mapping_contract[
            "quarantined_mapping_count"
        ],
        "cross_source_pooling_evidence_count": 12,
    }
    if mapping_summary != expected_mapping:
        raise UnifiedPricingReleaseError(
            "canonical Insurance scope-mapping summary is stale"
        )

    for artifact_name, artifact in (("model", model), ("evaluation", evaluation)):
        table = artifact.get("evidence_table")
        if not isinstance(table, Mapping):
            raise UnifiedPricingReleaseError(f"{artifact_name} lacks evidence lineage")
        if table.get("sha256") != canonical_sha256:
            raise UnifiedPricingReleaseError(
                f"{artifact_name} does not fingerprint the current canonical table"
            )
        if table.get("row_count") != EXPECTED_EVIDENCE_RECORD_COUNT:
            raise UnifiedPricingReleaseError(
                f"{artifact_name} has a stale canonical evidence row count"
            )
        if artifact.get("evidence_frame_sha256") != canonical_sha256:
            raise UnifiedPricingReleaseError(
                f"{artifact_name} evidence_frame_sha256 is stale"
            )

    expected_training_controls = build_release_training_controls()
    for artifact_name, artifact in (("model", model), ("evaluation", evaluation)):
        if artifact.get("training_governance_controls") != expected_training_controls:
            raise UnifiedPricingReleaseError(
                f"{artifact_name} training controls differ from closed governance"
            )
    expected_fit_support = {
        "version": expected_training_controls["fit_support_policy_version"],
        "minimum_rows": expected_training_controls["minimum_fit_rows"],
        "minimum_independent_leakage_groups": expected_training_controls[
            "minimum_fit_independent_leakage_groups"
        ],
    }
    if model.get("fit_support_policy") != expected_fit_support:
        raise UnifiedPricingReleaseError(
            "model fit-support controls differ from closed governance"
        )

    model_heads = model.get("heads")
    if not isinstance(model_heads, Mapping) or len(model_heads) != EXPECTED_TRAINED_HEAD_COUNT:
        raise UnifiedPricingReleaseError("unified estimator must contain nine trained heads")
    if evaluation.get("admitted_row_count") != EXPECTED_ESTIMATOR_ADMITTED_COUNT:
        raise UnifiedPricingReleaseError(
            f"evaluation admitted count is not {EXPECTED_ESTIMATOR_ADMITTED_COUNT:,}"
        )
    if evaluation.get("disposition_counts") != dispositions:
        raise UnifiedPricingReleaseError("disposition CSV and evaluation counts differ")
    evaluated_ledger = evaluation.get("disposition_ledger")
    expected_ledger = {
        key: disposition_ledger[key]
        for key in (
            "schema_version",
            "logical_sha256",
            "row_count",
            "admitted_row_count",
        )
    }
    if evaluated_ledger != expected_ledger:
        raise UnifiedPricingReleaseError(
            "disposition CSV logical identity does not match the evaluation ledger"
        )
    if sum(dispositions.values()) != EXPECTED_EVIDENCE_RECORD_COUNT:
        raise UnifiedPricingReleaseError("disposition table does not cover every evidence row")
    source_dispositions = evaluation.get("source_disposition_counts")
    if not isinstance(source_dispositions, Mapping):
        raise UnifiedPricingReleaseError("evaluation lacks source disposition counts")
    if source_dispositions.get("realbooks", {}).get("admitted") != 0:
        raise UnifiedPricingReleaseError("RealBooks must remain at zero admissions")
    if source_dispositions.get("k5", {}).get("admitted") != 1_202:
        raise UnifiedPricingReleaseError("all 1,202 compatible K5 native-total rows are required")
    controls = evaluation.get("controls")
    if not isinstance(controls, Mapping):
        raise UnifiedPricingReleaseError("evaluation lacks governance controls")
    required_controls = {
        "cross_partition_pooling": False,
        "evaluation_rows_used_in_holdout_fit": False,
        "one_estimator_artifact": True,
        "prior_anchors_evaluated_as_truth": False,
        "source_volume_balancing": True,
        "synthetic_rows_admitted": 0,
        "target_aware_heads": True,
        "unit_preserving_fallbacks_only": True,
    }
    for field, expected in required_controls.items():
        if controls.get(field) != expected:
            raise UnifiedPricingReleaseError(
                f"evaluation governance control {field} is not {expected!r}"
            )
    split = evaluation.get("split")
    if not isinstance(split, Mapping):
        raise UnifiedPricingReleaseError("evaluation lacks split governance")
    if split.get("leakage_group_overlap_count") != 0:
        raise UnifiedPricingReleaseError(
            "train/evaluation leakage_group_id overlap must be zero"
        )
    if split.get("weighting_family_is_split_key") is not False:
        raise UnifiedPricingReleaseError(
            "evidence_family_id must remain a weighting key, not the split key"
        )
    source_overlap = split.get("source_overlap_audit")
    if not isinstance(source_overlap, Mapping) or set(source_overlap) != set(
        EXPECTED_SOURCE_RECORD_COUNTS
    ):
        raise UnifiedPricingReleaseError(
            "evaluation must include a four-source overlap audit"
        )
    for source, audit in source_overlap.items():
        if not isinstance(audit, Mapping):
            raise UnifiedPricingReleaseError(
                f"malformed source overlap audit for {source}"
            )
        if audit.get("leakage_group_partition_overlap_count") != 0:
            raise UnifiedPricingReleaseError(
                f"{source} has train/evaluation leakage-group overlap"
            )
        if not str(audit.get("split_key_semantic", "")).strip():
            raise UnifiedPricingReleaseError(
                f"{source} overlap audit lacks split-key semantics"
            )
        if not str(audit.get("explanation", "")).strip():
            raise UnifiedPricingReleaseError(
                f"{source} overlap audit lacks an explanation"
            )
    for source in ("insurance_2026_q2", "faster_freedom"):
        if source_overlap[source].get("weighting_family_partition_overlap_count") != 0:
            raise UnifiedPricingReleaseError(
                f"{source} weighting-family overlap must be zero"
            )
    for source in ("k5", "realbooks"):
        audit = source_overlap[source]
        overlap = audit.get("weighting_family_partition_overlap_count")
        if not isinstance(overlap, int) or overlap < 0:
            raise UnifiedPricingReleaseError(
                f"{source} weighting-family overlap count is invalid"
            )
        if overlap > 0 and audit.get("weighting_family_partition_overlap_allowed") is not True:
            raise UnifiedPricingReleaseError(
                f"{source} overlap is not explicitly classified as allowed"
            )
    prohibited = {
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
    }
    prediction_features = set(model.get("prediction_features", ()))
    if prediction_features & prohibited:
        raise UnifiedPricingReleaseError(
            "raw source metadata or geography entered the estimator prediction features"
        )
    head_prediction_features = model.get("head_prediction_features")
    if not isinstance(head_prediction_features, Mapping):
        raise UnifiedPricingReleaseError(
            "model lacks target-aware prediction-feature lineage"
        )
    crew_identity_fields = {"crew_code", "crew_trade"}
    crew_features = set(head_prediction_features.get("crew_hourly_rate", ()))
    if not crew_identity_fields.issubset(crew_features):
        raise UnifiedPricingReleaseError(
            "crew-rate head does not preserve crew code/trade conditioning"
        )
    for head, features in head_prediction_features.items():
        if head != "crew_hourly_rate" and crew_identity_fields.intersection(features):
            raise UnifiedPricingReleaseError(
                f"crew identity leaked into non-crew estimator head: {head}"
            )
    crew_head = model_heads.get("crew_hourly_rate")
    if not isinstance(crew_head, Mapping):
        raise UnifiedPricingReleaseError("model lacks crew-rate head")
    lookup_levels = crew_head.get("lookup_levels")
    if (
        not isinstance(lookup_levels, list)
        or not lookup_levels
        or not isinstance(lookup_levels[0], Mapping)
        or lookup_levels[0].get("name")
        != "crew_scope_action_unit_tier_material"
    ):
        raise UnifiedPricingReleaseError(
            "crew-rate hierarchy does not begin with governed crew identity"
        )


def build_payload() -> dict[str, Any]:
    """Build the aggregate release payload from current local artifacts."""

    summary = _json(SUMMARY_PATH)
    model = _json(MODEL_PATH)
    evaluation = _json(EVALUATION_PATH)
    aggregates = _canonical_aggregates(CANONICAL_PATH)
    disposition_ledger = _disposition_ledger(DISPOSITIONS_PATH)
    dispositions = disposition_ledger["counts"]
    canonical_sha256 = sha256_file(CANONICAL_PATH)
    insurance_mapping_governance = _insurance_scope_mapping_review_counts()
    _assert_expected_counts(aggregates)
    _assert_cross_artifact_integrity(
        canonical_sha256=canonical_sha256,
        summary=summary,
        model=model,
        evaluation=evaluation,
        aggregates=aggregates,
        disposition_ledger=disposition_ledger,
    )
    artifact_records = {
        "insurance_scope_mapping": _artifact_record(
            INSURANCE_SCOPE_MAPPING_PATH,
            schema_version="insurance-job-scope-crosswalk.v1",
            privacy_classification="authorized_private_row_level_derivative",
            contains_or_may_reproduce_private_row_values=True,
        ),
        "canonical_evidence": _artifact_record(
            CANONICAL_PATH,
            schema_version="canonical-pricing-evidence.v1",
            privacy_classification="authorized_private_row_level_derivative",
            contains_or_may_reproduce_private_row_values=True,
        ),
        "canonical_summary": _artifact_record(
            SUMMARY_PATH,
            schema_version="canonical-pricing-evidence-summary.v1",
            privacy_classification="privacy_safe_aggregate_local_artifact",
            contains_or_may_reproduce_private_row_values=False,
        ),
        "model": _artifact_record(
            MODEL_PATH,
            schema_version="unified-pricing-estimator-artifact.v1",
            privacy_classification=(
                "authorized_private_derived_model_may_reproduce_source_values"
            ),
            contains_or_may_reproduce_private_row_values=True,
        ),
        "evaluation": _artifact_record(
            EVALUATION_PATH,
            schema_version="unified-pricing-evaluation-artifact.v1",
            privacy_classification="privacy_safe_aggregate_local_artifact",
            contains_or_may_reproduce_private_row_values=False,
        ),
        "dispositions": _artifact_record(
            DISPOSITIONS_PATH,
            schema_version="unified-pricing-dispositions.v1",
            privacy_classification="authorized_private_row_level_derivative",
            contains_or_may_reproduce_private_row_values=True,
        ),
    }
    state_adjustment = _state_adjustment_record()
    governance_policy = _governance_policy_record()
    head_serving_policies = build_head_serving_policies(
        evaluation,
        release_version=RELEASE_VERSION,
        artifact_hashes={
            "model": artifact_records["model"]["sha256"],
            "evaluation": artifact_records["evaluation"]["sha256"],
            "canonical_evidence": artifact_records["canonical_evidence"]["sha256"],
            "dispositions": artifact_records["dispositions"]["sha256"],
            "state_adjustment": state_adjustment["sha256"],
        },
    )
    return {
        "schema_version": "unified-pricing-release-manifest.v2",
        "release_version": RELEASE_VERSION,
        "evaluation_version": evaluation.get("head_evaluation_report_version"),
        "generator_version": GENERATOR_VERSION,
        "effective_at": EFFECTIVE_AT,
        "effective_at_semantic": (
            "release_candidate_business_effective_date_not_generation_timestamp"
        ),
        "governance_policy": governance_policy,
        "architecture": {
            "application_count": 1,
            "estimator_artifact_count": 1,
            "architecture_semantic": (
                "one canonical source-aware evidence table and one governed "
                "estimator with target-aware compatibility heads"
            ),
            "source_systems": sorted(EXPECTED_SOURCE_RECORD_COUNTS),
            "cross_partition_pooling": False,
            "raw_source_metadata_unconstrained_prediction_allowed": False,
            "governed_namespace_key_role": (
                "scope_identity_compatibility_firewall_and_fallback"
            ),
            "geography_is_prediction_feature": False,
            "state_adjustment_applied_after_model_lookup": False,
            "state_adjustment_version": STATE_MULTIPLIER_VERSION,
            "state_adjustment_validation_status": (
                "provisional_benchmark_adjustment"
            ),
            "state_adjustment_accuracy_claim": False,
            "streamlit_entrypoint": "app/unified_pricing_calculator.py",
            "streamlit_deployment_entrypoint": (
                "scripts/run_unified_pricing_app.py"
            ),
            "streamlit_direct_launch_supported": False,
            "streamlit_launcher_preflight_attestation_version": (
                LAUNCHER_PREFLIGHT_ATTESTATION_VERSION
            ),
            "public_lookup_disclosure_policy_version": (
                PUBLIC_LOOKUP_DISCLOSURE_POLICY_VERSION
            ),
            "public_lookup_minimum_row_count": (
                PUBLIC_LOOKUP_MINIMUM_ROW_COUNT
            ),
            "public_lookup_minimum_family_count": (
                PUBLIC_LOOKUP_MINIMUM_FAMILY_COUNT
            ),
            "public_lookup_singleton_cells_allowed": False,
            "public_lookup_published_levels": PUBLIC_LOOKUP_PUBLISHED_LEVELS,
            "public_lookup_complementary_suppression_policy": (
                PUBLIC_LOOKUP_COMPLEMENTARY_SUPPRESSION_POLICY
            ),
            "public_choice_disclosure_policy_version": (
                PUBLIC_CHOICE_DISCLOSURE_POLICY_VERSION
            ),
            "public_choice_minimum_row_count": (
                PUBLIC_CHOICE_MINIMUM_ROW_COUNT
            ),
            "public_choice_minimum_family_count": (
                PUBLIC_CHOICE_MINIMUM_FAMILY_COUNT
            ),
            "public_choice_singleton_projections_allowed": False,
            "public_choice_description_policy": (
                PUBLIC_CHOICE_DESCRIPTION_POLICY
            ),
            "public_choice_identifier_policy": (
                PUBLIC_CHOICE_IDENTIFIER_POLICY
            ),
            "public_lookup_value_policy_version": (
                PUBLIC_LOOKUP_VALUE_POLICY_VERSION
            ),
            "public_lookup_monetary_bucket_width": (
                PUBLIC_LOOKUP_MONETARY_BUCKET_WIDTH
            ),
            "public_lookup_productivity_bucket_width": (
                PUBLIC_LOOKUP_PRODUCTIVITY_BUCKET_WIDTH
            ),
            "public_lookup_private_target_value_reproduction_allowed": False,
            "streamlit_default_model_path": (
                "artifacts/unified_pricing_estimator.v1.json"
            ),
            "streamlit_default_evidence_path": (
                "data/processed/pricing/canonical_pricing_evidence.v1.csv"
            ),
            "streamlit_default_dispositions_path": (
                "data/processed/pricing/unified_pricing_dispositions.v1.csv"
            ),
            "streamlit_default_evaluation_path": (
                "data/processed/pricing/unified_pricing_evaluation.v1.json"
            ),
            "streamlit_model_path_environment_variable": (
                "REALBOOKS_UNIFIED_PRICING_MODEL"
            ),
            "streamlit_evidence_path_environment_variable": (
                "REALBOOKS_CANONICAL_PRICING_EVIDENCE"
            ),
            "streamlit_dispositions_path_environment_variable": (
                "REALBOOKS_UNIFIED_PRICING_DISPOSITIONS"
            ),
            "streamlit_evaluation_path_environment_variable": (
                "REALBOOKS_UNIFIED_PRICING_EVALUATION"
            ),
            "streamlit_default_release_path": (
                "data/manifests/unified_pricing_release.v2.json"
            ),
            "streamlit_default_state_multipliers_path": (
                "data/reference/florida_rebased_state_multipliers.v1.csv"
            ),
            "streamlit_state_multipliers_path_environment_variable": (
                "REALBOOKS_STATE_MULTIPLIERS"
            ),
            "streamlit_release_path_environment_variable": (
                "REALBOOKS_UNIFIED_PRICING_RELEASE"
            ),
            "streamlit_release_sha256_environment_variable": (
                "REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256"
            ),
            "streamlit_release_override_policy": (
                "an overridden release path requires an independently supplied "
                "matching SHA-256"
            ),
            "streamlit_asset_mode_environment_variable": SERVING_ASSET_MODE_ENV,
            "streamlit_default_asset_mode": DEFAULT_SERVING_ASSET_MODE,
            "streamlit_private_local_mode_requires_explicit_selection": True,
            "streamlit_release_hash_binding": (
                "full manifest and state-adjustment hashes validate loading only; "
                "governed response and export lineage uses the display-filtered "
                "governed release fingerprint"
            ),
            "streamlit_governed_release_fingerprint_version": (
                GOVERNED_RELEASE_FINGERPRINT_VERSION
            ),
            "streamlit_calculator_version": CALCULATOR_VERSION,
            "streamlit_allowance_calculation_version": (
                ALLOWANCE_CALCULATION_VERSION
            ),
            "streamlit_project_calculation_version": PROJECT_CALCULATION_VERSION,
            "streamlit_project_note_version": PROJECT_NOTE_VERSION,
            "streamlit_project_output_fingerprint_version": (
                PROJECT_OUTPUT_FINGERPRINT_VERSION
            ),
            "streamlit_default_workflow": "Project",
            "streamlit_available_workflows": ["Project", "Quick estimator"],
            "streamlit_multi_scope_project_enabled": True,
            "geography_identity_contract_path": (
                "data/reference/property_pricing_contract.v1.json"
            ),
            "geography_identity_contract_sha256": sha256_file(
                PROPERTY_PRICING_CONTRACT_PATH
            ),
            "geography_identity_contract_version": (
                PROPERTY_PRICING_CONTRACT_VERSION
            ),
            "geography_identity_crosswalk_path": (
                "data/reference/k5_zip_county_cbsa_crosswalk.csv"
            ),
            "geography_identity_crosswalk_sha256": sha256_file(
                IDENTITY_CROSSWALK_PATH
            ),
            "geography_identity_crosswalk_version": IDENTITY_CROSSWALK_VERSION,
            "geography_identity_has_price_effect": False,
            "geography_market_contract_path": (
                "data/contracts/governance/geography_market_challenger.v1.json"
            ),
            "geography_market_contract_sha256": sha256_file(
                GEOGRAPHY_MARKET_CONTRACT_PATH
            ),
            "geography_market_contract_version": (
                GEOGRAPHY_MARKET_CONTRACT_VERSION
            ),
            "geography_market_evaluation_path": (
                "reports/geography_market_challenger.v1.json"
            ),
            "geography_market_evaluation_sha256": sha256_file(
                GEOGRAPHY_MARKET_REPORT_PATH
            ),
            "geography_market_evaluation_version": (
                GEOGRAPHY_MARKET_REPORT_VERSION
            ),
            "geography_identity_layer_version": (
                "calculator-geography-identity.v2"
            ),
            "provisional_benchmark_overlay_version": (
                "provisional-benchmark-overlay.v1"
            ),
            "learned_market_effect_version": "learned-market-effect.v1",
            "learned_market_effect_status": "NOT_READY",
            "learned_market_effect_weight": 0.0,
            "learned_market_effect_production_promoted": False,
            "account_personalization_contract_path": (
                "data/contracts/governance/account_personalization_research.v1.json"
            ),
            "account_personalization_contract_sha256": sha256_file(
                ACCOUNT_PERSONALIZATION_CONTRACT_PATH
            ),
            "account_personalization_contract_version": (
                ACCOUNT_PERSONALIZATION_CONTRACT_VERSION
            ),
            "account_personalization_report_path": (
                "reports/account_personalization_research.v1.json"
            ),
            "account_personalization_report_sha256": sha256_file(
                ACCOUNT_PERSONALIZATION_REPORT_PATH
            ),
            "account_personalization_report_version": (
                ACCOUNT_PERSONALIZATION_REPORT_VERSION
            ),
            "account_personalization_status": "NOT_READY",
            "account_personalization_enabled_by_default": False,
            "account_personalization_production_enabled": False,
            "account_personalization_current_eligible_outcomes": 0,
            "account_personalization_applied_factor": 1.0,
            "account_personalization_preserves_baseline_bytes": True,
            "streamlit_contingency_rate": CONTINGENCY_RATE,
            "streamlit_stale_result_blocking": True,
            "streamlit_default_serving_mode": GOVERNED_RECOMMENDATION,
            "streamlit_available_serving_modes": [
                GOVERNED_RECOMMENDATION,
                INTERNAL_RESEARCH,
            ],
            "head_serving_policy_version": HEAD_SERVING_POLICY_VERSION,
            "release_governance_policy_version": GOVERNANCE_POLICY_VERSION,
            "streamlit_flow": (
                "default Project basket; governed priority-scope default with explicit "
                "full-catalog search; technical detail only when price differs; quantity, "
                "unit, edit/remove/override; state and "
                "ZIP identity; calculate; policy-labeled result or explicit abstention; "
                "immutable note and reconciled CSV/PDF exports; Quick estimator on the "
                "same adapter"
            ),
            "streamlit_product_head_roles": [
                "all_in_unit_cost_predictive",
                "job_scope_planning_prior",
            ],
            "component_breakdown_partitions": [
                "labor_unit_cost",
                "material_unit_cost",
                "equipment_unit_cost",
            ],
            "component_breakdown_is_non_additive": True,
            "component_breakdown_reconciles_to_all_in_base": True,
            "lookup_cell_source_lineage_required": True,
            "production_promotion_summary": production_promotion_summary(
                head_serving_policies
            ),
            "accuracy_claim": False,
            "production_database_writes_authorized": False,
        },
        "population": {
            "source_record_count": sum(EXPECTED_SOURCE_RECORD_COUNTS.values()),
            "evidence_record_count": EXPECTED_EVIDENCE_RECORD_COUNT,
            "source_record_counts": aggregates["source_record_counts"],
            "evidence_record_counts": aggregates["evidence_record_counts"],
            "compatibility_status_counts": aggregates[
                "compatibility_status_counts"
            ],
            "estimator_use_counts": aggregates["estimator_use_counts"],
            "estimator_eligible_count": EXPECTED_ESTIMATOR_ADMITTED_COUNT,
            "estimator_eligible_counts_by_source": aggregates[
                "estimator_eligible_counts"
            ],
            "eligible_for_geographic_effect_counts_by_source": aggregates[
                "eligible_for_geographic_effect_counts"
            ],
            "disposition_counts": dispositions,
            "disposition_ledger": {
                key: disposition_ledger[key]
                for key in (
                    "schema_version",
                    "logical_sha256",
                    "row_count",
                    "admitted_row_count",
                )
            },
        },
        "state_adjustment": state_adjustment,
        "head_serving_policies": head_serving_policies,
        "source_governance": {
            "insurance_2026_q2": {
                "role": "authoritative_costbook_training_truth",
                "grain": "source unit and separate component/crew targets",
                "geography_precision": "unknown",
                "observed_outcome": False,
                "scope_mapping_version": "insurance-job-scope-crosswalk.v1",
                "scope_mapping_source_row_count": 11_649,
                "cross_source_scope_bridge": "partially_established_direct_unit_only",
                "assembly_component_job_cost_promotion": False,
                "unseen_mapping_key_policy": "fail_closed_to_manual_review",
                **insurance_mapping_governance,
            },
            "faster_freedom": {
                "role": "static_catalog_prior",
                "grain": "controlled source unit or source-basis job",
                "price_adjustment_version": "faster-freedom-stl-cpi-adjustment.v1",
                "cpi_series": "CUURS24BSA0",
                "cpi_reference_period": "2025-06",
                "cpi_effective_period": "2026-06",
                "cpi_factor": "1.029004019347367",
                "scope_eligibility": (
                    "native_scope_anchor_with_governed_insurance_direct_unit_bridge"
                ),
                "cross_source_scope_bridge": "partially_established",
                "component_share_role": "engineering_planning_prior_only",
                "component_share_truth_claim": False,
                "geographic_evidence": False,
                "evaluation_truth": False,
            },
            "k5": {
                "role": "first_party_historical_billing_record",
                "grain": "historical transaction total or line-item total",
                "direct_unit_cost_labels": 0,
                "final_paid_claim": False,
            },
            "realbooks": {
                "role": "system_allowance",
                "source_environment": "authorized_development_database",
                "reconstructed_source_record_count": 613,
                "calculation_count": 116,
                "production_point_in_time_verified": False,
                "historical_membership_verified": False,
                "estimator_eligible_count": 0,
                "blocker": (
                    "source-graph gates, missing reviewed granular scope mapping, "
                    "and missing quantity/unit evidence"
                ),
            },
            "synthetic": {
                "admitted_count": 0,
                "default_training_eligible": False,
                "default_evaluation_eligible": False,
                "default_reporting_eligible": False,
            },
        },
        "model": {
            "schema_version": model.get("schema_version"),
            "model_version": model.get("model_version"),
            "canonical_evidence_contract_version": model.get(
                "canonical_evidence_contract_version"
            ),
            "weighting_policy_version": model.get("weighting_policy_version"),
            "split_policy_version": model.get("split_policy_version"),
            "trained_head_count": len(model.get("heads", {})),
            "prediction_features": model.get("prediction_features"),
            "head_prediction_features": model.get("head_prediction_features"),
            "crew_rate_highest_hierarchy_level": (
                model["heads"]["crew_hourly_rate"]["lookup_levels"][0]["name"]
            ),
            "head_results": _head_summary(model, evaluation),
            "evaluation_policy_version": evaluation.get(
                "evaluation_policy_version"
            ),
            "promotion_decision": evaluation.get("promotion_decision"),
            "split": evaluation.get("split"),
            "training_governance_controls": model.get(
                "training_governance_controls"
            ),
            "controls": evaluation.get("controls"),
        },
        "artifacts": artifact_records,
        "input_fingerprint": _tracked_input_fingerprint(),
        "limitations": [
            "The 613 RealBooks records are a development-database reconstruction, not a verified production point-in-time snapshot.",
            "Zero RealBooks rows pass current estimator admission; no RealBooks allowance calibration is claimed.",
            "The Insurance scope bridge covers all 11,518 item families, but only 3 exact soffit-installation families have rule-generated approval for cross-source pooling; there are 0 signed human approvals and 11,515 families remain quarantined.",
            "Labor, material, and equipment are explanatory allocations reconciled inside the governed all-in price. The labor and material heads are not promoted accuracy claims, and Faster Freedom component shares are engineering planning priors.",
            "Evidence-holdout diagnostics are not contractor-bid, final-paid, geographic, or production-accuracy validation.",
            "The unified Streamlit calculator is an internal candidate. Its geography-neutral base lookup has no legacy or synthetic fallback; the separately governed state factor is a provisional benchmark, not local observed truth.",
            "The serialized estimator is private-derived: lookup aggregates can reproduce exact source values, so the full model must remain ignored and must not be published. Only an independently authorized derived bundle may cross the public boundary, and only after exact evidence-based model reconstruction, three-row/three-family suppression, and versioned bucket coarsening that forbids reproduction of every admitted private target value.",
            "No production database write is implemented or authorized by this release.",
        ],
    }


def serialize(payload: Mapping[str, Any]) -> str:
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def _metric(value: object) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def _percent(value: object) -> str:
    if value is None:
        return "—"
    return f"{float(value):+.2%}"


def render_report(payload: Mapping[str, Any]) -> str:
    """Render a privacy-safe human view from the tracked manifest only."""

    population = payload["population"]
    model = payload["model"]
    lines = [
        "# Unified Pricing Release Evidence",
        "",
        (
            "This report is generated from "
            "`data/manifests/unified_pricing_release.v2.json`. It describes one "
            "canonical, source-aware pricing table and one governed estimator "
            "artifact with target-aware heads. Source systems are provenance and "
            "financial semantics—not competing applications."
        ),
        "",
        (
            "Governed model identity: `"
            + str(model["model_version"])
            + "`; canonical evidence contract: `"
            + str(model["canonical_evidence_contract_version"])
            + "`; evaluation: `"
            + str(payload["evaluation_version"])
            + "`."
        ),
        "",
        "## Candidate verdict",
        "",
        "The pipeline and local Streamlit calculator are internal candidates. They "
        "are not production-promoted, do not authorize database writes, and make no "
        "contractor-bid, final-paid, local-geographic, or production-accuracy claim.",
        "",
        "The calculator defaults to governed recommendation mode. The current "
        "`base_unit_cost` head is rejected and `scope_job_cost` is prior-only, so "
        "neither can return a recommended allowance. Explicit internal research "
        "mode labels them `Candidate estimate` and `Planning prior` respectively.",
        "",
        "Head evaluation decisions are automated governance evidence, not human "
        "production approvals. The current release has no production-promotion "
        "record for any head. A future production promotion must be separately "
        "reviewer-approved, versioned, and hash-bound. Hash validation detects "
        "missing, stale, inconsistent, or dependency-tampered artifacts, but "
        "cannot prove authenticity against a coherent rewrite of both a trusted "
        "manifest and its hashes without an external signature or attestation.",
        "",
        (
            "Procedural release rules are versioned in `"
            + str(payload["governance_policy"]["path"])
            + "` and hash-bound here as `"
            + str(payload["governance_policy"]["version"])
            + "`. Current counts and head decisions remain authoritative only in "
            "this release manifest."
        ),
        "",
        "## Population",
        "",
        f"- Source records: **{population['source_record_count']:,}**.",
        f"- Target-aware evidence records: **{population['evidence_record_count']:,}**.",
        f"- Estimator-admitted evidence records: **{population['estimator_eligible_count']:,}**.",
        "- Synthetic records admitted: **0**.",
        "",
        "| Source | Source records | Evidence records | Estimator-admitted | Role / compatible grain |",
        "|---|---:|---:|---:|---|",
    ]
    role_labels = {
        "insurance_2026_q2": "Authorized costbook unit/component/crew targets",
        "faster_freedom": "CPI-adjusted native-namespace planning prior",
        "k5": "Historical transaction/line-item totals",
        "realbooks": "System-allowance calibration only",
    }
    for source in sorted(population["source_record_counts"]):
        lines.append(
            f"| `{source}` | {population['source_record_counts'][source]:,} | "
            f"{population['evidence_record_counts'][source]:,} | "
            f"{population['estimator_eligible_counts_by_source'][source]:,} | "
            f"{role_labels[source]} |"
        )
    lines.extend(
        [
            "",
            "The 613 RealBooks rows reproduce the 116-calculation count gate from "
            "an authorized development-database reconstruction. They are not a "
            "verified production point-in-time snapshot, and all 613 currently "
            "remain outside estimator fit because no row passes the complete "
            "source-graph, reviewed mapping, unit, and quantity gates.",
            "",
            "Faster Freedom prices use BLS series `CUURS24BSA0`: June 2025 "
            "`293.580` to June 2026 `302.095`, factor "
            "`1.029004019347367`. Fixed/item/range values round upward to $50 and "
            "square-foot rates upward to $0.05. These are native-namespace prior "
            "anchors, not geographic observations or Insurance scope identities.",
            "",
            "## Estimator heads and evidence holdout",
            "",
            f"The artifact contains **{model['trained_head_count']}** trained "
            "target-aware heads. The table below reports governed evidence-holdout "
            "diagnostics only; it is not a production-accuracy scorecard.",
            "",
            "| Head | Training status | Decision | Fit rows | Holdout rows | MAE | Baseline MAE | MAE improvement | P95 AE | Coverage |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, head in model["head_results"].items():
        metrics = head["metrics"] or {}
        baseline = head["baseline_metrics"] or {}
        promotion = head["promotion_decision"] or {}
        lines.append(
            f"| `{name}` | `{head['training_status']}` | "
            f"`{promotion.get('decision', 'not_evaluated')}` | "
            f"{head['fit_row_count']:,} | {head['evaluation_truth_rows']:,} | "
            f"{_metric(metrics.get('mae'))} | "
            f"{_metric(baseline.get('mae'))} | "
            f"{_percent(head['mae_relative_improvement'])} | "
            f"{_metric(metrics.get('p95_absolute_error'))} | "
            f"{_metric(head['prediction_coverage'])} |"
        )
    lines.extend(
        [
            "",
            "Controls: leakage-group hashing plus source-specific overlap audits "
            "prevent declared duplicate/assembly leakage; evidence-family weighting "
            "prevents row-volume domination without becoming a blanket split key; "
            "raw source metadata and geography are excluded as unconstrained "
            "predictors; governed namespace remains a scope-identity/compatibility "
            "fallback firewall; preserved crew code/trade condition only the "
            "crew-rate head before its unchanged broader fallbacks; units and financial "
            "grains never fall back across compatibility heads; priors and "
            "calibration targets are not scored as outcomes.",
            "K5 or RealBooks weighting-family labels may appear in both partitions "
            "when their records belong to distinct source-native leakage groups. "
            "That condition is explicitly audited and allowed; every source must "
            "still have zero `leakage_group_id` overlap. Insurance and Faster "
            "Freedom must also have zero weighting-family overlap.",
            "",
            "## Run the internal calculator through the fail-closed entrypoint",
            "",
            "The local model, canonical table, precomputed disposition ledger, "
            "and evaluation artifact are required and are intentionally "
            "not bundled in a clean clone:",
            "",
            "```bash",
            "export REALBOOKS_PRICING_ASSET_MODE=private_local",
            "python scripts/run_unified_pricing_app.py -- --server.headless true",
            "```",
            "",
            "The calculator exposes controlled-scope and state selectors, governed "
            "unit and quantity inputs, and a single Calculate action. It displays "
            "the provisional state benchmark separately after the geography-neutral "
            "model lookup without applying it, applies the versioned 10% contingency "
            "to the governed geography-neutral amount, shows only contributing "
            "lookup-cell sources plus matching hierarchy, and "
            "hides a result immediately when any input becomes stale.",
            "The 50-state table is version `florida-rebased-state-multipliers.v1`, "
            "rebased to Florida/Sarasota at 1.0000. It is a Cost To Renovate "
            "benchmark prior, not a learned state effect, contractor outcome, or "
            "county/ZIP precision claim.",
            "",
            "Private-local defaults are "
            "`artifacts/unified_pricing_estimator.v1.json` "
            "(`REALBOOKS_UNIFIED_PRICING_MODEL`), "
            "`data/processed/pricing/canonical_pricing_evidence.v1.csv` "
            "(`REALBOOKS_CANONICAL_PRICING_EVIDENCE`), "
            "`data/processed/pricing/unified_pricing_dispositions.v1.csv` "
            "(`REALBOOKS_UNIFIED_PRICING_DISPOSITIONS`), and "
            "`data/processed/pricing/unified_pricing_evaluation.v1.json` "
            "(`REALBOOKS_UNIFIED_PRICING_EVALUATION`). The required release manifest "
            "defaults to `data/manifests/unified_pricing_release.v2.json` and may be "
            "overridden with `REALBOOKS_UNIFIED_PRICING_RELEASE` only when its "
            "independent expected digest is supplied in "
            "`REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256`. The app verifies "
            "the model, table, disposition, evaluation, and state-multiplier "
            "hashes against "
            "their records in that release and fails closed on stale "
            "hashes, missing artifacts, unsupported targets, or synthetic evidence. "
            "The state table defaults to "
            "`data/reference/florida_rebased_state_multipliers.v1.csv` and may be "
            "overridden with `REALBOOKS_STATE_MULTIPLIERS`; "
            "unapproved geography still cannot enter model prediction features, "
            "and the state benchmark remains an unapplied post-model metadata layer.",
            "The local serialized model is private-derived. Singleton-support "
            "lookup cells may reproduce exact source values, so the model remains "
            "ignored and is not a privacy-safe artifact to publish. The authorized "
            "public derivation must first reconstruct the model exactly from retained "
            "admitted evidence, suppress cells below three rows or families, and apply "
            "the versioned bucket policy so no serialized lookup value equals any "
            "admitted private target.",
            "",
            "## Reproducibility",
            "",
            "```bash",
            "python scripts/build_unified_pricing_release.py --check",
            "python scripts/build_unified_pricing_release.py --local-preflight",
            "```",
            "",
            "The first command validates tracked contracts, fingerprints, and this "
            "report without private files. The second additionally hashes and "
            "reconciles every local canonical/model/evaluation/disposition artifact.",
            "",
        ]
    )
    return "\n".join(lines)


def validate_tracked_release(payload: Mapping[str, Any]) -> None:
    """Validate tracked structure and fingerprints without private inputs."""

    if payload.get("schema_version") != "unified-pricing-release-manifest.v2":
        raise UnifiedPricingReleaseError("unexpected unified release schema")
    if payload.get("release_version") != RELEASE_VERSION:
        raise UnifiedPricingReleaseError("unexpected unified release version")
    if payload.get("evaluation_version") != "unified-pricing-head-evaluation.v1":
        raise UnifiedPricingReleaseError("unexpected head evaluation version")
    if payload.get("generator_version") != GENERATOR_VERSION:
        raise UnifiedPricingReleaseError("unexpected unified release generator")
    if payload.get("effective_at") != EFFECTIVE_AT or "generated_at" in payload:
        raise UnifiedPricingReleaseError(
            "release must use the pinned business effective date, not a fabricated timestamp"
        )
    expected_governance_policy = _governance_policy_record()
    if payload.get("governance_policy") != expected_governance_policy:
        raise UnifiedPricingReleaseError(
            "tracked release governance policy is missing, stale, or inconsistent"
        )
    architecture = payload.get("architecture")
    population = payload.get("population")
    if not isinstance(architecture, Mapping) or not isinstance(population, Mapping):
        raise UnifiedPricingReleaseError("unified release lacks architecture/population")
    if architecture.get("application_count") != 1:
        raise UnifiedPricingReleaseError("release must describe one pricing application")
    if architecture.get("estimator_artifact_count") != 1:
        raise UnifiedPricingReleaseError("release must describe one estimator artifact")
    if architecture.get("accuracy_claim") is not False:
        raise UnifiedPricingReleaseError("release cannot make an accuracy claim")
    if architecture.get("production_database_writes_authorized") is not False:
        raise UnifiedPricingReleaseError("release cannot authorize production writes")
    expected_calculator_controls = {
        "streamlit_calculator_version": CALCULATOR_VERSION,
        "streamlit_allowance_calculation_version": ALLOWANCE_CALCULATION_VERSION,
        "streamlit_project_calculation_version": PROJECT_CALCULATION_VERSION,
        "streamlit_multi_scope_project_enabled": True,
        "streamlit_contingency_rate": CONTINGENCY_RATE,
        "streamlit_stale_result_blocking": True,
        "streamlit_default_serving_mode": GOVERNED_RECOMMENDATION,
        "streamlit_available_serving_modes": [
            GOVERNED_RECOMMENDATION,
            INTERNAL_RESEARCH,
        ],
        "head_serving_policy_version": HEAD_SERVING_POLICY_VERSION,
        "release_governance_policy_version": GOVERNANCE_POLICY_VERSION,
        "streamlit_asset_mode_environment_variable": SERVING_ASSET_MODE_ENV,
        "streamlit_default_asset_mode": DEFAULT_SERVING_ASSET_MODE,
        "streamlit_private_local_mode_requires_explicit_selection": True,
        "streamlit_deployment_entrypoint": "scripts/run_unified_pricing_app.py",
        "streamlit_direct_launch_supported": False,
        "streamlit_launcher_preflight_attestation_version": (
            LAUNCHER_PREFLIGHT_ATTESTATION_VERSION
        ),
        "public_lookup_disclosure_policy_version": (
            PUBLIC_LOOKUP_DISCLOSURE_POLICY_VERSION
        ),
        "public_lookup_minimum_row_count": PUBLIC_LOOKUP_MINIMUM_ROW_COUNT,
        "public_lookup_minimum_family_count": (
            PUBLIC_LOOKUP_MINIMUM_FAMILY_COUNT
        ),
        "public_lookup_singleton_cells_allowed": False,
        "public_lookup_published_levels": PUBLIC_LOOKUP_PUBLISHED_LEVELS,
        "public_lookup_complementary_suppression_policy": (
            PUBLIC_LOOKUP_COMPLEMENTARY_SUPPRESSION_POLICY
        ),
        "public_choice_disclosure_policy_version": (
            PUBLIC_CHOICE_DISCLOSURE_POLICY_VERSION
        ),
        "public_choice_minimum_row_count": PUBLIC_CHOICE_MINIMUM_ROW_COUNT,
        "public_choice_minimum_family_count": (
            PUBLIC_CHOICE_MINIMUM_FAMILY_COUNT
        ),
        "public_choice_singleton_projections_allowed": False,
        "public_choice_description_policy": PUBLIC_CHOICE_DESCRIPTION_POLICY,
        "public_choice_identifier_policy": PUBLIC_CHOICE_IDENTIFIER_POLICY,
        "public_lookup_value_policy_version": PUBLIC_LOOKUP_VALUE_POLICY_VERSION,
        "public_lookup_monetary_bucket_width": (
            PUBLIC_LOOKUP_MONETARY_BUCKET_WIDTH
        ),
        "public_lookup_productivity_bucket_width": (
            PUBLIC_LOOKUP_PRODUCTIVITY_BUCKET_WIDTH
        ),
        "public_lookup_private_target_value_reproduction_allowed": False,
        "streamlit_product_head_roles": [
            "all_in_unit_cost_predictive",
            "job_scope_planning_prior",
        ],
        "lookup_cell_source_lineage_required": True,
        "state_adjustment_applied_after_model_lookup": False,
        "state_adjustment_version": STATE_MULTIPLIER_VERSION,
        "state_adjustment_validation_status": (
            "provisional_benchmark_adjustment"
        ),
        "state_adjustment_accuracy_claim": False,
        "geography_market_contract_path": (
            "data/contracts/governance/geography_market_challenger.v1.json"
        ),
        "geography_market_contract_sha256": sha256_file(
            GEOGRAPHY_MARKET_CONTRACT_PATH
        ),
        "geography_market_contract_version": GEOGRAPHY_MARKET_CONTRACT_VERSION,
        "geography_market_evaluation_path": (
            "reports/geography_market_challenger.v1.json"
        ),
        "geography_market_evaluation_sha256": sha256_file(
            GEOGRAPHY_MARKET_REPORT_PATH
        ),
        "geography_market_evaluation_version": GEOGRAPHY_MARKET_REPORT_VERSION,
        "geography_identity_layer_version": "calculator-geography-identity.v2",
        "provisional_benchmark_overlay_version": (
            "provisional-benchmark-overlay.v1"
        ),
        "learned_market_effect_version": "learned-market-effect.v1",
        "learned_market_effect_status": "NOT_READY",
        "learned_market_effect_weight": 0.0,
        "learned_market_effect_production_promoted": False,
        "account_personalization_contract_path": (
            "data/contracts/governance/account_personalization_research.v1.json"
        ),
        "account_personalization_contract_sha256": sha256_file(
            ACCOUNT_PERSONALIZATION_CONTRACT_PATH
        ),
        "account_personalization_contract_version": (
            ACCOUNT_PERSONALIZATION_CONTRACT_VERSION
        ),
        "account_personalization_report_path": (
            "reports/account_personalization_research.v1.json"
        ),
        "account_personalization_report_sha256": sha256_file(
            ACCOUNT_PERSONALIZATION_REPORT_PATH
        ),
        "account_personalization_report_version": (
            ACCOUNT_PERSONALIZATION_REPORT_VERSION
        ),
        "account_personalization_status": "NOT_READY",
        "account_personalization_enabled_by_default": False,
        "account_personalization_production_enabled": False,
        "account_personalization_current_eligible_outcomes": 0,
        "account_personalization_applied_factor": 1.0,
        "account_personalization_preserves_baseline_bytes": True,
    }
    for field, expected in expected_calculator_controls.items():
        if architecture.get(field) != expected:
            raise UnifiedPricingReleaseError(
                f"release calculator control {field} is stale"
            )
    policies = payload.get("head_serving_policies")
    if not isinstance(policies, Mapping):
        raise UnifiedPricingReleaseError("release lacks head-specific serving policy")
    try:
        validate_head_serving_policies(policies)
        validate_release_promotion_summary(architecture, policies)
    except ValueError as exc:
        raise UnifiedPricingReleaseError(str(exc)) from exc
    for partition in ("base_unit_cost", "scope_job_cost"):
        policy = policies.get(partition)
        if not isinstance(policy, Mapping):
            raise UnifiedPricingReleaseError(
                f"release lacks {partition} serving policy"
            )
        if policy.get("production_promotion") is not None:
            raise UnifiedPricingReleaseError(
                f"current release cannot production-promote {partition}"
            )
    state_adjustment = payload.get("state_adjustment")
    if state_adjustment != _state_adjustment_record():
        raise UnifiedPricingReleaseError(
            "tracked state-adjustment lineage is stale"
        )
    if population.get("source_record_count") != sum(
        EXPECTED_SOURCE_RECORD_COUNTS.values()
    ):
        raise UnifiedPricingReleaseError("tracked release source count is stale")
    if population.get("evidence_record_count") != EXPECTED_EVIDENCE_RECORD_COUNT:
        raise UnifiedPricingReleaseError("tracked release evidence count is stale")
    if (
        population.get("estimator_eligible_count")
        != EXPECTED_ESTIMATOR_ADMITTED_COUNT
    ):
        raise UnifiedPricingReleaseError("tracked release admitted count is stale")
    disposition_ledger = population.get("disposition_ledger")
    if not isinstance(disposition_ledger, Mapping):
        raise UnifiedPricingReleaseError("tracked release lacks disposition identity")
    if disposition_ledger.get("row_count") != EXPECTED_EVIDENCE_RECORD_COUNT:
        raise UnifiedPricingReleaseError("tracked disposition ledger count is stale")
    if (
        disposition_ledger.get("admitted_row_count")
        != EXPECTED_ESTIMATOR_ADMITTED_COUNT
    ):
        raise UnifiedPricingReleaseError("tracked disposition admission count is stale")
    ledger_digest = disposition_ledger.get("logical_sha256")
    if not isinstance(ledger_digest, str) or len(ledger_digest) != 64:
        raise UnifiedPricingReleaseError("tracked disposition ledger lacks SHA-256")
    source_governance = payload.get("source_governance")
    if not isinstance(source_governance, Mapping):
        raise UnifiedPricingReleaseError("release lacks source governance")
    insurance_governance = source_governance.get("insurance_2026_q2")
    if not isinstance(insurance_governance, Mapping):
        raise UnifiedPricingReleaseError("release lacks Insurance source governance")
    mapping_total = insurance_governance.get("scope_mapping_family_count")
    mapping_approved = insurance_governance.get(
        "scope_mapping_approved_family_count"
    )
    mapping_human_approved = insurance_governance.get(
        "scope_mapping_human_reviewed_approved_family_count"
    )
    mapping_rule_approved = insurance_governance.get(
        "scope_mapping_rule_approved_family_count"
    )
    mapping_decisions = insurance_governance.get(
        "scope_mapping_human_reviewed_decision_family_count"
    )
    if any(
        isinstance(value, bool) or not isinstance(value, int) or value < 0
        for value in (
            mapping_total,
            mapping_approved,
            mapping_human_approved,
            mapping_rule_approved,
            mapping_decisions,
        )
    ):
        raise UnifiedPricingReleaseError(
            "release has invalid Insurance mapping review counts"
        )
    if mapping_approved != mapping_human_approved + mapping_rule_approved:
        raise UnifiedPricingReleaseError(
            "release Insurance rule/human approvals do not reconcile"
        )
    if mapping_human_approved > mapping_decisions or mapping_approved > mapping_total:
        raise UnifiedPricingReleaseError(
            "release Insurance mapping review counts exceed their populations"
        )
    all_approvals_human = insurance_governance.get(
        "scope_mapping_approvals_are_human_reviewed"
    )
    if all_approvals_human is not (
        mapping_approved > 0 and mapping_approved == mapping_human_approved
    ):
        raise UnifiedPricingReleaseError(
            "release Insurance human-review attestation is inconsistent"
        )
    if source_governance.get("realbooks", {}).get("estimator_eligible_count") != 0:
        raise UnifiedPricingReleaseError("tracked release overstates RealBooks eligibility")
    fingerprints = payload.get("input_fingerprint")
    if fingerprints != _tracked_input_fingerprint():
        raise UnifiedPricingReleaseError(
            "tracked input fingerprint is stale; rebuild from final local artifacts"
        )
    artifacts = payload.get("artifacts")
    if not isinstance(artifacts, Mapping):
        raise UnifiedPricingReleaseError("release lacks artifact fingerprints")
    for name, artifact in artifacts.items():
        if not isinstance(artifact, Mapping):
            raise UnifiedPricingReleaseError(f"malformed artifact record: {name}")
        raw_path = artifact.get("path")
        if not isinstance(raw_path, str):
            raise UnifiedPricingReleaseError(f"artifact {name} lacks path")
        path = PurePosixPath(raw_path)
        if path.is_absolute() or ".." in path.parts:
            raise UnifiedPricingReleaseError(f"unsafe artifact path: {raw_path}")
        digest = artifact.get("sha256")
        if not isinstance(digest, str) or len(digest) != 64:
            raise UnifiedPricingReleaseError(f"artifact {name} lacks SHA-256")


def local_preflight(payload: Mapping[str, Any]) -> None:
    """Verify current local artifacts against the tracked release fingerprints."""

    artifacts = payload["artifacts"]
    for name, expected in artifacts.items():
        path = ROOT / expected["path"]
        if not path.is_file():
            raise UnifiedPricingReleaseError(
                f"local preflight requires {_repo_path(path)}"
            )
        if sha256_file(path) != expected["sha256"]:
            raise UnifiedPricingReleaseError(f"local artifact hash mismatch: {name}")
        if path.stat().st_size != expected["file_size"]:
            raise UnifiedPricingReleaseError(f"local artifact size mismatch: {name}")
        if expected["row_count"] is not None:
            rows, columns = _csv_shape(path)
            if rows != expected["row_count"] or columns != expected["column_count"]:
                raise UnifiedPricingReleaseError(f"local artifact shape mismatch: {name}")
    rebuilt = build_payload()
    if serialize(rebuilt) != serialize(payload):
        raise UnifiedPricingReleaseError(
            "local aggregate release payload differs from tracked manifest"
        )


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--from-local",
        action="store_true",
        help="Rebuild the tracked aggregate manifest/report from authorized local artifacts.",
    )
    mode.add_argument(
        "--check",
        action="store_true",
        help="Validate tracked fingerprints/report without requiring private artifacts.",
    )
    mode.add_argument(
        "--local-preflight",
        action="store_true",
        help="Validate tracked release and all local artifact hashes/counts.",
    )
    args = parser.parse_args(argv)
    try:
        if args.from_local:
            payload = build_payload()
            _write(MANIFEST_PATH, serialize(payload))
            _write(REPORT_PATH, render_report(payload))
            print(f"Wrote {_repo_path(MANIFEST_PATH)} and {_repo_path(REPORT_PATH)}")
            return 0
        payload = _json(MANIFEST_PATH)
        validate_tracked_release(payload)
        if not REPORT_PATH.is_file() or REPORT_PATH.read_text(
            encoding="utf-8"
        ) != render_report(payload):
            raise UnifiedPricingReleaseError(
                "privacy-safe release report is missing or stale"
            )
        if args.local_preflight:
            local_preflight(payload)
            print("Unified pricing release and local artifacts are current")
        else:
            print("Unified pricing release is current without private inputs")
        return 0
    except UnifiedPricingReleaseError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
