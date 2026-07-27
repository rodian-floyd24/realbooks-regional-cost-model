# Low-capacity point-model challengers

## Category-specific hierarchical shrinkage

The challenger keeps the same transparent subcategory → category fallback
path, selects every category strength inside training folds, requires at least
50 rows and
5 properties, and retains the global
strength otherwise.

| split                      | model                            |    n |     mae |   median_absolute_error |   underestimation_rate |   high_cost_tail_mae |   mae_delta_vs_incumbent |
|:---------------------------|:---------------------------------|-----:|--------:|------------------------:|-----------------------:|---------------------:|-------------------------:|
| property_held_out          | single_k_partial_pool            | 1202 | 411.924 |                 69.7085 |                 0.4326 |             2290     |                   0      |
| property_held_out          | category_specific_k_partial_pool | 1202 | 415.368 |                 69.4281 |                 0.4409 |             2328.14  |                   3.4448 |
| zip_held_out_diagnostic    | single_k_partial_pool            | 1202 | 423.403 |                 69.8889 |                 0.4884 |             2455.19  |                   0      |
| zip_held_out_diagnostic    | category_specific_k_partial_pool | 1202 | 426.441 |                 69.024  |                 0.5042 |             2468.8   |                   3.038  |
| future_time                | single_k_partial_pool            |  239 | 385.605 |                 60      |                 0.3096 |             2745.53  |                   0      |
| future_time                | category_specific_k_partial_pool |  239 | 381.979 |                 60      |                 0.3096 |             2714.87  |                  -3.6262 |
| source_held_out_diagnostic | single_k_partial_pool            |   33 | 156.065 |                102.29   |                 0.3939 |              552.185 |                   0      |
| source_held_out_diagnostic | category_specific_k_partial_pool |   33 | 156.065 |                102.29   |                 0.3939 |              552.185 |                   0      |

Interpretation: negative `mae_delta_vs_incumbent` favors the challenger.
Source-held-out values are diagnostic because the 33-row promoted receipt
cohort is severely imbalanced against 1,169 historical rows.

## External ridge, PCR, PLS, and explicit mechanism models

Not run on the billing book. No populated canonical historical-as-of
bitemporal mechanism matrix is available at 2023 request timestamps. Running
these models would require future-vintage OEWS/Zillow fields or unsupported
neutral imputation. The leakage-safe nested grouped implementations are
available for a future eligible matrix, but are marked research-only and
cannot be loaded by production serving.
