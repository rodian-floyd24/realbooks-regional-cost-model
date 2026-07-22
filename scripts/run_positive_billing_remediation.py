"""Fit the served estimator and regenerate its governed evaluation artifacts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from realbooks_cost_model.evaluation import positive_billing_validation as validation
from realbooks_cost_model.pricing import positive_billing_estimator as pb
from realbooks_cost_model.pricing.geographic_support import exclude_non_observed_sources


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-csv", default="outputs/canonical_expenses/transactions.csv")
    parser.add_argument("--artifact", default="artifacts/positive_billing_estimator.json")
    parser.add_argument("--output-dir", default="outputs/reports")
    parser.add_argument("--snapshot-manifest", default="data/data_snapshot.json")
    args = parser.parse_args()

    raw = pd.read_csv(args.input_csv, dtype={"zip_code": "string"})
    try:
        snapshot = str(json.loads(Path(args.snapshot_manifest).read_text())["generated"])
    except (OSError, KeyError, TypeError, ValueError):
        snapshot = "unknown"
    observed = exclude_non_observed_sources(raw)
    estimator = pb.fit_positive_billing_estimator(observed, data_snapshot_date=snapshot)
    artifact_path = pb.save_estimator(estimator, args.artifact)
    results = validation.run_validation(observed, data_snapshot_date=snapshot)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    tables = {
        "positive_billing_model_metrics.csv": results.model_metrics,
        "positive_billing_interval_metrics.csv": results.interval_metrics,
        "positive_billing_fallback_metrics.csv": results.fallback_metrics,
        "positive_billing_source_sensitivity.csv": results.source_sensitivity,
        "positive_billing_evidence_tier_metrics.csv": results.evidence_tier_metrics,
        "positive_billing_interval_utility_sensitivity.csv": results.interval_utility_sensitivity,
        "positive_billing_controlled_fallback_stress.csv": results.controlled_fallback_stress,
    }
    for name, frame in tables.items():
        frame.to_csv(output / name, index=False)
    # Aggregate-only, reviewable artifacts are tracked under reports; row-level
    # and private generated outputs remain in the gitignored outputs lane.
    results.evidence_tier_metrics.to_csv(
        "reports/positive_billing_evidence_tier_validation.csv", index=False
    )
    results.interval_utility_sensitivity.to_csv(
        "reports/positive_billing_interval_utility_sensitivity.csv", index=False
    )
    results.controlled_fallback_stress.to_csv(
        "reports/positive_billing_controlled_fallback_stress.csv", index=False
    )
    print(f"artifact={artifact_path} id={estimator.artifact_id} shrinkage={estimator.point_model.shrinkage_strength}")
    print(f"rows={len(observed)} outputs={', '.join(tables)}")


if __name__ == "__main__":
    main()
