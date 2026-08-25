# Completion Report — Next-Steps Execution Loop

> **Archived 2026-08-25.** This report describes the July 10–11 execution
> loop. It is retained for audit history and is not current release status.
> See `docs/CURRENT_STATE.md` and `reports/unified_pricing_release.md` for the
> governed August calculator state.

- **Spec:** `docs/prompts/next_steps_execution_loop.md` (now marked executed)
- **Branch:** `loop/next-steps-2026-07-10` · base `main@98de3a9`
- **Run date:** 2026-07-10 → 2026-07-11 · merge SHA recorded in the merge commit itself
- **Grounding:** `GROUNDING_OK` (A1–A10 all held; none skipped)
- **Self-corrections used:** 1 of 3 (terminal gate): the B6 promotion pass had
  overwritten the inventory-materialized canonical store with the
  reconciliation provenance vocabulary, failing 3 stage-contract tests. Fixed
  by giving the pass its own lane (`outputs/canonical_expenses/promotion/`)
  and re-materializing the store — no schema or threshold changed; D14's
  evaluation frame was row-identical, so its numbers stand.

## Per-item outcomes

| Item | Outcome | Evidence |
|---|---|---|
| A1 BLS OEWS pull | **DONE** | 50 wage cells (5 FL metros × 10 trades, 2025 vintage, API v2 keyed) → `data/external/florida_multi_metro/normalized_bls_oews.csv`; report row `context_only` |
| A2 Orlando permits | **DONE** | 12,000 rows normalized; **5,967 qualifying** residential rehab-like benchmarks; adapter keys extended to the live Socrata schema; debiasing honestly `not_fittable_no_matched_pairs_adr_0009` |
| A3 FHFA HPI + Census BPS | **DONE** | 87 metro-quarters (2019→) + 10 CBSA annual cells (2024–2025), provenance-stamped |
| A4 Replace provisional PPI | **DONE** | Published series `WPUSI012011`, 2019–2025 annual averages rebased 2023=100; `provisional=False`; stage-5 fence now data-driven (self-restores if placeholders return) |
| A5 Support gate re-run | **DONE** | Verdict: **NOT MET** — 1 of ≥3 metros with permit benchmarks; published plainly in `reports/florida_multi_metro_support_report.md`; no threshold adjusted |
| B6 Receipt promotion pass | **DONE** | `scripts/run_receipt_promotion.py`: 88 lines in → 33 promoted, **44 withheld** (high-confidence duplicates), 5 advisory; canonical 1,202 reproduced exactly |
| B7 Estimate-request capture | **DONE** | First live request served via `serve_and_capture` (demo path); validated record with full scope fields in `outputs/estimate_requests/estimate_requests.csv` |
| B8 Vendor-class backfill | **DONE** (+ null) | 761/1169 backfilled under ADR 0011's conditions, 408 honest unknowns; split re-attempted → see NULL_RESULT below |
| C9 Snapshot date | **DONE** | `data/data_snapshot.json` committed; every payload carries the snapshot date; test asserts non-None + manifest-consistent |
| C10 CURRENT_STATE refresh | **DONE** | `scripts/refresh_current_state.py`; `--check` wired into CI (30-day budget); page refreshed this run |
| C11 History scrub | **HUMAN_DECISION_PENDING** (Raymond + Aaron) | `docs/stakeholder/history_scrub_decision_memo.md` — both options, exact `git filter-repo` invocation, two-remote blast radius. **Not executed.** |
| C12 Recurring-cost split | **DONE** | `job_grain_interval` refuses recurring categories (`RECURRING_BILLING_CATEGORY`) → `recurring_cost_summary` billing-event object; shared category set in `data/transaction_schema.py`; test enforces |
| D13 Sign-off packet | **HUMAN_DECISION_PENDING** (Aaron/Michael/Olga) | `docs/stakeholder/refined_category_signoff_packet.md` — stats, grouped-validation survival, decision context, ratify/revert ask |
| D14 Protocol re-run | **DONE** (geography = null) | 100 splits + grouped validation on the enlarged 1,202-row canonical frame; see verdicts below |
| D15 Zone re-screen | **SKIPPED** | dependency D14 (no geographic signal) |

## Data landed this run (rows/series, provenance, role)

| Source | Landed | Role (never training truth) |
|---|---|---|
| BLS OEWS (API v2, keyed) | 50 wage cells, 5 metros × 10 trades | `labor_cost_index` |
| City of Orlando Socrata | 12,000 permits (5,967 qualifying) | `external_benchmark_observation` |
| FHFA HPI (bulk CSV) | 87 metro-quarters | `demand_pressure_index` |
| Census BPS (CBSA files) | 10 CBSA annual cells | `aggregate_market_context` |
| BLS PPI (API v2, keyed) | 7 published annual averages | `material_time_index` |
| Receipt promotion (internal) | 33 promoted rows (reproduced) | `ground_truth_label` |
| Estimate capture (internal) | 1 request record (lane now live) | product intake |

All external rows are provenance-stamped (source, URL, retrieval timestamp)
and `training_observation_eligible=False`. Raw + normalized data live in
gitignored lanes; tracked evidence is the regenerated reports.

## The two headline verdicts, stated plainly

1. **Support gate (≥3 metros × ≥150 qualifying × ≥30/metro × ≥5 scopes ×
   ≥12 months): NOT MET.** Permit benchmarks exist for one metro (Orlando,
   5,967 qualifying). Wage/demand/material/market indexes cover all five
   target metros but are index/context roles. Next lever: Tampa,
   Jacksonville, Miami municipal permit adapters.
2. **D14 geography verdict: NULL.** On the enlarged 1,202-row frame, the
   service-category median remains the strongest method out-of-sample;
   geographic fallback loses in every grouped mode (property $460 vs $432,
   time $509 vs $498, vendor $476 vs $469, ZIP $452 vs $444 MAE). **No zone
   is promoted.** The promoted subcategory taxonomy beats the baseline in
   every grouped mode ($404–460), consistent with its promotion evidence.

## NULL_RESULTs (what was and wasn't measurable)

- **B8 provenance split — UNDERPOWERED.** operator_entered n=0 (need ≥25
  per class; accrues only via forward intake); vendor_class_backfill n=761,
  median $120.00, interval [$23.81, $837.90], coverage 79.8%; 408 rows
  honestly `unknown`. Not re-ground toward a pass.
- **D14 geography — null on current data.** Measurable: full protocol on
  1,202 rows (+33 vs the 2026-07-08 run). Not measurable: multi-metro
  geographic lift — the second metro contributed **zero training rows by
  design** (benchmark/context roles only), so the ≥2-metro out-of-sample
  bar remains structurally unanswerable until real transactions exist
  outside Sarasota.
- **A2 debiasing — not fittable.** No matched (declared, receipt-actual)
  pairs exist for Orlando; permits stay benchmark-only per ADR 0009.

## Human handoffs (decision-ready)

1. **C11 — history scrub** (`docs/stakeholder/history_scrub_decision_memo.md`):
   Option 1 rewrite (exact commands + blast radius) vs Option 2 accept;
   non-binding recommendation: Option 2.
2. **D13 — refined-category sign-off**
   (`docs/stakeholder/refined_category_signoff_packet.md`): ratify or revert
   the live promotion; evidence table + decision context included.

## Post-run decision log

- **C11 — RESOLVED (Option 2, accept exposure) — Raymond, 2026-07-11.** No
  history rewrite; file stays untracked + gitignored. Basis and caveat
  (assumes no NDA/provenance obligation on the source workbook) recorded in
  `docs/stakeholder/history_scrub_decision_memo.md` and
  `outputs/loop_status/next_steps_loop_decisions.json`.
- **D13 — RESOLVED (operator-ratified, single-market scope) — Raymond,
  2026-07-11.** Model-card status `meets_statistical_criteria_pending_review`
  → `operator_ratified`; ratifies the taxonomy on the K5 2023 Sarasota book
  only, asserts no cross-market or geographic validity (consistent with the
  D14 null). Promotion stays live; no flag change. Named-reviewer sign-off
  (Aaron/Michael/Olga) remains outstanding and is not attributed.

## Invariant confirmation (§3)

No acceptance check, threshold, or test was weakened to turn anything green.
Thresholds touched: **none**. New checks added (strengthen-only): recurring
per-job refusal test, snapshot-date non-None test, CI freshness check,
label-stripped synthetic-guard tests. Null/underpowered results above are
reported, not suppressed. No paid sources; no zone promotion; the
product-contract ban list still enforces. Incidental bugs fixed in passing
(argparse `%` crash in `validate_statistical_performance.py`; hardcoded date
stamp in `run_vendor_class_backfill.py`) — neither changes any measured
number.
