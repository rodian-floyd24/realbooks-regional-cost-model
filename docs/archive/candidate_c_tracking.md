# Candidate C Tracking — `C_revised_market` ZIP → zone vocabulary

- **Status:** experimental, leading candidate, **NOT canonical**.
- **Date:** 2026-06-09
- **Related:** `adr/0002-zip-zone-vocabularies.md`, `geo/zone_design.py`, `reports/zone_candidate_evaluation_summary.md`, `reports/category_refinement_summary.md`.

## What Candidate C is

`C_revised_market` (defined in `geo.zone_design.REVISED_MARKET_ZONE_CANDIDATE`) is
a revised, human-designed market-zone hypothesis built **only** from ZIPs already
present in the K5 data and the existing zone tables. It refines the current
provisional zones — e.g. separating Lakewood-Ranch-adjacent `34243` from central
Sarasota `34232`, and Nokomis/Osprey `34275` from Venice `34293`.

In the zone-candidate study it had the **best directional** out-of-sample
performance among candidates (lowest credibility-weighted MAE), but it **did not
meet promotion criteria** — its bootstrap 95% CI for improvement included zero.

## What Candidate C is NOT

- It is **not canonical**. The canonical estimation path is unchanged.
- It is **not used in the Streamlit demo**.
- It is **not used in the canonical resolver** (`pricing.resolve_price_for_location`).
- It does **not** change `geo/zones.py` or any existing zone mapping.
- No status of "validated" is assigned to it.

## When to re-run Candidate C

Re-run (`scripts/evaluate_zone_candidates.py`, and the refined-category re-run via
`scripts/evaluate_category_refinement.py`) after:

- additional transactions land in underrepresented ZIPs (see `reports/zip_support_gap_analysis.md`), and/or
- the dataset becomes more granular (refined categories / genuine job-scope fields).

## Promotion criteria (all required; conservative)

Candidate C may be **considered for promotion** only if all hold:

1. Improves out-of-sample MAE by **>= 5%** versus the relevant service-category or refined-category baseline.
2. Improves in **>= 70%** of repeated holdout splits.
3. The bootstrap **95% CI** for paired absolute-error improvement is **above zero**.
4. Major zone/category cells have **sufficient support** (preferably n >= 25).
5. **Human review** confirms the geography is economically plausible.
6. **Team sign-off** approves the corresponding ADR 0002 change.
7. `tests/test_zones.py` is **deliberately rewritten in the same PR** as the signed-off mapping change.

Until every criterion is met and documented, Candidate C stays experimental and
the existing vocabularies remain provisional (ADR 0002 Option A).
