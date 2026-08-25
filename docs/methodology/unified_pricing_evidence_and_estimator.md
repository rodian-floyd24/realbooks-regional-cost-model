# Unified pricing evidence and estimator methodology

<!-- BEGIN GENERATED UNIFIED PRICING RELEASE TRUTH -->
## Unified pricing release truth (generated)

- Release: `unified-pricing-release.2026-08-19.v2` (effective `2026-08-19`).
- Governance policy: `unified-pricing-governance.2026-08-23.v2`; current release facts remain authoritative in the hash-bound release manifest.
- Model: `unified-source-aware-pricing-hierarchy.v2`; canonical evidence contract `canonical-pricing-evidence.v1`; evaluation `unified-pricing-head-evaluation.v1`.
- Private-local required assets: model `artifacts/unified_pricing_estimator.v1.json` via `REALBOOKS_UNIFIED_PRICING_MODEL`; evidence `data/processed/pricing/canonical_pricing_evidence.v1.csv` via `REALBOOKS_CANONICAL_PRICING_EVIDENCE`; dispositions `data/processed/pricing/unified_pricing_dispositions.v1.csv` via `REALBOOKS_UNIFIED_PRICING_DISPOSITIONS`; evaluation `data/processed/pricing/unified_pricing_evaluation.v1.json` via `REALBOOKS_UNIFIED_PRICING_EVALUATION`; release `data/manifests/unified_pricing_release.v2.json` via `REALBOOKS_UNIFIED_PRICING_RELEASE` with digest `REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256`; state multipliers `data/reference/florida_rebased_state_multipliers.v1.csv` via `REALBOOKS_STATE_MULTIPLIERS`; governance policy `data/policies/unified_pricing_governance.v1.json`.
- Population: 13,520 source records, 53,191 target-aware evidence records, 19,552 estimator-admitted, and 33,639 excluded.
- Source populations (source/evidence): Insurance 11,649/51,208; Faster Freedom 56/168; K5 1,202/1,202; RealBooks 613/613.
- Insurance mapping status: All Insurance families were deterministically reconciled and governed; three are currently approved for pricing and the remaining 11,515 are safely quarantined pending review. Current review evidence records 0 human-reviewed decisions; 0 human-reviewed approvals.
- Calculator: `unified-pricing-calculator.v9`; allowance calculation `unified-pricing-allowance.v6`; contingency `0.10`; default trust mode `governed_recommendation`.
- Public lookup disclosure: `public-pricing-lookup-disclosure.v1`; minimum 3 rows and 3 independent families; singleton cells `forbidden`; published levels `namespace_action_unit`; complementary suppression `single_non_overlapping_hierarchy_level_only`.
- Public choice disclosure: `public-pricing-choice-disclosure.v1`; minimum 3 rows and 3 independent families on the exact sanitized projection; singleton projections `forbidden`; descriptions `omit_row_descriptions`; identifiers `sha256_of_sanitized_public_projection`.
- Public value coarsening: `public-pricing-value-coarsening.v1`; monetary bucket `5.00`; labor-productivity bucket `0.25`; private-target reproduction `forbidden`.
- `base_unit_cost`: class `rejected`, evaluation `not_promoted`, production promotion `absent`; internal-research label `Candidate estimate`.
- `scope_job_cost`: class `prior_only`, evaluation `not_promoted`, production promotion `absent`; internal-research label `Planning prior`.
- Production-promoted heads: none.
- Governed recommendation mode fails closed for the current product heads; it returns no recommended monetary result without a valid reviewer-approved, versioned, hash-bound promotion record.
<!-- END GENERATED UNIFIED PRICING RELEASE TRUTH -->

## Canonical evidence, not source rivalry

The governed training input is one canonical source-aware table. `source_system`
and `source_role` retain provenance; `financial_stage`, `target_kind`,
`compatibility_partition`, `normalized_unit`, and scope identity retain meaning.
The estimator is one artifact with internal heads for incompatible targets.

The current generated release-truth block gives the authoritative aggregate and
per-source population. Every record is retained with `compatible`,
`quarantined`, or `incompatible` status. Ineligible rows are never silently
dropped.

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

The investor-delivery prices are `static_catalog_prior`, not supervised truth.
Version `faster-freedom-stl-cpi-adjustment.v1` uses BLS St. Louis series
`CUURS24BSA0`, June 2025 `293.580` and June 2026 `302.095`, producing factor
`1.029004019347367` (+2.9004019347367%). Fixed/item/range values round upward to
the next $50; square-foot rates round upward to the next $0.05. The all-inclusive
St. Louis history is provenance for the approved price restatement—not evidence
for a geographic multiplier.

The adjusted prices are eligible only as native Faster Freedom scope priors.
No cross-source Insurance or RealBooks identity is inferred.

### K5

The first-party historical billing records supervise separate transaction-total
and line-item-total native heads. They contain no direct unit-cost labels and
are not relabeled as final paid.

### RealBooks

`RehabCalculationItem.typical_cost` remains `system_allowance`. The authorized
development-database reconstruction is preserved in the allowance-calibration
partition but does not currently contribute estimator-eligible rows. It is not
a verified production point-in-time snapshot. Source-graph failures, missing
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
prevents a high-volume source from winning by row volume alone.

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
canonical evidence, precomputed disposition ledger, and evaluation artifact
hashes. Override the ledger with `REALBOOKS_UNIFIED_PRICING_DISPOSITIONS` and
the evaluation artifact with `REALBOOKS_UNIFIED_PRICING_EVALUATION`. An
overridden release path fails closed unless
`REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256` independently pins the exact manifest.
The exact manifest and state-table hashes stop invalid loading and drive UI
staleness only. Governed response/export lineage uses a canonical
`governed-pricing-release-fingerprint.v2` path-free view that omits the display-only
state benchmark.
The serving lookup cell records the source systems actually used. The current
allowance policy named in the generated block keeps unit and extended values
geography-neutral, then applies the governed contingency with cent-level
`ROUND_HALF_UP`. The separately displayed state table is an unapplied
provisional benchmark prior rebased to Florida/Sarasota, not a governed
dependency, fingerprint input, or learned geographic effect. Any scope,
state, unit, quantity, governed artifact, or display-benchmark change
invalidates the displayed result through separate signatures.
All four pinned sources are required for a canonical write. The only partial
mode is an explicit `--allow-partial --check` diagnostic; it cannot write a
partial canonical table or silently redefine the release population.
