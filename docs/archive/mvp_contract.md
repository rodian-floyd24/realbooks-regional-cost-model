# RealBooks Regional Rehab-Cost MVP Contract

## Objective

Provide a first-pass regional renovation/project-cost estimator for real estate owners and investors budgeting rehab work. The MVP prioritizes a testable, explainable, deterministic grouped-median estimator over a complex machine-learning model.

## Input Specification

The public MVP estimator accepts two required user-facing fields:

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `zip_code` | `str` | Yes | A 5-digit US ZIP code. ZIP codes are identifiers and must remain strings, including leading zeros. ZIP+4 values may be normalized to the first five digits by upstream validation. |
| `item_category` | `str` | Yes | A standardized renovation/project item category, such as `flooring_lvp_install`, `drywall_install`, or `plumbing_repair`. |

## Output Specification

The canonical public result is `PredictionResult.to_dict()`. The system returns a JSON-serializable estimate object:

```json
{
  "zip_code": "34232",
  "item_category": "flooring_lvp_install",
  "predicted_cost": 4850.0,
  "low_estimate": 3900.0,
  "high_estimate": 6100.0,
  "method": "credibility_weighted",
  "fallback_level_used": "service_region",
  "fallback_path": ["service_zip", "service_region"],
  "regional_cost_zone": "SRQ_CENTRAL_LWR_ADJACENT",
  "regional_cost_zone_name": "Central Sarasota / Lakewood Ranch-adjacent",
  "county": "Sarasota",
  "state": "FL",
  "observation_count": 17,
  "support_count": 17,
  "support_class": "medium support",
  "credibility_score": 0.72,
  "credibility_label": "moderate_high",
  "credibility_weight": 0.72,
  "source_mix": {
    "internal_realbooks": 1.0,
    "external_benchmark": 0.0
  },
  "geo_assignment_method": "zip_exact",
  "warnings": ["Using provisional Florida/K5 MVP zone reference data."],
  "limitations": ["Not a contractor quote."]
}
```

### Field Definitions

| Field | Type | Description |
| --- | --- | --- |
| `zip_code` | `str` | The normalized input ZIP code used for estimation. |
| `item_category` | `str` | The normalized item/category requested by the user. |
| `predicted_cost` | `float \| null` | Main MVP cost estimate. This is the public field name; `estimated_cost` is a Python-only compatibility property and is not emitted by `to_dict()`. |
| `low_estimate` | `float \| null` | Lower estimate, currently the 25th percentile of the matched cohort. |
| `high_estimate` | `float \| null` | Upper estimate, currently the 75th percentile of the matched cohort. |
| `method` | `str` | Estimation method, such as `credibility_weighted` or `hierarchical_median`. |
| `fallback_level_used` | `str` | Resolution used for the estimate. K5 MVP values include `service_subcategory_zip`, `service_subcategory_region`, `service_zip`, `service_region`, `service_county`, `service_category`, and `global`. The legacy grouped estimator may emit `zip_code`, `regional_cost_zone`, `county`, `state`, `global`, or `none`. |
| `fallback_path` | `list[str]` | Ordered fallback levels considered before selecting the estimate. |
| `regional_cost_zone` | `str \| null` | Provisional regional cost zone assigned to the input ZIP, when known. |
| `regional_cost_zone_name` | `str \| null` | Human-readable name for the provisional zone, when known. |
| `county` | `str \| null` | County used or inferred for fallback, when available. |
| `state` | `str \| null` | Two-letter state code used for fallback, when available. |
| `observation_count` | `int` | Number of valid records supporting the returned estimate. |
| `support_count` | `int` | Alias-style diagnostic count for estimator support; in the K5 MVP output this equals `observation_count`. |
| `support_class` | `str` | Support band such as `sparse`, `low support`, `medium support`, or `high support`. |
| `credibility_score` | `float` | Rule-based confidence score from `0.0` to `1.0`. |
| `credibility_label` | `str` | Human-readable credibility band derived from `credibility_score`, such as `low`, `moderate`, `moderate_high`, or `high`. |
| `credibility_weight` | `float` | Numeric credibility weight used by the K5 credibility-weighted estimator. |
| `source_mix` | `object` | Proportion of supporting records by source type. MVP keys include `internal_realbooks` and `external_benchmark`. |
| `geo_assignment_method` | `str \| null` | How the provisional region zone was assigned. |
| `warnings` | `list[str]` | Audit warnings about sparse support, fallbacks, provisional geography, validation limits, or normalized inputs. |
| `limitations` | `list[str]` | Standard MVP limitations that should travel with the estimate. |

## Source Priority

The primary labeled source is internal RealBooks/Aaron historical transaction or project-cost data. These observations are treated as the first source of truth for MVP estimates.

Approved external benchmark data may be used later for sanity checks, fallback context, or enrichment, but it is not the primary labeled target. Unapproved scraped, authenticated, private, or restricted third-party data is excluded.

## Geographic Fallback Logic

If `n < n_min` (where `n_min = 5` for MVP):

`zip_code -> regional_cost_zone -> county -> state -> global item/category median`

Fallback rules:

- Try exact ZIP and item/category first.
- If the ZIP cohort is too sparse, use the assigned regional cost zone for the same item/category.
- If the zone cohort is too sparse or unavailable, use county.
- If county is too sparse or unavailable, use state.
- If state is too sparse, use the global item/category median.
- If no valid records exist for the item/category, return `predicted_cost`, `low_estimate`, and `high_estimate` as `null`, with `fallback_level_used` set to `none`, `observation_count` set to `0`, and `credibility_score` set to `0.0`.

## Credibility Score Behavior

The MVP credibility score is deterministic and rule-based. In the K5 credibility-weighted estimator it is currently the rounded credibility weight. It should be interpreted together with:

- observation count, with larger cohorts receiving more credibility
- fallback level, with ZIP-level estimates scoring higher than broader geographic fallbacks
- source mix, with internal RealBooks/Aaron observations preferred over external benchmarks

Credibility labels are derived from the numeric score:

| Score Range | Label |
| --- | --- |
| `0.00` to `< 0.25` | `low` |
| `0.25` to `< 0.50` | `moderate` |
| `0.50` to `< 0.75` | `moderate_high` |
| `0.75` to `1.00` | `high` |

The credibility score is not a statistical guarantee. It is an explainability aid for sparse-data MVP estimates.

## Market Configuration

The current K5 MVP estimator defaults to the Florida/K5 market configuration (`default_state = "FL"`) and uses provisional Sarasota/Manatee reference zones. Callers may pass `state` per prediction or configure `default_state` on the estimator. Future Georgia and Texas expansion should add approved market-specific reference data rather than treating the Florida/Sarasota mappings as national defaults.

## Data Exclusions

The MVP must not use:

- unapproved scraped website data
- authenticated third-party data without explicit approval
- private or restricted third-party data
- credentials, API keys, passwords, or access tokens
- private client/user data outside approved RealBooks/Aaron historical transaction inputs
