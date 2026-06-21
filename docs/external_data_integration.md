# External Data Integration: Cost To Renovate, BLS OEWS, Zillow ZHVI

**Status: implementation complete; BLS validation pending.** All code, reference
data, features, tests, and experiments are in place and the six-metro OEWS pull
is done. What remains is *validation*: independent confirmation of the OEWS wage
values and a re-test once more geographically diverse observed transactions are
available.

This note records how three free external sources were integrated, the guards
that keep low-quality geography out of the model, and the experiment that gates
any spend on paid sources.

## 1. Cost To Renovate priors (`data/reference/`, version-controlled)

The "cost by ZIP" workbook is, in substance, **239 national project priors** and
**one state-level multiplier per state** (0.80–1.40). Its 119,500-row "All Data"
sheet is a Cartesian product (239 projects × 500 ZIPs) in which every ZIP in a
state shares the same multiplier, so it carries **no sub-state signal**.

We therefore store only the two real artifacts:

| File | Rows | Notes |
|---|---|---|
| `cost_to_renovate_national_priors.csv` | 239 | national project averages; no ZIP |
| `cost_to_renovate_state_multipliers.csv` | 50 | one factor per state; **all `classification = provisional`** (FL = 0.92) |
| `service_category_occupation_crosswalk.csv` | 9 | category → OEWS occupation for the labor index |

Built by `scripts/build_reference_priors.py` from `data/raw/cost_to_renovate_by_zip.xlsx`.

### Guards (`src/realbooks_cost_model/external/cost_to_renovate.py`)

Cost To Renovate rows are **benchmark priors**, never observed truth and never
sub-state geography. `enforce_truth_eligible(df, usage)` is the single boundary
the four protected consumers call:

- **training** — wired into `pipelines/build_training_dataset.build_training_dataframe`
- **support_counts**, **resolver_geography**, **evaluation** — call the same guard

Each rejects any Cost To Renovate row (and any ZIP-level expanded-grid row).
`tests/test_cost_to_renovate_priors.py` proves the 119,500-row grid is rejected
from all four usages, that the stored files contain exactly 239 / 50 rows with no
ZIP column, and that FL 0.92 is classified provisional.

## 2. BLS OEWS labor index (category-specific, not universal)

`scripts/collect_bls_oews_fl_construction.py` pulls construction-trade wages for
**six** FL metros — Miami, Tampa, Orlando, Jacksonville, **North Port-Sarasota-
Bradenton (35840)**, and **Punta Gorda / Charlotte County (39460)**. The
collector is **resumable** (`.cache/bls_oews_series_cache.json`) and uses the
registered v2 endpoint when `BLS_API_KEY` is set.

`external/labor_index.py` maps each service category to its relevant
occupation(s) via the crosswalk and produces a **per-category** labor index
(metro wage ÷ cross-metro mean, centered ~1.0). There is deliberately **no
single universal wage multiplier**: plumbing, painting, etc. each get their own
metro-relative index.

> **Status:** the six-metro pull is complete (2025 release) using the registered
> `BLS_API_KEY` (stored in the gitignored `.env`). Sarasota and Tampa — the only
> metros with observed modeling rows — are 100% covered; two Punta Gorda
> occupations are BLS-suppressed but have no modeling rows. See
> `reports/bls_coverage.md` for observed-vs-imputed counts by category/metro/fold.

## 3. Zillow ZHVI — capped, time-aligned contextual covariate

`external/zhvi.py` matches each transaction to its ZIP's ZHVI in its **own
month** (as-of) and divides by the **statewide median of that same month**, so
common appreciation nets out and only relative ZIP standing remains. The ratio is
**winsorized** to `[0.5, 2.5]` so luxury outliers (e.g. a barrier-island ZIP at
~18× the FL median) cannot dominate. It is used **only as a covariate**, never as
a multiplier or target.

## 4. Free-source ablation and the paid-source gate

`experiments/external_feature_ablation.py` runs four arms — `baseline`, `bls`,
`zhvi`, `bls_zhvi` — over identical GroupKFold (by `project_id`) folds, scores
out-of-fold MAE with paired bootstrap CIs, and checks per-category MAE.

**Promotion rule:** promote a feature only if its held-out MAE improvement is
credible (95% bootstrap CI of the delta entirely below zero) **and** no category
deteriorates beyond 2%.

**Current result** (`reports/external_feature_ablation.md`): no arm is promoted.
With full BLS coverage, BLS is marginally but credibly *worse* and ZHVI is clearly
worse under grouped (project) validation.

Held-out robustness (`reports/holdout_evaluation.md`): the same arms were also
evaluated **property-, vendor-, and time-held-out** on the K5 transactions. No arm
shows a material credible improvement under any scheme; ZHVI degrades MAE
throughout. (K5's accounting categories map to few trades, so BLS ≈ baseline
there — the trade-specific BLS test is the modeling-dataset ablation above.)

### RSMeans / Xactware decision

Per the gate, **do not evaluate paid sources yet.** Across grouped, property,
vendor, and time validation, free-source geography shows no material, credible
MAE improvement — so finer paid geography is not justified. Revisit only after
(a) independent validation of the BLS values and (b) more geographically diverse
observed transactions; if a free arm then earns promotion, scoping
RSMeans/Xactware becomes justified.
