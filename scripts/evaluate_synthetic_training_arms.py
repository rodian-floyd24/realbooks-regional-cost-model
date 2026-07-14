"""Evaluation arms for synthetic scenario-prior data (ADR 0010).

Synthetic rows may enter training ONLY as an experiment arm; evaluation is
always real-only, held-out, grouped by project.

| Arm | Training data                  | Test data      | Role            |
|-----|--------------------------------|----------------|-----------------|
| A   | real only                      | real held-out  | baseline        |
| B   | synthetic only                 | real held-out  | diagnostic only |
| C   | real + synthetic (weight 0.25) | real held-out  | candidate       |
| D   | real + synthetic (weight 1.0)  | real held-out  | usually risky   |

Estimator under test: the canonical service-category (weighted) median.
Promotion criteria (ALL must hold for an arm to be promotable over A):
MAE improves; large-job MAE does not worsen; small-job MAE does not worsen;
no category-level collapse (no category's MAE worsens by >10%).

Usage:
    python scripts/evaluate_synthetic_training_arms.py [--seed 20260707]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
REAL = REPO / "data/processed/modeling_dataset.csv"
SYNTH = REPO / "data/synthetic/synthetic_transactions_v2.csv"
OUT = REPO / "reports/synthetic_training_arms.md"

# controlled taxonomy -> modeling-dataset categories (evaluation join)
SYNTH_TO_REAL = {
    "hvac": "hvac_replacement",
    "plumbing": "plumbing_repair",
    "drywall_plaster": "drywall_install",
    "painting": "painting",
    "flooring": "flooring_install",
}
TEST_FRACTION = 0.25


def weighted_median(values: np.ndarray, weights: np.ndarray) -> float:
    order = np.argsort(values)
    v, w = values[order], weights[order]
    cum = np.cumsum(w)
    return float(v[np.searchsorted(cum, 0.5 * cum[-1])])


def split_real(real: pd.DataFrame, seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Project-grouped held-out split (no project appears in both sides)."""
    rng = np.random.default_rng(seed)
    projects = np.array(sorted(real["project_id"].unique()))
    rng.shuffle(projects)
    n_test = max(1, int(len(projects) * TEST_FRACTION))
    test_projects = set(projects[:n_test])
    is_test = real["project_id"].isin(test_projects)
    return real[~is_test].copy(), real[is_test].copy()


def evaluate_arm(
    train_real: pd.DataFrame | None,
    train_synth: pd.DataFrame | None,
    synth_weight: float,
    test: pd.DataFrame,
) -> dict:
    parts = []
    if train_real is not None:
        parts.append(pd.DataFrame({
            "category": train_real["item_category"],
            "cost": train_real["observed_cost"],
            "weight": 1.0,
        }))
    if train_synth is not None:
        parts.append(pd.DataFrame({
            "category": train_synth["real_category"],
            "cost": train_synth["amount"],
            "weight": synth_weight,
        }))
    train = pd.concat(parts, ignore_index=True)
    preds = {
        cat: weighted_median(grp["cost"].to_numpy(), grp["weight"].to_numpy())
        for cat, grp in train.groupby("category")
    }
    t = test.copy()
    t["pred"] = t["item_category"].map(preds)
    t = t.dropna(subset=["pred"])
    err = (t["pred"] - t["observed_cost"]).abs()
    q1, q3 = t["observed_cost"].quantile([0.25, 0.75])
    per_cat = err.groupby(t["item_category"]).mean().to_dict()
    return {
        "mae": float(err.mean()),
        "mae_small_jobs": float(err[t["observed_cost"] <= q1].mean()),
        "mae_large_jobs": float(err[t["observed_cost"] >= q3].mean()),
        "n_test": int(len(t)),
        "per_category_mae": per_cat,
    }


def promotable(arm: dict, baseline: dict) -> tuple[bool, list[str]]:
    reasons = []
    if not arm["mae"] < baseline["mae"]:
        reasons.append("MAE does not improve")
    if arm["mae_large_jobs"] > baseline["mae_large_jobs"]:
        reasons.append("large-job MAE worsens")
    if arm["mae_small_jobs"] > baseline["mae_small_jobs"]:
        reasons.append("small-job MAE worsens")
    for cat, mae in arm["per_category_mae"].items():
        base = baseline["per_category_mae"].get(cat)
        if base is not None and mae > base * 1.10:
            reasons.append(f"category collapse: {cat} MAE worsens >10%")
    return (not reasons, reasons)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", type=int, default=20260707)
    ap.add_argument("--synthetic", type=Path, default=SYNTH,
                    help="Synthetic vintage CSV to evaluate (default: v2).")
    ap.add_argument("--out", type=Path, default=OUT,
                    help="Report path (default: reports/synthetic_training_arms.md).")
    ap.add_argument("--label", default=None,
                    help="Vintage label shown in the report title.")
    args = ap.parse_args()

    real = pd.read_csv(REAL)
    synth = pd.read_csv(args.synthetic)
    synth["real_category"] = synth["service_category"].map(SYNTH_TO_REAL)
    synth = synth.dropna(subset=["real_category"])
    train_real, test = split_real(real, args.seed)

    arms = {
        "A (real only — baseline)": evaluate_arm(train_real, None, 0.0, test),
        "B (synthetic only — diagnostic)": evaluate_arm(None, synth, 1.0, test),
        "C (real + synthetic, weight 0.25)": evaluate_arm(train_real, synth, 0.25, test),
        "D (real + synthetic, weight 1.0)": evaluate_arm(train_real, synth, 1.0, test),
    }
    baseline = arms["A (real only — baseline)"]

    vintage = args.label or Path(args.synthetic).stem
    lines = [
        f"# Synthetic Training Arms — Evaluation Report ({vintage})",
        "",
        f"Seed: {args.seed} · Synthetic vintage: `{Path(args.synthetic).name}` "
        f"({len(synth)} evaluable rows after taxonomy join) · Test: {baseline['n_test']} "
        f"real rows, project-grouped held-out ({int(TEST_FRACTION*100)}% of projects) · "
        "Estimator: service-category (weighted) median · Evaluation data: REAL ONLY (ADR 0010).",
        "",
        "| Arm | MAE | Small-job MAE | Large-job MAE | Promotable vs A? |",
        "|---|---|---|---|---|",
    ]
    verdicts = {}
    for name, arm in arms.items():
        if name.startswith("A"):
            verdict = "— (baseline)"
        elif name.startswith("B"):
            ok, reasons = promotable(arm, baseline)
            verdict = "diagnostic only (never promotable)"
        else:
            ok, reasons = promotable(arm, baseline)
            verdict = "YES — meets all criteria" if ok else "NO — " + "; ".join(reasons)
        verdicts[name] = verdict
        lines.append(
            f"| {name} | {arm['mae']:,.0f} | {arm['mae_small_jobs']:,.0f} "
            f"| {arm['mae_large_jobs']:,.0f} | {verdict} |"
        )

    lines += ["", "## Per-category MAE", "",
              "| Category | " + " | ".join(a.split(" ")[0] for a in arms) + " |",
              "|---|" + "---|" * len(arms)]
    for cat in sorted(baseline["per_category_mae"]):
        row = [f"{arms[a]['per_category_mae'].get(cat, float('nan')):,.0f}" for a in arms]
        lines.append(f"| {cat} | " + " | ".join(row) + " |")
    lines += [
        "",
        "Promotion criteria: MAE improves vs real-only; small-job and large-job MAE do "
        "not worsen; no category MAE worsens >10%; synthetic rows remain traceable and "
        "removable (enforced by `synthetic=true` labels and separate storage).",
        "",
        "Arm B is diagnostic only and can never be promoted regardless of score.",
    ]
    args.out.write_text("\n".join(lines) + "\n")
    print(f"wrote {args.out}")
    for name, v in verdicts.items():
        print(f"  {name}: {v}")


if __name__ == "__main__":
    main()
