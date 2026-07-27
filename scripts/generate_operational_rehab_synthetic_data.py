"""Generate a governed relational synthetic rehab-operations population.

Usage:
    python scripts/generate_operational_rehab_synthetic_data.py
    python scripts/generate_operational_rehab_synthetic_data.py --projects 10000
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from realbooks_cost_model.synthetic.operational_generator import (  # noqa: E402
    DATA_DICTIONARY_VERSION,
    DEFAULT_PROJECTS,
    DEFAULT_SEED,
    OperationalSyntheticConfig,
    generate_operational_synthetic,
    load_external_scenario_priors,
    operational_data_dictionary,
)
from realbooks_cost_model.synthetic.artifact_manifest import (  # noqa: E402
    build_table_artifact_manifest,
)

DEFAULT_INPUT = REPO / "data/synthetic/florida_synthetic_rehab_v3.csv"
DEFAULT_OUTPUT_DIR = REPO / "outputs/synthetic/rehab_operations_v1"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--projects", type=int, default=DEFAULT_PROJECTS)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    return parser.parse_args()


def _write_deterministic_gzip(frame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as stream:
            frame.to_csv(stream, index=False, lineterminator="\n")


def main() -> None:
    args = parse_args()
    priors = load_external_scenario_priors(args.input)
    config = OperationalSyntheticConfig(
        n_projects=args.projects,
        seed=args.seed,
    )
    data = generate_operational_synthetic(priors, config=config)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    tables = {
        "projects": data.projects,
        "jobs": data.jobs,
        "line_items": data.line_items,
        "scope_revisions": data.scope_revisions,
        "documents": data.documents,
    }
    table_paths: dict[str, Path] = {}
    for name, frame in tables.items():
        output = args.output_dir / f"{name}.csv.gz"
        _write_deterministic_gzip(frame, output)
        table_paths[name] = output
        print(f"wrote {len(frame):,} rows -> {output.relative_to(REPO)}")

    dictionary_path = args.output_dir / "data_dictionary.csv"
    dictionary = operational_data_dictionary()
    dictionary.to_csv(
        dictionary_path,
        index=False,
        lineterminator="\n",
    )
    tables_with_dictionary = {**tables, "data_dictionary": dictionary}
    table_paths["data_dictionary"] = dictionary_path
    data.manifest["artifacts"] = {
        "tables": build_table_artifact_manifest(
            artifact_root=args.output_dir,
            table_paths=table_paths,
            tables=tables_with_dictionary,
            schema_versions=data.manifest["schema_versions"],
            dictionary_version=DATA_DICTIONARY_VERSION,
        )
    }
    manifest_path = args.output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(data.manifest, indent=2) + "\n")
    print(f"data dictionary -> {dictionary_path.relative_to(REPO)}")
    print(f"manifest -> {manifest_path.relative_to(REPO)}")
    print(
        "large-quote share: "
        f"{data.manifest['candidate_large_quote_share']:.1%} candidate -> "
        f"{data.manifest['selected_large_quote_share']:.1%} selected"
    )


if __name__ == "__main__":
    main()
