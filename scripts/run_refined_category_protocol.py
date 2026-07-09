#!/usr/bin/env python3
"""Promotion-protocol check for refined_service_category (Phase 2 of the
promotion & provenance loop).

Re-runs the refined-vs-original evaluation on current data and scores it
against the docs/EVALUATION_PROTOCOL.md promotion bar:

  1. >= 25 held-out observations per split
  2. >= 5% mean MAE improvement vs the broad category baseline
  3. improvement in >= 70% of splits
  4. overall paired bootstrap 95% CI strictly above zero

Emits outputs/loop_status/refined_category_protocol.json with n, effect,
and interval. `sourced-and-wired != informative`: the resolver promotion in
pricing/ is conditional on this file reporting clears_promotion_bar=true.

Run:  PYTHONPATH=src python scripts/run_refined_category_protocol.py
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

import numpy as np
import pandas as pd

from realbooks_cost_model.analysis import category_refinement as cr
from realbooks_cost_model.evaluation import statistical_validation as sv

TRANSACTIONS = Path("data/processed/k5_2023_historical_transactions_cleaned.csv")
OUTPUT_JSON = Path("outputs/loop_status/refined_category_protocol.json")

N_SPLITS = 100
SEED = sv.DEFAULT_SEED
MIN_SUPPORT_LABEL = 30  # the evaluated attach_refined_category configuration


def main() -> None:
    df = pd.read_csv(TRANSACTIONS)
    work = cr.attach_refined_category(df, min_support=MIN_SUPPORT_LABEL)
    config = sv.ValidationConfig(n_splits=N_SPLITS, seed=SEED)
    result = cr.evaluate_refined_category_baseline(work, config)

    ref = result.per_split[result.per_split.model_name == cr.MODEL_REFINED].set_index("split_id")
    orig = result.per_split[result.per_split.model_name == cr.MODEL_ORIGINAL].set_index("split_id")
    imp = ref["mean_improvement_vs_original"]
    mae_impr_pct = float(((orig["mae"] - ref["mae"]) / orig["mae"] * 100).mean())
    pct_splits_improved = float((imp > 0).mean() * 100)

    rng = np.random.default_rng(SEED)
    vals = imp.to_numpy()
    boots = np.array([rng.choice(vals, len(vals), replace=True).mean() for _ in range(1000)])
    ci_low, ci_high = (float(x) for x in np.percentile(boots, [2.5, 97.5]))

    min_n_test = int(ref["n_test"].min())
    criteria = {
        "held_out_n_per_split_min": {"value": min_n_test, "bar": 25, "pass": min_n_test >= 25},
        "mae_improvement_pct": {"value": round(mae_impr_pct, 2), "bar": 5.0, "pass": mae_impr_pct >= 5.0},
        "pct_splits_improved": {"value": round(pct_splits_improved, 1), "bar": 70.0, "pass": pct_splits_improved >= 70.0},
        "bootstrap_ci_above_zero": {"ci_low": round(ci_low, 2), "ci_high": round(ci_high, 2), "pass": ci_low > 0},
    }
    clears = all(c["pass"] for c in criteria.values())

    payload = {
        "candidate": "refined_service_category",
        "protocol": "docs/EVALUATION_PROTOCOL.md promotion bar",
        "config": {"n_splits": N_SPLITS, "seed": SEED, "test_size": config.test_size,
                   "label_min_support": MIN_SUPPORT_LABEL},
        "n_rows": int(len(work)), "n_refined_labels": result.n_refined_labels,
        "effect_mean_improvement_usd": round(float(imp.mean()), 2),
        "interval_bootstrap_95": [round(ci_low, 2), round(ci_high, 2)],
        "criteria": criteria,
        "clears_promotion_bar": clears,
        "status_note": ("statistical criteria met; per protocol this is "
                        "meets_statistical_criteria_pending_review — human review recorded "
                        "separately" if clears else
                        "does not clear on current data; broad category stays default"),
    }
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["criteria"], indent=2))
    print(f"clears_promotion_bar={clears} -> {OUTPUT_JSON}")


if __name__ == "__main__":
    main()
