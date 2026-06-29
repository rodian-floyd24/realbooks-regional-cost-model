# Current State

Date: 2026-06-12. Audience: anyone (including Aaron, Michael, Olga) who needs
the honest one-page status.

## Thesis

RealBooks predicts rehab costs from **RealBooks transaction data and seed
pricing priors**. External real-estate/geospatial APIs improve the **location
and property-context feature layer only**. Geography stays a candidate
explanatory feature until out-of-sample validation proves it improves the
cost model.

## What works (canonical)

- **Cost resolution** — `pricing.resolve_price_for_location`: service
  category + ZIP → estimate with support counts, credibility weight,
  confidence label, warnings, and a full fallback trace
  (ZIP → nearest credible ZIP → zone → county → CBSA → state →
  service-category baseline). Runs on minimum inputs with no enrichment and
  no network. Built on Aaron's K5 2023 Sarasota history (1,169 cleaned rows).
- **Data loading/validation** — cleaned-transaction schema, ZIP-as-string
  normalization, optional job-scope fields (nullable, backward compatible),
  and provenance stamping (`data/provenance.py`: `source_type` × `cost_role`;
  only RealBooks transactions may be ground truth).
- **Location enrichment (new)** — `geo/enrichment.py` + `geo/providers/`:
  live, verified, keyless adapters for the Census Geocoder, Sarasota County
  GIS, Manatee County GIS, FEMA NFHL, and OSM Overpass; env-gated clients for
  Census Data API, Regrid, ATTOM, Google Geocoding/Places. All optional;
  failures degrade to warnings. Enrichment attaches **context only** to a
  price resolution — it never changes the estimate.
- **Evaluation harness** — repeated-split out-of-sample validation
  (100 splits, test 0.20, seed 42, MAE-primary with log-MAE, paired
  improvement, bootstrap 95% CIs), grouped validation, scope
  residualization, and candidate-feature evaluation, all against the
  service-category-median baseline.
- **Receipt promotion (new)** — `reconciliation/`: the step the triage layer
  stops short of. Triaged receipt lines are reconciled against K5
  (exact/probable/extract-unique plus tax-rounding/split-receipt/refund/
  many-to-one duplicate diagnostics), high-confidence duplicates are withheld, and
  genuine-new lines are promoted to `realbooks_transaction`/`ground_truth_label`
  and surfaced with a `scope_quantity` proxy that feeds the ADR 0004 residualizer.
  Pipeline: `reconciliation.pipeline.triage_to_scope_frame`. See ADR 0007. Scope
  goes live once the receipt extraction captures `quantity` (the next ingestion
  enhancement); until then the scope feed is an honest no-op.

## What's experimental (not canonical, opt-in)

- Cluster-built candidate pricing zones (ADR 0003) — latest run: **null
  result**; nothing cleared the promotion bar.
- Scope residualization on real K5 data is currently a **documented no-op**
  (no numeric scope fields exist yet; ADR 0004).
- Static zone vocabularies, RandomForest baseline, legacy 3-tier blend
  (`modeling/`) — fenced support/legacy layers.

## What is intentionally NOT claimed

- **No geographic pricing zone is validated.** ZIP, zone, county, CBSA,
  tract, block group, parcel, flood zone, and supplier proximity are
  candidate features/context. Out-of-sample, the service-category median
  baseline still beats geographic segmentation.
- External data never asserts a rehab cost. Parcel/census/flood/supplier
  data are `context_feature`; permits/procurement/cost guides would enter as
  weak labels or priors with strictly lower credibility than RealBooks
  transactions. No broad free Sarasota-area residential line-item
  rehab-invoice database exists.
- Estimates are directional with credibility diagnostics, not production
  quotes; credibility weights are engineering priors, not learned parameters.

## Next engineering step

Wave 1 of the data roadmap (`docs/DATA_SOURCES.md`): Sarasota/Manatee permit
valuations + parcel/appraiser joins + flood context, ingested through the
provenance framework, then evaluated baseline-first
(`docs/EVALUATION_PROTOCOL.md`) before any credibility-weight increase.
