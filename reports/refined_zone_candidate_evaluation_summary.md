# ZIP -> Zone Vocabulary Candidate Evaluation — Summary

_Auditable MVP · out-of-sample validation · directional estimates · provisional zones · engineering prior (k=25) · no zone is validated here._

## Purpose

Before converging the two existing ZIP -> zone vocabularies, this study measures
whether **any** candidate vocabulary reduces out-of-sample rehab-cost prediction
error versus the conservative **service-category median baseline**, using
100 repeated 80/20 splits
(seed 42). MAE is primary (costs are right-skewed). No existing zone
mapping, estimator, resolver, or demo was changed.

## Candidates compared

- **A_provisional_four_zone** — existing provisional four-zone set (`assign_zip_to_initial_zone`).
- **B_static_coarse** — existing coarse static vocabulary (`assign_regional_cost_zone`).
- **C_revised_market** — revised human-designed market zones (experimental; real ZIPs only).
- **D_diagnostic_clusters** — diagnostic clusters (experimental, non-canonical) — included.

Each candidate is evaluated with two geographic models against the shared
service-category baseline: `zone_fallback_median` (category+zone grouped median with
fallback) and `credibility_weighted_zone` (credibility-weighted blend, `w=n/(n+25)`).

## Candidate comparison (credibility-weighted zone model, pooled)

| candidate | credibility_mae | baseline_mae | improvement_pct | pct_rows_improved | pct_splits_improved | ci_low | ci_high | overall_status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A_provisional_four_zone | 408.33 | 408.76 | 0.11 | 34.97 | 61.00 | -0.70 | 1.62 | provisional |
| B_static_coarse | 406.38 | 408.76 | 0.58 | 34.32 | 68.00 | 0.95 | 3.60 | provisional |
| C_revised_market | 408.29 | 408.76 | 0.12 | 38.29 | 60.00 | -0.89 | 1.82 | provisional |
| D_diagnostic_clusters | 410.38 | 408.76 | -0.39 | 38.76 | 46.00 | -2.51 | -0.63 | underperforms_baseline |

## Key questions

1. **Best candidate overall?** **B_static_coarse** (lowest credibility-weighted MAE $406.38 vs baseline $408.76).
2. **Beat the baseline by >=5%?** No candidate beat the service-category baseline by >=5%.
3. **Improved in >=70% of splits?** No candidate improved in >=70% of repeated splits.
4. **Bootstrap 95% CI above zero?** Yes: B_static_coarse
5. **Zones/categories with enough support (avg training support >= 25)?** A_provisional_four_zone/SRQ_VENICE_OSPREY_NOKOMIS (avg support 127), A_provisional_four_zone/SRQ_CENTRAL_LWR_ADJACENT (avg support 92), B_static_coarse/SARASOTA_COUNTY_GENERAL (avg support 133), B_static_coarse/MANATEE_SOUTH (avg support 66), B_static_coarse/SRQ_CENTRAL_LWR_ADJACENT (avg support 28), C_revised_market/C_VENICE (avg support 115), C_revised_market/C_LAKEWOOD_RANCH_ADJACENT (avg support 66), C_revised_market/C_CENTRAL_SARASOTA (avg support 28), D_diagnostic_clusters/DIAG_CLUSTER_1 (avg support 115), D_diagnostic_clusters/DIAG_CLUSTER_2 (avg support 73), D_diagnostic_clusters/DIAG_CLUSTER_0 (avg support 26)
6. **Too sparse?** A_provisional_four_zone/SRQ_NORTH_PORT_ENGLEWOOD_SOUTH, A_provisional_four_zone/UNZONED, B_static_coarse/FL_GENERAL, C_revised_market/C_OSPREY_NOKOMIS, C_revised_market/C_ENGLEWOOD, C_revised_market/C_CHARLOTTE_PORT_CHARLOTTE
7. **Promote any vocabulary?** No. No candidate meets the conservative promotion criteria; all remain provisional.
8. **Keep ADR 0002 as Option A?** ADR 0002 should remain **Option A (keep both vocabularies, document)** for now — convergence is not statistically justified.

## Conservative recommendation

No. No candidate meets the conservative promotion criteria; all remain provisional.

ADR 0002 should remain **Option A (keep both vocabularies, document)** for now — convergence is not statistically justified.
- Candidate D (diagnostic clusters) is **experimental**: clusters are defined on the full input as a fixed diagnostic vocabulary (mild optimism), are never canonical, and never touch the demo.

## Validation statuses used

`provisional`, `statistically_promising_pending_review`, `insufficient_support`,
`underperforms_baseline`. No status of *validated* is ever emitted automatically;
promotion to validated requires human review (documented separately).

## Limitations

- Single market (Sarasota/Manatee/Charlotte) and a single year (K5 2023); 7 ZIPs in the data.
- ZIP x category cells are sparse; medians are stable but thin, so geographic lift is hard to detect.
- Credibility `k=25` is an **engineering prior**, not a learned actuarial parameter.
- This compares prediction error only; it is not a causal cost-driver analysis and promotes no zone.

---

_Run command:_ `python scripts/evaluate_category_refinement.py --splits 100 --test-size 0.2 --random-seed 42 --k 25 (refined categories)`
