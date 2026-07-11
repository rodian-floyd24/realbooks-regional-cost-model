# MVP Release Checklist

Use this checklist before sharing or demoing the RealBooks regional rehab-cost MVP.

## Tests

- [ ] Run `pytest -q`.
- [ ] Confirm estimator payload tests cover `predicted_cost`, `source_mix`, `credibility_score`, `credibility_label`, location fields, warnings, and JSON serialization.
- [ ] Confirm `estimated_cost` remains only a Python compatibility property and is not emitted by public `to_dict()` payloads.

## Compile Validation

- [ ] Run `python -m compileall src tests scripts`.
- [ ] Confirm scripts compile from the repository root.

## Data Hygiene

- [ ] Confirm root-level `*.xlsx`, `*.xls`, `*.xlsm`, `*.csv`, and `*.pdf` files are ignored.
- [ ] Confirm raw private data is kept in `data/raw/`.
- [ ] Confirm processed generated outputs are kept in `data/processed/` or `reports/`.
- [ ] Confirm private/raw transaction files are not staged or committed.
- [ ] Confirm `data/reference/*_template.csv` files contain no private client/user data before staging.

## Audit CLI

- [ ] Run `python scripts/audit_transactions.py --help`.
- [ ] Run the audit CLI with explicit `--current`, `--output`, and `--summary-output` paths.
- [ ] Confirm missing inputs fail with a clear message.
- [ ] Confirm workbook inputs fail with a clear CSV-only message.
- [ ] Confirm `--historical` compares current and historical CSV exports.
- [ ] Confirm historical comparison reports schema drift, row-count delta, matching strategy, new/removed/changed record counts, warnings, and limitations.

## Prediction Payload Contract

- [ ] Confirm public JSON uses `predicted_cost`, not `estimated_cost`.
- [ ] Confirm payloads include `item_category`, `zip_code`, `county`, `state`, `regional_cost_zone`, `observation_count`, `support_count`, `credibility_score`, `credibility_label`, `source_mix`, `fallback_level_used`, `fallback_path`, `warnings`, and `limitations` where applicable.
- [ ] Confirm K5 and grouped estimators emit aligned public fields.
- [ ] Confirm CLI JSON output uses the same public payload.

## Geographic Validation

- [ ] Run `python scripts/validate_geographic_pricing_resolution.py`.
- [ ] Run `python scripts/validate_k5_geo_zones.py`.
- [ ] Confirm validation reports compare service-category baseline, ZIP, zone, county, CBSA, nearest-ZIP inheritance, and credibility-weighted hierarchy where data supports them.
- [ ] Confirm reports include support counts, fallback/warning behavior, and the provisional nature of geographic methods.

## Known Limitations

- Geographic zones remain provisional candidate pricing geographies.
- Dynamic clustering is not yet the primary estimator.
- Provider/listing geography is support-only and must not directly set prices.
- Pricing accuracy depends on available transaction support.
- The MVP is not a contractor quote, production ML model, or customer-facing pricing engine.
- Private/raw transaction files must not be committed.

## Intentional Deferrals

- Georgia/Texas market expansion requires approved market-specific reference data.
- Full production service scaffolding, model registry, scheduled retraining, and paid infrastructure remain out of scope.
- Live transaction learning and personalization require more validated data and product review.
