# Next-Steps Execution Plan

> **Archived 2026-08-25.** This July plan is complete or superseded and is
> preserved only as process history. Current work and limitations are recorded
> in `docs/CURRENT_STATE.md` and `docs/operations/UNIFIED_PRICING_RUNBOOK.md`.

Date: 2026-07-10. Successor to the original `project_brief.md` task list and
the archived `Next_Steps_Execution_Plan.pdf`; grounded in the binding
policies of `docs/MODEL_CARD.md` (data acquisition outranks modeling; no
overclaiming) and the 2026-07-10 repo evaluation (resolver v1.3.0
hardening, governance-scanner CI wiring).

Ordering principle: every step below buys either **more real rows**, **more
honest reporting of the rows we have**, or **product-grain answers** — in
that order. No new estimator work is scheduled; the category median stays
the reference until data changes the verdict.

---

## Track A — Activate the second-metro data lane (highest leverage)

The model card's #1 limitation is single-metro, single-year data, and the
multi-metro scaffold already exists (`external/florida_multi_metro/`: six
source adapters, schemas, a support gate needing >= 3 metros x >= 150
qualifying permit observations) — but every source still reads
`not_started` in `reports/florida_multi_metro_support_report.md`.

1. **BLS OEWS pull (unblocked today).** A registered `BLS_API_KEY` already
   sits in `.env` (v2 endpoint, 500 queries/day). Run the `bls_oews`
   adapter for the FL construction-trade series across Sarasota, Tampa,
   Orlando, Jacksonville, Miami; stamp provenance; regenerate the support
   report. Role: labor-cost index (`benchmark_prior`), never truth.
2. **Orlando permits ingestion.** The `orlando_permits` adapter targets the
   City of Orlando open-data portal (public, terms-permissive). Pull,
   normalize to the permit-benchmark schema, apply the ADR 0009 debiasing
   controls, and count qualifying rehab-like observations against the gate.
3. **FHFA HPI + Census BPS pulls.** Both are public bulk files with stable
   URLs; adapters exist. These fill the demand-pressure and market-context
   roles for the same metros.
4. **Replace the provisional BLS PPI seed.** `data/external/
   bls_ppi_construction_materials_provisional.csv` is self-labeled
   placeholder data (only the 2023 base row is exact). Replace with the
   published PPI series via the live API and delete the provisional rows.
   Until then the file remains fenced to the experimental stage-5 lane.
5. **Re-run the support gate.** `scripts/build_reliable_loop_inventory.py`
   + `build_support_report.py`; the gate promotes only at >= 3 metros /
   >= 150 observations / >= 12 months coverage. Publish the refreshed
   report either way (null results are reported plainly).

Exit criterion: the support report shows real counts per source, and the
geography-promotion question ("do >= 2 FL metros clear the bar?") becomes
empirically answerable instead of structurally unanswerable.

## Track B — Grow real internal rows (product-side data)

6. **Receipt promotion throughput.** The reconciliation lane (ADR 0007)
   already promoted receipts into the canonical store (1,202 rows vs 1,169
   source). Schedule a recurring pass over new expense reports in
   `data/raw/expense_reports/`; duplicates stay withheld.
7. **Turn on estimate-request capture.** The Stage-4 capture path
   (`serving/estimate_service.py` -> `outputs/estimate_requests/`) is armed
   but the directory is empty. Wire the demo/product surface to log every
   request (scope fields: `sub_category`, `purchase_channel`, `quantity`,
   `unit`, `finish_level`) so intake data accumulates from day one.
8. **Vendor-class backfill (ADR 0011, accepted).** The reviewed ETL
   (`ingestion/vendor_class_backfill.py`) may now run under its five
   binding conditions; the product contract reports
   `vendor_class_backfill` counts honestly (fixed 2026-07-10). Run it on
   the K5 frame, then re-attempt the operator-vs-backfill provenance split
   that was UNDERPOWERED on 2026-07-09.

## Track C — Honesty and auditability debt (small, near-term)

9. **Plumb `DATA_SNAPSHOT_DATE`.** The resolver emits `None` by design
   until wired; source it from `data/DATA_SNAPSHOT.md` generation metadata
   so every payload records which data snapshot priced it.
10. **Refresh `docs/CURRENT_STATE.md`** (was dated 2026-06-12; refreshed
    2026-07-10 alongside this plan) on every substantive merge — it is the
    one-page status stakeholders actually read.
11. **History scrub decision (Raymond + Aaron).** `reports/
    seed_workbook_inventory.md` (private-workbook cell dump) was untracked
    on 2026-07-10 but remains in git history on both remotes. Decide
    whether to rewrite history (`git filter-repo`) or accept the exposure
    (content is a generic rehab template plus workbook metadata naming a
    third party; no client transactions).
12. **Job-grain manual-review defaults.** `job_grain_interval` serves
    project episodes only (146 of 478); recurring-billing categories
    (utilities, landscaping, pest, pool) need a separate recurring-cost
    summary object before any product surface shows them a "job" number.

## Track D — Evaluation follow-ups (only after A/B land data)

13. **Refined-category human sign-off.** The `refined_service_category`
    promotion cleared the statistical bar and is live behind the
    `sub_category` parameter; the model card still requires human review
    (Aaron/Michael/Olga) — put it on the next check-in agenda.
14. **Re-run the protocol on the enlarged frame** (post receipt promotion
    + second metro): 100 stratified splits + grouped validation, MAE
    primary. Geography stays non-promoted unless >= 2 metros clear the bar
    out of sample — the same strengthen-only thresholds, no
    threshold-shopping.
15. **Zone-candidate re-screening** only if (14) shows geographic signal;
    experimental candidates (including Candidate C) remain diagnostic
    until then.

## Deliberately not planned

- No new estimator families (the category median is unbeaten out of
  sample; LightGBM lane exists as stage-4 evaluation only).
- No paid data sources or infrastructure (AGENTS.md guardrail).
- No zone promotion, no "validated pricing" language anywhere
  (tests/test_product_contract.py enforces the ban list).
