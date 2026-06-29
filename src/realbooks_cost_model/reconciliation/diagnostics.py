"""Post-classification duplicate diagnostics for the reconciliation ledger.

The ledger's exact/probable classification only catches *exact* property+amount
matches. Rows it labels ``unique_to_current_k5_extract`` are treated as new
economic events and appended to the canonical dataset -- but such a row can still
be a NON-exact duplicate of an existing K5 transaction:

* **tax / rounding** -- the amounts differ only by sales tax or cent rounding;
* **split receipt** -- one K5 charge was itemized across several expense lines;
* **refund / return** -- a credit that should offset a charge, not add an event;
* **many-to-one** -- several expense rows contend for one K5 transaction.

These diagnostics scan the extract-unique rows (and the matched set) for those
patterns so they can be reviewed before being trusted as truth. They are
**advisory**: they annotate and can flag rows for review, but they never silently
change the ledger's ``match_status``.
"""
from __future__ import annotations

import pandas as pd

from realbooks_cost_model.reconciliation.expense_reconciliation import (
    STATUS_EXACT,
    STATUS_NEW,
    STATUS_PROBABLE,
    _date_diff_days,
    normalize_vendor,
    to_cents,
)

# FL state sales tax (6%) plus common county discretionary surtaxes (up to ~1.5%).
SALES_TAX_RATES = (0.06, 0.065, 0.07, 0.075)
TAX_TOL_CENTS = 2          # rounding slack when checking a tax-adjusted amount
ROUNDING_TOL_CENTS = 2     # near-identical amounts (cent-rounding artifacts)
DIAG_DATE_TOL_DAYS = 31    # date window for a tax/rounding correspondence

DIAGNOSTIC_COLUMNS = [
    "diagnostic", "severity", "source_expense_row_id", "canonical_property_id",
    "expense_amount", "matched_k5_transaction_id", "k5_amount", "detail",
]

# ``high`` findings are confident enough to withhold the row from canonical truth;
# ``low`` findings (coincidence-prone pairwise sums, many-to-one contention) are
# flagged for review only and never change canonical membership.
SEVERITY_HIGH = "high"
SEVERITY_LOW = "low"


def _k5_by_property(k5: pd.DataFrame) -> dict[str, list[tuple[str, int, str]]]:
    """Map canonical property id -> list of (k5_txn_id, cents, date)."""
    idx: dict[str, list[tuple[str, int, str]]] = {}
    for r in k5.itertuples(index=False):
        idx.setdefault(str(r.property_id), []).append(
            (str(r.observation_id), to_cents(r.amount), str(r.transaction_date))
        )
    return idx


def _tax_or_rounding_match(exp_cents: int, k5_cents: int) -> str | None:
    """Describe how an expense amount maps to a K5 amount via rounding or tax."""
    if abs(k5_cents - exp_cents) <= ROUNDING_TOL_CENTS:
        return "rounding (≤2c)"
    for rate in SALES_TAX_RATES:
        if abs(round(exp_cents * (1 + rate)) - k5_cents) <= TAX_TOL_CENTS:
            return f"expense pre-tax + {rate * 100:.1f}% ≈ K5"
        if abs(round(k5_cents * (1 + rate)) - exp_cents) <= TAX_TOL_CENTS:
            return f"K5 pre-tax + {rate * 100:.1f}% ≈ expense"
    return None


def _finding(diagnostic: str, row, k5_txn, k5_amount, detail: str, severity: str) -> dict:
    return {
        "diagnostic": diagnostic,
        "severity": severity,
        "source_expense_row_id": row.transaction_id,
        "canonical_property_id": row.canon,
        "expense_amount": round(row.cents / 100, 2),
        "matched_k5_transaction_id": k5_txn,
        "k5_amount": (round(k5_amount, 2) if k5_amount is not None else None),
        "detail": detail,
    }


def diagnose_duplicates(
    k5: pd.DataFrame, expense: pd.DataFrame, crosswalk: pd.DataFrame, ledger: pd.DataFrame
) -> pd.DataFrame:
    """Scan extract-unique (and matched) rows for non-exact duplicate patterns."""
    alias_to_canon = crosswalk.set_index("property_id")["matched_k5_property_id"].to_dict()
    k5_idx = _k5_by_property(k5)
    status = ledger.set_index("source_expense_row_id")["match_status"].to_dict()

    exp = expense.copy()
    exp["canon"] = exp["property_id"].map(alias_to_canon)
    exp["cents"] = exp["amount"].map(to_cents)

    new_rows = [r for r in exp.itertuples(index=False)
                if status.get(r.transaction_id) == STATUS_NEW and pd.notna(r.canon)]

    findings: list[dict] = []
    findings += _refund_findings(new_rows, k5_idx)
    findings += _tax_rounding_findings(new_rows, k5_idx)
    findings += _split_receipt_findings(new_rows, k5_idx)
    findings += _many_to_one_findings(ledger)

    return pd.DataFrame(findings, columns=DIAGNOSTIC_COLUMNS)


def _refund_findings(new_rows, k5_idx) -> list[dict]:
    out = []
    for r in new_rows:
        if r.cents < 0:
            out.append(_finding("possible_refund", r, None, None,
                                "Negative line item: a refund/return should offset a charge, not add an event.",
                                SEVERITY_HIGH))
            continue
        mirror = next((c for c in k5_idx.get(str(r.canon), []) if c[1] == -r.cents), None)
        if mirror:
            out.append(_finding("possible_refund", r, mirror[0], mirror[1] / 100,
                                "K5 row of equal magnitude and opposite sign on this property.",
                                SEVERITY_HIGH))
    return out


def _tax_rounding_findings(new_rows, k5_idx) -> list[dict]:
    out = []
    for r in new_rows:
        if r.cents < 0:
            continue
        for txn, kc, kdate in k5_idx.get(str(r.canon), []):
            if kc == r.cents:
                continue  # an exact match would already have been caught
            dd = _date_diff_days(r.transaction_date, kdate)
            if dd is not None and dd > DIAG_DATE_TOL_DAYS:
                continue
            how = _tax_or_rounding_match(r.cents, kc)
            if how:
                out.append(_finding("possible_tax_or_rounding_duplicate", r, txn, kc / 100,
                                    f"{how}; date diff {dd}d.", SEVERITY_HIGH))
                break
    return out


def _split_receipt_findings(new_rows, k5_idx) -> list[dict]:
    """One K5 charge itemized across several expense lines: a group or pair sums to it.

    Bounded to the full per-(property, report) group sum and pairwise sums -- not a
    full subset-sum search -- which covers the common cases without combinatorial cost.
    """
    if not new_rows:
        return []
    df = pd.DataFrame([r._asdict() for r in new_rows])
    out = []
    for (canon, _report), grp in df.groupby(["canon", "report_id"]):
        rows = list(grp.itertuples(index=False))
        if len(rows) < 2:
            continue
        k5cands = {kc: txn for txn, kc, _kd in k5_idx.get(str(canon), [])}
        total = int(grp["cents"].sum())
        ids = ", ".join(str(x.transaction_id) for x in rows)
        if total in k5cands:
            # Whole group sums to one K5 charge: strong signal -> withhold.
            for x in rows:
                out.append(_finding("possible_split_receipt", x, k5cands[total], total / 100,
                                    f"{len(rows)} lines sum to K5 {k5cands[total]} (${total / 100:,.2f}): {ids}.",
                                    SEVERITY_HIGH))
            continue
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                pair = rows[i].cents + rows[j].cents
                if pair in k5cands:
                    # A coincidental two-line sum is weaker: flag for review only.
                    for x in (rows[i], rows[j]):
                        out.append(_finding("possible_split_receipt", x, k5cands[pair], pair / 100,
                                            f"Two lines sum to K5 {k5cands[pair]} (${pair / 100:,.2f}).",
                                            SEVERITY_LOW))
    return out


def _many_to_one_findings(ledger: pd.DataFrame) -> list[dict]:
    matched = ledger[ledger["match_status"].isin([STATUS_EXACT, STATUS_PROBABLE])]
    counts = matched["matched_k5_transaction_id"].value_counts()
    out = []
    for txn, n in counts.items():
        if pd.isna(txn) or n < 2:
            continue
        contenders = matched[matched["matched_k5_transaction_id"] == txn]
        ids = ", ".join(map(str, contenders["source_expense_row_id"]))
        for row in contenders.itertuples(index=False):
            out.append({
                "diagnostic": "many_to_one_competition",
                "severity": SEVERITY_LOW,
                "source_expense_row_id": row.source_expense_row_id,
                "canonical_property_id": row.canonical_property_id,
                "expense_amount": (round(row.expense_amount_cents / 100, 2)
                                   if pd.notna(row.expense_amount_cents) else None),
                "matched_k5_transaction_id": txn,
                "k5_amount": None,
                "detail": f"{n} expense rows reference K5 {txn}: {ids}.",
            })
    return out


def summarize_diagnostics(diagnostics: pd.DataFrame) -> pd.DataFrame:
    """Counts and flagged-dollar totals per (diagnostic, severity), for the report."""
    cols = ["diagnostic", "severity", "rows", "expense_dollars"]
    if diagnostics.empty:
        return pd.DataFrame(columns=cols)
    g = diagnostics.groupby(["diagnostic", "severity"])
    out = pd.DataFrame({
        "rows": g.size(),
        "expense_dollars": g["expense_amount"].sum().round(2),
    }).reset_index()
    return out.sort_values(["severity", "rows"], ascending=[True, False]).reset_index(drop=True)


def withheld_duplicate_ids(diagnostics: pd.DataFrame) -> set[str]:
    """Source expense-row ids confident enough to withhold from canonical truth.

    The ``high``-severity findings — group-sum split receipts, tax/rounding
    matches, and refunds, all on extract-unique rows — would double-count an
    existing K5 charge if appended. Returned ids are excluded by the canonical
    builder; ``low``-severity findings stay advisory (review only).
    """
    if diagnostics.empty:
        return set()
    high = diagnostics[diagnostics["severity"] == SEVERITY_HIGH]
    return set(high["source_expense_row_id"].astype(str))
