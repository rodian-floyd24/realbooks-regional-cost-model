#!/usr/bin/env python3
"""CLI: inventory of the current service taxonomy + subcategory proposal coverage.

Produces (under ``reports/``):

- record counts, median cost, IQR, and CV per service category,
- a high-dispersion flag and a split-first recommendation,
- coverage of the additive keyword-based subcategory proposals
  (how many rows get a proposed label, at which confidence).

Aggregate-only output; no raw notes, vendor invoices, or addresses are exported.
No estimator, resolver, zone mapping, or demo behavior changes.

Example
-------
    python scripts/report_service_taxonomy_inventory.py
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.evaluation.statistical_validation import (  # noqa: E402
    load_validation_transactions,
)
from realbooks_cost_model.taxonomy import (  # noqa: E402
    SERVICE_SUBCATEGORY_TAXONOMY,
    list_supported_parent_categories,
    propose_subcategories_for_frame,
)

DEFAULT_TRANSACTIONS = "data/processed/k5_2023_historical_transactions_cleaned.csv"
DEFAULT_OUTPUT_DIR = "reports"

# A category is flagged high-dispersion when CV >= 1.0; it is recommended for
# splitting first when it is also high-count (n >= 100).
HIGH_CV = 1.0
SPLIT_FIRST_MIN_N = 100


def category_inventory(df: pd.DataFrame, category_col: str = "service_category",
                       amount_col: str = "amount") -> pd.DataFrame:
    work = df.copy()
    work["_amt"] = pd.to_numeric(work[amount_col], errors="coerce")
    work = work[work["_amt"].notna() & (work["_amt"] >= 0)]
    rows = []
    for category, grp in work.groupby(work[category_col].astype("string").str.lower()):
        amt = grp["_amt"]
        mean = float(amt.mean())
        cv = float(amt.std() / mean) if mean else float("nan")
        n = int(len(grp))
        high = bool(np.isfinite(cv) and cv >= HIGH_CV)
        rows.append({
            "service_category": category,
            "n": n,
            "median_cost": float(amt.median()),
            "iqr": float(amt.quantile(0.75) - amt.quantile(0.25)),
            "cv": cv,
            "high_dispersion": high,
            "split_first": bool(high and n >= SPLIT_FIRST_MIN_N),
        })
    return pd.DataFrame(rows).sort_values("n", ascending=False).reset_index(drop=True)


def proposal_coverage(df: pd.DataFrame) -> pd.DataFrame:
    proposed = propose_subcategories_for_frame(df)
    supported = proposed[proposed["service_category"].astype("string").str.lower()
                         .isin(list_supported_parent_categories())]
    rows = []
    for (parent, confidence), grp in supported.groupby(
        [supported["service_category"].astype("string").str.lower(), "subcategory_confidence"]
    ):
        rows.append({"parent_category": parent, "confidence": confidence, "n": int(len(grp))})
    out = pd.DataFrame(rows)
    if not out.empty:
        totals = out.groupby("parent_category")["n"].transform("sum")
        out["share_pct"] = (out["n"] / totals * 100.0).round(1)
    return out.sort_values(["parent_category", "n"], ascending=[True, False]).reset_index(drop=True)


def proposed_label_counts(df: pd.DataFrame) -> pd.DataFrame:
    proposed = propose_subcategories_for_frame(df)
    assigned = proposed[proposed["proposed_service_subcategory"].notna()]
    out = (assigned.groupby([assigned["service_category"].astype("string").str.lower(),
                             "proposed_service_subcategory", "subcategory_confidence"])
           .size().reset_index(name="n"))
    out.columns = ["parent_category", "proposed_subcategory", "confidence", "n"]
    return out.sort_values(["parent_category", "n"], ascending=[True, False]).reset_index(drop=True)


def _md(df: pd.DataFrame, columns: list[str], floatfmt: int = 2, max_rows: int | None = None) -> str:
    view = df[columns] if max_rows is None else df[columns].head(max_rows)
    lines = ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    for _, row in view.iterrows():
        cells = []
        for value in (row[c] for c in columns):
            if isinstance(value, (float, np.floating)):
                cells.append("n/a" if not np.isfinite(value) else f"{value:,.{floatfmt}f}")
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--transactions", default=DEFAULT_TRANSACTIONS)
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args(argv)

    transactions_path = Path(args.transactions)
    if not transactions_path.is_absolute():
        transactions_path = PROJECT_ROOT / transactions_path
    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        df = load_validation_transactions(transactions_path)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    inventory = category_inventory(df)
    coverage = proposal_coverage(df)
    labels = proposed_label_counts(df)

    inventory.to_csv(output_dir / "service_taxonomy_inventory.csv", index=False)
    coverage.to_csv(output_dir / "service_taxonomy_proposal_coverage.csv", index=False)
    labels.to_csv(output_dir / "service_taxonomy_proposed_labels.csv", index=False)

    split_first = inventory[inventory["split_first"]]["service_category"].tolist()
    high_disp = inventory[inventory["high_dispersion"]]["service_category"].tolist()
    taxonomy_lines = []
    for parent, definitions in SERVICE_SUBCATEGORY_TAXONOMY.items():
        taxonomy_lines.append(f"- **{parent}**: " + ", ".join(d.label for d in definitions))

    content = f"""# Service Taxonomy Inventory

_Auditable MVP · aggregate counts only · existing categories are never deleted; refinement is an additive layer._

## Current service categories

{_md(inventory, ['service_category', 'n', 'median_cost', 'iqr', 'cv', 'high_dispersion', 'split_first'])}

- High-dispersion categories (CV >= {HIGH_CV}): {', '.join(high_disp) or 'none'}.
- **Split first** (high dispersion AND n >= {SPLIT_FIRST_MIN_N}): {', '.join(split_first) or 'none'}.

## Controlled subcategory vocabulary (additive layer)

{chr(10).join(taxonomy_lines)}

## Keyword-proposal coverage (supported parents only)

Proposals are deterministic keyword suggestions for **manual review**, not a
trained classifier. `unassigned` is the honest default when no rule matches.

{_md(coverage, ['parent_category', 'confidence', 'n', 'share_pct']) if not coverage.empty else 'No rows in supported parent categories.'}

## Proposed labels (where a rule matched)

{_md(labels, ['parent_category', 'proposed_subcategory', 'confidence', 'n']) if not labels.empty else 'No keyword rule matched any row.'}

## Notes

- The dominant `repairs_maintenance` sub-bucket in K5 2023 is `general_materials`
  (big-box store purchases) which carries no job-scope text, so most of those rows
  stay `unassigned` until job-scope fields are collected at entry time.
- `contractor_labor/general_contractor` invoices are genuinely multi-trade; they
  should be split by collected scope fields, not guessed from vendor names.
"""
    (output_dir / "service_taxonomy_inventory.md").write_text(content)

    print("Service taxonomy inventory written:")
    for name in ("service_taxonomy_inventory.md", "service_taxonomy_inventory.csv",
                 "service_taxonomy_proposal_coverage.csv", "service_taxonomy_proposed_labels.csv"):
        print(f"  - {output_dir / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
