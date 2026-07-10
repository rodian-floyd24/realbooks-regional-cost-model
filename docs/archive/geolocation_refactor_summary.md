# Geolocation Refactor Summary

## Files Added

- `src/realbooks_cost_model/geo/geography_schema.py`
- `src/realbooks_cost_model/geo/official_geography.py`
- `src/realbooks_cost_model/geo/geographic_resolution.py`
- `src/realbooks_cost_model/geo/candidate_pricing_zones.py`
- `src/realbooks_cost_model/geo/distance_features.py`
- `src/realbooks_cost_model/geo/validation_status.py`
- `src/realbooks_cost_model/evaluation/geography_resolution_evaluation.py`
- `tests/test_multi_resolution_geolocation.py`
- `docs/architecture/geolocation_architecture.md`
- `docs/methodology/candidate_pricing_zones.md`
- `docs/architecture/geographic_resolution_contract.md`
- `docs/methodology/geography_validation_policy.md`
- `docs/reports/geolocation_refactor_summary.md`

## Files Changed

- `src/realbooks_cost_model/geo/taxonomy.py`
- `src/realbooks_cost_model/pricing/geographic_pricing_resolution.py`
- `src/realbooks_cost_model/data/transaction_schema.py`
- `tests/test_geography_taxonomy.py`

## Behavior Before Versus After

Before, the resolver primarily exposed ZIP/zone/county/CBSA/state fallback
metadata. Candidate zones and official/reference geography were documented but
not represented as a multi-resolution metadata stack.

After, the resolver still selects prices in the same order and with the same
support thresholds, but it also returns a richer geography payload:

- official/reference geography fields
- candidate pricing-zone metadata
- selected geography entity type, precision, source, pricing role, and validation status
- nearest known transaction ZIP distance diagnostics when reference centroids exist
- fallback trace entries with geography role and validation status

Candidate zones remain `experimental` and `candidate_feature`. No Sarasota,
Venice, Bradenton, North Port, or Lakewood Ranch zone is canonical.

## Tests Added

`tests/test_multi_resolution_geolocation.py` covers:

- official/reference geography separated from candidate pricing zones
- candidate zones defaulting to experimental
- candidate zones blocked from canonical pricing role/status by default
- distance calculations and nearest transaction ZIP lookup
- resolver metadata and fallback trace for experimental zone fallback
- sparse ZIP-only behavior with missing latitude/longitude
- county fallback when candidate-zone mapping is absent
- candidate-zone evaluation remaining experimental unless evidence gates pass

Existing geography-taxonomy tests were updated to the new metadata contract.

## Remaining Limitations

- Address-level parsing/geocoding is not implemented and no external geocoding
  service is used.
- Candidate-zone ZIP coverage is intentionally incomplete where the repo lacks
  approved evidence.
- The evaluation helper is deterministic and lightweight; it does not replace a
  full production validation study.
- Candidate-zone promotion still requires grouped out-of-sample improvement,
  support review, administrative-geography review, and stakeholder approval.

## Recommended Next Steps

1. Add approved ZIP centroid/reference files for broader markets.
2. Add optional address/geocode ingestion once source permissions and privacy
   rules are defined.
3. Run candidate-zone evaluation on larger, cleaned transaction samples.
4. Refine service taxonomy and job-scope fields before interpreting geography
   as predictive.
5. Keep candidate zones out of canonical pricing inputs until explicit evidence
   gates pass.

## Verification Output

```text
$ python -m compileall src tests
Listing 'src'...
Listing 'src/realbooks_cost_model'...
Listing 'src/realbooks_cost_model/analysis'...
Listing 'src/realbooks_cost_model/data'...
Listing 'src/realbooks_cost_model/docs'...
Listing 'src/realbooks_cost_model/evaluation'...
Listing 'src/realbooks_cost_model/external'...
Listing 'src/realbooks_cost_model/features'...
Listing 'src/realbooks_cost_model/geo'...
Listing 'src/realbooks_cost_model/modeling'...
Listing 'src/realbooks_cost_model/models'...
Listing 'src/realbooks_cost_model/personalization'...
Listing 'src/realbooks_cost_model/pipelines'...
Listing 'src/realbooks_cost_model/pricing'...
Listing 'src/realbooks_cost_model/regions'...
Listing 'src/realbooks_cost_model/reporting'...
Listing 'src/realbooks_regional_cost_model.egg-info'...
Listing 'tests'...
```

```text
$ pytest -q
502 passed in 44.50s
```
