# Pricing Zone Governance

Official geography and pricing geography are governed separately.

Official geography answers: where is the property, and how does that location map
to ZIP, city, county, CBSA, state, or future Census geography?

Pricing geography answers: does a geographic feature improve cost estimation for
a specific service category after controlling for scope, vendor effects, time,
and sparse data?

## Governance Rules

- Candidate zones are experimental by default.
- Crosswalk validity is not pricing validity.
- Random splits alone cannot promote a zone.
- Vendor concentration can block promotion.
- Temporal instability can block promotion.
- Canonical validation requires repeated evaluations and change control.
- Rejected or retired zones must not be used as pricing fallback.

## Stakeholder Language

Use `experimental` for unvalidated hypotheses, `provisionally_validated` for
zone-service pairs that pass an initial evidence gate, and `canonical_validated`
only after repeated evaluation and review. Do not describe current candidate
zones as final pricing markets.
