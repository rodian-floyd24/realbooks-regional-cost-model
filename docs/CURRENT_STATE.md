# Current State

<!-- BEGIN GENERATED UNIFIED PRICING RELEASE TRUTH -->
## Unified pricing release truth (generated)

- Release: `unified-pricing-release.2026-08-19.v2` (effective `2026-08-19`).
- Governance policy: `unified-pricing-governance.2026-08-23.v2`; current release facts remain authoritative in the hash-bound release manifest.
- Model: `unified-source-aware-pricing-hierarchy.v2`; canonical evidence contract `canonical-pricing-evidence.v1`; evaluation `unified-pricing-head-evaluation.v1`.
- Private-local required assets: model `artifacts/unified_pricing_estimator.v1.json` via `REALBOOKS_UNIFIED_PRICING_MODEL`; evidence `data/processed/pricing/canonical_pricing_evidence.v1.csv` via `REALBOOKS_CANONICAL_PRICING_EVIDENCE`; dispositions `data/processed/pricing/unified_pricing_dispositions.v1.csv` via `REALBOOKS_UNIFIED_PRICING_DISPOSITIONS`; evaluation `data/processed/pricing/unified_pricing_evaluation.v1.json` via `REALBOOKS_UNIFIED_PRICING_EVALUATION`; release `data/manifests/unified_pricing_release.v2.json` via `REALBOOKS_UNIFIED_PRICING_RELEASE` with digest `REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256`; state multipliers `data/reference/florida_rebased_state_multipliers.v1.csv` via `REALBOOKS_STATE_MULTIPLIERS`; governance policy `data/policies/unified_pricing_governance.v1.json`.
- Population: 13,520 source records, 53,191 target-aware evidence records, 19,552 estimator-admitted, and 33,639 excluded.
- Source populations (source/evidence): Insurance 11,649/51,208; Faster Freedom 56/168; K5 1,202/1,202; RealBooks 613/613.
- Insurance mapping status: All Insurance families were deterministically reconciled and governed; three are currently approved for pricing and the remaining 11,515 are safely quarantined pending review. Current review evidence records 0 human-reviewed decisions; 0 human-reviewed approvals.
- Calculator: `unified-pricing-calculator.v8`; allowance calculation `unified-pricing-allowance.v6`; contingency `0.10`; default trust mode `governed_recommendation`.
- Public lookup disclosure: `public-pricing-lookup-disclosure.v1`; minimum 3 rows and 3 independent families; singleton cells `forbidden`; published levels `namespace_action_unit`; complementary suppression `single_non_overlapping_hierarchy_level_only`.
- Public choice disclosure: `public-pricing-choice-disclosure.v1`; minimum 3 rows and 3 independent families on the exact sanitized projection; singleton projections `forbidden`; descriptions `omit_row_descriptions`; identifiers `sha256_of_sanitized_public_projection`.
- Public value coarsening: `public-pricing-value-coarsening.v1`; monetary bucket `5.00`; labor-productivity bucket `0.25`; private-target reproduction `forbidden`.
- `base_unit_cost`: class `rejected`, evaluation `not_promoted`, production promotion `absent`; internal-research label `Candidate estimate`.
- `scope_job_cost`: class `prior_only`, evaluation `not_promoted`, production promotion `absent`; internal-research label `Planning prior`.
- Production-promoted heads: none.
- Governed recommendation mode fails closed for the current product heads; it returns no recommended monetary result without a valid reviewer-approved, versioned, hash-bound promotion record.
<!-- END GENERATED UNIFIED PRICING RELEASE TRUTH -->

## 2026-08-18 unified source-aware pricing candidate

| Capability | Current status | Boundary |
|---|---|---|
| Insurance-only costbook pricing/reporting | **READY WITH LIMITATIONS** | Authorized deterministic costbook methodology; not observed/final-paid truth and no geography |
| Unified source-aware training dataset | **READY WITH LIMITATIONS** | Complete four-source canonical table with release-governed source dispositions |
| Unified trained pricing estimator | **READY WITH LIMITATIONS** | One local nine-head candidate artifact; head-specific promotion decisions and no production-accuracy claim |
| Streamlit unified pricing calculator | **READY WITH LIMITATIONS** | Explicit private-local or public-deployment asset lane, release/hash-bound, unapplied 50-state research benchmark, no legacy fallback |
| Intended calculator for internal testing | **READY WITH LIMITATIONS** | May be exercised internally with human review; not customer/production promoted |
| Production database writes | **NOT READY** | Outside the implementation and authorization boundary |
| Geographic calibration | **NOT READY** | No authorized geographic model signal in the unified estimator |
| Production/final-paid accuracy claims | **NOT READY** | No qualifying prospective or admitted RealBooks outcome validation |

- Insurance, Faster Freedom, K5, and RealBooks now feed one
  `canonical-pricing-evidence.v1` table and one
  `unified-source-aware-pricing-hierarchy.v2` estimator artifact. They are
  provenance sources, not competing applications. Financially incompatible
  targets remain internal heads rather than being averaged together.
- The generated release-truth block is the sole aggregate population and
  product-head status statement in this document. Every canonical row still
  has a deterministic, hash-bound disposition.
- The source-input manifest pins every immediate input hash, row count, schema,
  and upstream lineage before canonicalization. Missing sources, hash/schema
  drift, or synthetic substitution fail closed.
- Insurance remains authorized costbook truth, not an observed outcome, and has
  unknown geography. Faster Freedom is an approved CPI-adjusted planning prior
  in its native scope namespace. K5 trains only native transaction/line-item
  total heads and has zero direct unit-cost labels. RealBooks `typical_cost`
  remains `system_allowance`.
- Source/family-balanced weights prevent volume domination. Deterministic whole-
  `leakage_group_id` splits and source-specific overlap audits prevent declared
  duplicate/assembly leakage; weighting families are not blanket split keys.
  Raw source metadata and geography are excluded as unconstrained predictors;
  `governed_namespace_key` remains a deliberate scope-identity/compatibility
  firewall for fallback. `crew_code` and `crew_trade` are retained and condition
  only the crew-rate head's highest hierarchy level; broader fallbacks and every
  non-crew head remain unchanged. Units and target grains cannot fall back
  across heads; prior anchors and allowances are not evaluation truth;
  synthetic rows have zero admissions.
- The unified Streamlit calculator v8 is implemented at
  `app/unified_pricing_calculator.py`. Explicit `private_local` mode requires the
  exact fingerprinted local model, evidence table, precomputed disposition
  ledger, evaluation artifact, governance policy, state table, and tracked
  release manifest. Public
  deployment cannot fall back to those inputs; it requires
  the authorized derived serving bundle, which excludes private row tables and
  identifiers. The simple Project flow starts with a homeowner project, no
  preselected scope, and a compact multi-scope basket with quantity and
  automatic governed unit fields. Category/search access to the complete
  technical catalog is available only through the explicit Advanced controls.
  Basket protection blocks duplicates and 19 known conflict pairs configured in
  the versioned presentation taxonomy; it does not claim catalog-complete
  component/assembly overlap detection across the 1,558 advanced scopes.
  State/ZIP and one Calculate action complete the flow; a
  changed pricing input blocks the stale result and its in-memory CSV/PDF
  exports. It reports the exact policy trust label, an itemized reconciliation,
  actual lookup-cell sources, hierarchy, version, fallback, and an unapplied state benchmark
  with one optional plain-language lineage expander. The rejected base-unit head
  and prior-only scope head abstain in governed mode; internal research labels
  them `Candidate estimate` and `Planning prior`. The 50-state
  factor is a separately governed provisional benchmark shown after the
  geography-neutral lookup but never applied to its arithmetic; it is not a
  learned local-market effect. The app
  has no legacy/synthetic fallback and fails closed on drift or unsupported requests. It is a public demo candidate,
  not production-promoted and not a production-accuracy claim.
- The exact Insurance 2026 Q2 workbook remains hash-pinned and authorized for
  deterministic reporting separately from model serving. Reporting uses
  Decimal arithmetic, period/version selection, explicit rounding, and source-
  row lineage; it is methodology implementation, not tax advice.
- Aaron's production schema is encoded separately from estimator extensions.
  The transport adapter validates integer IDs, tenant equality, active rows,
  physical/logical links, approved UID mappings, and RehabProperty-derived
  units.
- Read-only VPN connectivity is restored. The private development-database
  reconstruction cannot prove historical membership or production
  point-in-time identity; current cohort and disposition counts belong only in
  the generated release truth and hash-bound release manifest.
- Strict RealBooks reconciliation and costbook-to-system-allowance calibration
  remain blocked by graph failures, no approved granular bridge, and missing
  unit/quantity evidence. Review-only candidates are not silently admitted.
- Clean clones validate the source-input contract, aggregate unified release,
  data snapshot, contracts, and tests without private files. Authorized local
  preflight additionally verifies canonical/model/evaluation/disposition hashes.
  See [the operator runbook](operations/UNIFIED_PRICING_RUNBOOK.md),
  [the generated unified release](../reports/unified_pricing_release.md), and
  [the 2026-08-18 integration audit](reports/authoritative_costbook_integration_audit_2026-08-18.md).

## 2026-08-03 property estimator and operational-learning contract

- The default Streamlit surface is the multi-scope property estimator governed
  by ADRs 0018-0019. Quick mode builds a visible basket; detailed mode exposes
  all 56 scopes and the construction taxonomy.
- Scope and explicit quantity drive price. Property square footage is a final
  diagnostic only. Geography suggests construction but cannot confirm it or
  silently activate a ZIP multiplier.
- Construction-aware medians require a content-addressed, input-hashed manifest.
  The frozen July 31 artifact is research-only because external and operational
  inputs were absent. The current contract therefore records the explicit
  catalog fallback instead of mislabeling that artifact as production v1.
- Prospective gates count only live, positive, independently linked evidence,
  deduplicated by stable property/project identity. Demo, fixture, synthetic,
  backfill, zero-dollar, ambiguous, and incomplete records do not count.
- Comparisons require six-version lineage and reject mismatches. The frozen
  positive-billing pilot remains an unchanged historical reference and is not
  a competing source application for the unified candidate.

## 2026-07-28 scope evidence and static-geography implementation

- The legacy Streamlit interface opens on the Faster Freedom predefined scope
  catalog and retains the unchanged positive-billing comparison. The unified
  calculator has its own fail-closed entrypoint; these older surfaces remain
  historical/product references rather than separate source applications.
- The tracked catalog contains 56 reusable scopes across 12 trade/system
  categories. Each row carries component, operation, controlled work action,
  labor trade, material class, physical scope, quantity basis, unit, static
  cost, workbook cells, and source snapshot hash.
- Whole-property square footage does not adjust fixed job scopes. It is used
  only for catalog rows whose source price is explicitly per square foot.
- The static price has role `static_catalog_prior`. It is not an observed
  RealBooks outcome or a claim of production accuracy.
- Final paid and invoice outcomes earn the strongest feedback weight. Receipts,
  other finalized evidence, quotes, and manual adjustments have progressively
  lower explicit weights. Manual effective support is capped.
- The observed share is `n_eff/(n_eff+25)`. This is a transparent engineering
  policy, not learned ML or an automatic replacement of the frozen pilot.
- Extreme prior ratios and robust peer outliers are excluded pending human
  review. Invalid quantity/unit pairs and unlinked finalized outcomes remain
  excluded until corrected; review status cannot substitute for stable
  linkage. Decisions use the existing audited outcome-update ledger.
- Catalog v2 maps every scope to a versioned historical RealBooks
  category/subcategory proxy. Each summary exposes count, total, distribution,
  property/ZIP support, match level, and shared-scope count. These rows predate
  `scope_id`, remain descriptive, and have dynamic weight zero.
- Scope-aligned synthetic v1 contains 18,480 rows across all 56 scopes and 55
  broad geography profiles. It uses the new scope, action, labor/material,
  quantity/unit, and geography fields; it has dynamic and prospective weight
  zero.
- Static price starts from a broad geography profile: 50 state benchmarks
  rebased to Florida plus five Florida metro labor profiles. Nearby ZIPs inside
  one profile remain invariant. The static factor is a benchmark prior, not an
  observed geographic effect.
- Only direct, eligible, same-scope and same-market finalized outcomes can
  replace the static share through `n_eff/(n_eff+25)`. Historical proxies and
  synthetic scenarios never enter `n_eff`.
- ADR 0016 defines the scope catalog and feedback gate; ADR 0017 defines the
  evidence and geography boundary. The focused architecture and technology
  stack are in `docs/architecture/scope_catalog_feedback_architecture.md`.

## 2026-07-23 pilot serving policy (supersedes older serving descriptions)

- The interactive and offline path now uses one serialized
  `positive-billing-partial-pool.v2` estimator with its paired
  `positive-billing-log-split-conformal.v2` calibrator and
  `positive-billing-hard-holdout.v2` validation contract.
- The target is positive billing-event cost conditional on a recorded event
  and controlled request-time category/subcategory. It does **not** estimate
  occurrence, timing, horizon spend, or full-project cost.
- Geography has production point-estimate weight `0.0`; ZIP/county/metro/state
  are shown only as non-predictive diagnostics. Identical scope is invariant
  across ZIPs.
- Sparse subcategories are partially pooled toward service category using a
  shrinkage strength selected within training data. Historical P10–P90 ranges
  are displayed separately from the calibrated predictive interval.
- `job_size`, completed-episode fields, vendor/property identity, provenance,
  and future-year external values are excluded from official predictors.
- Project/recurring episode tables, permits, benchmarks, and synthetic records
  retain their governed descriptive/auxiliary roles and are not equal-weight
  billing labels.
- Estimate requests now retain model/calibration/validation versions, decision
  and outcome status, linkage IDs, and validated actual-outcome provenance.
  Pre-existing requests were not assigned outcomes.
- The reproducible artifact is `caab2afe37f66d59` (artifact schema v2). Its
  request-time predictor contract is exactly `service_category` and
  `sub_category`; evidence thresholds and support counts are fitted metadata.
- Response schema `5.0.0` gives every numerical tier a distinct product
  status. Supported subcategories are `PLANNING_ESTIMATE_AVAILABLE`;
  sparse partial pools are `LOW_CONFIDENCE_PLANNING_ESTIMATE`; parent
  fallbacks are `CATEGORY_LEVEL_PLANNING_ESTIMATE`. Global fallback is
  `ABSTAIN_INSUFFICIENT_EVIDENCE` and returns no validated point or bounds.
  A retained global median is diagnostic only and labeled
  `DESCRIPTIVE_REFERENCE_NOT_A_VALIDATED_ESTIMATE`.
- The immutable prospective pilot baseline is
  `positive-billing-pilot-caab2afe37f66d59.v1`. Artifact, training-data,
  feature-contract, policy-version, and zero-geography-weight drift checks
  must pass before pilot evaluation.

Reproduce with `PYTHONPATH=src python scripts/run_positive_billing_remediation.py`.
See `reports/positive_billing_estimator_remediation.md`, ADR 0012 for the
scientific estimator boundary, ADR 0013 for the feedback-loop priority and
modeling moratorium, and ADR 0014 for serving and prospective-pilot
governance.

### Operational feedback-loop contract

- Evidence routing is artifact-derived: supported subcategory, sparse partial
  pool, parent-category fallback, then global fallback.
- The app collects quantity/unit, room, building system, finish quality,
  repair/replace action, labor/material composition, and stable project/property
  IDs. They are user-supplied linkage/future-learning fields and do not change
  the current estimate.
- Interval policy `relative-width-severity-provisional.v2` classifies relative
  width `<=2` as `NORMAL`, `>2` through `5` as `BROAD`, and `>5` as
  `VERY_BROAD`; conformal endpoints are unchanged. The v1 policy remains
  readable for historical responses. ADR 0014 supersedes v1 prospectively.
- Outcome status reporting is read-only until a user records documented real
  evidence. Quotes, invoices, receipts, and final paid amounts remain distinct.
- App-test traffic was quarantined from the genuine live lane on 2026-07-23.
  The live store now has zero genuine requests and zero finalized actuals. The
  separate prospective report therefore renders
  `NO_PROSPECTIVE_OUTCOMES_AVAILABLE`; retrospective metrics are never
  substituted.
- ADR 0013 retains the data-readiness modeling moratorium; ADR 0014 adds
  measurable review gates and makes clear that reaching them does not
  authorize automatic retraining or promotion.

Date: 2026-07-27 (refreshed; previous edition 2026-07-23). Audience: anyone
who needs the honest one-page status.
Refresh at every substantive merge: update the content, then stamp via
`scripts/refresh_current_state.py` (CI fails the merge after 30 stale days).

ADR governance cleanup record:
`docs/reports/adr_governance_cleanup_2026-07-11.md`.

## Since the 2026-06-12 baseline

- **Governed all-data estimator added (2026-07-14):** every current dataset is
  assigned a valid role. The K5 billing-event point model uses the seen
  subcategory hierarchy (6.45% average MAE improvement across property,
  vendor, and future holdouts); its asymmetric 90% split-conformal ranges
  cover 92.5%/92.6%/94.1% on those modes. Purchase channel fails the vendor
  holdout and remains rejected. The separate 1,375-positive-row project/task
  lane keeps the category median because Ridge and LightGBM lose. Confidence
  is capped at medium. Evidence: `reports/governed_all_data_estimator.md`.
- **`refined_service_category` promoted** (the first candidate to clear the
  evaluation-protocol bar: 7.13% MAE improvement, 95% of splits, CI > 0;
  survives grouped validation). When a caller supplies `sub_category`, the
  resolver baseline is the refined-category median at ≥ 30 real observed
  rows. The single-market taxonomy decision was recorded on 2026-07-11; it
  asserts no cross-market or geographic validity.
- **ADR 0011 accepted**: historical vendor-class backfill may run under five
  binding conditions via the single allowed ETL; the product contract now
  reports backfill provenance counts from the data, not by assertion.
- **ADR governance cleanup executed**: ADRs 0001–0005 and 0007–0009 moved from
  Proposed to Accepted; ADR 0010 and ADR 0011 remain Accepted; ADR 0006 remains
  Deferred. Every touched ADR now separates architecture status,
  implementation, evidence, and promotion.
- **Resolver v1.3.0 (2026-07-10)**: candidate-zone pricing is now
  conservative by default — with no zone-validation results supplied, the
  zone tier is diagnostic-only and never prices. Confidence labels are
  capped at "medium" on county/CBSA/state fallbacks (no-overclaiming).
- **Product/serving surface live**: `product_estimate` (range + warnings +
  manual-review lane, never a bare regional point price) and
  `serve_estimate` (one callable, pydantic contracts, request capture
  active; app-test traffic is isolated and the genuine live store is empty).
- **Job-grain table built**: 478 job episodes (146 project-type) from 1,169
  line items; job-grain intervals served for project episodes only.
- **Governance hardening**: artifact scanner runs in CI against the real
  checkout; synthetic-row guards check all ADR 0010 labels; the private
  seed-workbook inventory dump was untracked.
- **Multi-metro lane ACTIVE (2026-07-10 execution loop)**: live pulls landed
  — 12,000 Orlando permits (5,967 qualifying rehab-like benchmarks), BLS
  OEWS wages for 5 FL metros × 10 trades, FHFA HPI, Census BPS, and the
  published BLS PPI series (provisional seed replaced).
- **Minimum support gate MET (2026-07-11)** — **three metros of benchmark
  depth, one an older single-city proxy**: Miami (City FeatureServer,
  3,224 qualifying) and St. Petersburg (DSD renovation layer, 2,105
  qualifying; ~89% 2019–2021 by issue year, carrying the Tampa CBSA alone)
  joined Orlando — 11,296 qualifying benchmark observations total.
  **Benchmark depth, not real-transaction identifiability**: the independently
  recomputed ADR 0006 trigger is still NOT MET (qualified/total real rows:
  North Port–Sarasota–Bradenton 726/1,194; Punta Gorda 2/8). The permit gate
  being MET does not promote a zone or change an estimate. Geography promotion
  still requires real RealBooks transactions in ≥2 FL metros clearing the
  protocol out of sample plus a separately recorded promotion decision. City
  of Tampa's own feed and Jacksonville resist
  automation (documented in the support report).
- **Estimate-request capture is live**: first request served and logged with
  full scope fields; receipt promotion is a repeatable pass
  (`scripts/run_receipt_promotion.py`: 1,169 + 33 promoted = 1,202, 44
  duplicates withheld).
- **Florida synthetic rehab dataset v3 (2026-07-14)**: 1,146 K5-free scenario
  priors across 5 FL metros, built from tracked external inputs (OEWS wage
  indexes labor-share-damped, published PPI temporal index, permit scope-mix
  composition). Training-arms re-test on real holdout under the new-external-
  information condition: **still NOT promotable** (closer than v2, but
  large-job MAE worsens; `reports/florida_synthetic_training_arms.md`).
  Sanctioned use: FL-metro cold-start planning priors via the resolver's
  labeled synthetic tier — never support counts, never training.
- **Protocol re-run on the enlarged 1,202-row frame (2026-07-10)**: geography
  is still null in every grouped mode; the category median stays the
  reference; the promoted subcategory taxonomy beats it in every mode. No
  zone promotion. History-scrub decision RESOLVED (Option 2, accept exposure
  — 2026-07-11; no rewrite). Refined-category promotion was recorded on
  2026-07-11 for single-market scope — K5 2023 Sarasota book only, with no
  cross-market or geographic validity asserted.

## Thesis

RealBooks predicts rehab costs from **RealBooks transaction data and seed
pricing priors**. External real-estate/geospatial APIs improve the **location
and property-context feature layer only**. Geography stays a candidate
explanatory feature until out-of-sample validation proves it improves the
cost model.

## What works (current and supporting)

- **Current internal planning service** —
  `serving.estimate_service.serve_estimate`: controlled category/subcategory
  → evidence-tiered point and calibrated interval or governed abstention,
  with support, pooling, warnings, versions, fallback trace, decision
  guidance, and zero-weight geography diagnostics. The Streamlit app uses
  `serve_and_capture` to append one immutable request record.
- **Legacy geographic resolution support** —
  `pricing.resolve_price_for_location`: retained for compatibility and
  geographic fallback research. It is not the current Streamlit production
  estimator and cannot promote geography by itself.
- **Data loading/validation** — cleaned-transaction schema, ZIP-as-string
  normalization, optional job-scope fields (nullable, backward compatible),
  and provenance stamping (`data/provenance.py`: `source_type` × `cost_role`;
  only RealBooks transactions may be ground truth).
- **Location enrichment (new)** — `geo/enrichment.py` + `geo/providers/`:
  live, verified, keyless adapters for the Census Geocoder, Sarasota County
  GIS, Manatee County GIS, FEMA NFHL, and OSM Overpass; env-gated clients for
  Census Data API, Regrid, ATTOM, Google Geocoding/Places. All optional;
  failures degrade to warnings. Enrichment attaches **context only** to a
  price resolution — it never changes the estimate.
- **Evaluation harness** — repeated-split out-of-sample validation
  (100 splits, test 0.20, seed 42, MAE-primary with log-MAE, paired
  improvement, bootstrap 95% CIs), grouped validation, scope
  residualization, and candidate-feature evaluation, all against the
  service-category-median baseline.
- **Receipt promotion (new)** — `reconciliation/`: the step the triage layer
  stops short of. Triaged receipt lines are reconciled against K5
  (exact/probable/extract-unique plus tax-rounding/split-receipt/refund/
  many-to-one duplicate diagnostics), high-confidence duplicates are withheld, and
  genuine-new lines are promoted to `realbooks_transaction`/`ground_truth_label`
  and surfaced with a `scope_quantity` proxy that feeds the ADR 0004 residualizer.
  Pipeline: `reconciliation.pipeline.triage_to_scope_frame`. See ADR 0007. Scope
  goes live once the receipt extraction captures `quantity` (the next ingestion
  enhancement); until then the scope feed is an honest no-op.

## What's experimental (not canonical, opt-in)

- The corrected 5,000-project operational simulation now drives a complete
  `RESEARCH_SYNTHETIC_ONLY` future-state estimator suite: line, job, project,
  quote-adjustment, change-order probability/magnitude, invoice/payment state,
  conditional intervals, and high-cost routing. Evaluation uses repeated
  property/project-disjoint synthetic splits, inverse sampling weights, tail
  and calibration metrics, and explicit stress scenarios. A separate service
  contract, Streamlit research lab, hash-addressed registry, JSONL monitor,
  SQLite lifecycle rehearsal, and retraining command are implemented. This is
  active model development under the current data constraint, but every metric
  remains simulation-based and the frozen positive-billing pilot is unchanged.
  See `docs/methodology/synthetic_research_estimator_suite.md` and
  `reports/synthetic_research_estimator_suite.md`.
- A local empirical synthetic lane can now generate 100,000 or more
  positive-billing-event rows from robust aggregate category/subcategory
  distributions. It uses partial pooling, heavy-tailed log-cost simulation,
  opaque property/project groups, property-disjoint research splits, and zero
  geographic cost effect. The artifact is ignored, derived private data and is
  suitable for pipeline/model experiments only; it is not default production
  training, real evaluation evidence, resolver fallback, or a prospective
  outcome. See
  `docs/methodology/empirical_synthetic_training_data.md`.
- The controlled 20-split real-held-out A–E experiment found **negative
  synthetic transfer**. Synthetic-only, synthetic-pretrained/real-fine-tuned,
  low-weight augmentation, and full-weight augmentation all worsened mean MAE,
  median absolute error, P90 tail MAE, and P95 tail MAE against the real-only
  arm. Low-weight augmentation was closest but still worsened mean MAE by
  $2.82 and P90/P95 tail MAE by $53/$82. No arm is promoted. Evidence:
  `reports/empirical_synthetic_training_arms.md`.
- The governed batch planning artifact (`evaluation.governed_estimators`) is
  hard-split evaluated and conformal-calibrated, but it does not replace the
  frozen positive-billing serving artifact or authorize customer-facing
  quotes.
- Cluster-built candidate pricing zones (ADR 0003) — latest run: **null
  result**; nothing cleared the promotion bar.
- Scope residualization on real K5 data is currently a **documented no-op**
  (no numeric scope fields exist yet; ADR 0004).
- Static zone vocabularies, RandomForest baseline, legacy 3-tier blend
  (`modeling/`) — fenced support/legacy layers.

## What is intentionally NOT claimed

- **No geographic pricing zone is validated.** ZIP, zone, county, CBSA,
  tract, block group, parcel, flood zone, and supplier proximity are
  candidate features/context. Out-of-sample, the service-category median
  baseline still beats geographic segmentation.
- External data never asserts a rehab cost. Parcel/census/flood/supplier
  data are `context_feature`; permits/procurement/cost guides would enter as
  weak labels or priors with strictly lower credibility than RealBooks
  transactions. No broad free Sarasota-area residential line-item
  rehab-invoice database exists.
- Estimates are directional with credibility diagnostics, not production
  quotes; credibility weights are engineering priors, not learned parameters.

## Next engineering step

The operational feedback lane is implemented, but infrastructure is not data.
As of 2026-07-23 the genuine live store has zero requests and zero
prospective-eligible finalized outcomes after app-test traffic was
quarantined. The governed next step is to capture genuine requests and collect
real finalized outcomes with controlled provenance, scope, and linkage.

The bitemporal external-feature contract now enforces
`available_at <= request time` and has one official BLS PPI fixture for offline
contract testing. Live priority-source ingestion and real-request as-of
coverage remain blocked/not run. External features are research-only and
production geography remains exactly zero.

Challenger reevaluation is `NOT_READY` under ADR 0014. Reaching 30 eligible
outcomes and 10 properties permits an integrity review; 100 outcomes, 20
properties, 90 days, and 30 outcomes in a tier permit preliminary review.
Neither gate authorizes automatic retraining or promotion.
