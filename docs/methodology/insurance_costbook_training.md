# Insurance 2026 Q2 costbook training methodology

## Authorized role and target boundary

The exact workbook with SHA-256
`6076ef5ac258d1cea816d93fc9f90a4b23cb6f441b5a507a7d0a6c19bde0f08b`
is RealBooks-authorized costbook truth for base unit-cost, component, crew-rate,
scope/action, internal validation, and approved reporting calculations. Its
role is `authoritative_costbook_training_truth`, its authority is
`RealBooks_Aaron`, and its separate reporting role is
`authoritative_reporting_costbook`. It is not an observed contractor bid,
transaction, invoice, or final-paid outcome.

The adapter fails closed on a different hash, worksheet, schema, formula, or
row count. It uses an OOXML-aware reader so shared empty strings cannot become
the shared-string index `22`. It preserves all source rows and produces a
deterministic canonical table plus a quarantine table with reason codes.

The Insurance adapter is one source adapter for
`canonical-pricing-evidence.v1`; it is not a separate pricing application. Its
eligible targets enter the single `unified-source-aware-pricing-hierarchy.v2`
artifact alongside compatible Faster Freedom prior anchors and native K5
billing-total evidence. Financially incompatible targets remain internal heads.
RealBooks allowances can join only their calibration head after full admission.

## Row eligibility

Base-cost training requires a resolved controlled unit, controlled scope or
approved reporting category, resolved work action and item/assembly identity,
valid component arithmetic or an explicit lump-sum soft-cost classification,
classified negative adjustments, no unresolved conflicting natural-key
duplicate, USD/effective-period metadata, and a compatible target role. Exact
duplicates and conflicts remain in lineage; neither is silently averaged.
Currency is supplied as governed manifest metadata (`USD`), not derived from a
numeric cell or filename.
The deterministic taxonomy's `manual_review_required` flag is a hard
quarantine gate; a broad fallback label such as `other_review` is not treated
as an approved reporting category.

The targets stay separate:

- Target A: positive `lump_sum_cost` per normalized source unit, conditioned
  on scope/category, work action, unit, tier, material/assembly class, and crew
  structure where applicable.
- Target B: material, labor, equipment, manhours, and embedded crew rate.
- Target C: compatibility against separately matched RealBooks
  `system_allowance` records, never final-paid accuracy.
- Target D: deterministic reporting calculations described separately.

Deductions/credits are preserved as `deduction_or_credit` but excluded from
the positive base-price lane. Component-blank permit, connection, estimating,
engineering, and plan-drawing rows are explicitly `lump_sum_soft_cost`;
componentized minimum charges are `minimum_charge`. Removal,
remove-and-reinstall, installation (the controlled new-installation action),
repair, and replacement are not collapsed into a single replacement target.

## Leakage, weighting, and evaluation

The unified evaluation split hashes `leakage_group_id` and assigns whole
declared duplicate/assembly groups to training or evaluation; source-specific
overlap audits must be zero. `evidence_family_id` remains a weighting key rather
than a blanket split key. Default training rejects synthetic rows and invented geography.
Weights give each source equal mass and each item family equal mass within its
source, so cloning rows from a high-volume family cannot increase its weight.

Reported diagnostics include MAE, median absolute error, weighted MAE,
underestimation rate, and P90/P95 absolute error. Results are segmented by
available scope/action/unit/source/conflict semantics. Comparisons to the
frozen positive-billing estimator are marked scientifically incomparable when
target or split differs. The frozen artifact is historical context, not a
competing application. The unified artifact remains an internal candidate and
is not production-promoted by a successful build.

The workbook has no authoritative geography. It therefore remains
`geography_precision=unknown`, supplies no local observation count, and cannot
train ZIP, county, state, metro, or region effects. Geographic calibration is a
separate governed mechanism.
