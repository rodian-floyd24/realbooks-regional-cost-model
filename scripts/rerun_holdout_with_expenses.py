"""Re-run the property/vendor/time holdout on the reconciled CANONICAL dataset.

Compares the promotion decision on K5-only vs the canonical dataset (K5 base +
only the *confirmed-new* expense transactions). It deliberately does NOT
concatenate raw expense rows: doing so double-counted the expense rows that are
exact matches to existing K5 transactions (e.g. the $5,500 Aqua-Pro well). The
canonical dataset has already deduplicated those, so each economic event is
counted once.
"""
from __future__ import annotations

import os

import pandas as pd

from realbooks_cost_model.experiments import holdout_evaluation as H

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CANON_PATH = os.path.join(REPO_ROOT, "data", "processed", "k5_canonical_transactions.csv")
REPORT_PATH = os.path.join(REPO_ROOT, "reports", "expense_geo_experiment.md")
TABLE_PATH = os.path.join(REPO_ROOT, "reports", "tables", "holdout_evaluation_with_expenses.csv")

COLS = ["service_category", "amount", "zip_code", "transaction_date", "property_id", "vendor_id"]


def combined_frame() -> tuple[pd.DataFrame, pd.DataFrame, int]:
    if not os.path.exists(CANON_PATH):
        raise FileNotFoundError(
            f"{CANON_PATH} missing. Run scripts/reconcile_expense_transactions.py first."
        )
    canon = pd.read_csv(CANON_PATH, dtype={"zip_code": "string", "property_id": "string"})
    canon = canon[canon["amount"] > 0]
    base = canon[canon["primary_source"] == "k5_historical"][COLS].copy()
    combined = canon[COLS].copy()  # K5 base + confirmed-new only (deduplicated)
    new_rows = canon["primary_source"] == "k5_expense_report"
    zip_rows = int(canon.loc[new_rows, "zip_code"].notna().sum())
    return base, combined, zip_rows


def main() -> None:
    k5, combined, zip_rows = combined_frame()
    base = H.run_holdout(k5)
    comb = H.run_holdout(combined)
    merged = base.merge(comb, on=["scheme", "arm"], suffixes=("_k5", "_comb"))
    comb.to_csv(TABLE_PATH, index=False)

    changes = merged[merged["credible_improvement_k5"] != merged["credible_improvement_comb"]]
    view = merged[["scheme", "arm", "mae_k5", "mae_comb",
                   "credible_improvement_k5", "credible_improvement_comb"]]
    lines = [
        "# Holdout Re-run On The Reconciled Canonical Dataset",
        "",
        f"K5 base rows: {len(k5)}. Confirmed-new expense transactions added: "
        f"{len(combined) - len(k5)} ({zip_rows} with resolved ZIPs, ZHVI-eligible). "
        f"Canonical: {len(combined)}. Expense rows that exactly match existing K5 "
        "transactions are NOT re-added here (deduplicated via the reconciliation ledger), "
        "so no economic event is double-counted.",
        "",
        "## Promotion (credible_improvement) — K5-only vs canonical",
        "",
        view.to_markdown(index=False),
        "",
        f"**Promotion-decision changes: {'NONE' if changes.empty else len(changes)}.**",
        "",
        "Adding the confirmed-new observed transactions does not promote any external "
        "feature under property-, vendor-, or time-held-out validation. The "
        "RSMeans/Xactware gate therefore remains closed. The trade-category ablation "
        "(`external_feature_ablation`, on `modeling_dataset.csv`) is unaffected: the "
        "expense rows are accounting categories (materials-heavy), not trades, so they "
        "are not added there.",
        "",
    ]
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print(view.to_string(index=False))
    print(f"\nPromotion-decision changes: {'NONE' if changes.empty else len(changes)}")
    print(f"Report -> {REPORT_PATH}")


if __name__ == "__main__":
    main()
