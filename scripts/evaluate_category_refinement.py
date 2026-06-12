#!/usr/bin/env python3
"""CLI: evaluate whether refined service categories improve out-of-sample prediction.

Additive analysis. Builds a support-aware ``refined_service_category`` from
``service_category`` x ``sub_category`` (fields known before cost is observed),
compares it out-of-sample against the original service-category median baseline,
emits a job-scope feature dictionary and a ZIP support-gap analysis, and — only
if refined categories improve directionally — re-runs the existing zone-candidate
framework using the refined category as the category field (Candidate C stays
experimental/non-canonical). Changes no estimator, resolver, zone mapping, or demo.

Examples
--------
    python scripts/evaluate_category_refinement.py
    python scripts/evaluate_category_refinement.py --splits 100 --random-seed 42
    python scripts/evaluate_category_refinement.py --skip-zone-rerun
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.analysis import category_refinement as cr  # noqa: E402
from realbooks_cost_model.evaluation import statistical_validation as sv  # noqa: E402
from realbooks_cost_model.evaluation.statistical_validation import (  # noqa: E402
    DEFAULT_BOOTSTRAP, DEFAULT_K, DEFAULT_MIN_SUPPORT, DEFAULT_SEED, DEFAULT_SPLITS, DEFAULT_TEST_SIZE,
    ValidationConfig,
)
from realbooks_cost_model.geo import zone_design as zd  # noqa: E402

DEFAULT_TRANSACTIONS = "data/processed/k5_2023_historical_transactions_cleaned.csv"
DEFAULT_OUTPUT_DIR = "reports"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--transactions", default=DEFAULT_TRANSACTIONS)
    parser.add_argument("--splits", type=int, default=DEFAULT_SPLITS)
    parser.add_argument("--test-size", type=float, default=DEFAULT_TEST_SIZE)
    parser.add_argument("--random-seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--min-support", type=int, default=DEFAULT_MIN_SUPPORT)
    parser.add_argument("--k", type=int, default=DEFAULT_K)
    parser.add_argument("--bootstrap", type=int, default=DEFAULT_BOOTSTRAP)
    parser.add_argument("--min-refined-support", type=int, default=30,
                        help="Min rows for a refined label to survive (else collapse to broad category).")
    parser.add_argument("--skip-zone-rerun", action="store_true",
                        help="Do not re-run the zone-candidate study with refined categories.")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    return parser


def _refined_zone_info(results: dict) -> dict:
    best_name, best_mae, best_imp = None, float("inf"), float("nan")
    any_promising = False
    for name, result in results.items():
        paired = result.paired[zd.MODEL_ZONE_CRED]
        if paired["model_mae"] < best_mae:
            best_mae, best_name, best_imp = paired["model_mae"], name, paired["mae_improvement_pct"]
        if paired["mae_improvement_pct"] >= sv.MIN_MAE_IMPROVEMENT_PCT and paired["bootstrap_ci_low"] > 0:
            any_promising = True
    return {"best_candidate": best_name, "best_improvement_pct": best_imp, "any_candidate_promising": any_promising}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 0.0 < args.test_size < 1.0 or args.splits < 1:
        print("error: invalid --test-size or --splits.", file=sys.stderr)
        return 2

    transactions_path = Path(args.transactions)
    if not transactions_path.is_absolute():
        transactions_path = PROJECT_ROOT / transactions_path
    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir

    config = ValidationConfig(n_splits=args.splits, test_size=args.test_size, seed=args.random_seed,
                              k=args.k, min_support=args.min_support, n_bootstrap=args.bootstrap)
    run_command = (f"python scripts/evaluate_category_refinement.py --splits {args.splits} "
                   f"--test-size {args.test_size} --random-seed {args.random_seed} --k {args.k}")

    try:
        df = sv.load_validation_transactions(transactions_path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    mapping = sv.infer_column_mapping(df)
    scoped = cr.infer_scope_features(df, category_col=mapping.category)
    refined = cr.attach_refined_category(df, min_support=args.min_refined_support)
    heterogeneity = cr.summarize_category_heterogeneity(df, category_col=mapping.category, amount_col=mapping.cost)
    subcategories = cr.summarize_existing_subcategories(df, category_col=mapping.category, amount_col=mapping.cost)
    broad = cr.identify_broad_categories(df, min_count=100, category_col=mapping.category)

    result = cr.evaluate_refined_category_baseline(refined, config, cost_col=mapping.cost, category_col=mapping.category)

    paths: dict[str, Path] = {}
    paths.update(cr.write_category_refinement_csvs(result, output_dir))
    paths["job_scope"] = cr.write_job_scope_feature_dictionary(scoped, output_dir)
    gap = cr.zip_support_gap_table(refined, category_col=mapping.category)
    paths.update({f"zip_gap_{k}": v for k, v in cr.write_zip_support_gap_reports(gap, output_dir).items()})

    refined_zone_info = None
    directional_improvement = result.paired["mae_improvement_pct"] > 0
    if directional_improvement and not args.skip_zone_rerun:
        zone_results = zd.compare_candidates(refined, config, category_col="refined_service_category")
        zone_paths = zd.write_zone_candidate_reports(zone_results, output_dir, config,
                                                     run_command=run_command + " (refined categories)", prefix="refined_")
        paths.update({f"refined_zone_{k}": v for k, v in zone_paths.items()})
        refined_zone_info = _refined_zone_info(zone_results)

    paths["summary"] = cr.write_category_refinement_summary(
        result, heterogeneity, subcategories, broad, output_dir, config,
        refined_zone_info=refined_zone_info, run_command=run_command)

    print("Category-refinement evaluation complete. Reports written:")
    for name, path in sorted(paths.items()):
        print(f"  - {name}: {path}")
    if refined_zone_info is None and not args.skip_zone_rerun:
        print("\nNote: refined categories did not improve directionally; zone re-run was skipped.")
    print("\nSee category_refinement_summary.md for the conservative conclusion.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
