# Temporal Normalization

The canonical dataset is multi-year (2022–2023). Reconciliation deliberately
preserves **nominal** amounts (and both receipt and posting dates); comparing a
$100 charge from early 2022 with one from late 2023 without adjustment conflates
~6% of CPI drift with real cost differences. `realbooks_cost_model.temporal`
deflates nominal amounts to a common base period at the modeling layer:

```
real_amount = nominal × index[base_period] / index[period_of_transaction]
```

## Index

The default deflator is **BLS CPI-U** (series `CUUR0000SA0`, U.S. city average,
all items, not seasonally adjusted), stored monthly in
[`data/reference/price_index_monthly.csv`](../data/reference/price_index_monthly.csv)
with full provenance and an approved entry in the external-data manifest. It is a
**deflator only** — `eligible_for_training_truth=False`,
`eligible_for_geo_validation=False`; it never enters the model as truth or as a
geographic feature.

Regenerate or extend the series from BLS (keyless works for short ranges; set
`BLS_API_KEY` for longer histories):

```bash
python scripts/collect_price_index.py
```

## Using it

`PriceIndex.deflate_frame(df)` returns a deflated copy plus coverage stats, adding
`nominal_amount` and `price_index_period` so every adjustment is auditable. Rows
whose period is **not covered** by the index are left nominal and counted, never
silently dropped. The base period defaults to the most recent month in the index
(express everything in latest dollars); pass `base_period="YYYY-MM"` to override.

The estimator consumes it as an opt-in:

```python
from realbooks_cost_model.estimation.build import build_estimator_from_canonical
estimator = build_estimator_from_canonical(normalize_temporal=True)  # base = latest month
```

With `normalize_temporal=True`, amounts are deflated to constant base-period
dollars before the estimator is fit, so multi-year cohorts are comparable. It is
opt-in and composes with `refine_categories`; the default estimator still fits on
nominal amounts so existing behavior is unaffected.

On the current canonical dataset (1,202 rows, 100% index coverage) this moves the
total from a nominal **$706,915** to **$712,872** in constant 2023-12 dollars.
