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

## Gate classification and read-only recomputation

The identifiability trigger in this ADR and the multi-metro support gate are
**different decisions** and remain separately named:

- **Real-transaction identifiability trigger:** asks whether scope × geography
  is estimable from qualified labor-intensive RealBooks transactions. It
  requires at least 150 such rows in each of at least three Florida metros.
- **Permit-benchmark support gate:** asks whether external permit benchmarks
  have enough metro, scope, and time depth to support benchmark diagnostics. It
  does not establish transaction identifiability, training eligibility, or
  geography promotion.

Read-only recomputation on 2026-07-14 produced:

```text
GATE_RECOMPUTED: gate=adr_0006_real_transaction_identifiability criterion="at least 150 qualified labor-intensive real-transaction rows in each of at least 3 distinct Florida metros" snapshot=2026-07-14/sha256:8069c458701a85255b02b9aba960d9f21fc8159c29c1c97123fa651457cda02c metro_counts="North Port-Sarasota-Bradenton=726/1194;Punta Gorda=2/8" command="PYTHONPATH=src python scripts/report_adr_governance_gates.py" verdict=NOT_MET
GATE_RECOMPUTED: gate=multi_metro_permit_benchmark_support criterion="at least 3 metros; at least 150 qualifying residential rehab-like permit benchmarks total; at least 30 per metro; at least 5 scopes; at least 12 months" snapshot=2026-07-14/sha256:9a4109fb6143d27c2778d779e9639b5f9085c27fde18cff168122936c1f048d9 metro_counts="Miami-Fort Lauderdale-West Palm Beach, FL=3224/12000;Orlando-Kissimmee-Sanford, FL=5967/12000;Tampa-St. Petersburg-Clearwater, FL=2105/3398" scope_count=10 month_span=141 command="PYTHONPATH=src python scripts/report_adr_governance_gates.py" verdict=MET
```

The Stage 6 evaluation was also recomputed without writing to the repository and
remains `INTERACTION_UNDERPOWERED` on 1,202 rows (MDE infinite; best measured
improvement 0.52%, below the unchanged 3% threshold).

**Historical threshold note.** The earlier identifiability criterion was the
same per-metro real-transaction rule and remains unmet. The support criterion
was the same aggregate permit-benchmark depth rule and remains met. Neither
criterion was weakened or replaced, and neither prior conclusion flips: permit
benchmark depth can coexist with an unidentifiable real-transaction interaction.
This ADR therefore remains Deferred.

## Consequences

- No downstream component may cite this ADR to claim geography is unimportant; the
  only supported claim is non-identifiability on the current data.
- The geography mechanisms built in Stage 5 (`labor_cost_index`,
  `material_cost_index`, `demand_pressure_index`) remain wired and provenance-
  stamped so the re-evaluation can run immediately once multi-metro mass exists.
