# External Feature Bitemporal Contract

Schema version: `external-feature-bitemporal.v1`

Implementation: `src/realbooks_cost_model/external/bitemporal.py`

Decision: ADR 0015

## Observation fields

| Field | Type | Meaning |
| --- | --- | --- |
| `source_id` | nonempty string | Stable provider/adapter identifier. |
| `series_id` | nonempty string | Stable source series or measure identifier. |
| `mechanism` | controlled enum | `labor_price`, `material_price`, `contractor_supply`, `demand_shock`, `permit_friction`, `property_context`, `broad_price_level`, or `benchmark_prior`. |
| `geo_type` | nonempty string | Grain of `geo_id`, such as `county`, `cbsa`, `state`, or `national`. |
| `geo_id` | nonempty string | Stable code at the declared grain; names are not join keys. |
| `geography_type`, `geography_id`, `geography_vintage` | strings | Canonical geography identity and its source/delineation vintage; legacy geo fields must agree. |
| `scope_or_trade_id` | nonempty string | Controlled scope, occupation, industry, or all-scope identifier. |
| `scope_type`, `scope_id` | strings | Canonical scope grain and identifier; legacy scope must agree. |
| `reference_start`, `reference_end` | dates | Period measured by the observation. Start may not exceed end. |
| `release_date` | date | Date the value became public. It is not the ingestion date. |
| `available_at` | timezone-aware datetime | Earliest timestamp at which a historical request may use the release. |
| `ingested_at` | timezone-aware datetime | UTC-normalized time the snapshot entered this repository. It may not precede release. |
| `vintage` | nonempty string | Source-defined release/snapshot vintage. |
| `source_vintage` | nonempty string | Canonical source vintage; legacy `vintage` must agree. |
| `revision_status` | controlled enum | `preliminary`, `revised`, `final`, or `unknown`. |
| `value` | nullable float | Observed value. Null means unavailable, never neutral. |
| `unit` | nullable string | Required for every present value. |
| `base_period` | nullable string | Reference/base period for an index when applicable. |
| `source_role` | controlled enum | `observed_mechanism`, `temporal_index`, `diagnostic`, `benchmark_prior`, `plausibility_bound`, or `outcome_label_prohibited`. |
| `training_eligible` | boolean | False for missing observations and prohibited roles. This is feature eligibility, never permission to treat the row as an outcome label. |
| `missing_reason` | controlled nullable enum | Required exactly when `value` is null. |
| `source_url` | nullable string | Primary source or retrieval endpoint. |
| `redistribution_status` | nullable string | Licensing/redistribution restriction when applicable. |
| `transformation_version` | nullable string | Version of a source-specific normalization. |
| `raw_snapshot_checksum` | string | Immutable source-snapshot checksum or an explicit legacy-metadata marker. |
| `license_or_terms_note` | string | Source terms/licensing note retained with the observation. |

Controlled missing reasons are `unresolved_geography`, `unpublished`,
`disclosure_suppressed`, `unavailable_as_of`, `unsupported_scope`,
`source_error`, `invalid_observation`, `not_applicable`, and `unknown`.

## Natural keys and revisions

One released version is keyed by source, series, mechanism, geography,
scope/trade, reference interval, release date, and source vintage. Conflicting
availability timestamps, checksums, values, or metadata with the same key are
rejected. A series query omits the temporal/version
fields; historical selection then chooses the latest permissible release,
followed deterministically by revision rank, vintage, ingestion time, and
reference dates.

## Join artifacts

`historical-as-of-join.v1` admits only
`available_at <= prediction_timestamp`. Both timestamps are timezone-aware and
normalized to UTC before comparison.
An unavailable query returns `unavailable_as_of`; a released suppressed value
retains `disclosure_suppressed`.

`current-dollar-restatement.v1` is incompatible by schema and API. It records
`restatement_base_period`, `index_vintage`, `restatement_generated_at`,
labor/material share assumptions, and `transformation_formula_version`.
Mode-specific artifact filenames are enforced.

## Geographic identity

`geo/identity.py` carries input ZIP, normalized ZIP, optional property/geocode
fields, stable FIPS/CBSA fields, resolution method/confidence, crosswalk
source/vintage, CBSA delineation vintage, and all weighted memberships. Partial
membership coverage remains missing; it is never renormalized.

For authoritative ZIP allocation, pin an official HUD-USPS quarterly snapshot
and declare whether `RES_RATIO`, `BUS_RATIO`, `OTH_RATIO`, or `TOT_RATIO` is the
weight basis. RealBooks housing use cases should normally justify and use
residential-address ratio. The repository's current K5 table is a prototype
subset and must not be relabeled as a full official snapshot.

## Primary source semantics

- [HUD-USPS ZIP crosswalk](https://www.huduser.gov/portal/datasets/usps_crosswalk.html),
  accessed 2026-07-23: quarterly snapshots, one-to-many membership, and address
  ratio definitions.
- [Census CBSA delineation files](https://www.census.gov/programs-surveys/metro-micro/about/delineation-files.html),
  accessed 2026-07-23: July 2023 OMB delineations based on 2020 standards.
- [BLS OEWS documentation](https://www.bls.gov/oes/oes_doc.htm), accessed
  2026-07-23: reference-year documentation and area-definition files.
- [BLS PPI presentation](https://www.bls.gov/opub/hom/ppi/presentation.htm),
  accessed 2026-07-23: interim revisions and finalization four months after
  original publication.
