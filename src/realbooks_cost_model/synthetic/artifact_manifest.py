"""Integrity metadata for generated relational synthetic artifacts."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Mapping

import pandas as pd


def sha256_file(path: Path) -> str:
    """Return the SHA-256 digest for one file without loading it into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_table_artifact_manifest(
    *,
    artifact_root: Path,
    table_paths: Mapping[str, Path],
    tables: Mapping[str, pd.DataFrame],
    schema_versions: Mapping[str, str],
    dictionary_version: str,
) -> dict[str, dict[str, Any]]:
    """Describe every emitted table with immutable content and shape metadata."""
    if set(table_paths) != set(tables):
        raise ValueError("table paths and frames must have identical names")
    records: dict[str, dict[str, Any]] = {}
    for name in sorted(tables):
        path = table_paths[name]
        if not path.is_file():
            raise FileNotFoundError(path)
        records[name] = {
            "relative_path": path.relative_to(artifact_root).as_posix(),
            "sha256": sha256_file(path),
            "byte_count": path.stat().st_size,
            "row_count": len(tables[name]),
            "column_count": len(tables[name].columns),
            "schema_version": schema_versions[name],
            "dictionary_version": dictionary_version,
        }
    return records


def verify_table_artifact_manifest(
    *,
    artifact_root: Path,
    table_manifest: Mapping[str, Mapping[str, Any]],
) -> dict[str, bool]:
    """Verify path containment, hash, bytes, and CSV shape for every table."""
    checks: dict[str, bool] = {}
    resolved_root = artifact_root.resolve()
    for name, record in sorted(table_manifest.items()):
        path = (artifact_root / str(record["relative_path"])).resolve()
        if resolved_root not in path.parents:
            raise ValueError(f"{name} path escapes artifact root")
        if not path.is_file():
            raise FileNotFoundError(path)
        frame = pd.read_csv(path)
        checks[f"{name}_sha256"] = sha256_file(path) == record["sha256"]
        checks[f"{name}_byte_count"] = path.stat().st_size == int(
            record["byte_count"]
        )
        checks[f"{name}_row_count"] = len(frame) == int(record["row_count"])
        checks[f"{name}_column_count"] = len(frame.columns) == int(
            record["column_count"]
        )
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise ValueError(f"artifact integrity checks failed: {failed}")
    return checks
