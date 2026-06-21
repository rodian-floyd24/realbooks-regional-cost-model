# Expense-Report Ingestion (K5 / Aaron Weikle)

Fourteen Expensify expense-report PDFs (submitter Aaron Weikle, `k5invest.com`),
one per property, were ingested as **internal observed transactions** — the
supervised "truth" the cost model is ultimately trained on.

## Source & parser

- Raw PDFs: `data/raw/expense_reports/*.pdf` (immutable, gitignored).
- Parser: [`scripts/parse_expense_reports.py`](../scripts/parse_expense_reports.py)
  (text via `pdftotext -layout`; receipt-image pages ignored).
- Output: `data/processed/k5_expense_reports_transactions.csv` (gitignored).

## Reconciliation policy (no fabrication, no lost money)

Every report is reconciled to its printed grand total, and the build **raises**
if any report's emitted rows don't sum to that total.

- **Line-item grain** (13 reports, 86 rows): when the inline
  `date · merchant · qty · amount` rows reconcile to the report total, granular
  transactions are emitted.
- **Category-aggregate grain** (1 report — Shamrock, 2 rows): the "itemized"
  Expensify export does not place line amounts reliably in the text layer, so we
  fall back to the always-reliable category subtotals, flagged
  `validation_status = category_aggregated_needs_review`. Amounts are never
  invented and the report still reconciles to its total.

Totals: 88 transactions, **$18,525.16**, 12 properties, dates 2022-06 → 2023-10.
Categories: materials (79), office_supplies (3), professional_services (2),
meals_and_entertainment (2), maintenance (1), equipment (1).

## Schema & provenance

Columns align with the canonical `RehabTransaction` fields (`transaction_id`,
`amount`, `category`, `state`, `vendor`, `transaction_date`, `property_id`,
`investor_id`, …) plus provenance (`report_id`, `source_type=internal_realbooks`,
`source_name=k5_expense_reports`, `grain`, `validation_status`,
`eligible_for_training_truth=True`, `eligible_for_geo_validation=False`).

This is **internal observed truth**, distinct from the external benchmark sources
in `external_data_manifest.csv`; it is eligible training truth and passes the
Cost To Renovate benchmark guard.

## Integration

The dataset flows through the canonical training path
(`build_training_dataframe`): rows are schema-validated, region-assigned, and the
benchmark guard confirms they are eligible truth (test:
`tests/test_expense_report_parser.py`).

## Geography (resolved via authoritative crosswalk)

The reports print only a property *nickname*, not an address. Rather than geocode
nicknames by guesswork, each is resolved against the repo's authoritative K5
transaction geo (`k5_2023_historical_transactions_cleaned.csv`, which already
carries verified `property_id → zip/county`), since the expense reports and K5
transactions are the same entity. See
[`build_property_geo_crosswalk.py`](../scripts/build_property_geo_crosswalk.py) →
`data/reference/property_geo_crosswalk.csv`, then
[`enrich_expense_geo.py`](../scripts/enrich_expense_geo.py) joins it in.

- **11 of 12 properties resolved** (6 high confidence, 5 medium unique-street)
  → 84 of 88 transactions now carry ZIP/county/metro.
- **`englewood` resolved by transaction fingerprint:** its three amounts
  ($76.83, $30.16, and a $5,500 Aqua-Pro well charge) match `prop_4480_englewood_rd`
  exactly (3/3) — i.e. it is a *second* report for the same physical property as
  `4480_sr776` (4480 Englewood Rd / SR-776), ZIP 34293. The report also supplies
  a vendor/date that K5 had recorded as `vendor_unknown`.
- **1 left null, not guessed**: `sarasota` (`geo_confidence = none`) — its items
  do not fingerprint to any K5 property (likely outside the 2023 K5 window).
- This approach caught a trap: the `odessa` nickname is **Odessa Rd in Venice**
  (Sarasota County), not Odessa FL town (33556) — exactly the kind of guess the
  authoritative-source approach avoids.

Pipeline order: `parse_expense_reports.py` → `build_property_geo_crosswalk.py` →
`enrich_expense_geo.py`. Tests: `tests/test_property_geo_crosswalk.py`.

## Reconciliation & the canonical dataset

Expense rows are primary-source *evidence*, not necessarily new economic events,
so they are reconciled against the existing K5 transactions before any training
use. [`reconcile_expense_transactions.py`](../scripts/reconcile_expense_transactions.py)
classifies every parsed row (deterministic tiers — canonical property + integer
cents + normalized vendor + date tolerance + report fingerprint, one-to-one) and
writes:

- `data/processed/k5_expense_transaction_reconciliation.csv` — per-row ledger.
- `data/processed/k5_canonical_transactions.csv` — deduplicated truth (K5 base
  enriched by exact matches + confirmed-new appended once).
- `reports/k5_expense_transaction_reconciliation.md` — audit report.

Of the 88 rows: **4 `exact_existing`** (enrich K5, incl. the $5,500 Aqua-Pro well
that already existed under `prop_4480_englewood_rd` as `vendor_unknown`),
**1 `probable_existing`** (withheld for review), **77 `unique_to_current_k5_extract`**
(appended), **2 `aggregate_only`** (Shamrock), **4 `unresolved`** (sarasota).
Canonical rows: **1,169 → 1,246**.

`unique_to_current_k5_extract` is deliberately weaker than "confirmed new":
absence of an exact property+amount match shows a row is not a duplicate of *this*
extract, but does not rule out tax/rounding/split/refund or many-to-one cases that
broader duplicate diagnostics (a modeling prerequisite) would catch.

**Duplicate handling, kept separate:**
- Confirmed duplicates prevented: **4** ($5,743.74 enriched, not re-added).
- Probable duplicates withheld (not yet prevented): **1** ($42.78).

**Multi-year scope:** the canonical dataset is **2022 + 2023** — appended
extract-unique rows include nominal 2022 expenses, so it is no longer a 2023-only
dataset. The report lists counts/dollars **by year**; amounts are kept **nominal**
(CPI/PPI normalization is a downstream modeling step, not done in reconciliation).

**Field-level provenance & dates:** purchase vs bank-posting dates are preserved
separately and never overwritten — `transaction_date`, `receipt_date`,
`posting_date`, `canonical_event_date`, `canonical_date_basis` — plus
`vendor_source` / `date_source` / `amount_source` / `property_source`. Because the
parser reads the Expensify expense table (not receipt-image pages), verification is
recorded as **`expense_report_verified`**, not `receipt_verified`.

> **Pipeline rule:** downstream training/experiments consume
> `load_canonical_transactions()` — never `pd.concat([k5, expense_rows])`, which
> double-counts the matched events. The holdout re-run uses the canonical set.

### Effect on the geographic experiments

With ZIPs attached, the resolved rows are ZHVI-eligible (BLS still maps few rows
— "materials" is not a trade). Re-running the property/vendor/time holdout on K5 +
these 86 added line items (`scripts/rerun_holdout_with_expenses.py`,
`reports/expense_geo_experiment.md`) changes **no** promotion decision: no
external feature is promoted. The RSMeans/Xactware gate stays closed.
