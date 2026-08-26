# Assignment Alignment — Repo Components vs. Original Assignment

Date: 2026-06-11
Audience: Aaron, Michael, Olga. Maps each requirement of the original
RealBooks rehab-cost assignment to the repository components that satisfy it,
and states current limitations honestly.

---

## 1. Florida-first strategy

- **Where:** all transaction data is Florida (Sarasota-centric K5 2023 history);
  `geo/zones.py` and `regions/static_regions.py` encode Florida-first static
  geography; `data/reference/k5_zip_county_cbsa_crosswalk.csv` covers the K5
  Florida footprint.
- **Status:** implemented. The estimator never claims coverage outside the data.

## 2. Static ZIP-code pricing first

- **Where:** `pricing/geographic_pricing_resolution.py` —
  `resolve_price_for_location` starts at ZIP, then walks nearest-ZIP → zone →
  county → CBSA → state → service-category baseline, with support floors at
  every tier and a full audit trace.
- **Status:** implemented as the canonical estimation path. ZIP logic is the
  MVP foundation the assignment asked for; ZIP codes are preserved as strings.

## 3. Dynamic clustering later

- **Where:** `geo/clustering.py`, `geo/zone_design.py`,
  `geo/candidate_pricing_zones.py`, `evaluation/candidate_zone_evaluation.py`,
  `scripts/evaluate_zone_candidates.py`, `scripts/evaluate_candidate_pricing_zones.py`;
  methodology in `docs/archive/candidate_pricing_zones.md` and
  `docs/archive/candidate_zone_promotion_workflow.md`.
- **Status:** experimental, deliberately **not canonical**. Out-of-sample
  validation shows the service-category baseline still beats geographic
  segmentation; no zone has met promotion criteria
  (`docs/archive/candidate_c_tracking.md`, `reports/zone_candidate_evaluation_summary.md`).

## 4. Sarasota County pricing-zone research

- **Where:** `docs/archive/sarasota_pricing_zones.md`,
  `docs/archive/geographic_zone_validation.md`,
  `reports/k5_geographic_zone_validation.md`, zone registry statuses in
  `geo/zone_registry.py`.
- **Status:** researched and documented; Sarasota zones are provisional
  vocabulary, not validated pricing markets.

## 5. Three-tier AI model

| Tier | Assignment requirement | Repo component | Status |
|---|---|---|---|
| Level 1: seed data | Rule-of-thumb regional seed pricing | `seed/` package (schema, CPI, crosswalk), `scripts/extract_seed_pricing.py`, `docs/methodology/seed_pricing_*.md` | Implemented; blending gated by reviewed crosswalk (`seed_to_live_blending.md`) |
| Level 2: live transactions | Learn from real transaction history | K5 ingestion pipeline, canonical resolver, credibility weighting (`pricing/`, `modeling/`, `models/`) | Implemented on K5 2023 (1,169 records) |
| Level 3: personalization | Investor-specific adjustment | Governed contract, private research adapter, and public-safe `NOT_READY` report | Research design implemented; production use blocked with zero qualifying real support |

## 6. Open-source-first technology choices

- **Where:** `docs/stakeholder/technology_evaluation.md`; the stack is Python,
  pandas, numpy, scikit-learn, scipy, pydantic, streamlit, pytest — no paid
  services, no scraping, no proprietary dependencies (`AGENTS.md` guardrails).
- **Status:** satisfied.

## 7. Formal proposal / review requirement

- **Where:** `docs/stakeholder/executive_proposal.md`,
  `docs/archive/problem_strategy.md` (+ presentation outline),
  `docs/adr/` decision records, `docs/stakeholder/decision_register.md`,
  `docs/MVP_DEMO_GUIDE.md`, and
  `docs/operations/UNIFIED_PRICING_RUNBOOK.md`.
- **Status:** in place; ADRs and the decision register give reviewers a
  sign-off trail.

## 8. Angi / manual external benchmark research

- **Where:** `docs/stakeholder/angies_list_research.md`, manual-collection
  schemas in `external/` (`angies_list_schema.py`, `manual_collection_template.py`),
  templates `outputs/tables/angies_list_manual_collection_template.csv` and
  `data/reference/angies_list_manual_benchmarks.csv`.
- **Status:** manual-collection path only — no scraping, per the compliance
  guardrails. External data is diagnostic, never a price source.

## 9. Daily/weekly communication readiness

- **Where:** `docs/archive/realbooks_day_3_summary.md`,
  `realbooks_day_4_summary.md` (day 1–2 exist as archived PDFs),
  `docs/archive/current_project_state.md`,
  `docs/archive/demo_briefing_for_ray.md`,
  `docs/archive/stakeholder_input_request_plan.md`.
- **Status:** the daily-summary habit and a current-state report exist;
  use `docs/CURRENT_STATE.md` and `docs/MVP_DEMO_GUIDE.md` for the current
  handoff rather than regenerating the retired legacy briefing.

## 10. Current limitations and next technical path

- **Limitations (honest):** data is sparse at ZIP×category; the
  service-category baseline remains the strongest out-of-sample method;
  geographic zones are provisional or experimental — none validated; credibility
  weights are engineering priors; estimates are directional, not production quotes.
- **Next path:** job-scope residualization before geography is judged,
  cluster-constructed candidate zones evaluated on the existing repeated-split
  harness, category gating, learned shrinkage/partial pooling, and conformal
  bands — all gated by the unchanged promotion criteria
  (`docs/archive/candidate_zone_promotion_workflow.md`).
