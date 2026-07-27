# PCA and source-confounding readiness audit

Status: `BLOCKED_NO_HISTORICAL_AS_OF_MATRIX`.

| feature_family           | candidate_file                                               |   billing_row_coverage | reference_period   | release_date_field   | historical_as_of_2023   | training_eligible   | reason                                                                  |
|:-------------------------|:-------------------------------------------------------------|-----------------------:|:-------------------|:---------------------|:------------------------|:--------------------|:------------------------------------------------------------------------|
| OEWS labor level         | data/external/bls_oews_fl_construction_wages_by_metro.csv    |                      0 | 2025               | False                | False                   | False               | 2025 values collected in 2026 postdate all 2023 requests                |
| Zillow ZHVI              | data/external/zillow_zhvi_fl_by_zip.csv                      |                      0 | 2023/2026 mixture  | False                | False                   | False               | 2026 collection/latest values and no request-time release lineage       |
| BLS PPI materials        | data/external/bls_ppi_construction_materials_provisional.csv |                      0 | annual 2019-2025   | False                | False                   | False               | annual national series retrieved in 2026; no row-level as-of artifact   |
| permit activity/friction | data/external/florida_multi_metro/*.csv                      |                      0 | mixed              | False                | False                   | False               | benchmark/context lane not joined through canonical bitemporal contract |

PCA, source classification, PCR, PLS, ridge, and explicit mechanism models
were **not run** on the billing book. A component plot from future-vintage or
mostly missing predictors would visualize ingestion provenance, not
request-time geographic cost information. Missing external observations
remain missing; no value was converted to a neutral `1.0`.

The research-only implementation enforces fold-fitted imputation,
missingness indicators, scaling, PCA/PLS, limited component grids, and
property-grouped nested selection. It becomes eligible only after ADR 0015
historical-as-of artifacts populate enough properties and dates.

Method caution:
[scikit-learn's PCR versus PLS example](https://scikit-learn.org/stable/auto_examples/cross_decomposition/plot_pcr_vs_pls.html)
shows why unsupervised PCA can discard a low-variance predictive direction
while target-informed PLS carries greater overfitting risk.
