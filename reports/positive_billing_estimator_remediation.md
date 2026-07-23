# Governed Positive-Billing Estimator Remediation

Date: 2026-07-23

## Executive result

RealBooks now has one coherent individual-expense path. Offline evaluation,
the service, and Streamlit use `positive-billing-partial-pool.v2` with the
paired `positive-billing-log-split-conformal.v2` calibrator and
`positive-billing-hard-holdout.v2` validation contract. The reproducible v2
artifact identifier is `caab2afe37f66d59`. Geography has exactly zero
point-estimate influence. No geography or high-capacity ML challenger was
promoted. Response schema `5.0.0` now enforces tier-specific product statuses
and governed global abstention. ADR 0014 records these serving and prospective
pilot decisions without reopening the Accepted scientific decision in ADR
0012 or the Accepted feedback-loop/moratorium decision in ADR 0013.

The scientific target is positive billing-event cost conditional on a
recorded event and controlled request-time category/subcategory. It is not
billing-event occurrence, timing, horizon spend, a contractor quote, or a
complete renovation-project total.

## Diff and artifact review

| Finding | Root cause | Remediation |
|---|---|---|
| Offline and UI estimates/intervals differed | Two point paths and an unrelated coverage label | One serialized point+calibration artifact routes offline, service, and app |
| ZIP changed price after geography failed promotion | Credibility resolver remained active | Production geography weight `0.0`; geography is diagnostic only |
| ElasticNet/LightGBM omitted subcategory | `_subcategory_key`/`sub_category` mismatch | Canonical `sub_category` is propagated and asserted in regenerated experiments |
| Leakage/deployment-invalid features | Full-book `job_size`, completed episode fields, and future external vintages | Official predictors are category/subcategory; temporal and deny-list tests enforce this |
| Sparse child discontinuity | Raw 30-row switch | Median partial pooling with training-selected `k=2.0` |
| Equivalent metro aliases split markets | Noncanonical source strings | Canonical Florida metro normalization precedes spatial splitting |
| Feedback was append-only | Outcome lineage/status were incomplete | Atomic keyed outcome updates retain the original prediction and versions |

The final review separated source, tests, governed aggregate reports, and
documentation from runtime state. The commit includes remediation and
feedback-loop code, tests, ADRs, scripts, and aggregate-only CSV/Markdown
reports. It excludes the real request store, generated model/output lanes,
caches, logs, temporary PDF/revision files, the supplied ZIP archive, and the
unrelated `reliable-rehab-cost-estimation-realbooks.md` file.

The v2 JSON artifact contains aggregate model parameters, calibration values,
and fitted support metadata. It has no request identifiers, outcomes,
credentials, private rows, or absolute machine paths. Its request-time feature
contract is exactly `service_category` and `sub_category`.

## Selected estimator and validation

MAE in dollars (lower is better):

| Hard split | Category median | Partial pooling | Relative MAE gain |
|---|---:|---:|---:|
| Property held out | 436.29 | 411.92 | 5.59% |
| Future time | 441.21 | 385.60 | 12.60% |
| ZIP held out (diagnostic) | 443.62 | 423.40 | 4.56% |

The model remains negatively biased on the right tail. Underestimation is
43.3% in the property holdout and 31.0% in future time; high-cost-tail miss
rates are 85.1% and 66.7%. The largest 10% of property-held-out events
contribute 61.1% of test dollars, so mean-only claims are inappropriate.

| Hard split | Estimable n | Interval coverage | Mean width | Median width |
|---|---:|---:|---:|---:|
| Property held out | 1,164 | 92.70% | $3,019 | $908 |
| Future time | 237 | 94.09% | $3,905 | $1,091 |
| ZIP held out (diagnostic) | 1,156 | 94.38% | $3,132 | $994 |

Property-held-out top-decile coverage falls to 78.63%, and Handyman coverage
is 73.33%; both remain explicit limitations. Historical P10–P90 comparables
are descriptive evidence and are shown separately from the calibrated
predictive interval.

Corrected ElasticNet uses category and canonical subcategory only. Its MAE is
$431.54 property-held out, $483.58 future-time, and $463.80 vendor-held out.
Corrected LightGBM loses to the nested partial-pool incumbent on every hard
split: $431.56 vs $404.77 property, $475.57 vs $453.97 future, $475.37 vs
$464.96 vendor, and $531.47 vs $529.01 normalized-metro diagnostic. Verdict:
`BLOCKED_NOT_PROMOTED`.

Removing 33 promoted receipt rows does not reverse the baseline conclusion.
Property-held-out partial-pool MAE is $411.92 with receipts and $418.91
without; future-time MAE is $385.60 and $389.23. Provenance is not a predictor.

## Evidence tiers and fallback validation

Tier assignment is deterministic and uses outer-training/artifact support,
never full-data request-time counts:

| Tier | Governed routing rule |
|---|---|
| `supported_subcategory` | Recognized child with at least 30 point-fit events; selected partial pooling still applies |
| `partially_pooled_subcategory` | Recognized child below 30 events; materially borrows from its parent |
| `parent_category_fallback` | Child is missing/unseen/malformed while the controlled parent is usable |
| `global_fallback` | No usable controlled parent; serving abstains and exposes any global history only as a non-estimate diagnostic |

Natural outer-holdout results are machine-readable in
`reports/positive_billing_evidence_tier_validation.csv`. Selected property
holdout results are:

| Natural tier | n | Properties | MAE | Coverage | Historical v1 warn >3 |
|---|---:|---:|---:|---:|---:|
| Global fallback | 38 | 4 | $784.30 | 63.16% | 100.00% |
| Parent fallback | 81 | 26 | $314.89 | 93.83% | 100.00% |
| Partially pooled | 198 | 26 | $802.64 | 89.39% | 99.49% |
| Supported | 885 | 22 | $327.63 | 93.33% | 75.71% |

The future split has only two natural global and four natural parent fallback
observations, so those cells do not validate future-time performance.
Natural global coverage of 63.16%, together with 81.28% controlled-stress
coverage, is the evidence for `ABSTAIN_INSUFFICIENT_EVIDENCE`: the production
point and predictive bounds are null. A retained global historical median is
separate and labeled `DESCRIPTIVE_REFERENCE_NOT_A_VALIDATED_ESTIMATE`.
Controlled input masking is kept in a separate artifact because it tests
routing robustness, not natural prevalence or production performance:

| Controlled stress | Split | n | MAE | Coverage | Historical v1 warn >3 |
|---|---|---:|---:|---:|---:|
| Parent fallback | Property | 1,202 | $438.13 | 91.51% | 92.43% |
| Global fallback | Property | 1,202 | $520.72 | 81.28% | 100.00% |
| Parent fallback | ZIP diagnostic | 1,202 | $444.93 | 91.68% | 95.42% |
| Global fallback | ZIP diagnostic | 1,202 | $525.78 | 82.95% | 100.00% |
| Parent fallback | Future | 239 | $446.74 | 92.47% | 100.00% |
| Global fallback | Future | 239 | $480.05 | 87.87% | 100.00% |

## Operational intake and interval utility

The request/outcome contracts and app collect quantity, unit, room, building
system, finish-quality tier, work action, cost composition, and stable
project/property IDs. These are user-supplied scope, linkage, and
future-learning fields. **Only controlled service category and subcategory
currently influence the estimator.** Missing fields remain null; identifiers
and scope are never inferred from amount or free text.

Relative interval width is:

`(upper_bound - lower_bound) / max(abs(point_estimate), 1e-9)`.

Policy `relative-width-severity-provisional.v2` uses `NORMAL` at relative
width `<=2`, `BROAD` above 2 through 5, and `VERY_BROAD` above 5. Broad and
very-broad warning codes request better scope but state explicitly that these
fields may not change the current estimate because the present model uses only
category and subcategory. Global abstention precedes severity classification.
The historical v1 binary rule remains readable. This communication rule
neither invalidates conformal coverage nor changes calibrated endpoints.

| Validation split | Warn @ 2.0 | Warn @ 3.0 | Warn @ 5.0 |
|---|---:|---:|---:|
| Property held out | 95.51% | 82.03% | 82.03% |
| ZIP held out (diagnostic) | 100.00% | 95.17% | 95.17% |
| Future time | 100.00% | 100.00% | 100.00% |

The high warning rates show that broad intervals are common, not exceptional;
they are a product limitation, not a reason to narrow intervals.

## Outcome feedback loop

The app can find a saved request, show its immutable prediction and versions,
record decision and open/completed/canceled/unknown status, attach stable
project/property/job/transaction IDs, capture confirmed scope, and save a
documented outcome atomically. Actual amounts require explicit provenance.
Quotes, approved estimates, invoices, receipts, and final paid amounts remain
distinct. Quotes and approved estimates may remain open and do not count as
actual outcomes; invoice/receipt/paid evidence requires a completed outcome.
A quote is not silently treated as final actual cost. Repeated updates preserve
creation lineage and update the modification timestamp.

At verification, the real store still contains **12 requests and zero actual
outcomes**. All success and rollback tests use temporary stores. Prospective
production accuracy therefore has not yet been measured. The frozen baseline
is `positive-billing-pilot-caab2afe37f66d59.v1`; its manifest binds the
artifact and training fingerprints, code commit, versions, two-feature
contract, target, limitations, and geographic weight `0.0`.

The separate prospective evaluator requires request-before-outcome ordering,
immutable original numeric predictions, complete model/policy lineage,
controlled finalized provenance, and explicit decision/censoring state. It
reports by baseline, model, evidence and interval tier, property/project,
provenance, and completion status. The honest current result is
`NO_PROSPECTIVE_OUTCOMES_AVAILABLE`.

Review gates are 30 eligible outcomes/10 properties for data integrity, then
100 outcomes/20 properties/90 days/30 observations in any independently
reviewed tier for a preliminary review. Neither gate promotes or retrains a
model automatically.

## Geography invariance and canonical example

The controlled request uses no ZIP/county/metro/state predictor. The
authoritative service and legacy research resolver expose production geography
weight `0.0`; location is diagnostic evidence only.

The General Contractor result is $1,594.21 with calibrated interval
$153.71–$9,098.01, partial-pooling weight 0.9815, and 106 point-fit events. Its
interval severity is `VERY_BROAD`. Point, interval, evidence tier, and pooling weight
were invariant across all seven observed ZIPs; diagnostic evidence could
differ while production geography weight remained exactly `0.0`.

## Operational smoke matrix

`scripts/run_positive_billing_smoke_matrix.py` passed nine canonical routes:
two supported children, two sparse children, unknown/blank/malformed children,
case-and-whitespace normalization, and global fallback. It also passed intake
invariance, missing optional fields, interval extremes, an isolated atomic
outcome update/rollback, global-abstention capture with a later actual, the
zero-outcome prospective report, and seven-ZIP invariance. Exact outputs are in
`reports/positive_billing_operational_smoke_matrix.md`.

Streamlit AppTest covers supported and sparse statuses, graduated severity,
explicit fallback and warning rendering, the distinct historical range,
geography-as-diagnostic, and an isolated provenance-required outcome save.
A renderer regression also verifies that global abstention shows no normal
estimate card and keeps its descriptive reference separate.

## Governance and data lanes

Canonical billing events remain primary positive-cost labels. Legacy
projects/tasks are separate historical targets. The 146 provisional episodes
retain 7/14/30-day sensitivity; completed-episode fields are post-outcome
descriptors. Permits remain weak auxiliary values. External benchmarks are
priors. Synthetic rows are stress/cold-start scenarios and never increase real
support.

ADR 0013 records a modeling moratorium: no further LightGBM tuning, deep
learning, geographic point-estimate modeling, high-capacity interactions,
project-total ML, or billing-occurrence ML until linked actual outcomes and
adequate property, time, scope, identity, and exposure coverage exist. ADR
0014 governs evidence-tier serving, global abstention, graduated interval
communication, the prospective baseline, measurable review gates, and the
continued non-production status of recurring-service prediction. Existing
research code remains available but is not promoted.

## Reproduction commands

```bash
PYTHONPATH=src python scripts/run_positive_billing_remediation.py
PYTHONPATH=src python scripts/run_positive_billing_smoke_matrix.py
PYTHONPATH=src python scripts/validate_positive_billing_pilot_baseline.py
PYTHONPATH=src python scripts/run_prospective_pilot_evaluation.py
PYTHONPATH=src python scripts/run_stage3_honest_baseline.py
PYTHONPATH=src python scripts/run_stage4_lightgbm_primary.py
pytest -q
python -m compileall -q src tests app scripts
git diff --check
```

The JSON artifact and detailed generated evaluation files live in ignored
`artifacts/` and `outputs/reports/` lanes. Aggregate evidence-tier, interval
sensitivity, controlled-stress, and smoke reports are tracked.

## Verification result

- Artifact: `caab2afe37f66d59`; 963 point-fit and 239 calibration rows; schema,
  model, calibration, and validation v2. Repeated generation is deterministic.
- Seven observed ZIPs return the same General Contractor point and interval
  with geography weight `0.0`.
- Serving/pilot/prospective/Streamlit suite: 113 passed in 48.32 seconds.
- ADR-boundary and pilot-governance suite: 36 passed in 41.42 seconds; ADR
  0013 matched its accepted `cbd95de4` content byte-for-byte.
- Positive-billing and Stage 3/4 governance regression suite: 130 passed with
  66 known Stage-4 warnings in 123.10 seconds.
- Full suite: 1,297 passed, 8 skipped, 66 known Stage-4 warnings in
  209.11 seconds.
- `python -m compileall -q src tests app scripts`: passed.
- `git diff --check`: passed.
- Real store: 12 pre-existing requests, zero actuals; no outcomes fabricated.

## Known limitations

- The 1,202 labels are positive billing events from a narrow market/time slice,
  not scoped contractor jobs or project totals.
- Right-tail misses remain material and intervals are frequently too broad for
  direct action; this is not a customer-facing quote engine.
- Tier metrics can share properties across taxonomy cells, and small natural
  fallback cells are not independently well powered.
- With zero linked actuals, historical billing calibration is not evidence of
  prospective quote-to-actual accuracy.
- Geography, optional scope, and identifiers are diagnostic/intake data only;
  they require new hard-holdout experiments before promotion.
