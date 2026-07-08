#!/usr/bin/env python3
"""CLI: seed-dependence check for the statistical validation harness.

The k / min-support axes are already swept by
``scripts/evaluate_support_sensitivity.py`` (conclusion: STABLE NEGATIVE for
geography). This script covers the remaining axis the protocol pins but never
varied: the random seed (default 42). It re-runs the full repeated-split
harness under several seeds at the frozen defaults (k=25, min_support=5) and
reports whether the qualitative conclusions move:

1. the model MAE ranking (does the category median stay strongest?);
2. whether the credibility-weighted model's paired bootstrap CI vs the
   category baseline ever sits strictly above zero.

Evaluation-only: no estimator, resolver, threshold, or default seed changes.

Run:  PYTHONPATH=src python scripts/evaluate_seed_sensitivity.py
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.evaluation import statistical_validation as sv  # noqa: E402

DEFAULT_TRANSACTIONS = "data/processed/k5_2023_historical_transactions_cleaned.csv"
DEFAULT_SEEDS = (7, 42, 123, 777, 2026)
OUTPUT_MD = Path("reports/seed_sensitivity_summary.md")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--transactions", default=DEFAULT_TRANSACTIONS)
    parser.add_argument("--seeds", type=int, nargs="+", default=list(DEFAULT_SEEDS))
    parser.add_argument("--splits", type=int, default=100)
    parser.add_argument("--test-size", type=float, default=0.20)
    parser.add_argument("--output", default=str(OUTPUT_MD))
    return parser


def main() -> None:
    args = build_parser().parse_args()
    df = sv.load_validation_transactions(args.transactions)
    mapping = sv.infer_column_mapping(df)

    rows = []
    for seed in args.seeds:
        config = sv.ValidationConfig(
            n_splits=args.splits, test_size=args.test_size, seed=seed
        )
        result = sv.run_validation(df, mapping, config)
        overall = result.overall.set_index("model_name")["mae"]
        paired = result.paired[sv.MODEL_CREDIBILITY]
        ranking = " < ".join(overall.sort_values().index)
        rows.append(
            {
                "seed": seed,
                "mae_category": overall[sv.MODEL_CATEGORY],
                "mae_geo": overall[sv.MODEL_GEO],
                "mae_credibility": overall[sv.MODEL_CREDIBILITY],
                "mae_global": overall[sv.MODEL_GLOBAL],
                "best_model": overall.sort_values().index[0],
                "ranking": ranking,
                "cred_ci_low": paired["bootstrap_ci_low"],
                "cred_ci_high": paired["bootstrap_ci_high"],
                "cred_beats_baseline": paired["bootstrap_ci_low"] > 0,
            }
        )
        print(f"seed {seed}: best={rows[-1]['best_model']}  "
              f"cat={rows[-1]['mae_category']:.2f}  cred CI "
              f"[{paired['bootstrap_ci_low']:.2f}, {paired['bootstrap_ci_high']:.2f}]")

    best_models = {r["best_model"] for r in rows}
    any_cred_win = any(r["cred_beats_baseline"] for r in rows)
    if any_cred_win:
        verdict = (
            "SEED-DEPENDENT — at least one seed produces a CI-above-zero win "
            "for the credibility-weighted model. Do not rely on the default "
            "seed's result until this is understood."
        )
    elif len(best_models) == 1:
        verdict = (
            "STABLE — the strongest model and the geography null result do "
            "not depend on the seed."
        )
    else:
        verdict = (
            "STABLE NULL — no seed produces a CI-above-zero win for "
            "geography; the claim 'no geographic model beats the category "
            "baseline' holds under every seed. The *nominal* top model flips "
            f"between {sorted(best_models)} across seeds, which is what "
            "statistically-tied models are expected to do; nominal rank "
            "order between tied models should not be quoted as a finding."
        )

    lines = [
        "# Seed-Dependence Check — Summary",
        "",
        "_Evaluation-only. Completes the sensitivity sweep: k and min_support",
        "axes are covered in `reports/support_sensitivity_summary.md`",
        "(STABLE NEGATIVE); this report covers the frozen seed._",
        "",
        f"Harness: {args.splits} repeated stratified splits per seed, test size "
        f"{args.test_size:.2f}, k=25, min_support=5, seeds {list(args.seeds)}.",
        "",
        "## Conclusion",
        "",
        f"**{verdict}**",
        "",
        "## Per-seed results",
        "",
        "| seed | best model | MAE category | MAE geo fallback | MAE credibility |"
        " credibility-vs-baseline 95% CI | CI > 0 |",
        "|---:|---|---:|---:|---:|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['seed']} | {r['best_model']} | {r['mae_category']:.2f} | "
            f"{r['mae_geo']:.2f} | {r['mae_credibility']:.2f} | "
            f"[{r['cred_ci_low']:.2f}, {r['cred_ci_high']:.2f}] | "
            f"{r['cred_beats_baseline']} |"
        )
    lines += [
        "",
        "## Notes",
        "",
        "- The default seed (42) stays frozen in the protocol for",
        "  comparability; this check exists to show conclusions do not hinge",
        "  on that choice.",
        "- `min_support` here is the uniform evaluation-layer threshold; the",
        "  resolver keeps its own per-level thresholds (unchanged).",
        "",
    ]
    out = Path(args.output)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
