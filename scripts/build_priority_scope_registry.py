"""Build deterministic priority and expansion-readiness artifacts."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from realbooks_cost_model.pricing.priority_scopes import (
    build_priority_registry,
    build_scope_expansion_queue,
)


ROOT = Path(__file__).resolve().parents[1]


def build() -> tuple[pd.DataFrame, pd.DataFrame]:
    catalog = pd.read_csv(ROOT / "data/reference/faster_freedom_scope_catalog.csv", dtype=str)
    evidence = pd.read_csv(ROOT / "data/processed/pricing/canonical_pricing_evidence.v1.csv", dtype=str)
    benchmarks = pd.read_csv(ROOT / "data/reference/rehab_scope_market_benchmarks.v1.csv", dtype=str)
    mapping = pd.read_csv(ROOT / "data/processed/insurance_costbook/insurance_2026_q2_job_scope_mapping.v1.csv", dtype=str)
    registry = build_priority_registry(catalog, evidence, benchmarks, mapping)
    return registry, build_scope_expansion_queue(registry)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    registry, expansion = build()
    outputs = {
        ROOT / "data/reference/rehab_priority_scope_registry.v1.csv": registry,
        ROOT / "reports/rehab_scope_expansion_queue.v1.csv": expansion,
    }
    for path, frame in outputs.items():
        payload = frame.to_csv(index=False, lineterminator="\n")
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != payload:
                raise SystemExit(f"generated priority artifact is stale: {path}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(payload, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

