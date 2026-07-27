# Empirical Synthetic Training Data

## Purpose and boundary

The empirical synthetic lane creates a large, reproducible table for model
development, schema testing, group-split testing, and software performance
work. It does **not** create new rehab evidence. The generated target is a
positive billing-event amount, matching the current canonical table; it is not
a whole-property rehabilitation total or a contractor quote.

The default artifact has 100,000 rows. Increasing that number reduces Monte
Carlo noise and helps exercise training infrastructure. It does not increase
the 1,202-row source sample, add independent properties, or satisfy the
prospective review gates in ADR 0014.

The output is derived from private RealBooks observations. It therefore lives
under ignored `outputs/synthetic/`, not tracked `data/synthetic/`, and should be
handled as derived private data even though source identifiers and notes are
excluded.

## Statistical method

`synthetic/empirical_generator.py` fits an interpretable hierarchical
simulator:

1. Keep positive canonical billing-event rows with category, ZIP, and event
   date.
2. Estimate the observed category/subcategory composition with a
   Dirichlet-smoothed categorical distribution.
3. Transform positive cost to log space.
4. Estimate global and service-category medians plus asymmetric lower and
   upper quartile scales.
5. Partially pool category parameters toward the global distribution and
   subcategory parameters toward their parent category. Sparse cells therefore
   borrow more information.
6. Draw heavy-tailed residuals from a clipped Student-t distribution and map
   them through the pooled asymmetric scales.
7. Sample geography independently of cost at synthetic-property grain. The
   recorded geographic cost effect is exactly zero.
8. Generate opaque synthetic property/project identifiers and assign
   property-disjoint train, validation, and test labels.

The generator does not copy transaction, observation, property, vendor,
report, or note fields. It perturbs any generated amount that exactly matches a
source amount. This is a practical anti-copy guard, not a differential-privacy
guarantee.

## Output contract

The training target is `log_realized_cost`; the readable dollar target is
`realized_cost`. Starter predictors are:

- `service_category`
- `sub_category`

Use `synthetic_property_id` as the grouping key and `research_split` for the
precomputed property-disjoint split. `synthetic_project_id` supports nested
pipeline tests, but source `project_id` is empty, so project structure is a
design prior rather than an empirical finding.

Do not use the following metadata as model predictors:

- `source_scope_support`
- `scope_pooling_weight`
- `scope_location_log`
- `scope_lower_scale_log`
- `scope_upper_scale_log`
- `synthetic_seed`
- `source_snapshot_sha256`

Those fields expose the simulator's fitted parameters and would create direct
target leakage.

Every row is labeled:

```text
source_type = synthetic
cost_role = benchmark_prior
synthetic = true
observed_transaction = false
eligible_as_training_observation = false
eligible_for_production_training = false
eligible_for_prospective_gate = false
training_role = synthetic_experiment_only
model_role = synthetic_empirical_research
```

## Unidentified fields remain unknown

The canonical table currently has only 33 non-null quantity values and no
reliable repair-versus-replacement, room/system, or finish-quality coverage.
The generator therefore leaves these effects unknown instead of inventing
relationships:

```text
quantity = null
quantity_unit = unknown
work_action = unknown
finish_quality = unknown
scope_field_status = not_simulated_insufficient_real_support
```

When sufficient finalized real outcomes arrive, those fields should be fit
prospectively and tested in challengers. Synthetic values should not pretrain a
zero or arbitrary effect into those future features.

## Generate and verify

Generate the deterministic 100,000-row compressed CSV and manifest:

```bash
PYTHONPATH=src python scripts/generate_empirical_synthetic_training_data.py
```

Choose a different research scale:

```bash
PYTHONPATH=src python scripts/generate_empirical_synthetic_training_data.py \
  --rows 250000 \
  --seed 20260727
```

Run the sklearn compatibility smoke test:

```bash
python scripts/check_empirical_synthetic_training.py
```

Its train/test metrics are software checks only. Because both splits come from
the same simulator, they are not evidence that a model will estimate future
real costs accurately.

## Controlled real-held-out training arms

Never use the 100,000-row all-data artifact in a held-out real evaluation. Its
aggregate distributions were fit from the complete canonical table, including
rows that would later appear in the real test fold.

Run the leakage-safe A–E experiment instead:

```bash
PYTHONPATH=src python scripts/run_empirical_synthetic_training_arms.py
```

For each of 20 repeated property-held-out real splits, the experiment:

1. divides the outer real-training partition into property-disjoint proper
   training and calibration sets;
2. fits a new synthetic generator using only real proper-training rows;
3. evaluates real-only, synthetic-only, synthetic-pretrained/real-fine-tuned,
   low-weight augmentation, and full-weight augmentation arms;
4. calibrates every arm on the same real-only calibration rows; and
5. evaluates every arm on the same outer real test rows.

Synthetic rows affect fitted locations only. Real point-fit counts control
pooling and evidence tiers in every arm.

The 2026-07-27 run found negative transfer. Every synthetic arm worsened mean
MAE, median absolute error, P90 tail MAE, and P95 tail MAE relative to the
real-only arm. Low-weight augmentation was closest, but still increased mean
MAE by $2.82, P90 tail MAE by $53.23, and P95 tail MAE by $82.06. No arm is
promotable. See
[`reports/empirical_synthetic_training_arms.md`](../../reports/empirical_synthetic_training_arms.md).

## Required evaluation before any use beyond research

Any candidate trained or pretrained with synthetic data must be compared with a
real-only baseline on held-out **real** data. Promotion still requires:

- correct request-time features;
- training-only feature construction and support counts;
- property-held-out and future-time improvement;
- no material tail-risk or calibration regression;
- offline-to-service artifact equivalence;
- a new artifact and explicit human promotion decision; and
- prospective evidence for newly collected intake fields.

The frozen artifact `caab2afe37f66d59`, its zero geography weight, and the ADR
0013 modeling moratorium remain unchanged.
