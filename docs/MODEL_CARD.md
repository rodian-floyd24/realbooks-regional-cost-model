# Model Card — RealBooks Regional Cost Model (current state)

Last updated: 2026-07-14. Regenerate the numbers cited here from
`reports/` and `data/DATA_SNAPSHOT.md`; do not hand-edit them elsewhere.

## What this is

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

**It is not** a production pricing engine, a trained ML artifact, a source
of contractor quotes, or a validated regional pricing model. Estimates are
directional planning figures.

## Training/evaluation data

- **1,169** cleaned real transactions (K5 2023, Sarasota-metro, single
  year), 16 service categories. Median $138, mean $599, max $15,000 —
  right-skewed accounting **line items**, not job-level quotes.
- 46% of rows sit in one catch-all category (`repairs_maintenance`).
- Synthetic scenario priors (1,648 rows) exist for coverage/demo/stress
  roles only; they are structurally excluded from training, evaluation,
  support counts, and credibility weights (ADR 0010,
  `docs/methodology/ml_readiness_real_modeling_table.md`).

## Current performance (out of sample)

Protocol: `docs/EVALUATION_PROTOCOL.md` — 100 repeated stratified 80/20
splits plus grouped (property/vendor/time/ZIP held-out) validation,
MAE primary, bootstrap 95% CIs, paired against the service-category
median baseline.

- **The service-category median is the strongest method** under grouped
  validation (MAE ≈ $441). Geographic fallback and credibility-weighted
  variants do not beat it (CIs straddle zero).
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
- **No overclaiming.** Null results are reported plainly; thresholds are
  strengthen-only; synthetic rows never masquerade as observations.

## Intended use / users

Internal MVP decision support for RealBooks (Projects + Dollar Bill AI
contractor workflow). Outputs require human review by people familiar
with renovation pricing before any customer-facing use.
