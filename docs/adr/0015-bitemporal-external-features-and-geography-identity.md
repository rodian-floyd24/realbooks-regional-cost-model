# ADR 0015: Bitemporal external features and stable geography identity

- Status: Accepted
- Date: 2026-07-23
- Deciders: RealBooks model-governance implementation
- Supersedes: none
- Related: ADR 0006, ADR 0008, ADR 0009, ADR 0012, ADR 0014

## Context

RealBooks has useful external context—OEWS wages, PPI indexes, permit
benchmarks, parcel context, and housing-market diagnostics—but its observed
positive-billing outcomes remain geographically concentrated. External
observations have different reference periods, release dates, revisions,
geographic grains, and scientific roles. A current value joined to a historical
row is not a historical as-of feature, and a missing external observation is not
a neutral index value.

ZIP codes also do not define stable Census geography. HUD-USPS crosswalks are
quarterly snapshots, ZIPs can intersect multiple counties or CBSAs, and address
ratios change over time. CBSA membership must additionally retain the OMB
delineation vintage. The [HUD-USPS documentation](https://www.huduser.gov/portal/datasets/usps_crosswalk.html)
describes quarterly snapshots and one-to-many, address-ratio allocation.
[Census delineation documentation](https://www.census.gov/programs-surveys/metro-micro/about/delineation-files.html)
records the July 2023 OMB delineation based on the 2020 standards.

## Decision

1. External-feature joins use stable codes (`county_fips`, `cbsa_code`,
   `tract_geoid`, `state_fips`) and explicit crosswalk/delineation vintages.
   Names remain labels only.
2. ZIP-only resolution preserves all weighted county/CBSA memberships. The
   weight basis and crosswalk provenance are mandatory. Weights must be
   nonnegative and sum to 1 within a declared tolerance. Weighted feature
   aggregation is `sum(weight_zip_g * x_g)` and may not silently renormalize
   partial coverage.
3. External observations use the versioned bitemporal contract in
   `external/bitemporal.py`. Reference time, public release date, ingestion
   time, vintage, revision state, role, eligibility, and missing reason are
   distinct fields.
4. Missing observations remain null and require a controlled missing reason.
   A genuine reference-level value of `1.0` remains an observed value.
5. Historical as-of joins admit only releases on or before the prediction
   timestamp and deterministically select among permissible revisions.
6. Current-dollar restatement is a separate API, schema, join-mode value, and
   artifact filename. It may use approved revised/final indexes and must record
   the base period, vintage, generation time, share assumptions, and formula
   version. It is never reported as historical as-of performance.
7. Numeric imputation, if a challenger requires it, is learned from the
   training partition only, serialized, and reused unchanged offline and at
   serving. A feature with no observed training values cannot receive an
   invented neutral fill.
8. External source roles that are benchmarks, plausibility bounds, or
   outcome-label-prohibited cannot be marked training eligible. External
   observations never become RealBooks transaction labels by schema accident.
9. Zillow/FHFA housing-price levels are broad market diagnostics, not
   construction-cost mechanisms.
10. All production external/geographic coefficients remain `0.0`. This ADR
    creates infrastructure for governed experiments; it does not promote a
    challenger.

## Consequences

Historical leakage and silent neutral defaults now fail contracts or tests.
Offline experiments can reproduce their geographic resolution, revision
selection, and imputation state. Existing legacy crosswalk and Stage 5 reports
remain readable, but any future source adapter must normalize into the new
contract before it can enter a governed challenger.

The current prototype crosswalk remains a documented K5 subset, not an
authoritative national HUD-USPS snapshot. Broader coverage requires a pinned
official crosswalk and explicit CBSA delineation vintage. No live network
lookup is required at request time.

## Promotion boundary

ADR 0012 remains the production-estimator decision and ADR 0014 remains the
prospective-pilot decision. Geography or an external mechanism may be promoted
only after the existing hard-split, tail-risk, calibration,
artifact-equivalence, prospective-evidence, and explicit human-decision gates
are met. This ADR does not change those gates.
