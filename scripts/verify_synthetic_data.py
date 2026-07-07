"""Group-review verification report for the synthetic scenario-prior dataset.

Checks (ADR 0010):
1. Labels — every row synthetic=true, observed_transaction=false,
   eligible_as_training_observation=false, model_role=synthetic_scenario_prior.
2. Bounds — every amount within [0.20x, 5.00x] of its extrapolated central
   cost (prior x state multiplier); the formula's factor ranges imply
   ~[0.34x, 3.4x] at 3 sigma, so this is a hard outer rail.
3. Reconciliation — receipt lines sum exactly to transaction amounts.
4. No fake evidence — no receipt-evidence columns exist in the outputs.
5. Leakage — nearest-neighbor distance from synthetic FL amounts to real K5
   amounts (parametric generation makes record cloning structurally
   impossible; reported for completeness).

Writes reports/synthetic_data_verification.md for Aaron/Michael/Raymond review.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
TXN = REPO / "data/synthetic/synthetic_transactions_v2.csv"
LINES = REPO / "data/synthetic/synthetic_receipt_lines_v2.csv"
REAL = REPO / "data/processed/modeling_dataset.csv"
OUT = REPO / "reports/synthetic_data_verification.md"

EVIDENCE_COLUMNS = {"report_id", "source_file", "expense_report_verified", "source_report_ids"}


def main() -> None:
    txn = pd.read_csv(TXN)
    lines = pd.read_csv(LINES)
    real = pd.read_csv(REAL)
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

    central = txn["basis_prior_cost"] * txn["state_multiplier"]
    ratio = txn["amount"] / central
    checks.append((
        "Amounts within [0.20x, 5.00x] of extrapolated central cost",
        bool(((ratio >= 0.20) & (ratio <= 5.00)).all()),
        f"observed ratio range [{ratio.min():.2f}, {ratio.max():.2f}]",
    ))
    checks.append(("No negative or zero costs", bool((txn["amount"] > 0).all() and (lines["amount"] > 0).all()), ""))

    sums = lines.groupby("canonical_transaction_id")["amount"].sum().round(2)
    joined = txn.set_index("canonical_transaction_id")["amount"].round(2)
    checks.append((
        "Receipt lines reconcile exactly to transaction amounts",
        bool((sums.reindex(joined.index) == joined).all()),
        f"{len(sums)} transactions checked",
    ))

    evidence = EVIDENCE_COLUMNS & (set(txn.columns) | set(lines.columns))
    checks.append(("No receipt-evidence columns present", not evidence, f"forbidden set: {sorted(EVIDENCE_COLUMNS)}"))

    syn_fl = txn.loc[txn["state"] == "FL", "amount"].to_numpy()
    real_amt = np.sort(real["observed_cost"].to_numpy())
    idx = np.clip(np.searchsorted(real_amt, syn_fl), 1, len(real_amt) - 1)
    dcr = np.minimum(np.abs(syn_fl - real_amt[idx - 1]), np.abs(syn_fl - real_amt[idx]))
    exact = int((dcr < 0.01).sum())
    checks.append((
        "Leakage: no synthetic FL amount clones a real record",
        exact == 0,
        f"min distance-to-closest-real ${dcr.min():.2f}, median ${np.median(dcr):.2f}, exact matches {exact}",
    ))

    per_tier = txn.groupby("generation_tier").agg(
        rows=("amount", "size"), metros=("metro_area", "nunique"),
        categories=("service_category", "nunique"),
        median_amount=("amount", "median"),
    )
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
    md += ["", "## Rows by generation tier", "", per_tier.to_markdown(), "",
           "## Amounts by category", "", per_cat.to_markdown(), ""]
    OUT.write_text("\n".join(md) + "\n")
    print(f"wrote {OUT} — {'ALL CHECKS PASS' if ok_all else 'FAILURES PRESENT'}")


if __name__ == "__main__":
    main()
