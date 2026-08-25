#!/usr/bin/env python3
"""Retrieve and validate an authorized public pricing bundle for deployment."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
for entry in (str(ROOT), str(SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from app.unified_pricing_calculator import (
    CalculatorSetupError,
    DEFAULT_IDENTITY_CROSSWALK_PATH,
    DEFAULT_PROPERTY_PRICING_CONTRACT_PATH,
    DEFAULT_RELEASE_PATH,
    DEFAULT_GOVERNANCE_POLICY_PATH,
    DEFAULT_STATE_MULTIPLIERS_PATH,
    PublicCalculatorPaths,
    load_public_calculator_assets,
    sha256_bytes,
)


BUNDLE_NAME = "unified_pricing_calculator_bundle.v2.json"
MANIFEST_NAME = "unified_pricing_calculator_bundle.v2.manifest.json"


class DeploymentStagingError(ValueError):
    """Raised when retrieved deployment inputs cannot be safely staged."""


def _read(path: Path, *, label: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise DeploymentStagingError(f"{label} is unavailable") from exc


def _write_private_temporary(directory: Path, name: str, payload: bytes) -> Path:
    descriptor, raw_path = tempfile.mkstemp(prefix=f".{name}.", dir=directory)
    path = Path(raw_path)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name == "posix":
            path.chmod(0o600)
        return path
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def stage_public_assets(
    *,
    source_bundle: Path,
    source_manifest: Path,
    expected_manifest_sha256: str,
    destination_dir: Path,
    state_multipliers: Path = DEFAULT_STATE_MULTIPLIERS_PATH,
    governance_policy: Path = DEFAULT_GOVERNANCE_POLICY_PATH,
    geography_release: Path = DEFAULT_RELEASE_PATH,
    geography_contract: Path = DEFAULT_PROPERTY_PRICING_CONTRACT_PATH,
    geography_crosswalk: Path = DEFAULT_IDENTITY_CROSSWALK_PATH,
    overwrite: bool = False,
) -> dict[str, str]:
    """Copy exact source bytes, validate them, then install with pair rollback."""

    bundle_bytes = _read(source_bundle, label="authorized public bundle")
    manifest_bytes = _read(source_manifest, label="authorized public manifest")
    destination_dir.mkdir(parents=True, exist_ok=True)
    bundle_destination = destination_dir / BUNDLE_NAME
    manifest_destination = destination_dir / MANIFEST_NAME
    existing = [
        path.name
        for path in (bundle_destination, manifest_destination)
        if path.exists()
    ]
    if existing and not overwrite:
        raise DeploymentStagingError(
            "deployment destination already contains public assets; use --overwrite "
            "only for an authorized replacement"
        )

    temporary_bundle = _write_private_temporary(
        destination_dir, BUNDLE_NAME, bundle_bytes
    )
    temporary_manifest = _write_private_temporary(
        destination_dir, MANIFEST_NAME, manifest_bytes
    )
    backup_bundle: Path | None = None
    backup_manifest: Path | None = None
    preserve_backups = False
    bundle_replaced = False
    manifest_replaced = False
    try:
        load_public_calculator_assets(
            PublicCalculatorPaths(
                bundle=temporary_bundle,
                manifest=temporary_manifest,
                state_multipliers=state_multipliers,
                governance_policy=governance_policy,
                geography_release=geography_release,
                geography_contract=geography_contract,
                geography_crosswalk=geography_crosswalk,
                expected_manifest_sha256=expected_manifest_sha256,
            )
        )
        if bundle_destination.is_file():
            backup_bundle = _write_private_temporary(
                destination_dir,
                f"{BUNDLE_NAME}.rollback",
                bundle_destination.read_bytes(),
            )
        if manifest_destination.is_file():
            backup_manifest = _write_private_temporary(
                destination_dir,
                f"{MANIFEST_NAME}.rollback",
                manifest_destination.read_bytes(),
            )
        os.replace(temporary_bundle, bundle_destination)
        bundle_replaced = True
        os.replace(temporary_manifest, manifest_destination)
        manifest_replaced = True
    except CalculatorSetupError as exc:
        raise DeploymentStagingError(
            f"public deployment assets are invalid: {exc}"
        ) from exc
    except OSError as exc:
        try:
            if bundle_replaced:
                if backup_bundle is not None and backup_bundle.exists():
                    os.replace(backup_bundle, bundle_destination)
                else:
                    bundle_destination.unlink(missing_ok=True)
            if manifest_replaced:
                if backup_manifest is not None and backup_manifest.exists():
                    os.replace(backup_manifest, manifest_destination)
                else:
                    manifest_destination.unlink(missing_ok=True)
        except OSError as rollback_exc:
            preserve_backups = True
            raise DeploymentStagingError(
                "public deployment pair installation and rollback failed; "
                "preserved rollback files require operator recovery"
            ) from rollback_exc
        raise DeploymentStagingError(
            "public deployment pair installation failed; previous assets restored"
        ) from exc
    finally:
        temporary_bundle.unlink(missing_ok=True)
        temporary_manifest.unlink(missing_ok=True)
        if not preserve_backups:
            if backup_bundle is not None:
                backup_bundle.unlink(missing_ok=True)
            if backup_manifest is not None:
                backup_manifest.unlink(missing_ok=True)

    return {
        "bundle": str(bundle_destination),
        "bundle_sha256": sha256_bytes(bundle_bytes),
        "manifest": str(manifest_destination),
        "manifest_sha256": sha256_bytes(manifest_bytes),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-bundle", type=Path, required=True)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--expected-manifest-sha256", required=True)
    parser.add_argument("--destination-dir", type=Path, required=True)
    parser.add_argument(
        "--state-multipliers",
        type=Path,
        default=DEFAULT_STATE_MULTIPLIERS_PATH,
    )
    parser.add_argument(
        "--governance-policy",
        type=Path,
        default=DEFAULT_GOVERNANCE_POLICY_PATH,
    )
    parser.add_argument(
        "--geography-release",
        type=Path,
        default=DEFAULT_RELEASE_PATH,
    )
    parser.add_argument(
        "--geography-contract",
        type=Path,
        default=DEFAULT_PROPERTY_PRICING_CONTRACT_PATH,
    )
    parser.add_argument(
        "--geography-crosswalk",
        type=Path,
        default=DEFAULT_IDENTITY_CROSSWALK_PATH,
    )
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = stage_public_assets(
            source_bundle=args.source_bundle,
            source_manifest=args.source_manifest,
            expected_manifest_sha256=args.expected_manifest_sha256,
            destination_dir=args.destination_dir,
            state_multipliers=args.state_multipliers,
            governance_policy=args.governance_policy,
            geography_release=args.geography_release,
            geography_contract=args.geography_contract,
            geography_crosswalk=args.geography_crosswalk,
            overwrite=args.overwrite,
        )
    except DeploymentStagingError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
