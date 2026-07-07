# Synthetic Data Verification Report (group review)

Dataset: `data/synthetic/synthetic_transactions_v2.csv` (1,648 transactions, 3,499 lines) · Status: **ALL CHECKS PASS**

Reviewers: Aaron Weikle, Michael Ehmke, Raymond Odian-floyd. Rows stay `verification_status=pending` until sign-off; only then may they enter training **arms** (never production ground truth — ADR 0010).

| Check | Result | Detail |
|---|---|---|
| Epistemic labels on every row | PASS | pydantic-enforced |
| Amounts within category-specific ratio bounds | PASS | 0 violations; per-category ranges in table below |
| Hard outer rail [0.20x, 5.00x] | PASS | observed ratio range [0.37, 3.00] |
| No negative or zero costs | PASS |  |
| Receipt lines reconcile exactly to transaction amounts | PASS | 1648 transactions checked |
| No receipt-evidence columns present | PASS | forbidden set: ['expense_report_verified', 'report_id', 'source_file', 'source_report_ids'] |
| Synthetic amounts rounded away from receipt-style cents (whole dollars) | PASS | real rows with nonzero cents: 97% |
| No exact (category, state, amount) clones of real records | PASS | no (category, state) overlap exists between synthetic and real rows — the gap plan only generates where real support < 50, so clone risk is structurally zero |
| Memorization: close-to-real rate does not exceed 3x chance rate | PASS | vacuously true: zero shared (category, state) strata (see clone check); this check activates automatically if the gap plan ever overlaps real cells |

Note on the memorization check: raw nearest-neighbor distance is not a pass/fail signal — with ~280 real rows per category, chance collisions dominate. Only closeness in excess of the seeded uniform chance baseline indicates memorization. Real rows currently expose only (category, state, amount); the feature set widens when receipt-derived scope fields land.

## Category ratio bounds vs observed

| service_category     |   bound_lo |   min |   max |   bound_hi |
|:---------------------|-----------:|------:|------:|-----------:|
| appliances_fixtures  |       0.4  |  0.42 |  2.12 |        2.5 |
| bathroom             |       0.35 |  0.42 |  3    |        3   |
| cabinets_countertops |       0.4  |  0.6  |  2.34 |        2.5 |
| electrical           |       0.3  |  0.37 |  2.53 |        4   |
| flooring             |       0.4  |  0.43 |  2.35 |        2.5 |
| hvac                 |       0.3  |  0.48 |  2.6  |        3.5 |
| kitchen              |       0.35 |  0.45 |  2.81 |        3   |
| plumbing             |       0.3  |  0.44 |  2.79 |        4   |
| roofing              |       0.3  |  0.4  |  2.57 |        3.5 |
| septic_sewer         |       0.3  |  0.61 |  1.86 |        4   |
| water_heater         |       0.35 |  0.67 |  2.07 |        3   |
| windows_doors        |       0.4  |  0.4  |  2.04 |        2.5 |

## Rows by generation tier

| generation_tier            |   rows |   metros |   categories |   median_amount |
|:---------------------------|-------:|---------:|-------------:|----------------:|
| gap_fill_florida           |    360 |        5 |            9 |            2082 |
| national_scenario_coverage |   1288 |       46 |            7 |            2409 |

## Amounts by category

| service_category     |   count |   median |   min |   max |
|:---------------------|--------:|---------:|------:|------:|
| appliances_fixtures  |      40 |    570   |   209 |  1062 |
| bathroom             |     224 |   3784   |  1307 | 12600 |
| cabinets_countertops |      40 |   4985.5 |  2472 |  9687 |
| electrical           |     224 |   1413.5 |   480 |  4451 |
| flooring             |     184 |   2702.5 |  1180 |  6607 |
| hvac                 |     184 |   3211.5 |  1357 |  8584 |
| kitchen              |     224 |   4934   |  2082 | 12216 |
| plumbing             |     184 |   1089   |   393 |  3537 |
| roofing              |     224 |   1279.5 |   473 |  3884 |
| septic_sewer         |      40 |   4310.5 |  2540 |  7693 |
| water_heater         |      40 |   1883   |  1135 |  3531 |
| windows_doors        |      40 |   1199   |   483 |  2435 |

