# Geography Validation Policy

## Official Geography

Official/reference geography includes ZIP, city/place, county, CBSA, state, and
future Census tract/block-group layers. These layers can be canonical reference
data when sourced from documented official GIS, Census, county, or crosswalk
files.

Official geography validates location relationships. It does not validate price
markets.

## Experimental Pricing Geography

Candidate pricing zones are business/modeling hypotheses. Sarasota, Venice,
Bradenton, North Port, and Lakewood Ranch groupings are useful for testing, but
they are not final pricing truth.

## Validation Statuses

Safe statuses include:

- `official_reference`
- `administratively_validated`
- `crosswalk_validated`
- `experimental`
- `under_review`
- `provisionally_validated`
- `insufficient_support`
- `rejected`
- `retired`
- `canonical_validated`

Legacy labels such as `validated_exact` and `validated_with_warning` normalize
to administrative statuses only. They must never imply pricing-zone validity.

## Evidence Required For Promotion

To promote a candidate zone, RealBooks needs enough observed transaction support,
service-taxonomy and job-scope control, grouped holdout improvement, stable
residual behavior, vendor concentration review, temporal stability, review of
reference-geography warnings, and stakeholder approval. If the candidate-zone
model does not outperform the service-category median baseline out of sample, it
remains experimental.

Validation is category-specific. A zone can be useful for exterior painting and
invalid for plumbing at the same time. Promotion decisions are indexed by
`zone_id`, `service_category`, optional `subcategory`, candidate-zone version,
and evaluation version.

Random train/test splits are weak diagnostics because repeated rows from the
same vendor, property, ZIP, or month can leak signal. Promotion should rely on
grouped validation when fields exist:

- property-held-out
- vendor-held-out
- ZIP-held-out
- time-held-out

Vendor concentration can create false geography signal. A zone-service pair is
blocked when one vendor contributes more than the configured threshold, currently
60% by default.

Temporal instability can invalidate a zone. If the zone effect disappears across
quarters, has large period-to-period swings, or lacks future-period validation,
it should stay experimental or be rejected.
