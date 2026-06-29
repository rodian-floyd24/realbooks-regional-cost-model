"""Reconcile parsed K5 expense-report rows against the existing K5 transactions.

Expense reports are primary-source evidence, not necessarily new economic events.
This module classifies every parsed expense row against the existing K5 dataset
so each economic event is represented exactly once in the canonical dataset.

Deterministic, auditable matching (no fuzzy amount-only matches):

* Vendor normalization: lowercase, strip the K5 ``vendor_`` prefix, drop
  punctuation and corporate suffixes (llc/inc/co/...), and alias the dominant
  retailers (Lowe's, Home Depot, Harbor Freight, Aqua-Pro).
* Amount is compared as integer cents; property is the *canonical* K5 property id
  (from the alias crosswalk), so aliases like ``englewood`` and ``4480_sr776``
  both resolve to ``prop_4480_englewood_rd``.
* A candidate is a K5 row with the same (canonical property, cents).
* ``exact_existing`` when a single candidate is INDEPENDENTLY corroborated by
  EITHER a date within ``DATE_TOL_DAYS`` OR an exact vendor within
  ``VENDOR_DATE_TOL_DAYS``.
* ``probable_existing`` (held for review) when property+amount match but neither
  date nor vendor corroborates -- INCLUDING reports whose amount fingerprint
  lands on the property. The fingerprint is computed from the same
  property+amount matches it would otherwise promote, so on its own it is
  circular evidence: it cannot turn an uncorroborated match (e.g. a $77 line a
  year apart) into a confirmed duplicate. It is recorded as supporting context
  only.
* ``unique_to_current_k5_extract`` when the property is resolved but no K5
  candidate exists (mostly pre-2023 rows outside the K5 window). Deliberately
  weaker than "confirmed new" — see the status-constant note below.
* ``unresolved`` when the property alias is unresolved.
* ``aggregate_only`` for the Shamrock category-subtotal fallback rows.

One existing K5 transaction is claimed by at most one expense row (one-to-one);
ties are broken deterministically and flagged for review, never chosen blindly.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

import pandas as pd

DATE_TOL_DAYS = 7
VENDOR_DATE_TOL_DAYS = 31
FINGERPRINT_MIN_MATCHES = 3
FINGERPRINT_MIN_FRACTION = 0.5

# Status names. "unique_to_current_k5_extract" is deliberately weaker than
# "confirmed_new": absence of an exact property+amount match shows the row is not
# a duplicate of THIS K5 extract, but does not rule out tax/rounding/split/refund
# or many-to-one relationships that broader duplicate diagnostics would catch.
STATUS_EXACT = "exact_existing"
STATUS_PROBABLE = "probable_existing"
STATUS_NEW = "unique_to_current_k5_extract"
STATUS_AGGREGATE = "aggregate_only"
STATUS_UNRESOLVED = "unresolved"

CORP_SUFFIXES = {"llc", "inc", "co", "corp", "corporation", "company", "ltd", "the"}

LEDGER_COLUMNS = [
    "source_report_id", "source_expense_row_id", "expense_property_alias",
    "canonical_property_id", "expense_date", "expense_vendor_raw",
    "expense_vendor_normalized", "expense_amount_cents", "expense_category",
    "match_status", "matched_k5_transaction_id", "match_method", "match_confidence",
    "date_difference_days", "vendor_match_type", "candidate_count",
    "evidence_summary", "line_item_truth_eligible", "review_required",
    "source_file", "source_row_hash",
]


def to_cents(amount) -> int:
    return int(round(float(amount) * 100))


def normalize_vendor(raw) -> str:
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return ""
    s = str(raw).lower().replace("vendor_", " ")
    if "lowe" in s:
        return "lowes"
    if "home depot" in s or "homedepot" in s:
        return "homedepot"
    if "harbor freight" in s or "harborfreight" in s:
        return "harborfreight"
    if "aqua" in s and "pro" in s:
        return "aquapro"
    tokens = [t for t in re.sub(r"[^a-z0-9]+", " ", s).split() if t not in CORP_SUFFIXES]
    return "".join(tokens)


def _row_hash(report_id, row_id, cents, date) -> str:
    return hashlib.sha1(f"{report_id}|{row_id}|{cents}|{date}".encode()).hexdigest()[:16]


def _date_diff_days(d1, d2) -> int | None:
    a, b = pd.to_datetime(d1, errors="coerce"), pd.to_datetime(d2, errors="coerce")
    if pd.isna(a) or pd.isna(b):
        return None
    return int(abs((a - b).days))


@dataclass
class _K5Cand:
    txn_id: str
    date: str
    vendor_norm: str


def _build_k5_index(k5: pd.DataFrame) -> dict[tuple[str, int], list[_K5Cand]]:
    idx: dict[tuple[str, int], list[_K5Cand]] = {}
    for row in k5.itertuples(index=False):
        key = (row.property_id, to_cents(row.amount))
        idx.setdefault(key, []).append(
            _K5Cand(str(row.observation_id), str(row.transaction_date),
                    normalize_vendor(row.vendor_id))
        )
    return idx


def build_reconciliation_ledger(
    k5: pd.DataFrame, expense: pd.DataFrame, crosswalk: pd.DataFrame
) -> pd.DataFrame:
    alias_to_canon = crosswalk.set_index("property_id")["matched_k5_property_id"].to_dict()
    k5_index = _build_k5_index(k5)

    exp = expense.copy()
    exp["canon"] = exp["property_id"].map(alias_to_canon)
    exp["cents"] = exp["amount"].map(to_cents)
    exp["vn"] = exp["vendor"].map(normalize_vendor)
    exp = exp.sort_values(["report_id", "transaction_id"]).reset_index(drop=True)

    # Report-level amount fingerprint: does most of a report land on its property?
    fp_confirmed: dict[str, bool] = {}
    for rid, grp in exp[exp["grain"] == "line_item"].groupby("report_id"):
        resolvable = grp["canon"].notna()
        n_resolvable = int(resolvable.sum())
        n_match = sum(
            1 for r in grp[resolvable].itertuples()
            if (r.canon, r.cents) in k5_index
        )
        fp_confirmed[rid] = (
            n_match >= FINGERPRINT_MIN_MATCHES
            and n_resolvable > 0
            and n_match / n_resolvable >= FINGERPRINT_MIN_FRACTION
        )

    claimed: set[str] = set()  # K5 txn ids already absorbed (one-to-one)
    rows: list[dict] = []
    for r in exp.itertuples(index=False):
        base = {
            "source_report_id": r.report_id,
            "source_expense_row_id": r.transaction_id,
            "expense_property_alias": r.property_id,
            "canonical_property_id": r.canon if pd.notna(r.canon) else None,
            "expense_date": r.transaction_date if pd.notna(r.transaction_date) else None,
            "expense_vendor_raw": r.vendor if pd.notna(r.vendor) else None,
            "expense_vendor_normalized": r.vn or None,
            "expense_amount_cents": r.cents,
            "expense_category": r.category,
            "matched_k5_transaction_id": None,
            "match_confidence": 0.0,
            "date_difference_days": None,
            "vendor_match_type": "na",
            "candidate_count": 0,
            "source_file": r.source_file,
            "source_row_hash": _row_hash(r.report_id, r.transaction_id, r.cents, r.transaction_date),
        }

        if r.grain == "category_aggregate":
            rows.append({**base, "match_status": STATUS_AGGREGATE, "match_method": "aggregate",
                         "evidence_summary": "Category subtotal fallback; no transaction-level detail.",
                         "line_item_truth_eligible": False, "review_required": False})
            continue

        if pd.isna(r.canon):
            rows.append({**base, "match_status": STATUS_UNRESOLVED, "match_method": "unresolved_no_property",
                         "evidence_summary": "Property alias unresolved; cannot match or confirm new.",
                         "line_item_truth_eligible": False, "review_required": True})
            continue

        cands = k5_index.get((r.canon, r.cents), [])
        base["candidate_count"] = len(cands)

        if not cands:
            rows.append({**base, "match_status": STATUS_NEW, "match_method": "no_exact_property_amount_in_extract",
                         "match_confidence": 0.0,
                         "evidence_summary": (f"No K5 row for {r.canon} at {r.cents}c in the current extract. "
                                              "Not an exact duplicate; broader diagnostics (tax/rounding/split/"
                                              "refund/many-to-one) not yet run."),
                         "line_item_truth_eligible": True, "review_required": False})
            continue

        # Deterministic best candidate: smallest date diff, then lowest txn id.
        def sort_key(c: _K5Cand):
            dd = _date_diff_days(r.transaction_date, c.date)
            return (dd if dd is not None else 10**9, c.txn_id)

        ordered = sorted(cands, key=sort_key)
        best = next((c for c in ordered if c.txn_id not in claimed), None)
        if best is None:  # all candidates already claimed by other expense rows
            chosen = ordered[0]
            dd = _date_diff_days(r.transaction_date, chosen.date)
            rows.append({**base, "match_status": STATUS_PROBABLE, "match_method": "candidate_claimed_tie",
                         "match_confidence": 0.5, "matched_k5_transaction_id": chosen.txn_id,
                         "date_difference_days": dd,
                         "vendor_match_type": "exact" if chosen.vendor_norm == r.vn and r.vn else "none",
                         "evidence_summary": "Only candidate already absorbed by another expense row; needs review.",
                         "line_item_truth_eligible": False, "review_required": True})
            continue

        dd = _date_diff_days(r.transaction_date, best.date)
        vmatch = bool(r.vn) and best.vendor_norm == r.vn
        vendor_match_type = "exact" if vmatch else "none"
        fingerprint = fp_confirmed.get(r.report_id, False)

        date_ok = dd is not None and dd <= DATE_TOL_DAYS
        vendor_ok = vmatch and dd is not None and dd <= VENDOR_DATE_TOL_DAYS
        # A report-level amount fingerprint is supporting context, NOT independent
        # evidence: it is derived from the same property+amount matches it would
        # promote, so on its own it cannot confirm a duplicate. Only an independent
        # date or exact-vendor signal yields exact_existing; a fingerprint-only
        # match stays probable_existing and is held for review.
        if date_ok or vendor_ok:
            method = "exact_property_amount_date" if date_ok else "exact_property_amount_vendor"
            evidence = (f"Unique K5 {best.txn_id} at {r.cents}c on {r.canon}; "
                        + ("date within tol" if date_ok else "exact vendor + near date"))
            claimed.add(best.txn_id)
            rows.append({**base, "match_status": STATUS_EXACT, "match_method": method,
                         "match_confidence": 1.0,
                         "matched_k5_transaction_id": best.txn_id, "date_difference_days": dd,
                         "vendor_match_type": vendor_match_type, "evidence_summary": evidence,
                         "line_item_truth_eligible": False, "review_required": False})
        else:
            method = "property_amount_fingerprint" if fingerprint else "property_amount_only"
            fp_note = ("report amount fingerprint present but uncorroborated by date/vendor"
                       if fingerprint else "no fingerprint")
            rows.append({**base, "match_status": STATUS_PROBABLE, "match_method": method,
                         "match_confidence": 0.5, "matched_k5_transaction_id": best.txn_id,
                         "date_difference_days": dd, "vendor_match_type": vendor_match_type,
                         "evidence_summary": (f"K5 {best.txn_id} shares property+amount but date "
                                              f"diff {dd}d; {fp_note}; not definitive."),
                         "line_item_truth_eligible": False, "review_required": True})

    return pd.DataFrame(rows, columns=LEDGER_COLUMNS)


# --------------------------------------------------------------------------- #
# Canonical dataset
# --------------------------------------------------------------------------- #
# Lineage + field-level provenance. Dates are preserved separately (purchase vs
# bank-posting) and never overwritten; ``canonical_event_date`` is the chosen
# basis. ``expense_report_verified`` (NOT ``receipt_verified``) is used because
# the parser reads the Expensify expense table, not receipt-image pages.
LINEAGE_COLUMNS = [
    "canonical_transaction_id", "primary_source", "supporting_sources",
    "source_transaction_ids", "source_report_ids",
    "expense_report_verified", "vendor_enriched_from_expense_report",
    "enriched_vendor", "enriched_date", "reconciliation_status",
    "receipt_date", "posting_date", "canonical_event_date", "canonical_date_basis",
    "vendor_source", "date_source", "amount_source", "property_source",
]
# Structured ingestion dimensions carried from expense rows (beyond the K5 schema)
# so quantity/room/system reach the canonical dataset; unit comes from K5 cost_unit.
INGESTION_COLUMNS = ["quantity", "room", "system"]
_PLACEHOLDER_VENDORS = {"", "unknown", "vendor_unknown", "aaronweikle", "vendor_aaron_weikle"}


def build_canonical_transactions(
    k5: pd.DataFrame, expense: pd.DataFrame, ledger: pd.DataFrame,
    withheld_row_ids: set[str] | None = None,
) -> pd.DataFrame:
    """K5 base, enriched by exact matches and extended by extract-unique rows.

    Probable, unresolved, and aggregate-only expense rows are intentionally NOT
    added to the canonical dataset (ledger-only, pending review). Extract-unique
    rows whose ``source_expense_row_id`` is in ``withheld_row_ids`` are also NOT
    appended: these are the high-confidence duplicate diagnostics (group-sum split
    receipts, tax/rounding matches, refunds) whose inclusion would double-count an
    existing K5 charge. The dataset is MULTI-YEAR (2022 + 2023): nominal amounts
    are preserved as-is; temporal normalization (CPI/PPI) is a downstream modeling
    concern, not done here.
    """
    withheld = withheld_row_ids or set()
    base = k5.copy()
    base["canonical_transaction_id"] = base["observation_id"].astype(str)
    base["primary_source"] = "k5_historical"
    base["supporting_sources"] = ""
    base["source_transaction_ids"] = base["observation_id"].astype(str)
    base["source_report_ids"] = ""
    base["expense_report_verified"] = False
    base["vendor_enriched_from_expense_report"] = False
    base["enriched_vendor"] = pd.NA
    base["enriched_date"] = pd.NA
    base["reconciliation_status"] = "k5_only"
    # K5 records the bank-posting date; no receipt-level date until enriched.
    base["receipt_date"] = pd.NA
    base["posting_date"] = base["transaction_date"]
    base["canonical_event_date"] = base["transaction_date"]
    base["canonical_date_basis"] = "k5_posting_date"
    base["vendor_source"] = "k5"
    base["date_source"] = "k5_posting"
    base["amount_source"] = "k5"
    base["property_source"] = "k5"

    by_id = base.set_index("canonical_transaction_id")
    exp_by_row = expense.set_index("transaction_id")

    # Enrich exact matches in place — never overwrite the K5 posting date; add the
    # receipt (purchase) date from the expense report as the canonical event date.
    for lr in ledger[ledger["match_status"] == STATUS_EXACT].itertuples(index=False):
        tid = lr.matched_k5_transaction_id
        if tid not in by_id.index:
            continue
        by_id.at[tid, "reconciliation_status"] = "enriched_by_expense"
        by_id.at[tid, "expense_report_verified"] = True
        by_id.at[tid, "supporting_sources"] = _append(
            by_id.at[tid, "supporting_sources"], f"k5_expense_report:{lr.source_report_id}")
        by_id.at[tid, "source_report_ids"] = _append(
            by_id.at[tid, "source_report_ids"], lr.source_report_id)
        if lr.expense_date:
            by_id.at[tid, "receipt_date"] = lr.expense_date
            by_id.at[tid, "canonical_event_date"] = lr.expense_date  # purchase date preferred
            by_id.at[tid, "canonical_date_basis"] = "expense_receipt_date"
            by_id.at[tid, "date_source"] = "expense_report"
        existing_vendor = normalize_vendor(by_id.at[tid, "vendor_id"]) if "vendor_id" in by_id.columns else ""
        if existing_vendor in _PLACEHOLDER_VENDORS and lr.expense_vendor_raw:
            by_id.at[tid, "vendor_enriched_from_expense_report"] = True
            by_id.at[tid, "enriched_vendor"] = lr.expense_vendor_raw
            by_id.at[tid, "enriched_date"] = lr.expense_date
            by_id.at[tid, "vendor_source"] = "expense_report"
    base = by_id.reset_index(drop=False).rename(columns={"index": "canonical_transaction_id"})

    # Append extract-unique rows mapped into the K5 schema, except those withheld
    # as high-confidence duplicates of an existing K5 charge.
    new_rows = []
    for lr in ledger[ledger["match_status"] == STATUS_NEW].itertuples(index=False):
        if str(lr.source_expense_row_id) in withheld:
            continue
        e = exp_by_row.loc[lr.source_expense_row_id]
        row = {c: pd.NA for c in k5.columns}
        row.update({
            "observation_id": f"k5exp_{lr.source_expense_row_id}",
            "amount": float(e["amount"]),
            "service_category": e["category"],
            "transaction_date": e["transaction_date"],
            "property_id": lr.canonical_property_id,
            "vendor_id": e["vendor"],
            "state": e.get("state", "FL"),
            "county": e.get("county"),
            "zip_code": e.get("zip_code"),
            "metro_area": e.get("metro_area"),
            "source_type": "internal_realbooks",
        })
        row.update({
            "canonical_transaction_id": f"k5exp_{lr.source_expense_row_id}",
            "primary_source": "k5_expense_report",
            "supporting_sources": "",
            "source_transaction_ids": lr.source_expense_row_id,
            "source_report_ids": lr.source_report_id,
            "expense_report_verified": True,
            "vendor_enriched_from_expense_report": False,
            "enriched_vendor": pd.NA,
            "enriched_date": pd.NA,
            "reconciliation_status": "new_from_expense",
            # Expense reports give the receipt (purchase) date; no bank posting matched.
            "receipt_date": e["transaction_date"],
            "posting_date": pd.NA,
            "canonical_event_date": e["transaction_date"],
            "canonical_date_basis": "expense_receipt_date",
            "vendor_source": "expense_report",
            "date_source": "expense_report",
            "amount_source": "expense_report",
            "property_source": "crosswalk",
        })
        # Carry the structured ingestion dimensions the expense rows provide
        # (quantity today; room/system reserved) so they survive into the
        # canonical dataset and reach the estimator. Unit comes from K5 cost_unit.
        row.update({
            "quantity": e.get("quantity"),
            "room": e.get("room"),
            "system": e.get("system"),
        })
        new_rows.append(row)

    new_df = pd.DataFrame(new_rows, columns=list(k5.columns) + LINEAGE_COLUMNS + INGESTION_COLUMNS)
    canonical = pd.concat([base, new_df], ignore_index=True)
    return canonical


def _append(current: str, value: str) -> str:
    parts = [p for p in str(current).split(";") if p] if current else []
    if value not in parts:
        parts.append(value)
    return ";".join(parts)

