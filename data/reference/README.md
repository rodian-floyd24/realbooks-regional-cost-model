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
this directory. It remains intentionally header-only: an authorized row-level
export now exists privately, but its actual `RehabCategory.uid` and
`RehabProperty.uid` pairs have only produced name-based review candidates and
none is approved for the committed crosswalk. Name-only mappings may be
reviewed as candidates but cannot be admitted as identity. The Insurance unit
crosswalk is also versioned under
`data/crosswalks/`; it normalizes source units without inventing geography.

`data/manifests/data_snapshot.v2.json` is the machine-readable inventory and
`data/DATA_SNAPSHOT.md` is generated from it. Run
`python scripts/build_data_snapshot.py --check` rather than hand-maintaining
counts in documentation.

`data/manifests/unified_pricing_source_inputs.v1.json` is the pre-ingestion
contract for the single source-aware pricing table. It pins the immediate
Insurance, CPI-adjusted Faster Freedom, K5, and RealBooks artifact hashes, row
counts, schemas, and available upstream hashes. The canonical builder fails
closed on a missing required source or mismatch; it never substitutes
synthetic evidence. Partial inputs are permitted only for explicit
`--allow-partial --check` diagnostics and cannot write the release table.
`data/manifests/unified_pricing_release.v1.json` is the
privacy-safe post-build record of canonical/model/evaluation/disposition
hashes and aggregate counts.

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
python scripts/build_faster_freedom_cpi_catalog.py --check
```

`faster_freedom_scope_catalog_cpi_2026_06.v1.csv` is the governed estimator
input. It restates the 12–18-month-old St. Louis investor-delivery prices with
BLS series `CUURS24BSA0`, June 2025 `293.580` to June 2026 `302.095` (factor
`1.029004019347367`). Fixed/item/range values round upward to $50 and square-
foot rates upward to $0.05. The source is all-inclusive and eligible only as a
native Faster Freedom namespace prior. Its historical market does not authorize
a geographic effect or a cross-source Insurance/RealBooks identity.

Catalog v2 also records a labor-share engineering prior and a transparent
mapping to the narrowest historical RealBooks accounting bucket. Those
mappings support descriptive aggregates only; they are not direct scope
labels.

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
