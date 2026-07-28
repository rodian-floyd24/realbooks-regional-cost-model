# Data Sources

## Governed modeling lanes (2026-07-22)

| Lane | Current role |
|---|---|
| Faster Freedom predefined scopes | Initial static catalog prior |
| RealBooks scope proxy aggregates | Descriptive old-taxonomy support; never direct scope credibility |
| Public state/metro profiles | Static broad-geography benchmark prior |
| Canonical billing events | Primary positive-cost labels |
| Legacy projects/tasks | Separate historical target |
| Derived job table | Descriptive episode research |
| External benchmarks | Priors and plausibility checks |
| Municipal permits | Weak auxiliary signals after deduplication/entity resolution |
| Synthetic rows | Stress tests and cold-start scenarios |
| Estimate requests/outcomes | Future supervised-learning lane |

No auxiliary lane is naively pooled as equal-weight transaction truth.

Every source is classified on two axes: **`cost_role`** (what it may do to
the model) and **access** (internal / free public / paid optional). The
provenance schema (`data/provenance.py`) enforces this at ingestion: every
row carries `source_type` + `cost_role`; only RealBooks transactions may be
`ground_truth_label`; `*_context` sources can never populate the target.

**State plainly:** no broad free Sarasota-area residential line-item
rehab-invoice database exists. Free public data is weak cost evidence or
context — never ground truth.

## By cost role (descending trust within each tier)

### Ground-truth labels
| Source | `source_type` | Access | Notes |
|---|---|---|---|
| RealBooks internal transactions (K5 2023, future live data) | `realbooks_transaction` | internal | The only ground truth. Strictly highest credibility weight. |

### Weak cost labels (descending trust; capped at credibility weight 0.5 until proven)
| Source | `source_type` | Access | Notes |
|---|---|---|---|
| Local building-permit valuations (Sarasota, Manatee, Charlotte, North Port) | `permit_valuation` | free public | Owner/contractor-declared valuations; coverage good, precision weak. Wave 1. |
| Public procurement/award records | `public_procurement_award` | free public | Actual renovation-style awarded costs — which is why they outrank housing/program datasets (e.g. HUD) for cost-modeling utility. But government scope, prevailing wage, and bid dynamics mean costs do **not** transfer one-to-one to investor rehab: sanity/range checks, never direct labels. Wave 2. |
| Manually collected local quote ranges | `manual_quote_range` | internal (manual) | Existing Angi-style manual templates; small n, honest provenance. Wave 2. |
| Public cost-guide ranges | `public_cost_guide` | free public | National/regional priors; lowest trust. Wave 2. |

### Benchmark priors
- Faster Freedom / BRRRS scope catalog — internal static planning prior,
  integrated as the default scope-planning lane with workbook cell and
  snapshot-hash lineage. It never counts as an observed outcome.
- Scope geography profiles — public state renovation indices rebased to the
  Florida catalog anchor and Florida metro labor indices. They initialize the
  static catalog side only; they are not learned geographic transaction truth.
- HUD program datasets — secondary benchmark/program context only.

### Context features (never the target)
| Source | `source_type` | Access | Adapter |
|---|---|---|---|
| County parcel/property-appraiser data (Sarasota, Manatee) | `parcel_context` | free public | `geo/providers/{sarasota,manatee}_gis.py` (live, verified) |
| County GIS layers (zoning, land use, footprints) | `parcel_context` | free public | same |
| Census tract/block-group/CBSA/ZCTA geography | `census_context` | free public | `census_geocoder.py` (keyless), `census_api.py` (free key) |
| FEMA flood/disaster layers | `flood_context` | free public | `fema.py` (NFHL, keyless) |
| OSM supplier proximity | `supplier_context` | free public | `overpass.py` (fair-use, cached) |
| BLS labor/material inflation context | `macro_context` | free public | Wave 3 (documented, unbuilt) |
| Regrid / ATTOM / Google | `parcel_context` / geocoding | paid optional | `paid.py`, env-gated |
| xBD disaster imagery | research backlog | free | not in scope |

## Acquisition waves (deferred build order; each ends at an evaluation gate)

- **Stage 0 (done this pass):** provenance schema + thin ingestion framework
  (`stamp_frame` → `validate_cost_frame_provenance`).
- **Wave 1:** Sarasota/Manatee/Charlotte/North Port permits + parcel/appraiser
  GIS + flood joins (same county access points; flood is high-relevance for
  FL substantial-improvement/permitting workflows).
- **Wave 2:** procurement/award records + manual benchmark table from
  localized cost guides and contractor quotes.
- **Wave 3:** OSM supplier proximity joins + census demographic join layer +
  BLS macro drift (lowest-priority context). The geocoder itself is already
  foundational in the provider stack — wave 3 is the join layer, not geocoding.

**Promotion gates (both required to advance a wave):**
1. *Ingestion-correct* — rows pass provenance validation with correct
   `source_type`/`cost_role`/`geography_precision` stamping.
2. *Modeling-justified* — the wave's features/weak labels are evaluated
   against the service-category-median MAE baseline
   (`docs/EVALUATION_PROTOCOL.md`) and earn weight only on demonstrated
   out-of-sample lift. Until both hold, later waves stay documented-but-unbuilt.
