"""Generate the Florida synthetic rehab dataset (v3, ADR 0010 lane).

Writes to data/synthetic/:
  florida_synthetic_rehab_v3.csv, florida_synthetic_receipt_lines_v3.csv,
  manifest_florida_v3.json

Deterministic: same seed -> byte-identical outputs. Scenario priors only —
labeled, removable, never production ground truth, never evaluation data.
Training use is decided by scripts/evaluate_synthetic_training_arms.py on
real held-out data, never assumed.

Usage:
    python scripts/generate_florida_synthetic_rehab_dataset.py [--seed 20260714]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from realbooks_cost_model.synthetic.florida_generator import (  # noqa: E402
    DEFAULT_SEED,
    generate_florida,
)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--outdir", type=Path, default=REPO / "data/synthetic")
    args = ap.parse_args()

    txns, lines, manifest = generate_florida(args.seed)
    args.outdir.mkdir(parents=True, exist_ok=True)

    pd.DataFrame([t.model_dump() for t in txns]).to_csv(
        args.outdir / "florida_synthetic_rehab_v3.csv", index=False
    )
    pd.DataFrame([line.model_dump() for line in lines]).to_csv(
        args.outdir / "florida_synthetic_receipt_lines_v3.csv", index=False
    )
    (args.outdir / "manifest_florida_v3.json").write_text(
        json.dumps(manifest, indent=2) + "\n"
    )
    print(
        f"wrote {len(txns):,} transactions / {len(lines):,} lines "
        f"(id block {manifest['id_block']}) -> {args.outdir}"
    )


if __name__ == "__main__":
    main()
