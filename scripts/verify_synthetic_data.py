"""Group-review verification report for the synthetic scenario-prior dataset.

Checks (ADR 0010, tightened per 2026-07-07 review):
1. Labels — every row synthetic=true, observed_transaction=false,
   eligible_as_training_observation=false, model_role=synthetic_scenario_prior.
2. Category-specific bounds — every amount within its category's ratio bounds
   (CATEGORY_RATIO_BOUNDS, imported from the generator so generation and
   verification share one table). A flooring install at 5x central cost is
   generator noise, not scope, and fails this check.
3. Outer rail — every amount also inside the coarse [0.20x, 5.00x] rail.
4. Reconciliation — receipt lines sum exactly to transaction amounts.
5. No fake evidence — no receipt-evidence columns exist in the outputs.
6. Anti-clone rounding — all synthetic amounts are whole dollars; real
   receipts carry cents, so exact amount clones are structurally impossible.
7. Exact-clone check — no synthetic row matches a real row on
   (category, state, amount-to-the-cent).
8. Memorization check — stratified by (category, state), the fraction of
   synthetic amounts "suspiciously close" (|delta log| < 0.001) to a real
   amount must not exceed 3x the chance rate estimated from a seeded uniform
   baseline in the same strata. Raw nearest-neighbor distance is NOT used as
   a pass/fail signal: with ~280 real rows per category, chance collisions
   dominate, so only closeness *in excess of chance* indicates memorization.
   (Parametric generation makes true memorization structurally impossible;
   this check exists so a future learned generator inherits a real guard.)

Limitations: real rows carry only (category, state, amount) — no finish tier,
quantity, or scope fields yet — so the multivariate distance is stratified
matching on the discrete dims plus scaled amount distance. Widen the feature
set when receipt-derived scope fields land in the modeling dataset.

Writes reports/synthetic_data_verification.md for Aaron/Michael/Raymond review.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from realbooks_cost_model.synthetic.generator import (  # noqa: E402
    CATEGORY_RATIO_BOUNDS,
    DEFAULT_RATIO_BOUNDS,
    REAL_CATEGORY_MAP,
)

TXN = REPO / "data/synthetic/synthetic_transactions_v2.csv"
LINES = REPO / "data/synthetic/synthetic_receipt_lines_v2.csv"
REAL = REPO / "data/processed/modeling_dataset.csv"
OUT = REPO / "reports/synthetic_data_verification.md"

EVIDENCE_COLUMNS = {"report_id", "source_file", "expense_report_verified", "source_report_ids"}
SUSPICIOUS_LOG_DISTANCE = 0.001  # |delta log amount| < 0.1%
MEMORIZATION_MULTIPLE = 3.0  # observed close-rate must be < 3x chance rate
BASELINE_SEED = 20260707


def main() -> None:
    txn = pd.read_csv(TXN)
    lines = pd.read_csv(LINES)
    real = pd.read_csv(REAL)
    real["controlled"] = real["item_category"].map(REAL_CATEGORY_MAP)
    checks: list[tuple[str, bool, str]] = []

    labels_ok = (
        txn["synthetic"].all()
        and (~txn["observed_transaction"]).all()
        and (~txn["eligible_as_training_observation"]).all()
        and (txn["model_role"] == "synthetic_scenario_prior").all()
        and (txn["verification_status"] == "pending").all()
        and lines["synthetic"].all()
    )
    checks.append(("Epistemic labels on every row", bool(labels_ok), "pydantic-enforced"))

    # --- Category-specific bounds (shared table with the generator) ---
    central = txn["basis_prior_cost"] * txn["state_multiplier"]
    ratio = txn["amount"] / central
    lo = txn["service_category"].map(lambda c: CATEGORY_RATIO_BOUNDS.get(c, DEFAULT_RATIO_BOUNDS)[0])
    hi = txn["service_category"].map(lambda c: CATEGORY_RATIO_BOUNDS.get(c, DEFAULT_RATIO_BOUNDS)[1])
    # Zero tolerance: the generator rounds whole-dollar amounts INWARD, so any
    # out-of-bounds ratio is a generator bug, not rounding noise.
    in_bounds = (ratio >= lo) & (ratio <= hi)
    worst = (
        txn.assign(ratio=ratio)
        .groupby("service_category")["ratio"]
        .agg(["min", "max"])
        .round(2)
    )
    checks.append((
        "Amounts within category-specific ratio bounds",
        bool(in_bounds.all()),
        f"{int((~in_bounds).sum())} violations; per-category ranges in table below",
    ))
    checks.append((
        "Hard outer rail [0.20x, 5.00x]",
        bool(((ratio >= 0.20) & (ratio <= 5.00)).all()),
        f"observed ratio range [{ratio.min():.2f}, {ratio.max():.2f}]",
    ))
    checks.append((
        "No negative or zero costs",
        bool((txn["amount"] > 0).all() and (lines["amount"] > 0).all()),
        "",
    ))

    sums = lines.groupby("canonical_transaction_id")["amount"].sum().round(2)
    joined = txn.set_index("canonical_transaction_id")["amount"].round(2)
    checks.append((
        "Receipt lines reconcile exactly to transaction amounts",
        bool((sums.reindex(joined.index) == joined).all()),
        f"{len(sums)} transactions checked",
    ))

    evidence = EVIDENCE_COLUMNS & (set(txn.columns) | set(lines.columns))
    checks.append((
        "No receipt-evidence columns present",
        not evidence,
        f"forbidden set: {sorted(EVIDENCE_COLUMNS)}",
    ))

    # --- Anti-clone rounding: synthetic = whole dollars, real carries cents ---
    whole = (txn["amount"] % 1 == 0).all()
    real_cents_frac = float((real["observed_cost"] % 1 != 0).mean())
    checks.append((
        "Synthetic amounts rounded away from receipt-style cents (whole dollars)",
        bool(whole),
        f"real rows with nonzero cents: {real_cents_frac:.0%}",
    ))

    # --- Exact-clone check on (category, state, amount) ---
    real_keyed = real.dropna(subset=["controlled"])[["controlled", "state", "observed_cost"]]
    merged = txn[["service_category", "state", "amount"]].merge(
        real_keyed,
        left_on=["service_category", "state"],
        right_on=["controlled", "state"],
    )
    exact_clones = int((merged["amount"].round(2) == merged["observed_cost"].round(2)).sum())
    clone_detail = (
        f"exact clones: {exact_clones} ({len(merged):,} stratified pairs compared)"
        if len(merged)
        else "no (category, state) overlap exists between synthetic and real rows — "
        "the gap plan only generates where real support < 50, so clone risk is "
        "structurally zero"
    )
    checks.append((
        "No exact (category, state, amount) clones of real records",
        exact_clones == 0,
        clone_detail,
    ))

    # --- Memorization check: closeness in excess of chance, per strata ---
    rng = np.random.default_rng(BASELINE_SEED)
    observed_close = baseline_close = compared = 0
    for (cat, state), grp in real_keyed.groupby(["controlled", "state"]):
        syn_amt = txn.loc[
            (txn["service_category"] == cat) & (txn["state"] == state), "amount"
        ].to_numpy()
        if len(syn_amt) == 0 or len(grp) < 10:
            continue
        real_log = np.sort(np.log(grp["observed_cost"].to_numpy()))

        def close_count(points: np.ndarray) -> int:
            idx = np.clip(np.searchsorted(real_log, points), 1, len(real_log) - 1)
            d = np.minimum(np.abs(points - real_log[idx - 1]), np.abs(points - real_log[idx]))
            return int((d < SUSPICIOUS_LOG_DISTANCE).sum())

        syn_log = np.log(syn_amt)
        observed_close += close_count(syn_log)
        # chance baseline: seeded uniform points over the same log-amount range
        baseline_close += close_count(
            rng.uniform(real_log.min(), real_log.max(), size=len(syn_log))
        )
        compared += len(syn_log)
    obs_rate = observed_close / compared if compared else 0.0
    base_rate = baseline_close / compared if compared else 0.0
    memorization_ok = obs_rate <= max(MEMORIZATION_MULTIPLE * base_rate, 0.01)
    memo_detail = (
        f"observed {obs_rate:.2%} vs chance baseline {base_rate:.2%} "
        f"({compared} synthetic rows compared in (category, state) strata)"
        if compared
        else "vacuously true: zero shared (category, state) strata (see clone check); "
        "this check activates automatically if the gap plan ever overlaps real cells"
    )
    checks.append((
        "Memorization: close-to-real rate does not exceed 3x chance rate",
        bool(memorization_ok),
        memo_detail,
    ))

    per_tier = txn.groupby("generation_tier").agg(
        rows=("amount", "size"), metros=("metro_area", "nunique"),
        categories=("service_category", "nunique"),
        median_amount=("amount", "median"),
    )
    bounds_table = worst.assign(
        bound_lo=[CATEGORY_RATIO_BOUNDS.get(c, DEFAULT_RATIO_BOUNDS)[0] for c in worst.index],
        bound_hi=[CATEGORY_RATIO_BOUNDS.get(c, DEFAULT_RATIO_BOUNDS)[1] for c in worst.index],
    )[["bound_lo", "min", "max", "bound_hi"]]
    per_cat = txn.groupby("service_category")["amount"].agg(["count", "median", "min", "max"]).round(2)

    ok_all = all(ok for _, ok, _ in checks)
    md = [
        "# Synthetic Data Verification Report (group review)",
        "",
        f"Dataset: `data/synthetic/synthetic_transactions_v2.csv` ({len(txn):,} transactions, "
        f"{len(lines):,} lines) · Status: **{'ALL CHECKS PASS' if ok_all else 'FAILURES PRESENT'}**",
        "",
        "Reviewers: Aaron Weikle, Michael Ehmke, Raymond Odian-floyd. Rows stay "
        "`verification_status=pending` until sign-off; only then may they enter "
        "training **arms** (never production ground truth — ADR 0010).",
        "",
        "| Check | Result | Detail |",
        "|---|---|---|",
    ]
    for name, ok, detail in checks:
        md.append(f"| {name} | {'PASS' if ok else '**FAIL**'} | {detail} |")
    md += [
        "",
        "Note on the memorization check: raw nearest-neighbor distance is not a "
        "pass/fail signal — with ~280 real rows per category, chance collisions "
        "dominate. Only closeness in excess of the seeded uniform chance baseline "
        "indicates memorization. Real rows currently expose only (category, state, "
        "amount); the feature set widens when receipt-derived scope fields land.",
        "",
        "## Category ratio bounds vs observed",
        "",
        bounds_table.to_markdown(),
        "",
        "## Rows by generation tier",
        "",
        per_tier.to_markdown(),
        "",
        "## Amounts by category",
        "",
        per_cat.to_markdown(),
        "",
    ]
    OUT.write_text("\n".join(md) + "\n")
    print(f"wrote {OUT} — {'ALL CHECKS PASS' if ok_all else 'FAILURES PRESENT'}")
    if not ok_all:
        # Non-zero exit so CI and pre-commit hooks can gate on this verifier.
        sys.exit(1)


if __name__ == "__main__":
    main()
