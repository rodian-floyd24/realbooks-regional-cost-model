"""Immutable prospective-pilot baseline manifest and drift checks."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

from realbooks_cost_model.pricing import interval_utility as iu
from realbooks_cost_model.pricing import positive_billing_estimator as pb
from realbooks_cost_model.pricing import serving_policy as sp


PILOT_BASELINE_ID = "positive-billing-pilot-caab2afe37f66d59.v1"
FROZEN_GOVERNANCE_ADR = (
    "docs/adr/"
    "0014-evidence-tier-serving-global-abstention-and-prospective-pilot-governance.md"
)
FROZEN_ARTIFACT_ID = "caab2afe37f66d59"
FROZEN_ARTIFACT_SHA256 = (
    "244edeb22105de69feca014827ea6e8c0b0a5a721545fe4703cff683fcbd971a"
)
FROZEN_MODEL_VERSION = "positive-billing-partial-pool.v2"
FROZEN_CALIBRATION_VERSION = "positive-billing-log-split-conformal.v2"
FROZEN_VALIDATION_VERSION = "positive-billing-hard-holdout.v2"
FROZEN_FEATURE_CONTRACT_VERSION = "category-subcategory-request-features.v1"
FROZEN_EVIDENCE_POLICY_VERSION = "artifact-support-routing.v1"
FROZEN_INTERVAL_POLICY_VERSION = "relative-width-severity-provisional.v2"
FROZEN_SERVING_POLICY_VERSION = "positive-billing-serving-policy.v1"
FROZEN_CODE_COMMIT = "cbd95de4b0b2ba54fb8ad885d706adca8edc7b14"
FROZEN_TRAINING_SHA256 = (
    "fbff105186bba3db75dc14d3d98e5b1aa96c12d57657bc7af1b34ac8a5536be4"
)
FROZEN_TRAINING_CUTOFF = "2023-09-25"
FROZEN_ARTIFACT_EVIDENCE_POLICY = {
    "supported_subcategory_min_events": 30,
    "source": "serialized_point_fit_support_only",
}
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MANIFEST_PATH = (
    REPOSITORY_ROOT / "docs/pilot/positive_billing_pilot_baseline.json"
)
DEFAULT_ARTIFACT_PATH = (
    REPOSITORY_ROOT / "artifacts/positive_billing_estimator.json"
)
DEFAULT_TRAINING_PATH = (
    REPOSITORY_ROOT / "outputs/canonical_expenses/transactions.csv"
)


@dataclass(frozen=True)
class PilotBaselineValidation:
    valid: bool
    errors: tuple[str, ...]
    pilot_baseline_id: str
    artifact_id: str


def file_sha256(path: str | Path) -> str:
    digest = sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_pilot_manifest(path: str | Path = DEFAULT_MANIFEST_PATH) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("pilot baseline manifest must be a JSON object")
    return payload


def validate_pilot_baseline(
    manifest_path: str | Path = DEFAULT_MANIFEST_PATH,
    artifact_path: str | Path = DEFAULT_ARTIFACT_PATH,
    training_path: str | Path | None = DEFAULT_TRAINING_PATH,
) -> PilotBaselineValidation:
    """Validate frozen metadata against the serialized production artifact."""

    manifest = load_pilot_manifest(manifest_path)
    artifact_file = Path(artifact_path)
    artifact_payload = json.loads(artifact_file.read_text(encoding="utf-8"))
    estimator = pb.load_estimator(artifact_file)
    errors: list[str] = []
    computed_artifact_id = estimator.to_dict()["artifact_id"]

    expected_pairs = {
        "pilot_baseline_id": PILOT_BASELINE_ID,
        "governance_adr": FROZEN_GOVERNANCE_ADR,
        "artifact_id": FROZEN_ARTIFACT_ID,
        "artifact_sha256": FROZEN_ARTIFACT_SHA256,
        "code_commit_generated_from": FROZEN_CODE_COMMIT,
        "model_version": FROZEN_MODEL_VERSION,
        "calibration_version": FROZEN_CALIBRATION_VERSION,
        "validation_version": FROZEN_VALIDATION_VERSION,
        "training_data_fingerprint": FROZEN_TRAINING_SHA256,
        "training_cutoff_date": FROZEN_TRAINING_CUTOFF,
        "feature_contract_version": FROZEN_FEATURE_CONTRACT_VERSION,
        "evidence_policy_version": FROZEN_EVIDENCE_POLICY_VERSION,
        "interval_utility_policy_version": FROZEN_INTERVAL_POLICY_VERSION,
        "serving_policy_version": FROZEN_SERVING_POLICY_VERSION,
    }
    for field, expected in expected_pairs.items():
        if manifest.get(field) != expected:
            errors.append(
                f"{field} mismatch: manifest={manifest.get(field)!r}, expected={expected!r}"
            )

    artifact_expectations = {
        "artifact_id": (estimator.artifact_id, FROZEN_ARTIFACT_ID),
        "artifact_sha256": (file_sha256(artifact_file), FROZEN_ARTIFACT_SHA256),
        "model_version": (estimator.model_version, FROZEN_MODEL_VERSION),
        "calibration_version": (
            estimator.calibration_version,
            FROZEN_CALIBRATION_VERSION,
        ),
        "validation_version": (
            estimator.validation_version,
            FROZEN_VALIDATION_VERSION,
        ),
    }
    for field, (actual, expected) in artifact_expectations.items():
        if actual != expected:
            errors.append(
                f"serialized {field} drift: actual={actual!r}, expected={expected!r}"
            )
    active_policy_versions = {
        "feature_contract_version": (
            sp.FEATURE_CONTRACT_VERSION,
            FROZEN_FEATURE_CONTRACT_VERSION,
        ),
        "evidence_policy_version": (
            sp.EVIDENCE_POLICY_VERSION,
            FROZEN_EVIDENCE_POLICY_VERSION,
        ),
        "interval_utility_policy_version": (
            iu.INTERVAL_UTILITY_POLICY_VERSION,
            FROZEN_INTERVAL_POLICY_VERSION,
        ),
        "serving_policy_version": (
            sp.SERVING_POLICY_VERSION,
            FROZEN_SERVING_POLICY_VERSION,
        ),
    }
    for field, (actual, expected) in active_policy_versions.items():
        if actual != expected:
            errors.append(
                f"active {field} drift: actual={actual!r}, expected={expected!r}"
            )
    if estimator.artifact_id != computed_artifact_id:
        errors.append(
            "serialized artifact_id does not match the artifact payload fingerprint"
        )
    if tuple(manifest.get("request_time_features", ())) != pb.OFFICIAL_REQUEST_TIME_FEATURES:
        errors.append("feature contract mismatch")
    if tuple(artifact_payload.get("request_time_features", ())) != (
        pb.OFFICIAL_REQUEST_TIME_FEATURES
    ):
        errors.append("serialized artifact feature contract mismatch")
    if manifest.get("artifact_evidence_policy") != FROZEN_ARTIFACT_EVIDENCE_POLICY:
        errors.append("manifest artifact evidence policy drift")
    if artifact_payload.get("evidence_policy") != FROZEN_ARTIFACT_EVIDENCE_POLICY:
        errors.append("artifact evidence policy mismatch")
    if float(manifest.get("geographic_production_weight", -1.0)) != 0.0:
        errors.append("geographic production weight changed from zero")
    if estimator.point_fit_end != FROZEN_TRAINING_CUTOFF:
        errors.append("training cutoff does not match the point-fit cutoff")
    if manifest.get("supported_prediction_target") != estimator.target_definition:
        errors.append("supported prediction target mismatch")

    if training_path is not None and Path(training_path).exists():
        fingerprint = file_sha256(training_path)
        if fingerprint != FROZEN_TRAINING_SHA256:
            errors.append("training data fingerprint drift")

    return PilotBaselineValidation(
        valid=not errors,
        errors=tuple(errors),
        pilot_baseline_id=str(manifest.get("pilot_baseline_id", "")),
        artifact_id=str(manifest.get("artifact_id", "")),
    )


def assert_valid_pilot_baseline(
    manifest_path: str | Path = DEFAULT_MANIFEST_PATH,
    artifact_path: str | Path = DEFAULT_ARTIFACT_PATH,
    training_path: str | Path | None = DEFAULT_TRAINING_PATH,
) -> PilotBaselineValidation:
    result = validate_pilot_baseline(manifest_path, artifact_path, training_path)
    if not result.valid:
        raise ValueError("pilot baseline drift: " + "; ".join(result.errors))
    return result
