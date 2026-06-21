# Holdout Re-run On The Reconciled Canonical Dataset

K5 base rows: 1169. Confirmed-new expense transactions added: 77 (77 with resolved ZIPs, ZHVI-eligible). Canonical: 1246. Expense rows that exactly match existing K5 transactions are NOT re-added here (deduplicated via the reconciliation ledger), so no economic event is double-counted.

## Promotion (credible_improvement) — K5-only vs canonical

| scheme   | arm      |   mae_k5 |   mae_comb | credible_improvement_k5   | credible_improvement_comb   |
|:---------|:---------|---------:|-----------:|:--------------------------|:----------------------------|
| property | baseline |   445.97 |     426.2  | False                     | False                       |
| property | bls      |   445.95 |     426.18 | False                     | False                       |
| property | zhvi     |   502.12 |     464.58 | False                     | False                       |
| property | bls_zhvi |   502.11 |     464.69 | False                     | False                       |
| vendor   | baseline |   470.41 |     469.78 | False                     | False                       |
| vendor   | bls      |   470.4  |     469.77 | False                     | False                       |
| vendor   | zhvi     |   598.75 |     603.7  | False                     | False                       |
| vendor   | bls_zhvi |   598.84 |     603.61 | False                     | False                       |
| time     | baseline |   442.5  |     433.75 | False                     | False                       |
| time     | bls      |   442.49 |     433.76 | False                     | False                       |
| time     | zhvi     |   540.88 |     511.17 | False                     | False                       |
| time     | bls_zhvi |   541.16 |     511.6  | False                     | False                       |

**Promotion-decision changes: NONE.**

Adding the confirmed-new observed transactions does not promote any external feature under property-, vendor-, or time-held-out validation. The RSMeans/Xactware gate therefore remains closed. The trade-category ablation (`external_feature_ablation`, on `modeling_dataset.csv`) is unaffected: the expense rows are accounting categories (materials-heavy), not trades, so they are not added there.
