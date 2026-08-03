"""Content-addressed construction-median artifact lineage."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, Field

MEDIAN_MANIFEST_SCHEMA_VERSION = "construction-median-manifest.v1"


@dataclass(frozen=True)
class VerifiedMedianArtifact:
    """Opaque estimator input produced only after artifact verification."""

    frame: pd.DataFrame
    artifact_version: str
    artifact_sha256: str


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class MedianInputRecord(BaseModel):
    role: str
    path: str
    required: bool
    present: bool
    sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class MedianArtifactManifest(BaseModel):
    schema_version: str = MEDIAN_MANIFEST_SCHEMA_VERSION
    artifact_version: str
    artifact_path: str
    artifact_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    generated_at: datetime
    row_count: int = Field(ge=1)
    inputs: list[MedianInputRecord]
    production_eligible: bool
    promotion_id: str | None = None
    promotion_record_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


def write_median_manifest(
    *, artifact: Path, manifest_path: Path, artifact_version: str,
    inputs: list[MedianInputRecord], row_count: int,
    promotion_id: str | None = None, promotion_record_sha256: str | None = None,
) -> MedianArtifactManifest:
    manifest = MedianArtifactManifest(
        artifact_version=artifact_version, artifact_path=str(artifact),
        artifact_sha256=sha256_file(artifact),
        generated_at=datetime.now(timezone.utc), row_count=row_count, inputs=inputs,
        production_eligible=(
            all(item.present and item.required for item in inputs)
            and promotion_id is not None and promotion_record_sha256 is not None
        ),
        promotion_id=promotion_id, promotion_record_sha256=promotion_record_sha256,
    )
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(manifest.model_dump_json(indent=2) + "\n")
    return manifest


def load_verified_median_artifact(artifact: Path, manifest_path: Path) -> VerifiedMedianArtifact:
    if not artifact.exists() or not manifest_path.exists():
        raise FileNotFoundError("median artifact and manifest are both required")
    manifest = MedianArtifactManifest.model_validate_json(manifest_path.read_text())
    if sha256_file(artifact) != manifest.artifact_sha256:
        raise ValueError("construction median artifact SHA-256 does not match manifest")
    missing = [item.role for item in manifest.inputs if item.required and not item.present]
    if missing:
        raise ValueError(f"median manifest has missing required inputs: {missing}")
    if not manifest.production_eligible:
        raise ValueError("median artifact is research-only because not every governed source was present")
    frame = pd.read_csv(artifact)
    if len(frame) != manifest.row_count:
        raise ValueError("construction median artifact row count does not match manifest")
    version = f"{manifest.artifact_version}+sha256:{manifest.artifact_sha256[:16]}"
    return VerifiedMedianArtifact(
        frame=frame, artifact_version=version,
        artifact_sha256=manifest.artifact_sha256,
    )
