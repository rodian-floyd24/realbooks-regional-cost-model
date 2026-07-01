# Reliability Loop — Final Summary (§8)

Staged, self-correcting build of the RealBooks reliability layer. Stages 0–6
executed sequentially with hard promotion gates; **Stage 7 skipped** (entry
precondition not met — Stage 6 was `INTERACTION_UNDERPOWERED`). For human sign-off:
**Aaron / Michael / Olga**.

Date: 2026-06-30 · Branch: `feat/external-source-governance` · Full suite: **1009
passed, 8 skipped**.

## Stage ledger

| Stage | Outcome | Checkpoint |
|---|---|---|
| 0 — grounding + data-trust contract | GREEN (2 HALT gates confirmed) | `10dabb3` |
| 1 — honest baseline under hard splits | GREEN | `f7df39a` |
| 2 — provisional marginal intervals | GREEN | `7952487` |
| 3 — conditional & time-aware intervals (mass-gated) | GREEN (model honestly not promotable) | `bdcdf04` |
| 4 — benchmark fusion | GREEN | `2c5a492` |
| 5 — geography-mechanism buildout | GREEN | `5821707` |
| 6 — ADR interaction test + power report | GREEN (`INTERACTION_UNDERPOWERED`) | this commit |
| 7 — explanation diagnostics | SKIPPED (needs `INTERACTION_SUPPORTED`) | — |

## §3 invariants → enforcing test

| Invariant | Enforced by | Test |
|---|---|---|
| §3.1 one canonical cost or excluded+logged | `modeling_contract.enforce_canonical_cost` | `test_modeling_contract::test_invariant_3_1_*` |
| §3.2 canonical date or flag; Expensify sentinel detected | `modeling_contract.detect_batch_sentinel` | `test_modeling_contract::test_invariant_3_2_*` |
| §3.3 asset link or `unresolved_provenance` | `modeling_contract` §3.3 wide check | `test_modeling_contract::test_invariant_3_3_*` |
| §3.4 geography from asset, not billing | `modeling_contract.crosscheck_asset_geography` | `test_modeling_contract::test_invariant_3_4_*` |
| §3.5 benchmark never in training set | `benchmark_fusion.assert_no_benchmark_in_training` + contract | `test_stage4::test_benchmark_row_in_training_is_rejected`, `test_modeling_contract::test_invariant_3_5_*` |
| §3.6 group-intact splits | `grouped_validation.assert_group_disjoint` | `test_stage1::test_no_group_spans_a_split`, `test_modeling_contract::test_invariant_3_6_*` |
| §3.7 `job_size` non-cost, pre-prediction | `modeling_contract.derive_job_size` + §3.7 wide check | `test_modeling_contract::test_invariant_3_7_*` |
| §3.8 every interval carries calibration provenance | `calibration_artifact.CalibrationArtifact` (§5 fields) | `test_stage2::test_artifact_has_all_section5_fields`, `test_stage3::test_artifact_section5_and_grouping_strategy` |
| §3.9 offline-by-default; live gated | `crosscheck_asset_geography(live=…)` via `REALBOOKS_LIVE_TESTS` | `test_live_geo_providers` (skipped unless gated) |

Anti-gaming guard (§2.4): frozen Stage-0 thresholds are strengthen-only —
`test_modeling_contract::test_frozen_thresholds_are_not_weakened`.

## Open REVIEW flags (human sign-off)

1. **`job_size` proxy** — no sqft/GFA exists; proxied by per-asset line count. (Stage 0)
2. **`project_id` is empty** — asset key = `property_id`; project-held-out split unrunnable (data limit). (Stage 0/1)
3. **Coarser-tier fallback is a no-op** — K5 categories are accounting buckets with no parent taxonomy. (Stage 1)
4. **Region-conditional coverage OFF** — insufficient measured mass; frozen off. (Stage 0/3)
5. **Most scopes pool to global width** — only `repairs_maintenance` has conditional-interval mass. (Stage 3)
6. **Benchmark scale mismatch** — benchmark is project-total, K5 is line-item; 11/17 scopes flagged `review_scale_mismatch`; `K5_TO_BENCHMARK_CATEGORY` needs curation. (Stage 4)
7. **`material_cost_index` provisional** — off-base PPI years are placeholders pending live BLS ingestion. (Stage 5)
8. **K5→OEWS trade crosswalk hand-mapped** — most categories fall back to `general_labor`. (Stage 5)
9. **Stage-6 engineering constants** — promotion threshold 3%, plausible β 0.10, injection grid. (Stage 6)

## Re-evaluation triggers (named conditions)

- **Stage-0 thresholds / Stage-3 mass gate** — re-run `scripts/measure_stage0_thresholds.py`
  and re-confirm when materially more per-scope mass accrues (e.g. a second metro's
  worth of labor-intensive rows).
- **Stage-3 conditional intervals** — more scope/size cells become promotable as mass grows.
- **Stage-4 benchmark fusion** — revisit once the benchmark taxonomy is reconciled to
  line-item scale (turns the residual series from a mismatch detector into a real
  local-vs-national price signal).
- **Stage-5 material index** — replace the provisional PPI seed with live BLS PPI
  before any cross-year material adjustment; build `permit_cost` if Sarasota/Manatee
  fee-schedule data is ingested.
- **Stage-6 geography×labor ADR (BLOCKING)** — **the ADR is NOT finalized.** Re-run
  Stage 6 when ≥150 qualified labor-intensive rows accumulate in each of ≥3 distinct
  FL metros, so `labor_cost_index` varies independently of scope. Only an
  `INTERACTION_SUPPORTED` re-run warrants Stage 7 (explanation diagnostics).

## Headline for the ADR authors

The reliability layer is honest about what this single-metro, ~1,200-row book can and
cannot support: calibrated **marginal** intervals are real; **conditional** intervals
exist only for the one high-mass scope; **geography-through-labor is untestable here**
(underpowered, not disproven). The scope→property-context→geography signal priority in
the architectural thesis is upheld by the evidence, and no gate was passed by softening
a check.
