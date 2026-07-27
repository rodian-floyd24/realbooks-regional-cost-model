"""Validate the generated operational rehab artifact and its freeze metadata."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from realbooks_cost_model.synthetic.artifact_manifest import (  # noqa: E402
    verify_table_artifact_manifest,
)
from realbooks_cost_model.synthetic.operational_generator import (  # noqa: E402
    OperationalSyntheticData,
    validate_operational_synthetic,
)

DEFAULT_ARTIFACT_DIR = REPO / "outputs/synthetic/rehab_operations_v1"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--artifact-dir",
        type=Path,
        default=DEFAULT_ARTIFACT_DIR,
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    manifest = json.loads((args.artifact_dir / "manifest.json").read_text())
    table_manifest = manifest["artifacts"]["tables"]
    integrity = verify_table_artifact_manifest(
        artifact_root=args.artifact_dir,
        table_manifest=table_manifest,
    )
    data = OperationalSyntheticData(
        projects=pd.read_csv(
            args.artifact_dir / table_manifest["projects"]["relative_path"],
            dtype={"zip_code": "string"},
        ),
        jobs=pd.read_csv(
            args.artifact_dir / table_manifest["jobs"]["relative_path"]
        ),
        line_items=pd.read_csv(
            args.artifact_dir / table_manifest["line_items"]["relative_path"]
        ),
        scope_revisions=pd.read_csv(
            args.artifact_dir
            / table_manifest["scope_revisions"]["relative_path"]
        ),
        documents=pd.read_csv(
            args.artifact_dir / table_manifest["documents"]["relative_path"]
        ),
        manifest=manifest,
    )
    validation = validate_operational_synthetic(data)
    print(
        f"artifact valid: {len(integrity)} integrity checks; "
        f"{len(validation)} relational checks"
    )


if __name__ == "__main__":
    main()
