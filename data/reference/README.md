# Reference Data Notes

This directory stores small, stable lookup and reference files that are safe to
track. Generated local priors and private client-derived artifacts remain
ignored unless explicitly reviewed for source rights and data sensitivity.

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
