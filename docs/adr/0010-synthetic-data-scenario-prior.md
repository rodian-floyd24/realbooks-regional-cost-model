# ADR 0010 — Synthetic Data Is a Scenario Prior, Not Transaction Truth

- **Status:** Accepted
- **Decision date:** 2026-07-07
- **Implementation:** implemented
- **Promotion:** not promoted
- **Evidence:** the labeled generation and resolver-fallback lane is landed; real-held-out evaluation rejected every synthetic training arm tested so far.

Context: 2026-07-01 synthetic-data strategy decision and subsequent lane-design
corrections.

## Decision

Synthetic data in this project is a **labeled, constrained, auditable scenario
layer** used for coverage, cold-start testing, and controlled experiments. Real
receipts and invoices remain the only production ground truth. Synthetic rows
may enter model training only as an experiment arm, and only after the
promotion rule below is satisfied on held-out **real** data.

We deliberately do not train a learned generator (CTGAN or similar) on our real
data: with ~1.2k modeling rows and <100 canonical receipt rows, a learned
generator would memorize assumptions and clone rare records. Instead we use a
**parametric, rule-constrained generator**
(`src/realbooks_cost_model/synthetic/generator.py`):

```text
synthetic_cost = national_scope_prior
               x state_or_metro_multiplier
               x category_factor
               x finish_tier_factor
               x quantity_factor
               x property_complexity_factor
               x exp(lognormal noise)
```

Numeric values come only from priors, multipliers, and seeded distributions.
LLMs may be used for scope descriptions, category aliases, or prompt templates
— never for numeric costs.

## Epistemic labeling (type-enforced)

Every synthetic row carries, enforced by pydantic `Literal` types
(`synthetic/schemas.py`) so unlabeled rows cannot be constructed:

```text
synthetic = true
synthetic_generator_version, synthetic_generation_method, synthetic_seed
source_prior_ids                         (traceable to specific priors)
observed_transaction = false
eligible_as_training_observation = false
model_role = synthetic_scenario_prior
verification_status = pending | approved | rejected
```

Three structural guards beyond the labels: (1) `source_type='synthetic'` is not
in the modeling contract's allowed set, so synthetic rows are rejected from the
production dataset by existing validation; (2) the synthetic schemas have no
receipt-evidence fields, so a synthetic row cannot claim receipt provenance;
(3) synthetic data lives only in `data/synthetic/`, never in `data/processed/`
or `outputs/canonical_expenses/`.

## Generation policy

Generate for gaps, not everywhere: Tier 1 fills Florida focus metros
(Sarasota/Venice/Bradenton home market plus major FL metros) for scopes lacking
real support (cells with >= 50 real rows are skipped); Tier 2 provides sparse
national scenario coverage (top-50 metros x seven core scopes). Hard
constraints validated on every run (`scripts/verify_synthetic_data.py`): line
totals reconcile to the cent, no non-positive costs, amounts inside
**category-specific ratio bounds** (one shared table, `CATEGORY_RATIO_BOUNDS`,
clips at generation and re-verifies afterward — tight for scope-driven installs
like flooring, wide for emergency-prone trades like plumbing) plus a coarse
outer rail, no receipt-evidence columns, **whole-dollar amounts** (real
receipts carry cents, so exact clones are structurally impossible), a
stratified (category, state, amount) exact-clone check, and a memorization
check that fails if synthetic amounts sit closer to real amounts than a seeded
chance baseline predicts. The gap plan currently generates only where real
support < 50 rows, so synthetic and real rows share no strata at all; the
clone and memorization checks activate automatically if that ever changes.

## Scenario-prior resolver fallback

The pricing resolver walks this hierarchy (`pricing/geographic_pricing_resolution.py`):

1. **Real transaction support** (zip → nearest_zip → zone → county → cbsa →
   state) — primary empirical estimator, credibility-weighted.
2. **Real service-category baseline** — geography not credible; category
   median of observed transactions. (External benchmark priors are fused at
   the modeling layer, `modeling/benchmark_fusion.py`, behind their own
   promotion gate — the resolver does not walk them.)
3. **Synthetic scenario prior** — only when zero real support exists for the
   category, and only when the labeled synthetic frame is passed explicitly.

A synthetic-backed result can never masquerade as a normal prediction: the
payload carries `estimate_source=synthetic_scenario_prior`, `confidence=low`,
`estimate_use_tier=planning_only`, `support_count=0`,
`credibility_weight=0.0`, a `SYNTHETIC_SCENARIO_PRIOR_USED` /
`PLANNING_RANGE_ONLY_NOT_QUOTE` structured warning pair, and a fallback-trace
entry naming the tier. Support tables exclude seed/synthetic rows
structurally (`pricing/geographic_support.py::exclude_non_observed_sources`),
so synthetic rows can never raise real support counts, credibility weights,
or geography validation status. Guardrail tests:
`tests/test_synthetic_separation_guardrails.py`.

## Promotion rule

Evaluation is **real-only**: project-grouped held-out splits (vendor- and
time-held-out splits as data allows). Never evaluate on synthetic.

| Arm | Training data                  | Test data     | Role            |
|-----|--------------------------------|---------------|-----------------|
| A   | real only                      | real held-out | baseline        |
| B   | synthetic only                 | real held-out | diagnostic only |
| C   | real + synthetic (low weight)  | real held-out | candidate       |
| D   | real + synthetic (high weight) | real held-out | usually risky   |

An arm may be promoted over A only if ALL hold: MAE improves; calibration does
not worsen; large-job error does not worsen; small-job error does not worsen;
no category-level collapse (>10% category MAE regression); synthetic rows
remain traceable and removable. Run:
`python scripts/evaluate_synthetic_training_arms.py` →
`reports/synthetic_training_arms.md`.

First evaluation (2026-07-07, seed 20260707): arms C and D both **failed**
promotion (MAE did not improve; large-job MAE worsened; D also collapsed
`plumbing_repair`). Synthetic rows are therefore not in any training path.

## Verification status and resolver eligibility

`verification_status` is row-level data-quality state, not this ADR's
architecture status and not a group-review gate. A `pending` row is eligible for
the explicitly supplied, planning-only resolver fallback when the requested
category has zero real support. That use is intentionally low-confidence, has
zero credibility weight, emits the synthetic warning pair, and does not make
the row an observed or training-eligible transaction.

Controlled training-arm evaluation remains governed by the real-held-out
promotion rule above, not by an outstanding group review. No verification value
promotes a row to transaction truth, raises real support, or makes the synthetic
lane a default resolver input.

## Consequences

Synthetic data gives us regional coverage scenarios and cold-start tests
without pretending we have thousands of real rehab transactions. It cannot
create real geographic signal; only receipts can. Diagnostics may later adopt
SDV/SDMetrics (column shapes, pair trends, privacy metrics) if the lane grows.

## Evidence update — 2026-07-27

A separate, ignored empirical research simulator now fits robust aggregate
category/subcategory distributions from fold-local RealBooks training rows.
It is not the v2/v3 resolver scenario-prior lane, does not use CTGAN or another
high-capacity learned generator, cannot enter the resolver fallback, and
remains derived private data.

The controlled A–E evaluation generated a fresh synthetic sample inside each
of 20 repeated property-held-out real splits. Synthetic rows entered neither
real calibration nor outer test sets, and real point-fit counts controlled
evidence tiers for every arm. Synthetic-only, synthetic pretraining followed
by real median fine-tuning, low-weight augmentation, and full-weight
augmentation all worsened mean MAE, median absolute error, P90 tail MAE, and
P95 tail MAE versus the real-only arm. Low-weight augmentation was closest but
still worsened MAE by $2.82 and P90/P95 tail MAE by $53/$82.

This is additional negative evidence under the existing promotion rule. It
does not alter the Accepted architecture, authorize synthetic production
training, or reopen the frozen estimator decision. See
`reports/empirical_synthetic_training_arms.md`.
