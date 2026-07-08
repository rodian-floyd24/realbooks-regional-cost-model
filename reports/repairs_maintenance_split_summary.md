# Splitting `repairs_maintenance` — Findings and Status

_Out-of-sample, grouped-validated, pending human review. Nothing here is
wired into the canonical resolver._

## Question

`repairs_maintenance` holds 533 of 1,169 rows (46%) with high internal
heterogeneity (cv 2.27). Can it be split into more predictive
subcategories using only prediction-time-safe fields?

## Answer

**Partially — and the split that exists now clears the statistical
promotion bar for the first time in this repo.**

1. **The `sub_category`-based refined vocabulary works.** Re-run on
   2026-07-08 (100 stratified 80/20 splits, seed 42,
   `scripts/evaluate_category_refinement.py`):
   - MAE $408.61 refined vs $440.09 original — **7.13% improvement**
   - improvement in **95% of splits** (bar: ≥70%)
   - overall paired bootstrap 95% CI **[$28.11, $34.73]** (bar: strictly > 0)
   - held-out n = 233 per split (bar: ≥25)

   Grouped validation (`scripts/evaluate_grouped_validation.py`) confirms
   the direction in **every** held-out mode — the first candidate to
   survive the pessimistic splits:

   | mode | category median MAE | subcategory MAE | Δ |
   |---|---:|---:|---:|
   | property_held_out | 440.96 | 416.52 | −5.5% |
   | time_held_out | 507.31 | 454.42 | −10.4% |
   | zip_held_out | 451.57 | 432.38 | −4.3% |
   | random_80_20 | 446.49 | 405.24 | −9.2% |

   Status earned: **`meets_statistical_criteria_pending_review`** — per
   `docs/EVALUATION_PROTOCOL.md` this still requires human review
   (Aaron/Michael/Olga) before the refined vocabulary can enter the
   canonical estimator path. Until then it stays analysis-lane.

2. **The residual block cannot be split with current fields.** 478 of 533
   repairs rows are `general_materials`, and within it every
   prediction-time covariate is degenerate: one `cost_unit`
   (`total_project`), one `property_type` (`single_family`). ZIP-level
   medians differ ($42–$120) but geography is not promotable
   (multi-metro policy, `geo/promotion_policy.py`).

3. **Audit finding (not a feature).** The large majority of
   `general_materials` rows are purchases from two retail building-supply
   chains — i.e., this block is mostly *retail material runs*, not
   contracted repairs. ADR 0004 forbids vendor-derived model features
   without team sign-off, so this is recorded as an audit fact only.

## Recommended next step (data, not modeling)

Add an operator-entered **`purchase_channel`** scope field at intake
(`retail_materials` | `contracted_service` | `unknown`). It is known
before the estimate, splits the 478-row block on job semantics rather
than vendor identity, and fits the existing job-scope field plan
(`reports/job_scope_feature_dictionary.md`). If the team signs off under
ADR 0004, a one-time vendor-class backfill of the historical rows can
seed it; otherwise it accrues on new data only.

## Decision needed from reviewers

Approve or reject promoting `refined_service_category` (sub_category-based,
support-aware) into the baseline estimator path. Evidence above; no other
candidate in the repo currently meets the bar.
