# Grouped Validation (Property / Vendor / Time / ZIP Held-Out)

_Status: additive evaluation layer. No estimator, resolver, zone mapping, or
demo behavior changes. Candidate pricing zones remain experimental._

## Why grouped validation is more honest than random splits

A random 80/20 split answers: "given that I've already seen most of this
property's and this vendor's transactions, how well do I predict the rest?"
That is almost never the production question. K5 2023 has 28 properties and 93
vendors across 1,169 rows — a random split virtually guarantees that every
test row shares a property and vendor with training rows, so the model is
partially graded on memorized entity-specific patterns (a vendor's price
level, a property's renovation style). The result is **optimistic**.

Grouped validation holds out whole entities:

| mode | held out | production question it answers |
| --- | --- | --- |
| `property_held_out` | entire properties (grouped K-fold) | "a property we've never worked on" |
| `vendor_held_out` | entire vendors (grouped K-fold) | "a contractor we've never paid" |
| `time_held_out` | the most recent period (train strictly earlier) | "next quarter's costs from this year's data" |
| `zip_held_out` | entire ZIPs (grouped K-fold) | "a ZIP with no history" — the truest test of geographic value |
| `random_80_20` | random rows (kept for comparison) | baseline for measuring the optimism gap |

The **optimism gap** (grouped-mode MAE minus random-split MAE) is reported
explicitly. A large positive gap means random splits were flattering the model.

Note that `zip_held_out` is intentionally adversarial for geography: a
ZIP-level estimator cannot know an unseen ZIP, so it must fall back gracefully.
Geography earning its keep means beating the category baseline under the
*other* grouped modes, where its information is at least available.

## Models compared (fit on the training fold only)

- `global_median` — sanity floor.
- `service_category_median` — the conservative production baseline.
- `service_subcategory_median` — additive taxonomy layer: median per
  (category, subcategory), falling back to the category median when the
  subcategory is missing or unseen. Coverage is reported.
- `geographic_fallback_median` — evaluation mirror of the resolver's tiered
  fallback (zip → zone → county → cbsa → state), reused from
  `evaluation/statistical_validation.py` without touching the resolver.
- `credibility_weighted_geographic` — **experimental**: blends the local
  geography median with the category baseline via `w = n/(n+k)`.

## Metrics

- **MAE** (primary), **RMSE** (secondary), **median absolute error**.
- **MAPE only where it is safe**: rows with actual cost ≥ $1; the number of
  qualifying rows is reported alongside (`mape_rows_used`).
- **Coverage**: share of rows where the subcategory model actually used a
  subcategory cell, and share where geography (any tier) was selected.
- **Row accounting**: rows evaluated and rows dropped (missing cost/category;
  missing group/date fields per mode) are reported, never silently discarded.

## Leakage guarantees (tested)

`tests/test_grouped_validation.py` asserts that:

- no property appears in both train and test of a property fold,
- no vendor appears in both train and test of a vendor fold,
- the latest training date is strictly earlier than the earliest test date,
- results are deterministic for a fixed seed.

The splitters themselves raise on violation (`assert_group_disjoint`), so a
leaky split is an error, not a silent bias.

## Running it

```bash
python scripts/evaluate_grouped_validation.py
# writes reports/grouped_validation_summary.md + CSVs
```

The summary also contains the **taxonomy-vs-geography** comparison per
category (does subcategory refinement reduce error more than geography?) and
the under-supported ZIP × category cells that need more data.

## Promotion policy unchanged

Even a model that wins under grouped validation is **not** thereby validated:
zone promotion still requires the evidence-gated workflow
(`docs/methodology/candidate_zone_promotion_workflow.md`) plus human review. Geography
remains provisional until it beats the baselines **under grouped validation**,
repeatedly, with support — not merely under random splits.
