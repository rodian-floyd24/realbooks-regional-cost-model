# Model Card — RealBooks Regional Cost Model (current state)

Last updated: 2026-08-18. Regenerate the numbers cited here from
`reports/` and `data/DATA_SNAPSHOT.md`; do not hand-edit them elsewhere.

## Unified source-aware pricing candidate

The current candidate is one `unified-source-aware-pricing-hierarchy.v1`
artifact over one `canonical-pricing-evidence.v1` table. Insurance, Faster
Freedom, K5, and RealBooks are evidence provenance—not separate applications.
Incompatible financial meanings remain target-aware heads inside the artifact;
they are never pooled into one label.

The governed population has 13,520 source records and 53,079 evidence records;
19,449 are estimator-admitted and 33,630 remain explicit exclusions.
Insurance contributes authoritative unit/component/crew targets; Faster Freedom
contributes CPI-adjusted native-scope prior anchors; K5 contributes historical
transaction and line-item totals in native heads; RealBooks contributes only
potential system-allowance calibration. Synthetic evidence has zero admissions.

Raw source system, role, and authority are used for enforcement,
family/source weighting, and diagnostics, but are not unconstrained predictors.
The estimator uses governed scope/category/namespace identity, work action,
normalized unit, finish tier, and material class. `governed_namespace_key`
acts as a compatibility firewall so an unbridged namespace cannot borrow
another namespace's fallback; it is not a learned raw-source price effect.
Every fallback retains the same compatibility partition and normalized unit.
The estimator has no geographic predictor. The calculator applies the governed
`florida-rebased-state-multipliers.v1` table only after the base-price lookup;
this post-model layer is a provisional benchmark prior, not learned local truth.
Preserved Insurance `crew_code` and
`crew_trade` fields condition only the `crew_hourly_rate` head's most-specific
lookup; they are absent from every other head, and broader crew-rate fallbacks
retain the standard scope/category/namespace hierarchy.

The split is deterministic by whole `leakage_group_id`; no leakage group may
enter both fit and evaluation, and source-specific overlap audits must remain
zero. `evidence_family_id` is a weighting key, not a blanket split key, so its
partition overlap is reported rather than misclassified as leakage. Weights
normalize source mass and then family mass so row repetition cannot dominate.
Faster Freedom priors are bounded and are not evaluation truth. RealBooks
allowances are calibration evidence, never final-paid outcomes.

Insurance is not a contractor bid, invoice, transaction, or final-paid outcome
and has no geographic signal. K5 billing totals are not direct unit prices.
Faster Freedom's St. Louis history defines the BLS CPI restatement, not a market
effect. No raw source-system/role/authority field or geography field is an
unconstrained predictor.

The authorized private read-only development reconstruction reproduces the
613-item/116-calculation count gate but cannot prove identical August 16
membership or production point-in-time identity. All 613 rows remain outside
estimator fit: 607 fail graph/activity gates and 6 are unmatched; all 474
name-only candidates are unreviewed, 139 items are unmatched, and the six rows
that reach the mapping gate lack quantity. No system-allowance calibration or
RealBooks accuracy result is claimed.

The unified Streamlit calculator is a public demonstration candidate. It requires the
tracked unified release manifest and verifies both the local model and
canonical-table fingerprints plus the precomputed disposition-ledger hash
recorded there. A nondefault release path also
requires an independent expected SHA-256. It has no legacy or synthetic
fallback, and the state table is separately hash/version bound. It is not
production-promoted, makes no contractor-bid, final-paid, local-geographic,
tax, or production-accuracy claim, and
performs no database write. Aggregate model results and hashes are generated in
`reports/unified_pricing_release.md`.

The calculator exposes a plain category, searchable human work label, optional
variant, quantity, automatically resolved unit, and one state/ZIP pair before a
single Calculate action. It uses `unified-pricing-allowance.v2` to apply the
selected state factor after base-price lookup and a fixed 10% contingency after
extension. It displays final allowance first, itemized reconciliation, exact
lookup-cell sources, state benchmark and matching hierarchy, and hides prior
output and exports whenever any pricing input becomes stale. Demo requests are
never written to training or prospective evaluation.

The complete serialized estimator and canonical row tables remain local. A
separate public serving bundle is explicitly authorized to publish derived
lookup values and contains no canonical evidence rows, disposition rows,
production identifiers, addresses, or property identity. Its compact manifest
binds the bundle, calculator version, state table, and upstream lineage.

## Frozen positive-billing reference contract

The older frozen model estimates **positive billing-event cost conditional on a
recorded event and controlled request-time scope**. It does not predict event
occurrence, event timing, total horizon spend, or a complete renovation
project. The point model is a transparent service-category/subcategory median
hierarchy with training-selected partial pooling. A fixed-tail, log-scale 90%
split-conformal calibrator is serialized with that exact point model.

Only controlled category and subcategory influence that frozen point. Geography is
diagnostic metadata with production weight `0.0`. Quantity, unit, room/system,
finish, property type, and purchase channel are captured but remain unused
until consistent request-time collection and governed validation justify them.
Historical P10–P90 comparables are descriptive evidence, not the calibrated
predictive interval.

Evidence tiers are determined from support stored in the fitted point artifact:

- `supported_subcategory`: recognized with at least 30 point-fit events; the
  selected partial-pooling formula still applies.
- `partially_pooled_subcategory`: recognized but below 30 point-fit events.
- `parent_category_fallback`: missing or unseen subcategory with a known parent.
- `global_fallback`: missing or unseen parent category; the service abstains
  and returns no validated point estimate or predictive bounds.

Response schema `5.0.0` maps those tiers respectively to
`PLANNING_ESTIMATE_AVAILABLE`, `LOW_CONFIDENCE_PLANNING_ESTIMATE`,
`CATEGORY_LEVEL_PLANNING_ESTIMATE`, and
`ABSTAIN_INSUFFICIENT_EVIDENCE`. The natural global-fallback property-holdout
coverage was only 63.16%; controlled global masking reached 81.28%. Any
retained global historical median is a separate
`DESCRIPTIVE_REFERENCE_NOT_A_VALIDATED_ESTIMATE`, never a production point.

Provisional interval policy `relative-width-severity-provisional.v2` uses
`NORMAL` at relative width `<=2`, `BROAD` above 2 through 5, and `VERY_BROAD`
above 5. The measured warning rates were 95.51%/100%/100% at threshold 2 and
82.03%/95.17%/100% at threshold 5 for property/ZIP/future splits; broad
intervals are normal under current data, not exceptional. This is a
communication policy, not a coverage-promotion test, and it does not narrow
the calibrated interval. Historical v1 records remain readable.

Artifact `caab2afe37f66d59` is frozen as prospective pilot
`positive-billing-pilot-caab2afe37f66d59.v1`. Future outcomes are evaluated
against the immutable prediction and versions captured at request time.
There are currently zero eligible prospective outcomes, so prospective
accuracy is unknown. These serving, abstention, and pilot decisions are
governed by ADR 0014; ADR 0012 remains the scientific estimator decision and
ADR 0013 retains the operational feedback-loop priority and modeling
moratorium.

Project episodes are provisional 7/14/30-day constructions without real
project IDs and are descriptive only. External benchmarks are priors and
plausibility checks; permits are weak auxiliary signals; synthetic rows are
stress/cold-start scenarios. None are equal-weight transaction labels.

## Geography and external-feature scientific status

ADR 0015 establishes a research-only identity and bitemporal feature
foundation. ZIP-only resolution must preserve weighted county/CBSA membership
with crosswalk and CBSA-delineation vintages; stable codes are join keys and
names are labels. External observations now have distinct reference, release,
and ingestion times, controlled roles/eligibility, revision state, unit, and
missing reason. Historical as-of joins cannot use future releases.
Current-dollar restatement is a separate schema and artifact mode.

Stage 5 no longer converts unresolved OEWS geography or unavailable PPI periods
to `1.0`. They remain null with `unresolved_geography` or
`unavailable_as_of`; a real reference-level observation may still equal
`1.0`. Any challenger imputation must be fit within the training fold and
serialized. Zillow/FHFA housing-price levels are broad market diagnostics, not
construction-cost mechanisms. None of these mechanisms enters the current
production point model: labor geography, material geography, contractor
supply, demand, permit friction, property context, and market residual
coefficients all remain `0.0`.

## Legacy research context

An auditable decision-support estimator for real-estate rehab/repair costs
by service category and location (ZIP). Given a category and ZIP, the
canonical path (`realbooks_cost_model.pricing.resolve_price_for_location`)
walks a documented geographic fallback hierarchy (ZIP → nearest credible
ZIP → zone → county → CBSA → state → category baseline), enforces minimum
support at every tier, blends local medians toward the category baseline
with a credibility weight `w = n/(n+k)` where `k` is the tier's
minimum-support threshold (10 ZIP/nearest-ZIP, 15 zone, 20 county,
25 CBSA, 30 state), multiplied by variance and recency penalties
(`pricing/credibility.py`), and returns support counts, confidence,
warnings, and a full fallback trace. (The flat `w = n/(n+25)` prior
belongs to the `models/` K5 baseline estimator and the evaluation
protocol, not this resolver.)

**It is not** a production pricing engine, a source of contractor quotes, or
a validated regional pricing model. Estimates are directional planning
figures. The governed offline estimator added on 2026-07-14 is a fitted median
plus split-conformal calibration artifact, not a black-box production model.

## Training/evaluation data

- **1,202** canonical validated transactions (1,169 K5 rows plus 33 novel
  receipt-promoted rows; duplicates withheld), Sarasota-metro and mostly
  2023. These are right-skewed accounting **billing events**, not job quotes.
- 46% of rows sit in one catch-all category (`repairs_maintenance`).
- The older Aaron modeling frame contributes **1,375 positive-cost
  project/task records** (25 zero/invalid costs withheld). It is modeled as a
  separate target because its project/task grain and five-category taxonomy
  cannot be safely pooled with K5 billing events.
- Synthetic scenario priors (1,648 rows) exist for coverage/demo/stress
  roles only; they are structurally excluded from training, evaluation,
  support counts, and credibility weights (ADR 0010,
  `docs/methodology/ml_readiness_real_modeling_table.md`).

## Current performance (out of sample)

Protocol: `docs/EVALUATION_PROTOCOL.md` — 100 repeated stratified 80/20
splits plus grouped (property/vendor/time/ZIP held-out) validation,
MAE primary, bootstrap 95% CIs, paired against the service-category
median baseline.

- For K5 billing events, the selected offline planning method is the
  **service-category → subcategory median hierarchy**. It improves MAE over
  the category median on all accepted hard splits (property $404 vs $432,
  vendor $460 vs $469, future-time $443 vs $498), averaging **6.45%**. Sparse
  subcategories remain low-confidence/manual-review.
- Elastic Net and LightGBM (including OEWS labor and Zillow demand indices)
  lose to the median hierarchy. The ADR-0011 purchase-channel candidate helps
  property/time splits but loses the vendor holdout, so it is not selected.
- The separate project/task lane keeps the category median: Ridge and
  LightGBM lose on project, vendor, and time holdouts.
- Asymmetric 90% log split-conformal intervals cover **92.5% property-held
  out, 92.6% vendor-held out, and 94.1% future-held out** for K5. Project/task
  coverage is 89.7%, 89.2%, and 93.4% respectively. Confidence is capped at
  medium and uses support plus the worst sufficiently-powered category
  coverage, never model self-certainty.
- Best R² on random splits is ≈ 0.09: beyond the category median, current
  features explain essentially no cost variance.
- No *geographic* segment, zone, or enrichment feature has met the
  promotion bar (≥25 held-out obs, ≥5% MAE improvement, ≥70% of splits,
  CI > 0).
- One taxonomy candidate cleared and is **promoted**: the
  sub_category-based `refined_service_category` vocabulary passes all
  statistical criteria on a fresh protocol run and survives grouped
  validation in every mode (`reports/repairs_maintenance_split_summary.md`,
  `outputs/loop_status/refined_category_protocol.json`). Promotion was
  authorized by the promotion & provenance loop's AUTO_GATE (Decision A,
  `docs/prompts/promotion_and_provenance_loop.md`): when a caller supplies
  `sub_category`, the resolver's baseline is the refined-category median
  (support ≥ 30 real observed rows; honest fallback to the broad category
  otherwise, with the reason recorded in `metadata.baseline_taxonomy`).
  The promotion decision was recorded on 2026-07-11 (the prior automated
  literal was `meets_statistical_criteria_pending_review`). It covers the
  taxonomy split on the K5 2023 Sarasota book only and asserts no cross-market
  or geographic validity; no additional sign-off is outstanding.
  Geography remains non-promoted; it still only adjusts around this
  baseline (ADR 0006).

## Known limitations

1. **Single metro, single year.** Geographic price variation is
   confounded and underpowered; seasonality/trend are unlearnable.
2. **Line-item grain.** Amounts are bookkeeping entries; the product
   question (quote a job) lives at job/scope grain.
3. **Accounting taxonomy.** Categories are chart-of-accounts buckets, not
   scope definitions; model quality is bounded by label semantics.
4. **Engineering priors.** Credibility `k=25` and `min_support=5` are
   chosen constants, not learned. Sensitivity is swept and stable:
   `reports/support_sensitivity_summary.md` (k × min_support, STABLE
   NEGATIVE for geography) and `reports/seed_sensitivity_summary.md`
   (5 seeds, STABLE NULL).

## Binding policies

- **Operational intake is not automatically predictive.** Quantity, unit,
  room, building system, finish quality, work action, cost composition, and
  stable project/property IDs are captured for linkage and future governed
  experiments. The frozen positive-billing reference continues to read only
  controlled category and subcategory; the unified candidate uses only the
  explicitly contracted, request-time fields listed above.
- **Modeling moratorium (ADR 0013).** Defer further LightGBM tuning, deep
  learning, geographic point modeling, high-capacity interactions,
  project-total prediction, recurring-service prediction, and
  billing-occurrence ML until genuine prospective outcomes and the required
  independent-property, time, identity, scope, and exposure coverage exist.
  No future model is promoted automatically.

- **Geography is not promotable on current evidence.** No pricing zone may
  be described or configured as validated until multi-metro evidence
  clears the promotion bar out of sample — concretely, real transaction
  support in ≥2 distinct FL metros for the segment in question, plus a
  separately recorded promotion decision. This is distinct from the MET
  external permit-benchmark support gate; ADR 0006's three-metro
  real-transaction identifiability trigger remains NOT MET. Enforced by
  `tests/test_geography_promotion_policy.py` and the
  zone registry status vocabulary.
- **Data acquisition outranks modeling.** The next accuracy gain comes
  from more/better real rows (a second metro, receipt promotion, scope
  fields: quantity, unit, finish level), not from a fancier estimator.
  New modeling work should be justified against this default.
- Full consolidated evidence and estimate tables are generated by
  `scripts/run_governed_estimators.py`; see
  `reports/governed_all_data_estimator.md`. External benchmarks, permits,
  providers, and synthetic data are inventoried there in their governed roles
  and contribute zero mislabeled training rows.
- **No overclaiming.** Null results are reported plainly; thresholds are
  strengthen-only; synthetic rows never masquerade as observations.

## Intended use / users

Internal MVP decision support for RealBooks (Projects + Dollar Bill AI
contractor workflow). Outputs require human review by people familiar
with renovation pricing before any customer-facing use.
