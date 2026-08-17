# Florida Zone Alignment — 2026-08-16

## Decision

Apply the existing seven governed Florida county-zone IDs as an administrative
overlay after county resolution, with every multiplier held at `1.00`.

Do not rename the zones as CBSAs or claim that OMB validates them as pricing
markets. County identities are validated against the current 2025 Census
National Counties Gazetteer, with HUD-USPS 2026 Q1 as the active ZIP authority.
Stakeholder approval and local price validation remain pending.

## Evidence applied

The active nationwide reference joins HUD-USPS 2026 Q1 ZIP/county and ZIP/CBSA
address-ratio crosswalks to the internal Florida county-zone table. The July
2023 OMB county delineation remains the official CBSA identity check. Results:

| Internal zone | Counties | Distinct official CBSAs represented |
| --- | ---: | ---: |
| Gainesville/North Central Florida | 13 | 3 |
| Jacksonville/Northeast Florida | 7 | 3 |
| Miami/Fort Lauderdale | 6 | 3 |
| Orlando/Central Florida | 9 | 6 |
| Panhandle | 16 | 4 |
| Southwest Florida | 10 | 7 |
| Tampa Bay | 6 | 3 |

All 67 counties are mapped once and all seven zone IDs occur. The active HUD
artifact contains 1,610 Florida ZIP/county memberships for 1,404 ZIPs; 172 ZIPs
have more than one county membership. The lower-authority Census fallback
continues to cover 1,013 Florida ZCTAs.

## Administrative alignment exception

One official CBSA crosses an internal zone boundary:

- OMB CBSA `19660`, Deltona-Daytona Beach-Ormond Beach, FL:
  Flagler County is in `fl_jacksonville_northeast`; Volusia County is in
  `fl_orlando_central`.

This is not automatically an error because internal pricing zones and OMB
statistical areas have different purposes. There is not enough observed local
scope-cost evidence to decide whether Flagler should move. The current mapping
is therefore retained and the exception is explicit for stakeholder review.

## Non-CBSA counties

Fifteen mapped Florida counties are outside the July 2023 CBSA delineation:
eight in Gainesville/North Central Florida, six in the Panhandle, and one in
Southwest Florida. They remain assigned through the governed county overlay;
no CBSA is fabricated.

## Pricing guardrail

This work changes administrative coverage and zone labeling only. It does not
create geographic pricing evidence. Every Florida county multiplier stays at
`1.00`, and the application continues to label the zones as technical-review
complete, stakeholder-review pending, and locally unvalidated.
