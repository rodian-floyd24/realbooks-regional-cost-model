# Reference Data Notes

This directory stores small, stable lookup and reference files that are safe to
track. Generated local priors and private client-derived artifacts remain
ignored unless explicitly reviewed for source rights and data sensitivity.

## Authoritative RealBooks governance references

`realbooks_data_role_registry.v1.csv` defines non-interchangeable source and
financial roles. In particular, the exact Insurance 2026 Q2 artifact is
`authoritative_costbook_training_truth`, while historical RealBooks
`typical_cost` is `system_allowance`; neither is `final_paid`.

The production UID crosswalk lives under
`data/crosswalks/realbooks_scope_to_rehab_property_crosswalk.v1.csv`, not in
this directory. It is intentionally header-only until an authorized row-level
export supplies actual `RehabCategory.uid` and `RehabProperty.uid` values.
Name-only mappings may be reviewed as candidates but cannot be admitted as
identity. The Insurance unit crosswalk is also versioned under
`data/crosswalks/`; it normalizes source units without inventing geography.

`data/manifests/data_snapshot.v2.json` is the machine-readable inventory and
`data/DATA_SNAPSHOT.md` is generated from it. Run
`python scripts/build_data_snapshot.py --check` rather than hand-maintaining
counts in documentation.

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

`florida_county_pricing_zones.v1.csv` keeps county identity separate from the
coarse Florida zone assignment. All 67 rows passed Codex-assisted technical
identity and assignment checks, but stakeholder review is explicitly pending;
no human approval is claimed. A stable `pricing_zone_id` is stored separately
from the display name so future naming or county-assignment changes do not
rewrite historical estimate snapshots. All 67 price multipliers remain 1.00
pending stakeholder review and local validation.
`florida_rebased_state_multipliers.v1.csv` is the
self-contained serving fallback table: each source-native state index is
divided by the source-native Florida index and each row carries its baseline,
source, source-year status, inflation method, effective date, version, and
validation status. These are provisional state-level benchmark adjustments,
not county prices or transaction truth.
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

The request-time ZIP resolver still uses the explicitly incomplete K5
prototype subset. `hud_usps_zip_county_crosswalk.manifest.json` and the
credentialed pull script define the governed full-coverage replacement, but it
must not be activated until an official quarterly HUD-USPS snapshot is
materialized and pinned. The normalized replacement retains every ZIP/county
membership and separately marks the highest residential-address (or, when all
residential shares are zero, total-address) operational default.
The governed acquisition target is the meeting-agreed 2022 Q4 release. HUD
documents that this release uses 2010 Census geography, so the adapter selects
the 2010 National Counties Gazetteer for county identity; releases from 2023 Q1
onward instead select the 2020 Gazetteer.

## Scope geography profiles

`scope_geography_profiles.csv` contains 50 state benchmark profiles rebased to
the Florida catalog anchor plus five Florida metro labor profiles. The profiles
set initial static scope prices. They do not represent learned ZIP effects or
observed RealBooks geographic accuracy.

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
