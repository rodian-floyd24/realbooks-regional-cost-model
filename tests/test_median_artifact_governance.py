from pathlib import Path

import pandas as pd
import pytest

from realbooks_cost_model.governance.median_artifact import (
    MedianInputRecord,
    load_verified_median_artifact,
    sha256_file,
    write_median_manifest,
)


def test_verified_median_artifact_is_content_addressed(tmp_path: Path) -> None:
    artifact = tmp_path / "medians.csv"
    artifact.write_text("scope_id,median_unit_cost\nroof,10\n")
    source = tmp_path / "source.csv"
    source.write_text("value\n1\n")
    manifest_path = tmp_path / "manifest.json"
    write_median_manifest(
        artifact=artifact, manifest_path=manifest_path,
        artifact_version="construction-price-medians.v1",
        inputs=[MedianInputRecord(role="operational", path=str(source), required=True,
            present=True, sha256=sha256_file(source))], row_count=1,
        promotion_id="promotion-1", promotion_record_sha256="1" * 64,
    )
    loaded = load_verified_median_artifact(artifact, manifest_path)
    assert isinstance(loaded.frame, pd.DataFrame)
    assert loaded.artifact_version.startswith("construction-price-medians.v1+sha256:")
    artifact.write_text("scope_id,median_unit_cost\nroof,11\n")
    with pytest.raises(ValueError, match="SHA-256"):
        load_verified_median_artifact(artifact, manifest_path)


def test_research_artifact_with_missing_source_fails_closed(tmp_path: Path) -> None:
    artifact = tmp_path / "medians.csv"
    artifact.write_text("scope_id,median_unit_cost\nroof,10\n")
    manifest_path = tmp_path / "manifest.json"
    write_median_manifest(
        artifact=artifact, manifest_path=manifest_path,
        artifact_version="construction-price-medians.v1",
        inputs=[MedianInputRecord(role="external", path="missing.csv", required=False,
            present=False)], row_count=1,
    )
    with pytest.raises(ValueError, match="research-only"):
        load_verified_median_artifact(artifact, manifest_path)
