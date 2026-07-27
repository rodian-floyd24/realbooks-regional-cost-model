"""Generate a large, governed empirical synthetic training artifact.

The default output contains 100,000 positive-billing-event rows.  It is a
research and pipeline-development artifact, not new RealBooks evidence and not
an approved production training table.

Usage:
    python scripts/generate_empirical_synthetic_training_data.py
    python scripts/generate_empirical_synthetic_training_data.py --rows 250000
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from realbooks_cost_model.synthetic.empirical_generator import (  # noqa: E402
    DEFAULT_ROWS,
    DEFAULT_SEED,
    EmpiricalGeneratorConfig,
    build_manifest,
    fidelity_metrics,
    fit_empirical_distribution,
    generate_empirical_synthetic,
    load_canonical_source,
    sha256_file,
    validate_empirical_synthetic,
)

DEFAULT_SOURCE = REPO / "outputs/canonical_expenses/transactions.csv"
DEFAULT_OUTPUT = (
    REPO / "outputs/synthetic/empirical_positive_billing_events_v1.csv.gz"
)
DEFAULT_MANIFEST = (
    REPO / "outputs/synthetic/empirical_positive_billing_events_v1.manifest.json"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--rows", type=int, default=DEFAULT_ROWS)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    source_sha256 = sha256_file(args.input)
    source = load_canonical_source(args.input)
    config = EmpiricalGeneratorConfig(n_rows=args.rows, seed=args.seed)
    fit = fit_empirical_distribution(
        source,
        source_snapshot_sha256=source_sha256,
        config=config,
    )
    synthetic = generate_empirical_synthetic(fit, config=config)
    validation = validate_empirical_synthetic(synthetic, source=source)
    fidelity = fidelity_metrics(source, synthetic)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("wb") as raw:
        with gzip.GzipFile(
            filename="",
            mode="wb",
            fileobj=raw,
            mtime=0,
        ) as compressed:
            synthetic.to_csv(compressed, index=False, lineterminator="\n")

    output_sha256 = sha256_file(args.output)
    manifest = build_manifest(
        config=config,
        fit=fit,
        output_path=args.output.relative_to(REPO),
        output_sha256=output_sha256,
        output_bytes=args.output.stat().st_size,
        validation=validation,
        fidelity=fidelity,
    )
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    args.manifest.write_text(json.dumps(manifest, indent=2) + "\n")

    print(f"wrote {len(synthetic):,} rows -> {args.output}")
    print(f"sha256 {output_sha256}")
    print(
        "scope TV distance "
        f"{fidelity['scope_distribution_total_variation']:.4f}; "
        "exact source amount matches 0"
    )
    print(f"manifest -> {args.manifest}")


if __name__ == "__main__":
    main()
