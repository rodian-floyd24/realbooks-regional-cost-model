# k / Min-Support Sensitivity Analysis — Summary

_Auditable MVP · directional estimates · provisional zones · engineering prior sweep · nothing here is validated or promoted._

## Key question

Does geography become materially useful only under fragile parameter settings,
or is the conclusion stable across credibility priors k ∈ [10, 25, 50]
and uniform min-support thresholds ∈ [5, 10, 25]?

## Conclusion

**STABLE** — STABLE NEGATIVE: under all 9 k/min-support settings, neither the geographic fallback nor the credibility-weighted model beats the service-category baseline (bootstrap 95% CI never sits above zero). Geography's weakness is not an artifact of one parameter choice; the conservative baseline stands.

## Scope note: uniform vs per-level thresholds

This sweep varies a **uniform** min-support inside the additive evaluation
framework. The canonical resolver keeps its own **per-level** thresholds
(zip=10, nearest_zip=10, zone=15, county=20, cbsa=25, state=30); those defaults were **not** modified by this analysis, and the
resolver/demo behavior is unchanged.

## MAE and coverage by setting

(30 repeated splits per setting, test size 20%, seed 42;
`credibility_beats_baseline` requires the bootstrap 95% CI of the paired improvement to sit above zero.)

| k | min_support | n_rows_evaluated | mae_category_baseline | mae_geographic_fallback | mae_credibility_weighted | credibility_mae_improvement_vs_baseline | credibility_ci_low | credibility_ci_high | geo_coverage_pct | avg_credibility_weight | credibility_beats_baseline | geography_beats_baseline |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 5 | 6990 | 447.20 | 454.25 | 449.46 | -2.26 | -4.71 | 0.29 | 98.28 | 0.81 | False | False |
| 10 | 10 | 6990 | 447.20 | 450.26 | 448.55 | -1.35 | -3.86 | 1.49 | 96.14 | 0.82 | False | False |
| 10 | 25 | 6990 | 447.20 | 448.64 | 447.66 | -0.47 | -3.04 | 2.02 | 90.13 | 0.81 | False | False |
| 25 | 5 | 6990 | 447.20 | 454.25 | 447.93 | -0.73 | -2.61 | 1.34 | 98.28 | 0.68 | False | False |
| 25 | 10 | 6990 | 447.20 | 450.26 | 447.67 | -0.47 | -2.49 | 1.80 | 96.14 | 0.70 | False | False |
| 25 | 25 | 6990 | 447.20 | 448.64 | 447.16 | 0.04 | -2.03 | 2.02 | 90.13 | 0.71 | False | False |
| 50 | 5 | 6990 | 447.20 | 454.25 | 447.21 | -0.01 | -1.39 | 1.50 | 98.28 | 0.56 | False | False |
| 50 | 10 | 6990 | 447.20 | 450.26 | 447.19 | 0.01 | -1.51 | 1.61 | 96.14 | 0.57 | False | False |
| 50 | 25 | 6990 | 447.20 | 448.64 | 446.90 | 0.30 | -1.26 | 1.84 | 90.13 | 0.59 | False | False |

## Fallback-tier distribution by setting (% of evaluated rows)

| k | min_support | service_category | service_category_county | service_category_state | service_category_zip | service_category_zone |
| --- | --- | --- | --- | --- | --- | --- |
| 10.00 | 5.00 | 1.72 | 2.32 | 0.20 | 94.82 | 0.94 |
| 10.00 | 10.00 | 3.86 | 2.73 | 1.34 | 87.63 | 4.43 |
| 10.00 | 25.00 | 9.87 | 6.29 | 0.00 | 80.31 | 3.52 |
| 25.00 | 5.00 | 1.72 | 2.32 | 0.20 | 94.82 | 0.94 |
| 25.00 | 10.00 | 3.86 | 2.73 | 1.34 | 87.63 | 4.43 |
| 25.00 | 25.00 | 9.87 | 6.29 | 0.00 | 80.31 | 3.52 |
| 50.00 | 5.00 | 1.72 | 2.32 | 0.20 | 94.82 | 0.94 |
| 50.00 | 10.00 | 3.86 | 2.73 | 1.34 | 87.63 | 4.43 |
| 50.00 | 25.00 | 9.87 | 6.29 | 0.00 | 80.31 | 3.52 |

## Credibility-label distribution by setting (% of evaluated rows)

| k | min_support | high | low | medium | none |
| --- | --- | --- | --- | --- | --- |
| 10.00 | 5.00 | 81.06 | 0.92 | 16.31 | 1.72 |
| 10.00 | 10.00 | 83.06 | 0.00 | 13.08 | 3.86 |
| 10.00 | 25.00 | 90.13 | 0.00 | 0.00 | 9.87 |
| 25.00 | 5.00 | 64.68 | 11.55 | 22.06 | 1.72 |
| 25.00 | 10.00 | 66.68 | 5.72 | 23.73 | 3.86 |
| 25.00 | 25.00 | 73.75 | 0.00 | 16.38 | 9.87 |
| 50.00 | 5.00 | 48.71 | 17.91 | 31.66 | 1.72 |
| 50.00 | 10.00 | 50.24 | 13.76 | 32.13 | 3.86 |
| 50.00 | 25.00 | 55.49 | 0.69 | 33.95 | 9.87 |

## Guardrails

- No setting promotes Candidate C or any candidate pricing zone; statuses
  stronger than 'provisional/experimental' do not appear in this analysis.
- Resolver fallback order and per-level thresholds are unchanged.
- Provider/listing geography and administrative crosswalk checks remain non-pricing.

Warnings: k=10,min_support=10: 1 small service categories never appear in the test set (test fraction rounds to zero); they are kept in train only.; k=10,min_support=25: 1 small service categories never appear in the test set (test fraction rounds to zero); they are kept in train only.; k=10,min_support=5: 1 small service categories never appear in the test set (test fraction rounds to zero); they are kept in train only.; k=25,min_support=10: 1 small service categories never appear in the test set (test fraction rounds to zero); they are kept in train only.; k=25,min_support=25: 1 small service categories never appear in the test set (test fraction rounds to zero); they are kept in train only.; k=25,min_support=5: 1 small service categories never appear in the test set (test fraction rounds to zero); they are kept in train only.; k=50,min_support=10: 1 small service categories never appear in the test set (test fraction rounds to zero); they are kept in train only.; k=50,min_support=25: 1 small service categories never appear in the test set (test fraction rounds to zero); they are kept in train only.; k=50,min_support=5: 1 small service categories never appear in the test set (test fraction rounds to zero); they are kept in train only.

---

_Run command:_ `python scripts/evaluate_support_sensitivity.py --transactions data/processed/k5_2023_historical_transactions_cleaned.csv --k-values 10 25 50 --min-support-values 5 10 25 --splits 30 --random-seed 42`
