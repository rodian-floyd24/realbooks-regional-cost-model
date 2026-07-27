# Empirical Synthetic Training Arms

Status: `RESEARCH_ONLY_NOT_PROMOTED`

Experiment: `empirical-synthetic-training-arms.v1`

## Scientific contract

- Target: positive billing-event cost, not a whole-project rehab total.
- Features: `service_category` and `sub_category` only.
- Model family: the incumbent hierarchical-median point architecture inside a
  common experimental split/calibration wrapper, with one real-selected
  pooling constant.
- Outer evaluation: 20 repeated property-held-out real splits.
- Calibration: the same property-disjoint real calibration partition for all
  arms in each fold.
- Synthetic generation: fold-local and fit only on real proper-training rows.
- Synthetic calibration rows: 0.
- Synthetic outer-test rows: 0.
- Geography cost effect: zero.
- Evidence tiers and pooling support: real point-fit counts only.
- The 100,000-row all-data synthetic artifact is not used because it was fit
  from the complete canonical table and would leak outer-test distribution
  information. Every fold creates a fresh synthetic sample.

| Arm | Training location data | Role |
|---|---|---|
| A | Real only | Canonical baseline |
| B | Synthetic only | Transfer diagnostic |
| C | Synthetic location pretraining, then real median fine-tuning with a 5-row prior | Initialization/prior diagnostic |
| D | Real plus synthetic at weight 0.05 | Low-weight augmentation |
| E | Real plus full-weight synthetic | Aggressive generator-dominated arm |

The median architecture has no gradient state. Arm C therefore transfers
synthetic cell locations as fixed pseudocount priors and then updates them with
real rows; this is the controlled median-model analogue of pretraining followed
by fine-tuning.

## Overall error across repeated splits

### MAE

| arm   |    mean |   std_across_splits |   median |     p10 |     p90 |
|:------|--------:|--------------------:|---------:|--------:|--------:|
| A     | 397.557 |             69.6544 |  408.724 | 325.101 | 477.42  |
| B     | 428.601 |             76.1148 |  446.397 | 348.968 | 494.024 |
| C     | 422.361 |             77.0822 |  433.417 | 345.067 | 489.745 |
| D     | 400.373 |             70.0078 |  414.173 | 334.087 | 478.598 |
| E     | 418.19  |             69.6752 |  432.988 | 345.892 | 487.858 |

### Median absolute error

| arm   |    mean |   std_across_splits |   median |     p10 |     p90 |
|:------|--------:|--------------------:|---------:|--------:|--------:|
| A     | 62.2547 |             13.9887 |  60.5825 | 50.0189 | 78.7622 |
| B     | 67.5827 |             11.9436 |  67.507  | 57.2953 | 80.2595 |
| C     | 62.4558 |             13.1775 |  60.8409 | 51.615  | 78.4849 |
| D     | 62.4247 |             14.0561 |  61.4087 | 47.5346 | 79.1283 |
| E     | 65.5746 |             11.6688 |  67.0502 | 56.6297 | 78.4209 |

### WAPE

| arm   |   mean |   std_across_splits |   median |    p10 |    p90 |
|:------|-------:|--------------------:|---------:|-------:|-------:|
| A     | 0.699  |              0.0502 |   0.6992 | 0.6389 | 0.7569 |
| B     | 0.752  |              0.0438 |   0.7496 | 0.7089 | 0.7945 |
| C     | 0.7407 |              0.0475 |   0.7395 | 0.6954 | 0.7767 |
| D     | 0.703  |              0.044  |   0.7063 | 0.654  | 0.7611 |
| E     | 0.7347 |              0.0344 |   0.7329 | 0.6891 | 0.7783 |

### Underestimation rate

| arm   |   mean |   std_across_splits |   median |    p10 |    p90 |
|:------|-------:|--------------------:|---------:|-------:|-------:|
| A     | 0.4612 |              0.095  |   0.4672 | 0.351  | 0.5735 |
| B     | 0.5131 |              0.0848 |   0.5055 | 0.4064 | 0.6089 |
| C     | 0.4776 |              0.088  |   0.4901 | 0.3851 | 0.5741 |
| D     | 0.4633 |              0.0945 |   0.4642 | 0.3687 | 0.5741 |
| E     | 0.5073 |              0.0781 |   0.5053 | 0.415  | 0.6008 |

## High-cost tails

P90 and P95 thresholds are computed from each outer real-training fold, never
from its test rows.

### P90 tail MAE

| arm   |    mean |   std_across_splits |   median |     p10 |     p90 |
|:------|--------:|--------------------:|---------:|--------:|--------:|
| A     | 2899.4  |            1038.61  |  2693.07 | 1840.06 | 3856.03 |
| B     | 3219.42 |             935.981 |  3022.53 | 2188.73 | 4346    |
| C     | 3207.35 |             971.885 |  2992.35 | 2101.53 | 4303.8  |
| D     | 2952.63 |            1024.25  |  2786.65 | 1916.43 | 3864.65 |
| E     | 3182.92 |             951.64  |  2896.83 | 2180.18 | 4256.5  |

### P95 tail MAE

| arm   |    mean |   std_across_splits |   median |     p10 |     p90 |
|:------|--------:|--------------------:|---------:|--------:|--------:|
| A     | 4369.4  |             1515.35 |  4232.3  | 3147.47 | 5049.47 |
| B     | 4752.9  |             1306.42 |  4549.45 | 3762.88 | 5224.43 |
| C     | 4764.28 |             1370.46 |  4572.01 | 3738.36 | 5220.88 |
| D     | 4451.46 |             1492.08 |  4340.47 | 3223.47 | 5041.14 |
| E     | 4711.59 |             1352.44 |  4544.87 | 3670.01 | 5208.28 |

### P90 tail underestimation rate

| arm   |   mean |   std_across_splits |   median |    p10 |   p90 |
|:------|-------:|--------------------:|---------:|-------:|------:|
| A     | 0.9282 |              0.1108 |   0.9686 | 0.785  |     1 |
| B     | 0.9952 |              0.0172 |   1      | 0.9979 |     1 |
| C     | 0.9834 |              0.0545 |   1      | 0.9894 |     1 |
| D     | 0.9532 |              0.0812 |   1      | 0.9059 |     1 |
| E     | 0.9931 |              0.0214 |   1      | 0.9936 |     1 |

### P95 tail underestimation rate

| arm   |   mean |   std_across_splits |   median |    p10 |   p90 |
|:------|-------:|--------------------:|---------:|-------:|------:|
| A     | 0.9833 |              0.0417 |        1 | 0.9082 |     1 |
| B     | 1      |              0      |        1 | 1      |     1 |
| C     | 1      |              0      |        1 | 1      |     1 |
| D     | 0.995  |              0.0224 |        1 | 1      |     1 |
| E     | 1      |              0      |        1 | 1      |     1 |

## Prediction intervals

Every arm uses signed log split-conformal residuals from the same real-only
calibration rows.

### Coverage

| arm   |   mean |   std_across_splits |   median |    p10 |    p90 |
|:------|-------:|--------------------:|---------:|-------:|-------:|
| A     | 0.9031 |              0.0392 |   0.9123 | 0.8553 | 0.943  |
| B     | 0.9035 |              0.0389 |   0.9057 | 0.8473 | 0.9544 |
| C     | 0.9023 |              0.038  |   0.9062 | 0.8479 | 0.9536 |
| D     | 0.8976 |              0.0465 |   0.9121 | 0.8244 | 0.943  |
| E     | 0.9036 |              0.0361 |   0.9077 | 0.8483 | 0.9421 |

### Mean width

| arm   |    mean |   std_across_splits |   median |     p10 |     p90 |
|:------|--------:|--------------------:|---------:|--------:|--------:|
| A     | 3240.07 |             2338.34 |  2483.09 | 1234.74 | 6348.81 |
| B     | 2652.88 |             1234.03 |  2273.38 | 1323.4  | 4233.74 |
| C     | 3009.1  |             2028.31 |  2289.84 | 1434.12 | 5032.37 |
| D     | 3080.98 |             2197.43 |  2409.07 | 1222.31 | 5948.07 |
| E     | 2536.13 |             1191.01 |  2231.66 | 1341.29 | 4260.87 |

## Paired differences from Arm A

Negative error deltas favor the candidate. Win rate is the fraction of
identical folds in which the candidate beats A; coverage wins mean closer to
the 90% target.

### MAE

| arm   |   mean_arm_minus_A |   median_arm_minus_A |   std_arm_minus_A |   win_rate_vs_A |
|:------|-------------------:|---------------------:|------------------:|----------------:|
| B     |            31.0435 |              22.3745 |           26.6289 |            0.15 |
| C     |            24.8037 |              19.7368 |           24.6946 |            0.15 |
| D     |             2.8158 |               1.1583 |            9.386  |            0.45 |
| E     |            20.6328 |              14.0054 |           26.1642 |            0.2  |

### P90 tail MAE

| arm   |   mean_arm_minus_A |   median_arm_minus_A |   std_arm_minus_A |   win_rate_vs_A |
|:------|-------------------:|---------------------:|------------------:|----------------:|
| B     |           320.026  |             262.091  |          265.629  |            0.1  |
| C     |           307.955  |             255.827  |          238.457  |            0.05 |
| D     |            53.2305 |              35.9171 |           75.2147 |            0.05 |
| E     |           283.522  |             239.491  |          224.092  |            0.1  |

### P90 tail underestimation rate

| arm   |   mean_arm_minus_A |   median_arm_minus_A |   std_arm_minus_A |   win_rate_vs_A |
|:------|-------------------:|---------------------:|------------------:|----------------:|
| B     |             0.067  |               0.0314 |            0.0987 |               0 |
| C     |             0.0553 |               0.0314 |            0.0736 |               0 |
| D     |             0.025  |               0      |            0.0577 |               0 |
| E     |             0.0649 |               0.0314 |            0.0927 |               0 |

### Interval coverage

| arm   |   mean_arm_minus_A |   median_arm_minus_A |   std_arm_minus_A |   win_rate_vs_A |
|:------|-------------------:|---------------------:|------------------:|----------------:|
| B     |             0.0004 |               0.0039 |            0.0148 |            0.35 |
| C     |            -0.0008 |               0      |            0.0139 |            0.35 |
| D     |            -0.0055 |               0      |            0.0212 |            0.15 |
| E     |             0.0005 |               0.0016 |            0.0143 |            0.5  |

## Research verdict

An arm is not retained when mean MAE, median absolute error, P90 tail MAE, or
P95 tail MAE fails to improve over A. This is a screening rule, not a
production promotion decision.

| arm   | research_verdict   | reason                                                                                                                                                     |
|:------|:-------------------|:-----------------------------------------------------------------------------------------------------------------------------------------------------------|
| B     | DO_NOT_PROMOTE     | MAE worsens; median absolute error worsens; P90 tail MAE worsens; P90 tail underestimation worsens; P95 tail MAE worsens; P95 tail underestimation worsens |
| C     | DO_NOT_PROMOTE     | MAE worsens; median absolute error worsens; P90 tail MAE worsens; P90 tail underestimation worsens; P95 tail MAE worsens; P95 tail underestimation worsens |
| D     | DO_NOT_PROMOTE     | MAE worsens; median absolute error worsens; P90 tail MAE worsens; P90 tail underestimation worsens; P95 tail MAE worsens; P95 tail underestimation worsens |
| E     | DO_NOT_PROMOTE     | MAE worsens; median absolute error worsens; P90 tail MAE worsens; P90 tail underestimation worsens; P95 tail MAE worsens; P95 tail underestimation worsens |

## Segmented results

### Mean MAE by service category

Sparse-category means are diagnostic; the private segment summary includes
fold count, mean fold support, and minimum fold support for interpretation.

| segment             |        A |        B |        C |        D |        E |
|:--------------------|---------:|---------:|---------:|---------:|---------:|
| contractor_labor    | 1717.37  | 1783.37  | 1774.85  | 1725.45  | 1776.16  |
| debris_removal      |  284.491 |  759.723 |  759.723 |  315.711 |  311.881 |
| electrical          |  948.655 |  792.67  |  792.67  |  955.577 |  722.865 |
| fees_permits        |  149.277 |  193.229 |  191.694 |  128.899 |  129.457 |
| fencing             |  214.32  |  214.32  |  214.32  |  214.32  |  214.32  |
| furnishings         | 1099.91  | 1100.82  | 1100.03  | 1100.01  | 1100.93  |
| hvac                |  460.892 |  498.985 |  486.085 |  460.109 |  485.826 |
| inspections         |  165.171 |  277.058 |  277.058 |  172.732 |  235.663 |
| landscaping         |   65.539 |   65.155 |   65.263 |   65.417 |   64.824 |
| materials           |  252.57  |  248.506 |  248.506 |  251.449 |  248.894 |
| pest_control        |   53.944 |  135.886 |   53.944 |   53.944 |  108.944 |
| plumbing            |  504.654 |  484.496 |  486.693 |  484.879 |  467.329 |
| pool_service        |   20     |   18.755 |   19.83  |   19.86  |   18.595 |
| repairs_maintenance |  369.223 |  389.708 |  381.504 |  375.704 |  386.645 |
| sealing             |  873.846 | 2601.04  | 2602.28  |  870.672 | 2333.97  |
| septic              | 1943.48  | 2439.07  | 2440.42  | 2041.51  | 2293.85  |
| utilities           |   65.767 |   65.86  |   65.564 |   65.803 |   65.349 |

### Mean MAE by fold-local real-support evidence tier

| segment                      |        A |        B |        C |        D |        E |
|:-----------------------------|---------:|---------:|---------:|---------:|---------:|
| global_fallback              | 1104.63  | 1101.87  | 1104.3   | 1103.24  | 1101.97  |
| parent_category_fallback     |  237.245 |  283.06  |  248.734 |  241.775 |  267.573 |
| partially_pooled_subcategory |  941.529 | 1098.61  | 1078.63  |  952.941 | 1039.18  |
| supported_subcategory        |  273.669 |  272.609 |  273.234 |  272.991 |  272.52  |

### Mean interval coverage by evidence tier

| segment                      |     A |     B |     C |     D |     E |
|:-----------------------------|------:|------:|------:|------:|------:|
| global_fallback              | 0.654 | 0.677 | 0.677 | 0.654 | 0.664 |
| parent_category_fallback     | 0.934 | 0.965 | 0.96  | 0.936 | 0.95  |
| partially_pooled_subcategory | 0.814 | 0.784 | 0.775 | 0.814 | 0.792 |
| supported_subcategory        | 0.922 | 0.926 | 0.926 | 0.914 | 0.926 |

`global_fallback` rows above are latent scientific diagnostics. Production
serving still returns `ABSTAIN_INSUFFICIENT_EVIDENCE` with no validated point
or interval for that tier.

### Mean MAE by training-threshold job-size stratum

| segment        |        A |        B |        C |        D |        E |
|:---------------|---------:|---------:|---------:|---------:|---------:|
| high_top_10pct | 2899.39  | 3219.42  | 3207.35  | 2952.63  | 3182.92  |
| lower_50pct    |   67.734 |   57.769 |   59.355 |   64.762 |   53.627 |
| middle_40pct   |  293.997 |  309.053 |  295.249 |  291.274 |  297.855 |

### Mean interval coverage by job-size stratum

| segment        |     A |     B |     C |     D |     E |
|:---------------|------:|------:|------:|------:|------:|
| high_top_10pct | 0.676 | 0.586 | 0.578 | 0.661 | 0.602 |
| lower_50pct    | 0.913 | 0.92  | 0.916 | 0.903 | 0.92  |
| middle_40pct   | 0.939 | 0.953 | 0.954 | 0.942 | 0.95  |

The private aggregate CSV contains every requested error, tail, and interval
metric plus across-split standard deviations for every service category,
evidence tier, and job-size stratum:
`outputs/synthetic/training_arms/segment_summary.csv`.

## Interpretation boundary

This experiment may reject or support synthetic transfer for further research.
It does not authorize production replacement. Any candidate still needs the
existing governed hard-split protocol, tail/calibration non-regression,
offline-to-service equivalence, a new artifact, and an explicit human
promotion decision. The frozen pilot is unchanged.
