# ADR 0004: Job-Scope Fields and Leakage-Safe Scope Residualization

Date: 2026-06-11

Status: Proposed for Aaron, Michael, and Olga review

## Context

Prior out-of-sample validation established that geography alone has a weak,
noisy effect: the service-category median baseline remains the strongest
conservative method, raw geographic fallback is slightly worse than the
baseline, credibility-weighted geography is roughly flat, and the
administrative zone tier is the weakest geographic performer.

The large categories — `repairs_maintenance` and `contractor_labor` — almost
certainly carry major **job-scope** variance (small vs medium vs large jobs)
that geography was never going to explain. A $200 faucet swap and a $6,000
repipe land in the same ZIP×category cell. Until scope is controlled, any
geographic signal is measured against noise, so a fair test of "tight pricing
zones" (and of the assignment's material/labor/geography framework) requires
scope residualization **first**. This task is upstream of cluster-based zone
construction (ADR 0003), which must reuse the same residualizer.

## What K5 2023 can actually exercise — stated honestly

The cleaned K5 dataset
(`data/processed/k5_2023_historical_transactions_cleaned.csv`) carries
**essentially no usable job-scope information**:

- No numeric scope fields are populated (`scope_quantity`, `labor_hours`,
  square footage, line-item counts, and job duration are all absent).
- `notes` is redacted (`[REDACTED_FOR_PRIVACY]`) before export, so
  description-derived labels cannot be produced from the cleaned data.
- The closest structuring signals are `sub_category` and `cost_unit`
  (almost uniformly `total_project`) — categorical context, not physical scope.

Consequently this deliverable is **forward-looking infrastructure validated on
synthetic fixtures**. On real K5 data the residual workflow runs as a clean,
warned no-op: geography-on-residual is identical to geography-on-raw until
scope data arrives. We state this rather than implying scope is being
controlled when, on the real data, it is not.

## Decision

1. **Optional scope schema fields** (already in
   `data/transaction_schema.py`, documented in
   `docs/methodology/job_scope_fields.md`): `scope_unit`, `scope_quantity`,
   `job_complexity`, `finish_level`, `urgency`, `labor_hours`,
   `material_cost`, `labor_cost`, `room_or_system`, `repair_or_replace`,
   `interior_or_exterior`, `occupied_status`, `service_subcategory`. All are
   optional and nullable; historical rows and old templates load unchanged;
   types/vocabularies are enforced only when a value is present.

2. **Canonical shared residualizer**
   (`evaluation/scope_residualization.py`): inside each of the existing 100
   repeated splits, a scope baseline (service-category median plus a linear
   adjustment on numeric scope proxies) is fit **on the training fold only**;
   residuals are computed **out-of-sample** on the held-out fold; the existing
   geographic-fallback and credibility models are then evaluated on those
   residuals. Downstream experiments (ADR 0003 residual clustering) delegate
   to this module — there is no second, divergent residualizer.

3. **Derivation layer** (`data/scope_derivation.py`): an ingestion-only
   helper may read free-text descriptions to emit low-confidence physical
   scope labels (`sqft`, hours, unit counts, urgency, repair/replace). Raw
   text is never stored in the output and never leaves ingestion.
   **Vendor-name-based inference is not implemented**: it risks encoding
   vendor identity into features (privacy/fairness concern) and is gated on
   explicit team sign-off. Description-derived physical scope is preferred.

4. **Evaluation contract**: geography is reported **before and after**
   residualization on the same harness — same 100 splits, test size 0.20,
   seed 42, `min_support=5`, `k=25`, MAE-primary with log-MAE alongside,
   paired per-row improvement, bootstrap 95% CIs. Raw-cost error and residual
   geographic effect are reported as separate phases. The promotion bar is
   unchanged (≥25 held-out obs, avg support ≥25, ≥5% MAE improvement,
   improvement in ≥70% of splits, bootstrap CI strictly above zero; best
   automated status `meets_statistical_criteria_pending_review`, never
   "validated").

## Why this is a prerequisite for "tight pricing zones"

Any zone constructed or scored on raw cost in scope-heavy categories is fit to
job-mix noise. A defensible zone claim requires showing geographic structure
in **scope-adjusted** residuals. Until then, claims about geographic pricing
zones overstate the evidence — which is why no such claim is made today.

## Consequences

- Ingestion does not break: all scope fields stay optional; missing fields
  produce warnings, not crashes; with zero scope fields the workflow reduces
  exactly to the category-baseline residual (proved by test).
- No raw private text or vendor identity is used or exported.
- Geography is not claimed to be strong: on real K5 data the residual
  analysis is currently a documented no-op, and the raw-cost result (baseline
  strongest) stands.
- Promotion criteria, `k`, and validation constants are untouched.

## Re-Evaluation Trigger

Named trigger: **Scope-Coverage 30% Recheck**.

Re-test scope-residual geography once at least 30% of cleaned transactions in
the high-support categories (`repairs_maintenance`, `landscaping`,
`utilities`, `contractor_labor`) carry at least one populated numeric scope
field (`scope_quantity` or `labor_hours`), or when the RealBooks live intake
template begins collecting scope fields in production — whichever comes first.
