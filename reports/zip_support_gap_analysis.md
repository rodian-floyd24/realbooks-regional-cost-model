# ZIP Support-Gap Analysis

_Auditable MVP · out-of-sample readiness · provisional zones. Identifies where
**more transactions are needed** before geography can be validated. Aggregate
counts only._

## Support thresholds

`unusable(n<5)` unusable · `very_weak(5-9)` · `weak_exploratory(10-24)` · `usable_caution(25-49)` · `stronger(50+)`.

## Transactions by ZIP

| zip_code | n | support_bucket |
| --- | --- | --- |
| 34293 | 628 | stronger(50+) |
| 34243 | 218 | stronger(50+) |
| 34275 | 185 | stronger(50+) |
| 34232 | 66 | stronger(50+) |
| 34223 | 37 | usable_caution(25-49) |
| 34224 | 32 | usable_caution(25-49) |
| 33952 | 3 | unusable(n<5) |

## Sparse ZIP x service-category cells (n < 10)

| label | n | support_bucket |
| --- | --- | --- |
| 34275 | pool_service | 9 | very_weak(5-9) |
| 34293 | plumbing | 9 | very_weak(5-9) |
| 34223 | utilities | 7 | very_weak(5-9) |
| 34232 | contractor_labor | 7 | very_weak(5-9) |
| 34243 | debris_removal | 6 | very_weak(5-9) |
| 34224 | contractor_labor | 4 | unusable(n<5) |
| 34293 | electrical | 4 | unusable(n<5) |
| 34293 | septic | 4 | unusable(n<5) |
| 34224 | inspections | 3 | unusable(n<5) |
| 34243 | landscaping | 3 | unusable(n<5) |
| 34293 | debris_removal | 3 | unusable(n<5) |
| 34293 | inspections | 3 | unusable(n<5) |
| 34293 | sealing | 3 | unusable(n<5) |
| 33952 | hvac | 2 | unusable(n<5) |
| 34223 | contractor_labor | 2 | unusable(n<5) |
| 34223 | pest_control | 2 | unusable(n<5) |
| 34232 | fees_permits | 2 | unusable(n<5) |
| 34232 | pest_control | 2 | unusable(n<5) |
| 34232 | utilities | 2 | unusable(n<5) |
| 34243 | fencing | 2 | unusable(n<5) |
| 34275 | plumbing | 2 | unusable(n<5) |
| 34293 | fees_permits | 2 | unusable(n<5) |
| 33952 | pest_control | 1 | unusable(n<5) |
| 34224 | hvac | 1 | unusable(n<5) |
| 34224 | pest_control | 1 | unusable(n<5) |
| 34224 | plumbing | 1 | unusable(n<5) |
| 34232 | inspections | 1 | unusable(n<5) |
| 34243 | electrical | 1 | unusable(n<5) |
| 34275 | pest_control | 1 | unusable(n<5) |

## Recommended data-collection priorities

- ZIPs with weak or no representation (raise these first): 33952.
- Categories with poor geographic coverage appear as many sparse `zip x category` cells above.
- **More transactions are needed across underrepresented ZIPs before geography can be promoted.** Until then, the service-category baseline remains the conservative method and zones stay provisional.
