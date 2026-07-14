# ADR 0006: Geography is a benchmark-grade adjustment, not the primary pricing signal

- **Status:** Deferred
- **Decision date:** 2026-06-30
- **Implementation:** partial
- **Promotion:** not promoted
- **Evidence:** Stage 6 remains `INTERACTION_UNDERPOWERED`; qualified real transactions do not meet the three-metro identifiability trigger.

The governing evidence (Stage 6 of the reliability loop) returned
`INTERACTION_UNDERPOWERED`, so this ADR is not finalized.

Relates to: ADR 0004 (job-scope residualization), ADR 0008 (scope-first external
data-source strategy). Evidence: `STAGE6_REPORT.md`,
`src/realbooks_cost_model/evaluation/stage6_interaction.py`,
`RELIABILITY_LOOP_FINAL_SUMMARY.md`.

## Context

The architectural thesis orders the pricing signal **scope → property-context →
geography**, treating geography as an adjustment whose importance is mediated by
labor and material mechanisms rather than as a primary signal. Whether
geography-through-labor materially improves cost prediction is a *testable* claim,
adjudicated by the Stage 6 interaction test — not an assumption to hardcode.

## Finding (Stage 6 evidence)

Geography-through-labor is unidentifiable on the current book, not shown to be
weak. The Stage 6 interaction test compared a base model against one adding
`scope_tier × labor_cost_index` under property/vendor/time-held-out splits. The
interaction improved held-out error by 0.2–0.5%, below the 3% promotion threshold
— but this null is not evidence that the interaction is small. The current export
is ~99.3% one metro, so `labor_cost_index` is near-constant within each scope,
making `scope × labor` collinear with scope. The accompanying power analysis
confirms this directly: injected synthetic interactions up to β=0.80 remain
undetected (minimum detectable effect = ∞), while the same machinery recovers a
finite MDE on a multi-metro synthetic. The design therefore cannot distinguish
"no interaction" from "a large interaction we are blind to."

The consequence for this ADR's governing claim is a deliberately narrowed one. On
this book, scope accounts for essentially all of the identifiable cost variation —
but that is partly structural: with the geographic axis nearly degenerate,
geography has almost no variation available to contribute, so "scope dominates
geography" is not adjudicated here so much as geography is rendered invisible. The
defensible statement is therefore: within the current single-metro book,
geography-through-labor cannot be identified, and scope accounts for the
identifiable signal. This upholds the scope → property-context → geography priority
as an evidence-consistent ordering, not as a demonstrated ranking of geography
against scope. Final wording of the geography thesis is deferred until the
re-evaluation trigger is met: rerun the interaction test with ≥150 labor-intensive
rows across ≥3 Florida metros. Until then, no claim that geography "doesn't matter"
for rehab cost is supported by this analysis — only that it is not measurable on
the data in hand.

## Decision

Deferred. Do not finalize the geography thesis wording on the current evidence.
Retain the scope → property-context → geography ordering as an evidence-consistent
working assumption, explicitly labeled as not-yet-adjudicated against geography.

## Re-evaluation trigger

Rerun the Stage 6 interaction test (`scripts/run_stage6_interaction.py`) when
**≥150 qualified labor-intensive rows accumulate in each of ≥3 distinct Florida
metros**, so `labor_cost_index` varies independently of scope. Only an
`INTERACTION_SUPPORTED` re-run finalizes this ADR (and warrants Stage 7 explanation
diagnostics).

## Consequences

- No downstream component may cite this ADR to claim geography is unimportant; the
  only supported claim is non-identifiability on the current data.
- The geography mechanisms built in Stage 5 (`labor_cost_index`,
  `material_cost_index`, `demand_pressure_index`) remain wired and provenance-
  stamped so the re-evaluation can run immediately once multi-metro mass exists.
