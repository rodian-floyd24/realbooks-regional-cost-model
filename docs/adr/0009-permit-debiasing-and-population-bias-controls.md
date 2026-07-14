# ADR 0009: Permit debiasing adapter and HUD population-bias controls

- **Status:** Accepted
- **Decision date:** 2026-07-11
- **Implementation:** implemented
- **Promotion:** not promoted
- **Evidence:** eligibility infrastructure is landed, but correction is not estimable because there are no matched permit-to-receipt pairs; all current permit rows remain benchmark-only.

Relates to: ADR 0008 (scope-first external data-source strategy), ADR 0004
(job-scope residualization), ADR 0007 (reconciliation promotes receipts to
ground truth)

## Context

ADR 0008 admitted county permits (Wave 2) and HUD CDBG rehab (Wave 3) only under
bounded roles and deferred them "pending a debiasing adapter and population-bias
controls." Those two prerequisites are the subject of this ADR. Both sources
carry real dollars but are biased in different ways:

- **County permits** record an *applicant-declared* valuation
  (`declared_project_cost`) that is systematically lower than actual rehab cost
  (fee minimization, permitted-work skew) and aggregated to one value per
  permit.
- **HUD CDBG** records *observed* project costs (`observed_project_cost`) but
  from an affordable-housing / code-compliance population that does not match the
  investor-rehab population the model serves.

Naively using either as a target would contradict ADR 0008's scope-first stance.

## Decision

Implement two transparent, deterministic adapters (architecture + fixtures, no
live ingestion), plus a catalog-aware guard that enforces the source-level
downgrades:

1. **Permit debiasing** (`external/wave2/permit_debiasing.py`): learn the
   **median** correction `actual / declared` from matched pairs (global and
   per work-class stratum, with explicit global fallback below `min_support`).
   Apply it to promote declared valuations to *weak* observations
   (`weak_observed_project_cost`, `bias_adjusted=True`).
2. **HUD population-bias control** (`external/wave3/population_bias.py`):
   post-stratification reweighting `weight = target_share / sample_share`,
   excluding (weight 0) strata absent from the target population. Emit
   bias-controlled observations carrying the weight and flagged `bias_adjusted=True`.
3. **Catalog-aware guard** (`source_catalog.assert_records_respect_catalog`):
   enforce each record's catalog `training_eligibility` in addition to the role
   rule, so an `observed_project_cost` source the catalog downgraded to
   `eligible_after_debiasing` (HUD) is blocked until bias-controlled.

Median correction and reweighting are chosen for robustness and auditability
over learned/opaque alternatives.

`bias_adjusted` is a semantic contract, not a word ban. The permitted payload
flag is exactly `bias_adjusted`; no adapter payload may expose `debiased=True`.
The flag means only that the documented control ran. Documentation may describe
data as not fully debiased or still biased, but may not claim complete bias
removal.

## Consequences

- Raw declared permits and raw HUD records **cannot** enter training targets;
  only their adapter outputs (flagged `bias_adjusted=True`) can, and only after the
  ADR 0008 / strategy-doc evidence gates.
- The previously latent gap — `observed_project_cost` passing the role guard
  regardless of source — is closed for catalog sources via the source-aware
  guard, now used by the training pipeline.
- These controls **reduce but do not eliminate** bias; the flag is therefore
  `bias_adjusted`, not `debiased` — it asserts a documented control ran, not that
  the data is unbiased.
- Eligibility is **not** promotion. A separate gate
  (`source_catalog.assert_promotion_recorded`, backed by a catalog
  `promotion_recorded` flag, default False for all Wave 2/3 sources) bars a
  bias-adjusted record from production model targets until the evidence below is
  produced and the decision recorded.
- Promotion remains evidence-based (property/vendor/time-held-out, calibration +
  MAE, recorded decision).
- Still no live ingestion: per-county portals and HUD program access remain
  future work; a single open-data county pilot precedes multi-county scaling.

## Non-goals

- No automatic promotion of permits or HUD to model targets.
- No proprietary cost tables; no scraping sprint.
