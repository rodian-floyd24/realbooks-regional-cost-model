# STAGE 0 — Grounding Map (repo reality vs. the reliability-loop prompt)

**Status: CONFIRMED 2026-06-30** (per prompt §6 Stage 0 step 2). Human confirmed
the mapping and resolved all five SPEC points (see "Confirmed decisions" below).
Proceeding to Stage-0 step 3 (data-trust contract). This document maps every
concept the prompt assumes onto concrete repo symbols/paths, or marks it
**DOES NOT EXIST YET**.

## Confirmed decisions (2026-06-30)

- **A — validation lib:** Pandera for the **frame-level** invariants (groups,
  sentinel, flags, cross-row); keep **Pydantic** for row schemas. Hybrid.
- **B — canonical modeling frame:** `data/processed/k5_canonical_transactions.csv`
  (1,202 rows; carries `canonical_event_date`/`canonical_date_basis` + group keys).
- **C — `job_size` source:** line-item count per `project_id`, bucketed
  small/medium/large (`# REVIEW:`); record sqft/GFA absence as a Stage-0 limit.
- **D — `scope_tier`:** `service_category` (the service taxonomy — what modeling
  stratifies on today).
- **E — Expensify sentinel:** build a batch-sentinel detector (rows sharing an
  identical submit/batch timestamp across many distinct receipts) → new
  `date_quality_flag`. No known fixed sentinel value supplied; detect by pattern.

Date: 2026-06-30 · Branch: `feat/external-source-governance` · Author: Claude (Stage 0)

---

## 0. Headline findings (read these first)

1. **No Pandera, no Great Expectations anywhere in the repo.** Validation today
   is **Pydantic v2** models (`data/transaction_schema.py`, `data/provenance.py`,
   `data/validators.py`) plus pytest. The prompt's Stage-0 step 3 ("implement
   Pandera contracts on the modeling DataFrame") is therefore a **new dependency
   and a new layer**, not an extension of an existing one. → SPEC point A below.
2. **There are three candidate "modeling DataFrames," and they disagree on
   columns.** The prompt says "the modeling DataFrame" as if singular. We must
   pick the canonical one before writing a contract. → SPEC point B.
3. **`job_size` exists as an unpopulated `Optional[str]` column** on
   `CanonicalTransaction` — never derived, never written by any pipeline, never
   read by any estimator. The §4 non-cost `job_size` bucket is effectively
   **DOES NOT EXIST YET** as a value. → SPEC point C.
4. **`scope_tier` is ambiguous.** The prompt (§4) calls it "the existing closed
   three-tier controlled vocabulary." The repo has *three different* closed
   vocabularies that could be meant, none of them named `scope_tier` on the
   transaction side. → SPEC point D.
5. **No interval/quantile/conformal/calibration machinery exists.** Every
   `coverage` hit in the codebase is *geographic support coverage*, not
   *interval coverage*. Stages 2–3 are greenfield. (Not a Stage-0 blocker, but
   confirms the §5 calibration artifact is built from scratch.)
6. **Expensify "batch-sentinel timestamp" detection (invariant §3.2) DOES NOT
   EXIST.** There is date-*basis* tracking (`canonical_date_basis`) but nothing
   that detects a batch/submit sentinel and flags it. → SPEC point E.

---

## 1. §4 shared definitions → repo symbols

| Prompt §4 concept | Repo reality | Path / symbol | Verdict |
|---|---|---|---|
| **`job_size`** (pre-prediction non-cost scalar bucket) | Column declared but never populated or derived; `Optional[str]`, no source logic | `data/transaction_schema.py:140` (`CanonicalTransaction.job_size`) | **Column exists, VALUE does not.** Need a non-cost derivation. No gross floor area / sqft column exists in any modeling table; candidate non-cost size signals = line-item count per `project_id`, or distinct `service_category` count per project. **`# REVIEW:`** likely no sqft → size-conditional coverage (Stage 3) may be unevaluable; to be measured in `STAGE0_THRESHOLDS.md`. |
| **`scope_tier`** (closed 3-tier vocabulary) | No `scope_tier` on the transaction side. Three closed vocabularies compete (see SPEC D) | seed side: `seed/external_ingestion/base.py:313` `{line_item, project, regional_headline}`; transaction side: `transaction_schema.py:33` `job_complexity {low,medium,high,unknown}`, `:34` `finish_level {basic,standard,premium,unknown}` | **AMBIGUOUS — needs human pick.** The actual pricing stratifier used in modeling today is `service_category` (the service taxonomy), not any of these. |
| **grouped split keys** (`asset_id`, `project_id`, `vendor_id`, temporal) | `project_id`, `vendor_id` present; **`asset_id` ≡ `property_id`** (repo uses `property_id`); temporal = `transaction_date` (cleaned table) or `canonical_event_date` (reconciled table) | cleaned eval table cols 9–11 (`project_id`,`property_id`,`vendor_id`); splits implemented in `evaluation/grouped_validation.py` (`MODE_PROPERTY/VENDOR/TIME/ZIP`, `assert_group_disjoint`, `time_held_out_split`) | **EXISTS** (strong). Note: prompt's "asset" = repo's "property". No separate asset≠property distinction. |
| **calibration mass** (qualified exchangeable rows per (window,grouping)) | Concept of "support count" exists for geography (`service_category_zip_count`, credibility `w=n/(n+k)`), but **no calibration-mass measurement** per grouping/window | `pricing/`, `modeling/credibility.py` (support→credibility); nothing window-based | **PARTIAL** — support counting exists, calibration-mass-by-window does not. To be measured in Stage-0 step 5. |

---

## 2. Stage-0 step-1 inventory targets → repo symbols

| Prompt asks to find | Repo reality | Path |
|---|---|---|
| **Canonical price path** | `resolve_price_for_location` — single auditable entry point: service category + ZIP → estimate + support + credibility + confidence label + tiered fallback trace (ZIP→nearest ZIP→zone→county→CBSA→state→category baseline). No network, no enrichment required. | `pricing/__init__.py`, `pricing/resolution.py`; re-exported at package root `__init__.py` |
| **Receipt → Transaction → Project → Asset join** | Reconciliation fold: triage table → expense rows → reconcile/dedup vs K5 → promote to RealBooks ground truth → scope frame | `reconciliation/pipeline.py:24` `triage_to_scope_frame`; `reconciliation/promotion.py` `reconcile_and_promote`; `reconciliation/expense_reconciliation.py` (builds `canonical_event_date`/`canonical_date_basis`); `reconciliation/scope_feed.py` `to_scope_frame` (adds `scope_quantity`). ADR 0007. | 
| **Current test layout** | 120 test files under `tests/`, flat, pytest, `pythonpath=["src"]`, `testpaths=["tests"]`; live geo tests gated (`test_live_geo_providers.py`) | `tests/`, `pyproject.toml` |
| **Existing ADRs (esp. 0005)** | 0001 modeling-pkg disposition · 0002 zip/zone vocab · 0003 experimental candidate zones (null result) · 0004 job-scope residualization (currently a no-op) · **0005 opt-in external renovation-cost seed ingestion** · 0007 reconciliation promotion + scope feed · 0008 scope-first external-source strategy · 0009 permit debiasing + population-bias controls. (No 0006 file on disk — referenced in memory as scope-primary; confirm.) | `docs/adr/` |
| **Existing Pandera / GE usage** | **NONE.** Pydantic + pytest only. | — |
| **Scope vocabulary representation** | Transaction side: controlled job-scope vocabularies (`scope_unit`, `job_complexity`, `finish_level`, `urgency`, `repair_or_replace`, `interior_or_exterior`, `occupied_status`) — additive, optional, **read by no estimator**. Modeling stratifier in practice = `service_category` / `item_category` (service taxonomy). | `data/transaction_schema.py:30-48`; `taxonomy/service_taxonomy.py`, `taxonomy/rehab_taxonomy.py`; `docs/methodology/job_scope_fields.md` |
| **Benchmark representation** | External seeds ingested as **priors/fallbacks**, never ground truth: Cost To Renovate (state-multiplier), Property Blueprint (line-item scope prior), House Remodel Cost, Angi guide; all flow through provenance stamping with credibility cap `0.5` for non-RealBooks. | `seed/external_ingestion/*` (`cost_to_renovate.py`, `property_blueprint.py`, `house_remodel_cost.py`, `runner.py`, `seed_roles.py`); `data/provenance.py` (`SourceType`, `CostRole`, `MAX_NON_REALBOOKS_CREDIBILITY_WEIGHT=0.5`); `external/` (wave1 BLS OEWS/PPI, wave2 permits, wave3 HUD/population-bias) |

---

## 3. §3 cross-cutting invariants → current enforcement status

| # | Invariant | Today | Gap to close in Stage-0 contract |
|---|---|---|---|
| 3.1 | One canonical cost per row, or excluded+logged | `observed_cost`/`amount` required `ge=0`; `build_modeling_dataset` drops invalid amounts with `validation_status` | Pydantic enforces non-null cost; **no explicit "exclusion reason log"** as a first-class artifact. |
| 3.2 | One canonical date or `date_quality_flag`; **Expensify batch-sentinel detected & flagged** | `canonical_event_date` + `canonical_date_basis` exist on reconciled table; receipt_triage prefers receipt date over Expensify submit date | **`date_quality_flag` column DOES NOT EXIST; no batch-sentinel detector exists.** Net-new. |
| 3.3 | One canonical asset/project link, or `unresolved_provenance` flag | `project_id`/`property_id`/`vendor_id` present; reconciliation stamps source ids | **`unresolved_provenance` flag column DOES NOT EXIST.** Net-new. |
| 3.4 | Geography from asset location, never billing/shipping | `geo/` resolves from property/project location; provider geo "does not price" (`test_provider_geo_does_not_price.py`); enrichment is context-only | Largely enforced; need an explicit **asset-vs-receipt geography cross-check** (Census Geocoder, live-gated) + flag. |
| 3.5 | Every benchmark row `source_type=benchmark`, never in training set | `provenance.py` forbids non-RealBooks `ground_truth_label`; seeds capped at 0.5 | Enforced via Pydantic; note repo label is `source_type` ∈ enum (e.g. `public_cost_guide`) + `cost_role`, **not literally `source_type="benchmark"`**. Map prompt's "benchmark" → repo's `cost_role ∈ {benchmark_prior, weak_cost_label}`. |
| 3.6 | Splits keep asset/project/vendor groups intact | **EXISTS & TESTED** — `grouped_validation.py` `assert_group_disjoint`, grouped K-fold, chronological time split | Strongest invariant already. Reuse, don't rebuild. |
| 3.7 | `job_size` is pre-prediction, never cost-derived; no bucketing coverage by predicted cost | No `job_size` value exists yet, so not currently violated, but also not satisfied | Must derive `job_size` from a **non-cost** signal and assert it (Stage-0 contract). |
| 3.8 | Every interval carries calibration provenance | No intervals exist | Greenfield (Stage 2+). |
| 3.9 | Offline-by-default; live APIs gated by `REALBOOKS_LIVE_TESTS=1` w/ fixtures | Live geo providers gated (`test_live_geo_providers.py`, env-gated clients) | Pattern exists; reuse for the Census geo cross-check. |

---

## 4. Decisions I need from you before generating downstream code (SPEC points)

**A. Pandera adoption.** The prompt mandates Pandera contracts; the repo has none
and validates with Pydantic. Options: **(A1)** add `pandera` as a dependency and
build the modeling-frame contract in it (literal to the prompt); **(A2)** satisfy
the same invariants by extending the existing Pydantic + a thin DataFrame-check
layer (less new surface, idiomatic to this repo). The prompt §2.4 forbids me
weakening *acceptance criteria*, but choice of validation library is an
architecture call that's yours, not mine. **Which?**

**B. Canonical modeling DataFrame.** Pick the one the Stage-0 contract governs:
- `data/processed/k5_2023_historical_transactions_cleaned.csv` (1,169 rows) —
  the default input to statistical/grouped validation; has `project_id`,
  `property_id`, `vendor_id`, `transaction_date`. **No** canonical_event_date,
  job_size, scope_quantity.
- `data/processed/k5_canonical_transactions.csv` (1,202 rows) — richer
  *reconciled* table; adds `canonical_event_date`, `canonical_date_basis`,
  `reconciliation_status`, receipt/posting dates, vendor enrichment. Closest to
  the invariants' intent (canonical date basis already present).
- `data/processed/modeling_dataset.csv` (1,400 rows) — older
  `build_modeling_dataset.py` output; **lacks vendor_id/property_id**, so fails
  §3.6 grouping. Likely **not** the right target.

My recommendation: **`k5_canonical_transactions.csv`** (it already carries date
basis + group keys + provenance), with the contract also runnable on the cleaned
eval table. **Confirm or override.**

**C. `job_size` source.** No sqft/GFA exists. Proposed non-cost fallback (per §4
priority c): **count of line items per `project_id`** bucketed
small/medium/large, tagged `# REVIEW:`. If you know of a property sqft field
(parcel join?) I should use instead, point me to it. Otherwise I'll record
"size-conditional coverage may be unevaluable" as a Stage-0 finding.

**D. `scope_tier` meaning.** Which closed vocabulary is the prompt's `scope_tier`?
- (D1) service taxonomy `service_category` — what modeling actually stratifies on today (my recommendation);
- (D2) transaction `job_complexity` {low/medium/high};
- (D3) seed `scope_tier` {line_item/project/regional_headline} — but that's benchmark-resolution granularity, not job scope.
The prompt says "do not invent new tiers," so I need you to name the existing one.

**E. Expensify batch-sentinel.** I'll build a detector that flags rows whose
date basis is an Expensify submit/batch timestamp shared across many rows (vs a
genuine receipt date) and sets a new `date_quality_flag`. Confirm this is the
intended §3.2 behavior, and tell me if there's a known sentinel value/pattern in
the K5 export I should key on.

---

## STAGE 0 — Repo grounding + data-trust contract — GREEN (2026-06-30)

Plan: (1) inventory repo + map every §4 definition/§3 invariant to real symbols;
(2) HALT for mapping confirmation; (3) on confirmation, build the Pandera
frame-level data-trust contract enforcing §3.1–§3.7 + provenance flags + sentinel
detection + live-gated geo cross-check; (5) measure real per-cell mass and
propose thresholds, then HALT again.

What changed:
- `STAGE0_GROUNDING.md` (this file) — grounding map + confirmed decisions.
- `src/realbooks_cost_model/data/modeling_contract.py` — Pandera
  `modeling_frame_schema()` (§3.1–§3.7), `derive_job_size` (non-cost line-count
  tertiles), `detect_batch_sentinel` (§3.2), `crosscheck_asset_geography`
  (§3.4, live-gated via `REALBOOKS_LIVE_TESTS=1`), `enforce_canonical_cost`
  (§3.1 exclude-with-reason), `validate_modeling_frame` (end-to-end).
- `tests/test_modeling_contract.py` — one targeted failing fixture per
  §3.1–§3.7 + happy path on the real frame (14 tests).
- `scripts/measure_stage0_thresholds.py` → `STAGE0_THRESHOLDS.md`.
- `pyproject.toml` — added `pandera>=0.20` (frame-level layer; Pydantic kept).

Acceptance results (Stage-0):
- Grounding maps every §4 def + inventory target to a concrete symbol or explicit
  "does not exist yet" — **PASS**. Mapping confirmed by human 2026-06-30.
- Pandera schema rejects a synthetic violation fixture for each of §3.1–§3.7 —
  **PASS** (14/14 in `test_modeling_contract.py`; full suite 943 passed, 8 skipped).
- <5% of real rows unresolved-geography or sentinel after flagging — **PASS**:
  measured **3/1202 = 0.25%** unresolved geo, **0** sentinel.
- `job_size` provenance documented; limitation (no sqft/GFA; proxied by per-asset
  line count) explicitly recorded — **PASS**.
- `STAGE0_THRESHOLDS.md` exists with per-cell distributions + proposed mass gate,
  finest viable grouping, rolling-window length, size-conditional verdict — **PASS**.
- Human confirmation of proposed thresholds — **PASS (2026-06-30)**. Frozen into
  `data/stage0_governance.py` (gate ≥50; region-conditional OFF; splits =
  property/vendor/time held-out), strengthen-only and test-guarded (§2.4).

**Stage 0 is GREEN. Entry precondition for Stage 1 is satisfied.** Next:
checkpoint commit, then await go-ahead for Stage 1 (honest baselines under the
three accepted hard splits).

Self-corrections: none. Two grounding *corrections* surfaced during
implementation (not loop self-corrections): `project_id` is 100% empty → asset
key + job_size grouping use `property_id`; `source_type` vocabulary is
`{live_transaction, internal_realbooks}`, not the provenance enum's
`realbooks_transaction` (no benchmark rows in the training frame at all).

REVIEW flags raised:
- `job_size` proxied by per-asset line count (no sqft/GFA exists) — `# REVIEW:`.
- `project_id` empty → project-held-out split (Stage 1) is unrunnable on this book.
- `scope × region` has no viable calibration mass → Stage 3 must not promise
  region-conditional coverage.
- Sentinel thresholds (`SENTINEL_MIN_ROWS_ON_DATE`, etc.) are loose placeholders.

SPEC_QUESTIONs raised: none open — A–E resolved (see "Confirmed decisions").

Re-evaluation triggers recorded: re-run `measure_stage0_thresholds.py` and revisit
the gate when materially more mass accrues (e.g. ≥ a second metro's worth of
labor-intensive rows) — feeds the Stage 6 re-evaluation trigger too.

Checkpoint commit: not yet committed — **Stage 0 halts at the step-5 threshold
gate for human confirmation before any stage consumes the proposed numbers.**
