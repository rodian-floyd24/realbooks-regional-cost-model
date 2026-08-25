"""Generate the synthetic scenario-prior dataset (ADR 0010).

Writes to data/synthetic/:
  synthetic_transactions_v2.csv, synthetic_receipt_lines_v2.csv, manifest.json

Deterministic: same seed -> byte-identical outputs. Every row is pydantic-
validated (labels enforced at type level) and lines reconcile to the cent.
Synthetic rows are scenario priors — never production ground truth, never
evaluation data. Group review (Aaron, Michael, Raymond) is required before any
training-arm use; see reports/synthetic_data_verification.md.

Usage:
    python scripts/generate_synthetic_training_data.py [--seed 20260707]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from realbooks_cost_model.synthetic.generator import DEFAULT_SEED, generate  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--outdir", type=Path, default=REPO / "data/synthetic")
    args = ap.parse_args()

    txns, lines, manifest = generate(args.seed)
    args.outdir.mkdir(parents=True, exist_ok=True)

    txn_frame = pd.DataFrame([t.model_dump() for t in txns])
    line_frame = pd.DataFrame([line.model_dump() for line in lines])
    txn_frame.to_csv(args.outdir / "synthetic_transactions_v2.csv", index=False)
    line_frame.to_csv(args.outdir / "synthetic_receipt_lines_v2.csv", index=False)
    (args.outdir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    print(
        f"wrote {len(txns):,} transactions / {len(lines):,} lines "
        f"(tiers: {manifest['tiers']}) -> {args.outdir}"
    )


if __name__ == "__main__":
    main()
