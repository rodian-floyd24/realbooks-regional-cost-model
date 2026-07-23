from __future__ import annotations

import json
from pathlib import Path

import pytest

from realbooks_cost_model.governance import pilot_baseline as pilot


def _write_json(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def test_repository_pilot_baseline_is_valid() -> None:
    result = pilot.assert_valid_pilot_baseline()
    assert result.valid
    assert result.pilot_baseline_id == pilot.PILOT_BASELINE_ID
    assert result.artifact_id == "caab2afe37f66d59"


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("artifact_id", "drifted", "artifact_id mismatch"),
        ("governance_adr", "docs/adr/other.md", "governance_adr mismatch"),
        ("model_version", "model.v999", "model_version mismatch"),
        ("calibration_version", "calibration.v999", "calibration_version mismatch"),
        ("feature_contract_version", "features.v999", "feature_contract_version mismatch"),
        ("geographic_production_weight", 0.1, "geographic production weight"),
    ],
)
def test_manifest_drift_is_detected(tmp_path, field, value, error) -> None:
    manifest = pilot.load_pilot_manifest()
    manifest[field] = value
    manifest_path = _write_json(tmp_path / "manifest.json", manifest)
    result = pilot.validate_pilot_baseline(
        manifest_path=manifest_path,
        training_path=pilot.DEFAULT_TRAINING_PATH,
    )
    assert not result.valid
    assert any(error in item for item in result.errors)


def test_serialized_artifact_id_tampering_is_detected(tmp_path) -> None:
    artifact = json.loads(pilot.DEFAULT_ARTIFACT_PATH.read_text(encoding="utf-8"))
    artifact["artifact_id"] = "caab2afe37f66d50"
    artifact_path = _write_json(tmp_path / "artifact.json", artifact)
    manifest = pilot.load_pilot_manifest()
    manifest["artifact_id"] = artifact["artifact_id"]
    manifest["artifact_sha256"] = pilot.file_sha256(artifact_path)
    manifest_path = _write_json(tmp_path / "manifest.json", manifest)
    result = pilot.validate_pilot_baseline(
        manifest_path=manifest_path,
        artifact_path=artifact_path,
        training_path=pilot.DEFAULT_TRAINING_PATH,
    )
    assert not result.valid
    assert any("payload fingerprint" in item for item in result.errors)


def test_training_fingerprint_drift_is_detected(tmp_path) -> None:
    fake_training = tmp_path / "transactions.csv"
    fake_training.write_text("amount\n1\n", encoding="utf-8")
    result = pilot.validate_pilot_baseline(training_path=fake_training)
    assert not result.valid
    assert "training data fingerprint drift" in result.errors
