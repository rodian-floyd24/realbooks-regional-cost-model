# ADR 0008: Scope-first external data-source strategy

- **Status:** Accepted
- **Decision date:** 2026-07-11
- **Implementation:** implemented
- **Promotion:** not promoted
- **Evidence:** controlled roles, the canonical source catalog, and training guards are landed; no external benchmark source is promoted to transaction truth.

Relates to: ADR 0004 (job-scope residualization), ADR 0006 (geography is a
benchmark-grade adjustment, not the primary pricing signal), ADR 0007
(reconciliation promotes receipts to ground truth and feeds scope)

## Context

A research memo ("Candidate Data Sources - Scope-First Prioritization")
inventories external feeds we could add: county permits, HUD CDBG rehab,
CSI/Craftsman scope vocabulary, Florida parcels, BLS OEWS wages, BLS PPI
indices, Census/FRED/NAHB market series, third-party aggregators, and opaque
cost APIs. Several carry dollar amounts. The risk is that a dollar-bearing feed
silently becomes a training label and quietly contradicts our standing
conclusion that scope — not geography — is the pricing engine.

We need a governance layer that makes the admissible role of each source
explicit and machine-checkable before any ingestion happens, so adding a source
cannot accidentally contaminate the model's targets.

## Decision

External data sources are admitted according to their **role and provenance**,
not their apparent price content. A dollar-bearing external record is not
automatically a label. Scope-cost observations are the only direct target
candidates. Property context, labor benchmarks, material indices, taxonomy
references, and market geography sources are admitted only under bounded roles.
Geography remains a trim-level adjustment unless future out-of-sample validation
proves otherwise.

Concretely:

- `source_type` and `cost_role` are controlled enums
  (`external/source_provenance.py`). No free-text cost-role strings in
  source-catalog code.
- Training eligibility is derived conservatively from `cost_role`
  (`infer_training_eligibility`) and enforced by guardrails
  (`may_enter_training_targets`, `may_enter_feature_matrix`,
  `requires_bias_adjustment`, `assert_no_ineligible_training_targets`).
- A canonical in-code catalog (`external/source_catalog.py`) records each
  candidate's tier, wave, role, biases, and recommended use, and
  `validate_source_catalog` rejects promotions of geography/parcel/benchmark/
  index/taxonomy/aggregator data into observed cost truth.
- Every new source must receive a valid catalog entry before ingestion code for
  that source lands. A later catalog entry cannot retroactively make an
  uncataloged ingestion admissible.
- Wave 1 implements low-risk enrichment/normalization only: Florida parcels
  (feature), BLS OEWS (labor input price), BLS PPI (temporal normalization).

## Consequences

- Source role is **mandatory**; provenance is attached before targets are formed
  (the training pipeline rejects ineligible `cost_role` rows).
- Benchmark and trim sources **cannot silently become labels**.
- Permit data is **deferred** (Wave 2) until a debiasing adapter exists;
  declared valuations are weak observations until calibrated against
  receipt-derived actuals.
- HUD CDBG is **deferred** (Wave 3) and downgraded to `eligible_after_debiasing`
  because of program/population bias.
- Wave 1 focuses on low-risk enrichment and normalization, improving features
  and temporal comparability without touching labels.
- Model promotion remains **evidence-based**: see the promotion criteria in
  `docs/external_data_source_strategy.md`.

## Non-goals

- Do not treat parcel/assessment values, BLS wages/indices, Cost To Renovate, or
  market/geography series as observed cost targets.
- Do not ingest proprietary RSMeans cost tables (the CSI/Craftsman structure is
  admissible as vocabulary only).
- Do not perform a large live ingestion under this ADR; this is architecture and
  governance plus Wave 1 schema scaffolding.
