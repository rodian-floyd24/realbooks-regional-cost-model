# ML Readiness: Synthetic Data Verdict and the Real Modeling Table

Status: adopted 2026-07-07 (companion to ADR 0010).

## Senior-analyst verdict

**Synthetic data is good engineering data and weak ML training data.**

The synthetic lane (`data/synthetic/`) is generated from a known formula
(national prior × state multiplier × category factor × finish tier ×
complexity × noise). A model trained on it can only re-learn that formula; it
cannot learn anything about the world the formula does not already assume.
Synthetic data can reduce system failure modes — blank outputs, untested code
paths, schema drift — but it cannot increase empirical truth.

Allowed roles:

- coverage (scenario priors for unsupported category/state/metro cells)
- demo fallback (low-confidence planning ranges instead of blank outputs)
- stress testing (volume, reconciliation, resolver walks)
- schema validation (pipeline and contract tests)
- future feature simulation (exercising scope fields before real data has them)

Forbidden roles (enforced in code, not by convention):

| Forbidden role | Enforcement |
|---|---|
| default model training | `build_training_dataframe` raises on `source_type='synthetic'` unless `allow_synthetic_experiment_arm=True` |
| model evaluation | evaluation is real-only, project-grouped held-out (ADR 0010 promotion rule) |
| accuracy claims | synthetic-backed estimates carry `estimate_source=synthetic_scenario_prior`, `confidence=low`, `estimate_use_tier=planning_only` |
| geography validation | resolver support tables drop seed/synthetic rows (`exclude_non_observed_sources`); synthetic tier maps to `geo_validation_status=unresolved` |
| credibility weighting | synthetic tier fixes `support_count=0`, `credibility_weight=0.0` |
| production quotes as ground truth | modeling contract source vocabulary excludes `synthetic`; synthetic schemas forbid receipt-evidence fields (`extra="forbid"`) |

## The next serious ML improvement is a table, not a model

The next accuracy gain does not come from a fancier estimator. It comes from a
cleaner **real** modeling table with scope fields and strict provenance. The
current honest baseline — category/scope median with empirical ranges — is
limited by what each row records, not by the statistic. In particular,
**quantity and unit are probably more valuable for prediction than another
geographic feature**: "120 sqft of tile at standard finish" identifies the job;
a fifth geography column does not.

### Proposed real modeling table (one row per prediction target)

Required identifiers:

| Field | Notes |
|---|---|
| `transaction_id` | canonical, stable |
| `property_id` | asset link (grouped-split key) |
| `project_id` | currently empty in the K5 export — must be populated |

Target:

| Field | Notes |
|---|---|
| `final_paid_amount` | observed, receipt-reconciled; never declared/benchmark |
| `currency` | ISO code |
| `transaction_date` | event time, never batch-sentinel timestamps |

Taxonomy:

| Field | Notes |
|---|---|
| `service_category` | controlled vocabulary (`docs/methodology/service_taxonomy.md`) |
| `normalized_subcategory` | crosswalked, not free text |
| `item_task` | the specific item or task |
| `unit` | sqft, lf, each, job… |

Geography (adjustment, not primary signal — ADR 0006):

| Field | Notes |
|---|---|
| `zip_code`, `county`, `metro`, `state` | asset-derived |
| `geo_confidence` | numeric or tiered |
| `geo_resolution_method` | exact / crosswalk / state_fallback |

Scope (the high-value block — mostly missing today):

| Field | Notes |
|---|---|
| `quantity` | with `unit`; likely the single most valuable predictor |
| `room_type` | kitchen, bath, bedroom… |
| `finish_level` | budget / standard / premium |
| `property_complexity` | simple / typical / complex |
| `property_type`, `property_sqft`, `year_built` | asset context |
| `condition_grade` | pre-work condition |
| `project_phase` | rough-in vs finish vs punch-out |

Evidence / provenance:

| Field | Notes |
|---|---|
| `source_type` | controlled; `synthetic` structurally excluded |
| `receipt_evidence_status` | attached / referenced / none |
| `vendor_type` | GC, sub, retail |
| `labor_material_split` | from receipt lines where available |
| `permit_required` | boolean |
| `observed_transaction` | must be true for training rows |
| `eligible_as_training_observation` | explicit, defaults false for anything non-observed |

## Honest model evaluation (binding)

Every proposed model improvement must be evaluated on **real held-out
transactions**. Synthetic data may help the software run; real holdout data
decides whether the model is better. Minimum design:

- property-held-out split (no property in both train and test)
- vendor-held-out split (as vendor coverage allows)
- time-held-out split (train past, test future)
- category-level MAE (no category-level collapse hidden by the aggregate)
- large-job MAE reported separately (dollar-weighted risk lives there)
- interval coverage (do empirical ranges contain the observed amount at the stated rate?)
- fallback-source audit (what fraction of estimates came from each resolver tier, including `synthetic_scenario_prior`)

The promotion rule for any training arm containing synthetic rows is in ADR
0010; as of the first evaluation (2026-07-07) no synthetic arm has beaten the
real-only baseline, so no synthetic row is in any training path.

## Position to preserve

The mathematically honest baseline remains **category/scope median with
empirical ranges**, plus a **low-confidence synthetic scenario-prior fallback**
when real support is missing — clearly labeled, planning-range only, never a
quote.
