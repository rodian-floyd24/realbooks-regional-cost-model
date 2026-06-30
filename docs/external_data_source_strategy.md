# External Data-Source Strategy (Scope-First)

Audience: Aaron, Michael, Olga, and anyone extending the cost model with
external data. This document is the human-readable companion to the in-code
catalog (`src/realbooks_cost_model/external/source_catalog.py`) and the
provenance enums (`src/realbooks_cost_model/external/source_provenance.py`).
It is governance, not marketing: its job is to prevent overclaiming.

## 1. Strategic principle

> **Scope is the engine. Property context is secondary. Geography is a trim.**

- **Scope** (what work is actually done — the line items and their quantities)
  is the primary pricing signal and the only direct source of training targets.
- **Property context** (year built, area, construction class) is a **secondary**
  signal: useful **features**, never a cost target.
- **Geography / market** is a **trim-level adjustment**. The current validation
  conclusion is that geography has **not** promoted as the main signal
  (`reports/scope_residual_geography_summary.md`,
  `docs/architecture/geography_safety_guards.md`). We do not reverse that on the
  strength of a new data feed; we reverse it only on out-of-sample evidence.

No source becomes training truth merely because it carries a dollar amount.
Admission is governed entirely by a source's **`cost_role`**, not by whether it
"looks like" a price.

## 2. Source hierarchy (tiers)

| Tier | Meaning | Examples |
| --- | --- | --- |
| 1 | Real scope-cost observations | County permits (declared), HUD CDBG rehab |
| 2 | Scope vocabulary / decomposition | CSI MasterFormat/Craftsman, BLS PPI assemblies methodology |
| 3 | Property-context enrichment | Florida statewide parcels |
| 4 | Cost-driver decomposition / calibration | BLS OEWS wages, BLS PPI material indices |
| 5 | Geographic / market trim | Census/FRED/NAHB series, Cost To Renovate seed, ATTOM/BuildChek, opaque cost APIs |

Tier is *priority/value*, not *training eligibility*. A Tier 1 source
(permits) can still be barred from targets until bias-adjusted; a Tier 4 source
(OEWS) is valuable but is feature-only forever.

## 3. The `source_type x cost_role` model

`source_type` describes how an artifact is produced; `cost_role` describes the
statistical role it is allowed to play. Training eligibility is derived from
`cost_role` (`infer_training_eligibility`) and is intentionally conservative:

| `cost_role` | Training eligibility |
| --- | --- |
| `observed_line_item_cost`, `observed_project_cost` | `eligible_observation` |
| `declared_project_cost`, `weak_observed_project_cost` | `eligible_after_debiasing` |
| `property_context_feature`, `labor_input_price`, `material_input_price`, `temporal_price_adjustment_factor` | `eligible_feature_only` |
| `benchmark_prior` | `eligible_benchmark_only` |
| `market_context_covariate_trim` | `eligible_trim_only` |
| `decomposition_template`, `taxonomy_reference`, `cross_check_only`, `not_cost_data` | `not_training_eligible` |

Guardrails (`source_provenance.py`) enforce this in code:
`may_enter_training_targets`, `may_enter_feature_matrix`,
`requires_bias_adjustment`, and `assert_no_ineligible_training_targets`.

## 4. Wave plan

- **Wave 1 (now):** Florida parcels (property-context features), BLS OEWS
  (labor input prices), BLS PPI material indices (temporal normalization).
- **Wave 2:** county building permits, CSI/Craftsman scope vocabulary, BLS PPI
  assemblies methodology.
- **Wave 3:** HUD CDBG rehab and possible procurement sources.
- **Deferred:** Census/FRED/NAHB market series; ATTOM/BuildChek aggregator.
- **Rejected (for training):** opaque free cost APIs (e.g. estimationpro.ai) —
  cross-check only.

## 5. Why Wave 1 comes before permits

Wave 1 is **not** higher-signal than permits. Permits are Tier 1; parcels/OEWS/
PPI are Tier 3–4. Wave 1 is sequenced first because it is:

- **Low-integration** — public, stable, batch files; no per-county portal
  scraping or schema drift.
- **Low-risk** — it improves **features** and **temporal normalization** without
  touching the training **labels**. None of the Wave 1 schemas can even express
  an observed cost target (`cost_role` is pinned at the field level).

So Wave 1 buys real modeling improvement with near-zero contamination risk while
the permit debiasing adapter is still being designed.

## 6. Explicit non-goals

- Do **not** treat parcel assessment values as rehab cost.
- Do **not** treat BLS OEWS wages as observed contractor invoices.
- Do **not** treat BLS PPI indices as a project-cost predictor/target.
- Do **not** treat Cost To Renovate as observed transaction truth (benchmark
  prior only).
- Do **not** treat market/geography sources as canonical pricing foundations.
- Do **not** ingest proprietary RSMeans cost data. The CSI MasterFormat /
  Craftsman *structure* is admissible as vocabulary; RSMeans cost tables are not.

## 7. Promotion criteria

A source may influence model **targets** only after **all** of the following:

1. Schema validation passes.
2. The provenance `cost_role` is target-eligible (observed; or
   declared/weak **after** debiasing).
3. Join leakage is checked (no target leaking through join keys).
4. Null rates are reported.
5. Known bias is documented.
6. Property-held-out, vendor-held-out, **and** time-held-out evaluation does not
   degrade.
7. Both calibration **and** MAE are reported (not one in isolation).
8. The promotion decision is recorded (decision register / ADR).

Until then a source stays in its bounded role (feature / benchmark / trim /
normalization / cross-check).

## 8. County permits (Tier 1, high value) — debiasing adapter

County permits are the highest-value Tier 1 candidate, but their valuations are
**systematically biased** — applicant-declared, often under-reported to reduce
fees, skewed toward permitted work, and recorded as one aggregate value per
permit rather than line items.

The Wave 2 scaffolding is now implemented (schema + debiasing adapter; see
section 9), but the operational posture is unchanged:

- Raw declared valuations (`declared_project_cost`) **cannot** be training
  targets.
- They become **weak observations** (`weak_observed_project_cost`,
  `bias_adjusted=True`) only after the adapter calibrates them against
  receipt-derived actuals.
- We will still **pilot one open-data county** before any multi-county
  ingestion, and promotion to model targets remains gated on the section 7
  criteria.

This keeps the model scientifically honest: a large, biased, dollar-bearing feed
is exactly the kind of source that must not silently become labels.

## 9. Implemented debiasing & bias-control adapters (Wave 2 / Wave 3)

The deferred prerequisites — "a debiasing adapter and population-bias controls"
— are now implemented as deterministic, auditable scaffolding (no live
ingestion). They do **not** auto-promote any source; they are the mechanism that
lets a per-record value *become eligible* once the evidence gates in section 7
are met.

### 9.1 County permit debiasing (`external/wave2/`)

- `permit_schema.CountyPermitRecord` — the raw declared permit. `cost_role` is
  pinned to `declared_project_cost`; `bias_adjusted=False`.
- `permit_debiasing.fit_permit_debiasing(pairs)` — learns a transparent
  multiplicative correction: the **median** ratio `actual / declared`, computed
  globally and per work-class stratum. Strata below `min_support` fall back to
  the global factor, recorded explicitly on every observation.
- `permit_debiasing.apply_permit_debiasing(record, model)` — emits a
  `BiasAdjustedPermitObservation` with `cost_role = weak_observed_project_cost`
  and `bias_adjusted=True`, which the guardrails then admit (still subject to
  section 7). `bias_adjusted` records only that the correction was applied; it
  does not claim the result is unbiased.

### 9.2 HUD CDBG population-bias control (`external/wave3/`)

- `hud_cdbg_schema.HudCdbgRehabRecord` — observed project cost, but
  `bias_adjusted=False` because the sample is population-biased.
- `population_bias.compute_population_weights(sample_counts, target_shares)` —
  post-stratification reweighting: `weight = target_share / sample_share`.
  Strata in the sample but absent from the target are down-weighted to zero
  (excluded) and the exclusion is recorded — never silent.
- `population_bias.apply_population_bias_control(record, control)` — emits a
  `BiasControlledObservation` carrying the sample weight and flagged
  `bias_adjusted=True`.

### 9.3 Catalog-aware guard (closing the observed-role gap)

`observed_project_cost` is, by role, target-eligible — so the role rule alone
would let raw HUD records through. The catalog conservatively downgrades HUD to
`eligible_after_debiasing`, and `source_catalog.assert_records_respect_catalog`
(used by the training pipeline) enforces that **source-level** downgrade in
addition to the role rule. Raw HUD/permit records are blocked until their
adapter has run and stamped `bias_adjusted=True`.

Reweighting and median correction reduce, but do not eliminate, bias — which is
why the flag is `bias_adjusted`, not `debiased`. The names assert that a
documented control was applied, not that an asymptotic or causal correction has
been proven.

### 9.4 Promotion gate (eligibility is not promotion)

Clearing the adapters makes a record *eligible*; it does not *promote* it. A
second, stricter gate — `source_catalog.assert_promotion_recorded` — bars any
catalog source from production model targets until `promotion_recorded` is set
in the catalog (i.e. the section 7 evidence has been produced and the decision
recorded). No Wave 2/3 source is promoted today, and a test
(`test_bias_adjusted_records_still_require_promotion_decision`) makes that
non-negotiable: a bias-adjusted permit/HUD record passes eligibility yet is
still rejected for production until its promotion decision exists.
