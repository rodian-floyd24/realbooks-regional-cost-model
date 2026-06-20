# External Renovation-Cost Seed Ingestion

Status: opt-in research prototype; disabled by default; Wave 2.

## Decision and boundaries

Public cost-guide estimates belong in Wave 2 of the deferred-ingestion roadmap
because `docs/DATA_SOURCES.md` classifies public cost-guide ranges as low-trust
priors. They can help benchmark scope and unit costs after the higher-value
permit/parcel work, but they are not observed transactions, geographic support,
or training truth. The one-shot path does not schedule refreshes and does not
wire external records into `pricing.resolve_price_for_location()`; that requires
a separate reviewed blending decision and compatible units.

The earlier compliance-gate section was removed from the active request, so no
site receives a compliance verdict in this change. Before enabling live fetches,
the operator remains responsible for confirming current robots rules, terms,
and pricing-data reuse rights. The client still checks `robots.txt`, honors its
`Crawl-delay`, stops on a disallowed path, and never retries a 4xx response; none
of those technical controls substitutes for permission to reuse data.

## Schema

`ExternalSeedRecord` is additive to the BRRRS-specific `SeedPricingRecord`.
External pages cannot truthfully supply BRRRS workbook cells, CPI assumptions,
or workbook versions, so coercing them into that class would create false
lineage. Every external record includes:

- `source_site`, `source_url`, and UTC `retrieved_at`;
- native `geo_key` and `geo_granularity` (`zip`, `city`, `metro`, `state`,
  `regional`, or `national`); ZIP keys remain five-character strings;
- controlled `taxonomy_node` plus its parent `taxonomy_category`;
- `scope_tier`, `value`, controlled scope `unit`, and verbatim
  `raw_scope_label`;
- `source_context`, documenting source-side multipliers and any baseline
  scenario used to calculate a value;
- orthogonal `quality_tier`, `room_or_area`, and `cost_component` fields;
- taxonomy mapping method/confidence/review flags and a stable `record_hash`;
- hard-false `eligible_for_training_truth` and `eligible_for_geo_support`.

The record hash identifies source + page + geography + raw scope + quality +
room + component. Price and retrieval time are excluded so a refreshed price
updates the same logical CSV row rather than duplicating it.

## Enabling a source

No source runs unless named explicitly:

```bash
python scripts/ingest_external_seeds.py \
  --enable cost-to-renovate \
  --target-state FL
```

Valid names are `property-blueprint`, `house-remodel-cost`, and
`cost-to-renovate`; repeat `--enable` and `--source-url` for multiple sources.
Raw HTML and retrieval metadata are cached under `.cache/external_seed/`, and
the idempotent combined output defaults to
`data/processed/external_seed_costs.csv`. Re-parsing a cached URL does not make
another request.

`--target-state` is required to apply Cost To Renovate's location factor. The
site accepts ZIP input but its live payload exposes only a state multiplier, so
the emitted geographic key is the state (for example `FL/state`), never the ZIP.

## Adapter and parsing contract

Each source implements `fetch -> parse -> normalize -> validate` behind
`ExternalSeedAdapter`. Fetching uses a descriptive user-agent, at least one
second between requests plus jitter, robots crawl delays, cached raw responses,
and bounded exponential backoff for transient errors. Parsing isolates each
result card, logs malformed cards as structured failures, and continues with
other records. Normalization uses the existing deterministic rehab crosswalk;
unknown or ambiguous labels remain `other_review`/manual review instead of
creating categories.

The committed HTML fixtures are synthetic snapshots and tests never use the
network. They cover both fallback result cards and the live page structures:
Property Blueprint's embedded US calculator model, House Remodel Cost's
published project-range JavaScript, and Cost To Renovate's server-rendered
Next.js project/multiplier payload.

## Live run: 2026-06-20

An explicitly enabled Florida run produced 358 unique rows in
`data/processed/external_seed_costs.csv`:

| source | records | native geography | scope detail |
| --- | ---: | --- | --- |
| Property Blueprint | 108 | US national | 9 project scenarios + 99 category-share line items |
| House Remodel Cost | 11 | US national | scoped project ranges, stored as range midpoints |
| Cost To Renovate | 239 | Florida state | live national averages × source FL factor 0.92 |

The second run inserted zero and updated all 358 rows, confirming idempotency.
Property Blueprint values use the source's US calibration and scope multiplier
with neutral/default 1.0 size, layout, site, and context assumptions; those
assumptions and category shares are recorded in `source_context`. Cost To
Renovate supplies no sub-state signal despite its ZIP input, and House Remodel
Cost's published ranges are national. None of these rows is ZIP evidence.
