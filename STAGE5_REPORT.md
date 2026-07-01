# STAGE 5 — Canonical geography-mechanism buildout (availability-gated) — GREEN (2026-06-30)

Plan: Decompose "geography" into named mechanisms, each gated on REAL feature
availability. Build labor + material indices (sourced, provenance-stamped); build
demand-pressure where sourceable; mark everything else `unavailable` /
`research_only` with a documented profile. Keep permit cost and permit friction
distinct; never backfill a mechanism with an administrative label.

What changed:
- `src/realbooks_cost_model/features/geography_mechanisms.py` —
  `build_labor_cost_index` (BLS OEWS metro×trade), `build_material_cost_index`
  (national PPI temporal), `build_demand_pressure_index` (Zillow ZHVI/ZIP),
  `MechanismProfile`, `build_geography_mechanisms`,
  `assert_no_mechanism_equals_admin_location`, `write_stage5_report`.
- `data/external/bls_ppi_construction_materials_provisional.csv` — provisional PPI
  seed (base 2023=100; off-base years flagged provisional; mirrors the repo's
  PROVISIONAL_CPI pattern).
- `scripts/run_stage5_geography_mechanisms.py` → report + profiles CSV.
- `tests/test_stage5_geography_mechanisms.py` — 9 acceptance tests.

Acceptance results (each criterion + deciding evidence):
- **labor_cost_index & material_cost_index built, sourced, provenance-stamped** —
  **PASS**. labor: BLS OEWS metro×trade, 7 distinct values 0.974–1.025, 0%
  missing; material: national BLS PPI temporal index (provisional seed, base 2023),
  0% missing. Both carry source + freshness + resolution.
- **Every other mechanism populated-with-profile or explicitly unavailable; no
  mechanism silently equals administrative location** — **PASS**.
  `assert_no_mechanism_equals_admin_location` enforces each built mechanism is a
  numeric, non-admin-sourced index that varies within a county (labor varies by
  trade: Sarasota 5 distinct values); `test_assertion_catches_admin_relabel` proves
  the guard bites. `administrative_location` kept as a labeled WEAK proxy;
  `permit_cost` / `property_site_access` marked `unavailable` with no fabricated
  column.
- **permit_cost and permit_friction are distinct symbols; friction not faked from
  cost** — **PASS**. Distinct profiles; `permit_friction` is `research_only` with
  `feature_column=None` and a note that it is never fabricated from cost.

Built (3): labor_cost_index, material_cost_index (provisional), demand_pressure_index
(Zillow ZHVI, real ZIP variation 0.63–1.44, 100% resolved).
Gated (4): administrative_location (weak proxy), permit_cost (unavailable),
permit_friction (research_only), property_site_access (unavailable).

Full suite: **1002 passed, 8 skipped**.

Self-corrections: 0 acceptance-driven (1 doc note softened: "all 2023" → "predominantly
2023", since ~8 rows are 2022 and correctly receive the provisional off-base index).

REVIEW flags raised:
- `material_cost_index` off-base years are PROVISIONAL placeholders pending live BLS
  PPI ingestion (base 2023=1.000; K5 is predominantly 2023). `# REVIEW:`.
- K5→OEWS trade crosswalk is hand-mapped; most K5 accounting categories fall back to
  `general_labor`. `# REVIEW:`.
- `permit_cost` schema exists but no permit data is ingested for this book — genuinely
  unavailable, not backfilled.

SPEC_QUESTIONs raised: none.

Re-evaluation triggers recorded: replace the provisional PPI seed with live BLS PPI
before any cross-year material adjustment; build `permit_cost` if/when Sarasota/Manatee
fee-schedule data is ingested (Wave-2 roadmap).

Checkpoint commit: pending (this report) — see git log for hash.
