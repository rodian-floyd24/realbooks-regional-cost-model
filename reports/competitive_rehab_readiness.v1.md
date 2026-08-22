# Competitive rehab calculator readiness

Report version: `competitive-rehab-readiness-report.v1`

## Current decision

`NOT_READY` for production pricing or competitor-superiority claims. The multi-scope calculator is functional for research planning and the evaluation harness is ready to ingest reviewed observations, but the actual reviewed gold set contains zero rows.

## Priority scopes

1. `exterior__windows` — Windows
2. `exterior__roof_tear_off` — Roof (tear off)
3. `flooring__luxury_vinyl_plank` — Luxury Vinyl Plank
4. `paint__ceilings_walls` — Ceilings & Walls
5. `kitchen__full_replacement` — Full Replacement
6. `mechanical__furnace_and_ac` — Furnace and AC
7. `bathroom__full_replacement` — Full Replacement
8. `mechanical__water_heater` — Water Heater
9. `electrical__panel` — Panel
10. `miscellaneous__junk_removal_demo` — Junk Removal/Demo
11. `plumbing__stack_replacement` — Stack Replacement
12. `electrical__outlets_and_switches` — Outlets and Switches

Selection is deterministic from controlled unit readiness, reviewed public-benchmark coverage, prior dollar exposure, canonical partition availability, and the versioned investor-turn business-importance policy. Historical frequency is marked unavailable rather than inferred from allowances or priors.

## Actual gold-set readiness

Reviewed nonsynthetic observations: **0**. Original-scope final-paid observations: **0**. Every priority scope is `NOT_READY`; collection goals are not reported as achieved support.

## Insurance assemblies

Complete: **0**. Blocked definitions: **2** (vinyl siding and junk-removal/demolition). Pending or rejected mappings are excluded.

## Candidate comparison and promotion gates

All registered candidates are `NOT_EVALUATED` because there is no admissible reviewed outcome truth. No MAE, MdAPE, tail-risk, interval-coverage, or superiority result is claimed. The promotion gate is `not_eligible`, and even a future computed pass can only produce `eligible_for_human_review`.

## Scope expansion

All **44** nonpriority scopes remain `NOT_READY`. The ranked CSV identifies missing reviewed mappings, assemblies, benchmarks, source diversity, outcomes, leakage-safe evaluation, tail-risk evaluation, and human review.

## Readiness distinctions

- Functional calculator: `READY_FOR_RESEARCH_USE`
- Benchmark evaluation harness: `READY_FOR_REVIEWED_DATA`
- Production pricing: `NOT_READY`
- Geography: `NOT_READY`; provisional post-model state benchmark only
- Outcome data: `NOT_READY`; zero reviewed gold-set rows
- Competitor superiority claim: `NOT_AUTHORIZED`
