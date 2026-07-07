# Synthetic Data Verification Report (group review)

Dataset: `data/synthetic/synthetic_transactions_v2.csv` (1,648 transactions, 3,499 lines) · Status: **ALL CHECKS PASS**

Reviewers: Aaron Weikle, Michael Ehmke, Raymond Odian-floyd. Rows stay `verification_status=pending` until sign-off; only then may they enter training **arms** (never production ground truth — ADR 0010).

| Check | Result | Detail |
|---|---|---|
| Epistemic labels on every row | PASS | pydantic-enforced |
| Amounts within [0.20x, 5.00x] of extrapolated central cost | PASS | observed ratio range [0.37, 3.32] |
| No negative or zero costs | PASS |  |
| Receipt lines reconcile exactly to transaction amounts | PASS | 1648 transactions checked |
| No receipt-evidence columns present | PASS | forbidden set: ['expense_report_verified', 'report_id', 'source_file', 'source_report_ids'] |
| Leakage: no synthetic FL amount clones a real record | PASS | min distance-to-closest-real $0.01, median $1.62, exact matches 0 |

## Rows by generation tier

| generation_tier            |   rows |   metros |   categories |   median_amount |
|:---------------------------|-------:|---------:|-------------:|----------------:|
| gap_fill_florida           |    360 |        5 |            9 |         2081.89 |
| national_scenario_coverage |   1288 |       46 |            7 |         2413.73 |

## Amounts by category

| service_category     |   count |   median |     min |      max |
|:---------------------|--------:|---------:|--------:|---------:|
| appliances_fixtures  |      40 |   569.92 |  209.34 |  1061.79 |
| bathroom             |     224 |  3784.06 | 1307.1  | 13940.5  |
| cabinets_countertops |      40 |  4985.2  | 2471.65 |  9687.36 |
| electrical           |     224 |  1413.5  |  479.93 |  4450.97 |
| flooring             |     184 |  2702.66 | 1180.09 |  6606.69 |
| hvac                 |     184 |  3211.3  | 1357.4  |  8584.47 |
| kitchen              |     224 |  4934.08 | 2081.54 | 12216.5  |
| plumbing             |     184 |  1089.36 |  392.95 |  3537.42 |
| roofing              |     224 |  1279.04 |  473.49 |  3883.99 |
| septic_sewer         |      40 |  4310.58 | 2539.97 |  7692.68 |
| water_heater         |      40 |  1883.06 | 1135.03 |  3530.83 |
| windows_doors        |      40 |  1198.99 |  482.67 |  2435.18 |

