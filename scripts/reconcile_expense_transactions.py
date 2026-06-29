"""Reconcile parsed expense rows with K5 and emit ledger, canonical set, report.

Outputs (none overwrite the cleaned K5 or parsed-expense source files):
  data/processed/k5_expense_transaction_reconciliation.csv  (per-expense-row ledger)
  data/processed/k5_canonical_transactions.csv              (deduplicated truth)
  reports/k5_expense_transaction_reconciliation.md          (audit report)
"""
from __future__ import annotations

import os

import pandas as pd

from realbooks_cost_model.reconciliation.diagnostics import (
    diagnose_duplicates,
    summarize_diagnostics,
    withheld_duplicate_ids,
)
from realbooks_cost_model.reconciliation.expense_reconciliation import (
    STATUS_AGGREGATE,
    STATUS_EXACT,
    STATUS_NEW,
    STATUS_PROBABLE,
    STATUS_UNRESOLVED,
    build_canonical_transactions,
    build_reconciliation_ledger,
)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K5_PATH = os.path.join(REPO, "data", "processed", "k5_2023_historical_transactions_cleaned.csv")
EXPENSE_PATH = os.path.join(REPO, "data", "processed", "k5_expense_reports_transactions.csv")
CROSSWALK_PATH = os.path.join(REPO, "data", "reference", "property_geo_crosswalk.csv")
LEDGER_PATH = os.path.join(REPO, "data", "processed", "k5_expense_transaction_reconciliation.csv")
CANON_PATH = os.path.join(REPO, "data", "processed", "k5_canonical_transactions.csv")
DIAGNOSTICS_PATH = os.path.join(REPO, "data", "processed", "k5_reconciliation_duplicate_diagnostics.csv")
REPORT_PATH = os.path.join(REPO, "reports", "k5_expense_transaction_reconciliation.md")

STATUS_ORDER = [STATUS_EXACT, STATUS_PROBABLE, STATUS_NEW, STATUS_AGGREGATE, STATUS_UNRESOLVED]


def _year_breakdown(ledger: pd.DataFrame) -> pd.DataFrame:
    """Counts and dollars by expense-row year (the canonical set is multi-year)."""
    df = ledger.copy()
    yr = pd.to_datetime(df["expense_date"], errors="coerce").dt.year
    df["year"] = yr.astype("Int64").astype("string").fillna("undated")
    out = (df.groupby(["year", "match_status"], dropna=False)
           .agg(rows=("source_expense_row_id", "size"),
                dollars=("expense_amount_cents", lambda s: round(s.sum() / 100, 2)))
           .reset_index()
           .sort_values(["year", "match_status"]))
    return out


def _dollars(ledger: pd.DataFrame, status: str) -> float:
    return ledger.loc[ledger.match_status == status, "expense_amount_cents"].sum() / 100.0


def _render_report(ledger: pd.DataFrame, k5: pd.DataFrame, canon: pd.DataFrame,
                   diagnostics: pd.DataFrame) -> str:
    diag_summary = summarize_diagnostics(diagnostics)
    n_parsed = len(ledger)
    parsed_dollars = ledger["expense_amount_cents"].sum() / 100.0
    by = (ledger.groupby("match_status")
          .agg(rows=("source_expense_row_id", "size"),
               dollars=("expense_amount_cents", lambda s: round(s.sum() / 100, 2)))
          .reindex(STATUS_ORDER).fillna(0))
    by["rows"] = by["rows"].astype(int)

    enriched = ledger.loc[ledger.match_status == STATUS_EXACT, "matched_k5_transaction_id"].nunique()
    new_rows = int((ledger.match_status == STATUS_NEW).sum())
    appended = len(canon) - len(k5)            # extract-unique rows actually kept
    withheld = new_rows - appended             # withheld as high-confidence duplicates
    n_exact = int(by.loc[STATUS_EXACT, "rows"])
    n_probable = int(by.loc[STATUS_PROBABLE, "rows"])
    exact_d, prob_d = _dollars(ledger, STATUS_EXACT), _dollars(ledger, STATUS_PROBABLE)
    new_d, agg_d = _dollars(ledger, STATUS_NEW), _dollars(ledger, STATUS_AGGREGATE)
    unres_d = _dollars(ledger, STATUS_UNRESOLVED)
    year_tbl = _year_breakdown(ledger)

    cov_report = (ledger[ledger.match_status != "aggregate_only"]
                  .groupby("source_report_id")["match_status"]
                  .apply(lambda s: ", ".join(f"{k}:{v}" for k, v in s.value_counts().items())))
    cov_prop = (ledger.groupby("expense_property_alias")["match_status"]
                .apply(lambda s: ", ".join(f"{k}:{v}" for k, v in s.value_counts().items())))
    review = ledger[ledger.review_required]

    lines = [
        "# K5 Expense-Report Transaction Reconciliation",
        "",
        f"Parsed expense rows: **{n_parsed}**, totaling **${parsed_dollars:,.2f}** "
        "(14 Expensify reports). Each row is classified exactly once below.",
        "",
        "> **Scope note:** the canonical dataset is **multi-year (2022 + 2023)** — the "
        "appended extract-unique rows include nominal 2022 expenses, so this is no longer "
        "a 2023-only dataset. Amounts are preserved **nominal**; CPI/PPI normalization is "
        "a downstream modeling step, not done in reconciliation.",
        "",
        "## Reconciliation status",
        "",
        "| status | rows | dollars |",
        "|---|---:|---:|",
        *[f"| `{s}` | {int(by.loc[s,'rows'])} | ${by.loc[s,'dollars']:,.2f} |" for s in STATUS_ORDER],
        f"| **total** | **{n_parsed}** | **${parsed_dollars:,.2f}** |",
        "",
        "## Dollar accounting (do not conflate these)",
        "",
        f"- **Source-report dollars reconciled:** ${parsed_dollars:,.2f} (all {n_parsed} rows).",
        f"- **Existing dollars enriched (already in K5, NOT added):** ${exact_d:,.2f} "
        f"({n_exact} exact matches → {enriched} K5 rows enriched).",
        f"- **Dollars unique to current K5 extract (appended):** ${new_d:,.2f} ({new_rows} rows).",
        f"- Held for review (probable): ${prob_d:,.2f}. Aggregate-only (reconciliation): "
        f"${agg_d:,.2f}. Unresolved: ${unres_d:,.2f}.",
        "",
        "## Duplicate handling (kept separate)",
        "",
        f"- **Confirmed duplicates prevented:** {n_exact} (exact matches, independently "
        f"corroborated by date or vendor) — enriched the existing K5 rows, "
        f"${exact_d:,.2f} not re-added.",
        f"- **Probable duplicates withheld (not yet prevented):** {n_probable} "
        f"(${prob_d:,.2f}) — property+amount matches without independent date/vendor "
        f"corroboration (incl. the $5,500 Aqua-Pro well, linked only by report "
        f"fingerprint); excluded from training pending manual review, not counted as prevented.",
        "",
        "## Canonical dataset impact (multi-year)",
        "",
        f"- Canonical rows before: **{len(k5)}** (K5 base).",
        f"- Canonical rows after: **{len(canon)}** (= {len(k5)} + {appended} appended; "
        f"{withheld} extract-unique rows withheld as high-confidence duplicates).",
        f"- Existing K5 transactions enriched: **{enriched}**.",
        f"- Transactions unique to current extract (appended): **{appended}**.",
        f"- Extract-unique rows withheld as duplicates (high-severity diagnostics): **{withheld}**.",
        "",
        "## Counts and dollars by year (report before modeling)",
        "",
        year_tbl.to_markdown(index=False),
        "",
        "## Exact matches (enrich existing, not appended)",
        "",
        "| expense row | property | $ | matched K5 | method |",
        "|---|---|---:|---|---|",
        *[f"| {r.source_expense_row_id} | {r.canonical_property_id} | "
          f"${r.expense_amount_cents/100:,.2f} | {r.matched_k5_transaction_id} | {r.match_method} |"
          for r in ledger[ledger.match_status == STATUS_EXACT].itertuples()],
        "",
        "## Cases requiring manual review",
        "",
        (("| expense row | status | $ | matched K5 | why |\n|---|---|---:|---|---|\n" +
          "\n".join(f"| {r.source_expense_row_id} | {r.match_status} | ${r.expense_amount_cents/100:,.2f} | "
                    f"{r.matched_k5_transaction_id or '-'} | {r.evidence_summary} |"
                    for r in review.itertuples()))
         if len(review) else "_None._"),
        "",
        "## Duplicate diagnostics (beyond exact matches)",
        "",
        "Scan of the extract-unique rows for NON-exact duplicates of existing K5 "
        "charges — tax/rounding, split receipts, refunds, and many-to-one. "
        "**High**-severity findings (group-sum split receipts, tax/rounding, "
        "refunds) are **withheld from the canonical dataset** above as "
        "double-counts; **low**-severity findings (coincidence-prone pairwise "
        "sums, many-to-one contention) are flagged for review only. Each finding "
        "carries its own evidence string in the diagnostics CSV.",
        "",
        (diag_summary.to_markdown(index=False) if len(diag_summary)
         else "_No duplicate diagnostics flagged._"),
        "",
        "## Match coverage by report",
        "",
        *[f"- `{rid}`: {summary}" for rid, summary in cov_report.items()],
        "",
        "## Match coverage by property alias",
        "",
        *[f"- `{p}`: {summary}" for p, summary in cov_prop.items()],
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    k5 = pd.read_csv(K5_PATH, dtype={"zip_code": "string"})
    expense = pd.read_csv(EXPENSE_PATH, dtype={"zip_code": "string", "property_id": "string"})
    crosswalk = pd.read_csv(CROSSWALK_PATH, dtype={"property_id": "string"})

    ledger = build_reconciliation_ledger(k5, expense, crosswalk)
    assert len(ledger) == len(expense), "every expense row must appear once in the ledger"
    diagnostics = diagnose_duplicates(k5, expense, crosswalk, ledger)
    withheld = withheld_duplicate_ids(diagnostics)
    canonical = build_canonical_transactions(k5, expense, ledger, withheld_row_ids=withheld)

    ledger.to_csv(LEDGER_PATH, index=False)
    canonical.to_csv(CANON_PATH, index=False)
    diagnostics.to_csv(DIAGNOSTICS_PATH, index=False)
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as fh:
        fh.write(_render_report(ledger, k5, canonical, diagnostics))

    print(ledger["match_status"].value_counts().to_string())
    print(f"\nLedger      -> {LEDGER_PATH} ({len(ledger)} rows)")
    print(f"Canonical   -> {CANON_PATH} ({len(k5)} -> {len(canonical)} rows, "
          f"{len(withheld)} duplicates withheld)")
    print(f"Diagnostics -> {DIAGNOSTICS_PATH} ({len(diagnostics)} flagged)")
    print(f"Report      -> {REPORT_PATH}")


if __name__ == "__main__":
    main()
