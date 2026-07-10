# Pricing Zone Promotion Summary

## Files Added

- `src/realbooks_cost_model/geo/zone_promotion_policy.py`
- `src/realbooks_cost_model/geo/zone_validation_result.py`
- `src/realbooks_cost_model/evaluation/candidate_zone_evaluation.py`
- `scripts/evaluate_candidate_pricing_zones.py`
- `tests/test_zone_promotion_policy.py`
- `tests/test_zone_validation_result.py`
- `tests/test_candidate_zone_evaluation.py`
- `tests/test_resolver_zone_validation_behavior.py`
- `docs/methodology/candidate_zone_promotion_workflow.md`
- `docs/methodology/pricing_zone_governance.md`
- `docs/reports/pricing_zone_promotion_summary.md`

## Files Changed

- `src/realbooks_cost_model/geo/taxonomy.py`
- `src/realbooks_cost_model/pricing/geographic_pricing_resolution.py`
- `docs/methodology/geography_validation_policy.md`
- `docs/architecture/geographic_resolution_contract.md`

## New Promotion Framework

Candidate pricing zones now move through explicit statuses:

- `experimental`
- `under_review`
- `provisionally_validated`
- `canonical_validated`
- `insufficient_support`
- `rejected`
- `retired`

Candidate zones default to `experimental` and `candidate_feature`. No Sarasota,
Venice, Bradenton, North Port, or Lakewood Ranch candidate zone defaults to
canonical pricing use.

Promotion checks include support count, zone-service support, vendor count,
property/job count, top-vendor share, time span, MAE improvement over
service-category median, grouped validation, temporal validation, and documented
business explanation.

## New Evaluation Behavior

`scripts/evaluate_candidate_pricing_zones.py` evaluates candidate zones by
zone-service pair and writes reports under `reports/geography/`.

The evaluation compares:

- service-category median baseline
- ZIP-level fallback model
- county fallback model
- CBSA fallback model
- candidate-zone model
- combined fallback resolver

It reports missing grouped-validation fields instead of failing silently.

## New Resolver Behavior

Existing MVP behavior is preserved when no zone-validation results are supplied.

When validation results are supplied:

- `canonical_validated` zones may be used as zone fallback.
- `provisionally_validated` zones may be used only when explicitly enabled.
- `experimental`, `under_review`, `insufficient_support`, `rejected`, and
  `retired` zones are diagnostic-only and skipped as pricing fallback.

Resolver outputs now include zone validation status, pricing role, support,
promotion eligibility, promotion blockers, and warning/limitation metadata.

## Tests Added

The new tests cover:

- default experimental candidate-zone status
- insufficient support blockers
- top-vendor concentration blockers
- grouped-validation blockers
- under-review and provisional promotion paths
- prevention of single-cycle canonical validation
- category-specific zone validation
- sparse bootstrap uncertainty
- versioned report conclusion and limitations
- resolver gating for experimental and provisionally validated zones

## Remaining Limitations

- The evaluation framework is deterministic and prototype-scale; it is not a
  full production validation service.
- Canonical validation still requires repeated dataset refreshes and change
  control records.
- Temporal diagnostics depend on clean `transaction_date` coverage.
- Vendor-held-out validation depends on vendor identifiers being present.
- Promotion still requires documented business/domain explanation.

## Recommended Data Collection Priorities

1. Consistent `vendor_id` or `vendor_name`.
2. Stable `property_id`, `job_id`, or project identifiers.
3. Clean `transaction_date`.
4. Service subcategory and job-scope fields.
5. More observations per zone-service pair before promotion review.

## Verification Output

```text
$ python scripts/evaluate_candidate_pricing_zones.py --help
usage: evaluate_candidate_pricing_zones.py [-h] [--input INPUT]
                                           [--output-dir OUTPUT_DIR]
                                           [--candidate-zone-version CANDIDATE_ZONE_VERSION]
                                           [--evaluation-version EVALUATION_VERSION]

Evaluate experimental candidate pricing zones and write versioned reports.
```

```text
$ python -m compileall src tests scripts/evaluate_candidate_pricing_zones.py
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
Compiling 'scripts/evaluate_candidate_pricing_zones.py'...
```

```text
$ pytest -q
519 passed in 372.79s (0:06:12)
```
