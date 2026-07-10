# Candidate Pricing Zones

Candidate pricing zones are experimental feature hypotheses. They are not
canonical pricing markets and are not official geography.

## Current Local Vocabulary

The additive module `geo/candidate_pricing_zones.py` defines:

| Candidate zone | Known ZIP coverage | Status |
| --- | --- | --- |
| Sarasota Core / Coastal | `34232`, `34236`, `34239`, `34242` | experimental |
| Venice / South Sarasota | `34275`, `34285`, `34292`, `34293` | experimental |
| North Port / Inland South | `34286`, `34287`, `34288`, `34289`, `34291` | experimental |
| Bradenton / West Manatee | `34205` | experimental, incomplete coverage |
| Lakewood Ranch / East Manatee | `34243` | experimental, multi-county-sensitive |

Unknown or unsupported ZIPs remain unmapped rather than guessed.

## Promotion Rule

A candidate zone may be considered for canonical pricing only after all are true:

- sufficient support by service category and geography
- grouped out-of-sample validation beats the service-category median baseline
- ZIP/county/CBSA reference issues are reviewed
- internal dispersion is acceptable
- stakeholder review approves the evidence

Until those gates pass, candidate zones use `geo_pricing_role=candidate_feature`
and `geo_validation_status=experimental`.
