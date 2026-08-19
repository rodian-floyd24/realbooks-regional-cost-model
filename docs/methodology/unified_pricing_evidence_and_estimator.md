# Unified pricing evidence and estimator methodology

## Canonical evidence, not source rivalry

The governed training input is one canonical source-aware table. `source_system`
and `source_role` retain provenance; `financial_stage`, `target_kind`,
`compatibility_partition`, `normalized_unit`, and scope identity retain meaning.
The estimator is one artifact with internal heads for incompatible targets.

The current expansion preserves 13,520 source records as 53,079 evidence rows:

- Insurance: 11,649 source rows / 51,208 target rows.
- Faster Freedom: 56 / 56.
- K5: 1,202 / 1,202.
- RealBooks: 613 / 613.

Every record is retained with `compatible`, `quarantined`, or `incompatible`
status. Ineligible rows are never silently dropped.

## Source contracts

### Insurance 2026 Q2

The hash-pinned workbook is `authoritative_costbook_training_truth` and its
reporting view is `authoritative_reporting_costbook`. Eligible rows supervise
base unit cost, material, labor, equipment, manhours, and embedded crew-rate
targets. Raw `crew_code` and `crew_trade` remain explicit canonical fields. They
condition the most-specific crew-rate lookup only, preventing mixed-rate cells
when different crews share scope/action/unit semantics; the ordinary hierarchy
still supplies the broader fallbacks. Deductions retain a separate adjustment
target. The workbook is not a
bid, invoice, transaction, or final-paid outcome, and its geography is unknown.

### Faster Freedom

The 56 investor-delivery prices are `static_catalog_prior`, not supervised
truth. Version `faster-freedom-stl-cpi-adjustment.v1` uses BLS St. Louis series
`CUURS24BSA0`, June 2025 `293.580` and June 2026 `302.095`, producing factor
`1.029004019347367` (+2.9004019347367%). Fixed/item/range values round upward to
the next $50; square-foot rates round upward to the next $0.05. The all-inclusive
St. Louis history is provenance for the approved price restatement—not evidence
for a geographic multiplier.

The adjusted prices are eligible only as native Faster Freedom scope priors.
No cross-source Insurance or RealBooks identity is inferred.

### K5

The 1,202 rows are first-party historical billing records. The 1,169 transaction
records and 33 line-item records supervise separate native-total heads. They
contain zero direct unit-cost labels and are not relabeled as final paid.

### RealBooks

`RehabCalculationItem.typical_cost` remains `system_allowance`. The 613-row
development-database reconstruction is preserved in the allowance-calibration
partition but currently contributes zero estimator-eligible rows. It is not a
verified production point-in-time snapshot. Source-graph failures, missing
approved granular scope mapping, and missing quantity/unit evidence must be
repaired before admission.

## Admission and target separation

The estimator firewall requires compatible target/partition semantics, a
resolved unit, controlled source or canonical scope identity, supported
currency, finite target, valid financial sign, no unresolved identity conflict,
and an authorized estimator use. RealBooks additionally requires an approved
canonical scope key and must remain a calibration target. Synthetic roles fail
closed.

One estimator artifact can fit many heads, but no head may pool incompatible
grains. Priors receive fit weight but never evaluation-truth status. RealBooks
allowances are calibration evidence and never realized outcomes.

## Weighting and split

`source-family-credibility-weighting.v1` assigns source mass by evidence role,
equal family mass within source, and divides repeated family rows. It therefore
prevents the 11,649-row Insurance source from winning by volume alone.

`cross-source-leakage-group-hash-split.v1` assigns whole `leakage_group_id`
groups through deterministic SHA-256. Declared duplicate or assembly variants
inside a leakage group cannot occur in both fit and evaluation. A source-
specific overlap audit verifies that invariant. `evidence_family_id` separately
controls weight and may span partitions when its rows belong to distinct
leakage groups; that overlap is reported and is not called leakage. The
source audit requires zero weighting-family overlap for Insurance and Faster
Freedom. K5 or RealBooks family overlap is permitted only when distinct native
leakage groups justify it and the audit records the allowance and explanation.
The evaluation set does not participate in holdout fit; the final artifact refits
all admitted evidence only after evaluation.

## Evaluation boundary

Only `supervised_target` rows are outcome truth. Each trained head reports MAE,
median absolute error, weighted MAE, underestimation rate, P90/P95 absolute
error, prediction coverage, and a governed train-only median baseline where
available. Results stay segmented by native target dimensions.

These evidence-holdout diagnostics do not validate contractor bids, final-paid
rehab cost, geographic calibration, tomorrow's business workflow, or production
accuracy. The positive-billing pilot is historical context, not a competing
application or a scientifically comparable baseline unless target and split are
identical.

## Reproducibility and privacy

Build locally from authorized inputs, then train:

```bash
python scripts/build_canonical_pricing_evidence.py --help
python scripts/train_unified_pricing_estimator.py --help
```

Validate the privacy-safe release in a clean clone, or additionally verify the
local artifacts:

```bash
python scripts/build_unified_pricing_release.py --check
python scripts/build_unified_pricing_release.py --local-preflight
```

The tracked manifest contains counts, hashes, versions, controls, and aggregate
metrics only. Row-level canonical evidence and dispositions remain ignored.
The complete serialized model remains ignored. Public demonstration uses the
separately generated, explicitly authorized serving bundle of derived lookup
values; canonical evidence rows, disposition rows, production identifiers, and
property identities remain excluded.
The Streamlit calculator requires this manifest at the default path or through
`REALBOOKS_UNIFIED_PRICING_RELEASE` and uses it to bind the local model,
canonical evidence, and precomputed disposition-ledger hashes. Override the
ledger with `REALBOOKS_UNIFIED_PRICING_DISPOSITIONS`. An overridden release path fails closed unless
`REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256` independently pins the exact manifest.
The serving lookup cell records the source systems actually used. The
calculator's `unified-pricing-allowance.v2` policy first applies the selected
row from `florida-rebased-state-multipliers.v1` to the geography-neutral unit
and extended values, then applies a 10% contingency with cent-level
`ROUND_HALF_UP`. The state table is a provisional benchmark prior rebased to
Florida/Sarasota, not a learned geographic effect. Any scope, state, unit,
quantity, or artifact change invalidates the displayed result.
All four pinned sources are required for a canonical write. The only partial
mode is an explicit `--allow-partial --check` diagnostic; it cannot write a
partial canonical table or silently redefine the release population.
