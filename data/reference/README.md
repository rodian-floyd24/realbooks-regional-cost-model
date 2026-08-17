# Reference Data Notes

This directory stores small, stable lookup and reference files that are safe to
track. Generated local priors and private client-derived artifacts remain
ignored unless explicitly reviewed for source rights and data sensitivity.

## Faster Freedom predefined scope catalog

`faster_freedom_scope_catalog.csv` is the reviewed, curated planning catalog
from the private Faster Freedom / BRRRS workbook. The workbook stays ignored.
The reference contains only reusable scope definitions, static typical prices,
units, and cell/hash lineage.

Every row has role `static_catalog_prior`; none is an observed transaction or
production-accuracy label. Regenerate and compare it with:

```bash
python scripts/build_faster_freedom_scope_catalog.py
python scripts/build_faster_freedom_scope_catalog.py --check
```

Catalog v2 also records a labor-share engineering prior and a transparent
mapping to the narrowest historical RealBooks accounting bucket. Those
mappings support descriptive aggregates only; they are not direct scope
labels.

## Governed property-pricing contract

`regional_pricing_baseline.v1.json` freezes the pre-geography estimator and
truthfully records the catalog's St. Louis/Midwest investor-prior origin. The
Sarasota designation is an operational policy anchor, not evidence of local
calibration. `property_pricing_contract.v1.json` pins the current runtime
versions and every pricing reference by SHA-256.

`florida_county_pricing_zones.v2.csv` is the active, stakeholder-approved
seven-zone assignment for all 67 Florida counties. A stable `pricing_zone_id`
is stored separately from the display name so future naming or assignment
changes do not rewrite historical estimate snapshots. Approval covers the
county grouping only. All 67 local price multipliers remain 1.00 pending
scope-aligned bid, contract, and final-paid validation. Version 1 is retained
as pending-review lineage.
`state_rehab_cost_multipliers.v1.csv` is the active 51-jurisdiction state
benchmark. It combines official BLS May 2025 construction-occupation wages and
official BEA 2024 goods Regional Price Parities, with both components rebased
to Florida. The published column uses a 50/50 reference mix; runtime pricing
uses each catalog scope's labor/material shares. It is an active
`benchmark_prior`, never county precision or transaction truth. The prior
`florida_rebased_state_multipliers.v1.csv` is retained as inactive historical
lineage.
The mapping is checked against the pinned 67-row 2010 Census Florida identity
subset in `florida_county_identity_2010.csv`, and each assignment separately
carries technical-review status and provenance plus stakeholder-review status.

`rehab_scope_market_benchmarks.v1.csv` supplies scope-compatible public range
checks. Those rows can raise a review warning but cannot overwrite a catalog
allowance or enter training truth.

Property-estimate persistence schema v3 stores queryable state code, county
FIPS, and stable pricing-zone ID beside each immutable JSON snapshot. The JSON
remains the authoritative historical record; indexed identity columns are
backfilled without recalculating or rewriting its prices or scope quantities.
The same schema writes each unique manual line adjustment to the append-only
`property_estimate_override_events` table with the original amount, replacement
amount, pre-contingency signed delta, reason, timestamp, scope, and frozen
geography identity. A stable override-event ID prevents rename/save snapshots
from duplicating one edit; copied estimates are explicitly labeled rather than
treated as new manual judgments. The prospective scorecard separately reports the
whole-property post-contingency system and override amounts.
Project budgets and final-paid actuals remain separate operational records.

The request-time resolver now uses the activated HUD-USPS 2026 Q1 ZIP/county
and ZIP/CBSA artifact. It contains 54,554 county memberships for 39,476 ZIPs,
covers all 67 Florida counties, and records eight non-county GEOID rows in an
explicit quarantine rather than inventing county FIPS codes.

The tracked nationwide Census ZCTA reference remains active only when the
hash-validated HUD artifact is absent. The fallback preserves every official
2020 ZCTA/county intersection, joins July 2023 OMB CBSA delineations, carries
2025 Census Gazetteer centroids, and explicitly labels every row
`census_zcta_approximation`. It covers the 50 states, District of Columbia, and
Puerto Rico; it is not presented as USPS ZIP or HUD data.

`hud_usps_zip_geography_crosswalk.manifest.json` records the active 2026 Q1 HUD
artifact and source hashes. `scripts/pull_hud_usps_nationwide_geography.py` acquires
both type-2 ZIP/county and type-3 ZIP/CBSA official responses, refuses partial
or mismatched ZIP coverage, and composes the higher-authority request-time
artifact. HUD operational defaults use the highest residential-address ratio,
or total-address ratio only when all residential shares are zero. The validated
artifact automatically supersedes the ZCTA fallback.
See `docs/data_sources/nationwide_geography.md` for sources and limitations.

## Scope geography profiles

`scope_geography_profiles.csv` contains 51 official state benchmark profiles
rebased to the Florida catalog anchor plus five Florida metro research
profiles. State scope prices use the profile's official labor/material
components and the catalog scope shares. The profiles do not represent learned
ZIP effects or observed RealBooks geographic accuracy.

Generate profiles, local RealBooks proxy aggregates, and tracked exact-schema
synthetic scope scenarios with:

```bash
python scripts/build_scope_evidence_products.py
python scripts/build_scope_evidence_products.py --check
```

## Cost To Renovate ZIP Expansion Guard

The `cost_to_renovate_by_zip.xlsx` workbook contains an `All Data` sheet with a
large ZIP-by-project expansion. Treat that sheet as a Cartesian pricing surface,
not observed ZIP-level evidence. It must not be reconstructed into training
rows, joined as transaction support, or counted as local ZIP observations.

Permitted derived reference uses:

- `National Averages`: benchmark priors only.
- `ZIP Multipliers`: state-level adjustment or sanity-bound priors only,
  aggregated before use.

These priors are never RealBooks ground truth and never training labels.

## Combined Renovation Reference Workbook

`scripts/ingest_combined_reference_workbook.py` separates the supplied combined
workbook by evidence role:

- House Remodel public ranges become benchmark-only rows in
  `data/external/house_remodel_cost_benchmarks.csv`.
- Property Blueprint's published calculator dimensions become the non-numeric
  scope reference `property_blueprint_calculator_schema.csv`.
- Source capabilities and limitations become
  `external_cost_source_comparison.csv`.
- The duplicated Cost To Renovate project and state values are reconciled to
  the governed priors and are not appended a second time. Results are recorded
  in `renovation_cost_sources_reconciliation.json`.

All numeric rows from this workbook have
`eligible_for_training_truth=False`.

## DOE/NLR REMDB public benchmark lane

`scripts/collect_public_rehab_benchmarks.py` uses a single Camoufox session to
verify the official OEDI landing page, after registry and robots checks. It
downloads the four allow-listed REMDB artifacts with caching, hashes, bounded
retries, and skip records. The complete 133-row machine-readable table becomes
`data/external/remdb_retrofit_benchmarks.csv`; both raw analysis workbooks and
the guidance document remain ignored cache artifacts used for lineage and
calculation interpretation.

Every populated machine-readable publisher field is retained. Reference
material and retrofit values are calculated at the midpoint of the publisher's
performance bounds and are explicitly marked as national benchmark priors,
never observations, geography support, or training truth. Source permissions
and resource roles are recorded in `public_rehab_web_sources.csv`.

## Provider Listing Research

The supplied Angi listing report is normalized privately by
`scripts/extract_angi_provider_listings.py`. It preserves one row per search
appearance and then creates a separate canonical-provider table plus diagnostic
support features. Provider addresses, search areas, ratings, and listing
frequency are market-supply/data-quality context only; they are not observed
job locations and cannot modify price estimates.

## Rehab operational source map

`rehab_operational_source_catalog.csv` maps public procurement, bid, funded
project, transaction, and change-order sources against the operational fields
needed for future rehab learning. These sources are benchmark and schema
references only. None is residential RealBooks final-paid truth.

The catalog deliberately places future RealBooks invoice/payment capture first.
Public sources may help design identifiers, quantity/unit fields, revision
lineage, and tail sampling, but they cannot satisfy prospective outcome gates.
