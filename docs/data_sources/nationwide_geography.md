# Nationwide Geography Sources and Activation

## Current serving order

1. A fully validated, matched HUD-USPS ZIP-to-county and ZIP-to-CBSA release,
   when `data/reference/hud_usps_zip_geography_crosswalk.csv.gz` exists.
2. The official Census ZCTA administrative fallback in
   `data/reference/nationwide_zcta_county_cbsa_crosswalk.v2020-2025.csv.gz`.
3. The small legacy K5 prototype subset only when neither national artifact is
   present.

The current active national artifact is item 1: HUD-USPS 2026 Q1. The Census
ZCTA artifact remains the lower-authority credential-free fallback and must
still be described as an approximation rather than USPS ZIP data.

## Official source evidence

| Layer | Pinned source | Role |
| --- | --- | --- |
| Exact ZIP/county | HUD-USPS type 2, 2026 Q1 | Preferred exact quarterly address-ratio crosswalk; login/token required |
| Exact ZIP/CBSA | HUD-USPS type 3, 2026 Q1 | Preferred exact quarterly address-ratio crosswalk; login/token required |
| ZCTA/county | Census 2020 national ZCTA-to-county relationship | Credential-free nationwide fallback; all intersections retained |
| County identity | Census 2025 National Counties Gazetteer plus 2020 National County Codes | Current county equivalents plus Island Area identities |
| ZCTA centroid | Census 2025 National ZCTA Gazetteer | Low-precision centroid only |
| County/CBSA | OMB July 2023 delineations distributed by Census | Current county-based CBSA membership |
| CBSA identity | Census 2025 National CBSA Gazetteer | Code/name validation |
| Florida zones | `florida_county_pricing_zones.v1.csv` | Governed internal county overlay; not an official geography |

HUD's official update schedule identified 2026 Q1 as current on 2026-08-16.
HUD documents that ZIPs can cross administrative boundaries, that each
intersection is a separate row, and that its ratios allocate addresses. The
HUD portal and API both require a registered HUD User account. The official
2026 Q1 type-2 and type-3 responses were acquired on 2026-08-16; the bearer
token was supplied only in the request header and was not persisted.

The activated artifact contains 54,554 ZIP/county memberships for 39,476 ZIPs,
including all 67 Florida counties and all seven governed Florida zones. It has
11,372 ambiguous ZIPs and covers 55 USPS state/territory codes.

OMB Bulletin 23-01 states that the July 2023 delineations supersede the prior
2020 delineations and are statistical areas, not pricing markets. Accordingly,
CBSA is reference/fallback context and does not validate a price zone.

## Active HUD build evidence

HUD type 2 returned eight ZIP rows for American Samoa and the Freely Associated
States using two-digit state/associated-state GEOIDs rather than five-digit
county GEOIDs. These rows are preserved in
`hud_usps_zip_county_quarantine.csv`; no county was fabricated. HUD type 3
omitted three Northern Mariana Islands ZIPs (`96950`–`96952`). Their valid HUD
county mappings are retained, with an explicitly derived OMB `Not in a CBSA`
runtime classification. Both dispositions are recorded in the active manifest.

## Census fallback build evidence

The checked-in manifest records source URLs and SHA-256 hashes. The published
fallback contains:

- 46,940 ZCTA/county memberships;
- 33,774 unique ZCTAs;
- 10,185 multi-county ZCTAs;
- 52 state/territory codes: the 50 states, District of Columbia, and Puerto Rico;
- 2,577 leading-zero ZCTAs;
- 1,013 Florida operational ZCTA defaults;
- all 67 Florida counties and all seven governed Florida zone IDs.

The operational county default uses the largest total ZCTA-area intersection,
then ascending county FIPS for a tie. This rule is only for the Census fallback.
HUD activation instead uses the largest residential-address ratio and falls
back to total-address ratio only when all residential ratios are zero.

## Florida overlay

Florida's seven zones are an internal, technically reviewed and
stakeholder-approved county grouping.
They are not OMB CBSAs and must not be presented as official market areas. The
overlay is applied after county resolution. Approval governs the assignment,
not a price effect. Every local multiplier remains `1.00` until scope-aligned
local price validation; activating the approved map does not silently create a
Florida premium or discount.

## Active state pricing layer

Administrative resolution and pricing evidence remain separate. After ZIP,
state, and county resolution, new estimates apply the official state benchmark
defined in [`state_rehab_cost_multipliers.md`](state_rehab_cost_multipliers.md).
It combines Florida-rebased BLS construction wages and BEA goods price
parities using each scope's catalog labor/material shares. Florida remains the
state anchor and every Florida local-zone factor remains `1.00`. No ZIP, CBSA,
county, or zone receives an independent price effect without separately
approved local evidence.

## Known limitations

- ZCTAs approximate USPS delivery ZIP Codes and remain fallback-only. USPS-only
  and PO-box ZIPs can be absent.
- The 2020 relationship predates Connecticut's 2022 switch to planning-region
  county equivalents. Affected CBSA joins remain blank rather than guessed.
- National Gazetteer coverage excludes Island Areas other than Puerto Rico;
  those identities are not fabricated.
- ZIP centroids are low precision and cannot be treated as rooftop coordinates.
- Administrative validity does not establish geographic pricing lift.

## Reproduction

Credential-free Census/OMB fallback:

```bash
python scripts/pull_nationwide_geography.py --retrieval-date 2026-08-16
```

HUD refresh after obtaining a HUD User API token:

```bash
HUD_USER_ACCESS_TOKEN=... \
python scripts/pull_hud_usps_nationwide_geography.py \
  --year 2026 --quarter 1 --retrieval-date 2026-08-16
```

For an offline replay, supply both official JSON responses with
`--hud-county-json` and `--hud-cbsa-json`. The builder refuses partial or
mismatched ZIP coverage and never persists the bearer token.
