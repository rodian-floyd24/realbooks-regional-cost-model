# RealBooks rehab integration architecture

## Boundary

Aaron's `Data_Model_Reference_2026-06-11.md` defines the canonical shared
SQLAlchemy/MariaDB schema. This repository does not redefine those ORM models.
It accepts one canonical separated-JSON transport, validates the production
relationships, and creates estimator inputs behind a governed adapter. The
domain adapter is decoupled from SQLAlchemy and database transport concerns;
lossy flattened CSV is explicitly not accepted.

```text
Project --logical--> Asset
   |
   +--physical--> RehabCalculation --physical--> RehabCalculationItem
                           |
                           +--physical--> RehabRegion

RehabCategory --physical--> RehabProperty
                           (approved UID crosswalk)
RehabCalculationItem ---------------------------> estimator scope line
```

`RehabCalculationItem` has no production foreign key to `RehabProperty` or
`RehabCategory`; it stores historical labels. The dashed conceptual mapping is
therefore accepted only when the versioned crosswalk contains actual production
UIDs plus reviewed evidence. Name-only matches are never identity matches.
Each approved mapping's `source_hash` must equal the stable taxonomy digest over
the reviewed category/property UIDs, links, labels, cost types, and units;
otherwise ingestion fails closed. The full cohort hash remains separate row
lineage and does not force re-review after an unrelated export.

## Validation and dispositions

The adapter in `src/realbooks_cost_model/integration/realbooks_rehab.py`
requires positive integer production identifiers, stable project-to-asset and
calculation-to-project links, tenant equality through `account_id`, active
parents (`delete_timestamp IS NULL AND is_archived = 0`), an existing active
region, item-to-calculation linkage, property-to-category linkage, and a unit
derived from `RehabProperty.unit`. A missing `Asset.entity_id` is preserved as
source evidence and rejected. The adapter never manufactures identifiers or
turns missing values into zero.

Every source item receives one explicit disposition:

- `admitted`: canonical graph, reviewed UID mapping, and unit agree;
- `quarantined`: potentially repairable ambiguity such as unit conflict;
- `unmatched`: no approved production-property/scope identity;
- `rejected`: invalid canonical graph, inactive record, or tenant/linkage
  violation.

Canonical fields, estimator derivations, governed sidecar evidence, and
proposed future production fields remain separate in the output contract.
Every disposition also retains the item record and best-available resolved
parent IDs/timestamps, including for rejected, quarantined, and unmatched
items. The machine-readable transport schema is generated from the runtime
Pydantic model with `python scripts/build_realbooks_rehab_export_schema.py`
and is checked for drift in the test suite.
Historical `RehabCalculationItem.typical_cost` is always
`system_allowance`. It is never relabeled as a user override, bid, contract,
invoice, or final-paid outcome.

## Read-only canonical export

`scripts/export_realbooks_rehab.py` opens one `REPEATABLE READ` transaction,
asserts `@@tx_read_only = 1` before any source `SELECT`, verifies a UTC database
session, explicitly projects the seven canonical tables, then rolls back and
closes. It writes separated JSON only to a newly created ignored/external
private path with mode `0600`; it neither overwrites nor prints private rows.
Install the clean-clone dependency with `pip install -e '.[realbooks-database]'`.

The configured development database principal can `SELECT`, but its grant set
is not least-privilege read-only. The exporter therefore proves and enforces a
read-only transaction for every run. Before broader staging use, a database
administrator should provision a dedicated principal limited to connection and
`SELECT` on the required schema (plus metadata reads needed for schema checks),
then rotate the local secret. Transaction enforcement remains defense in depth;
it is not a substitute for least-privilege grants.

The current audited count gate is 652 active items linked to 124 active
calculations and uses no timestamp cutoff. The 613/116 lane is explicitly named
`reconstructed_historical_cohort_2026-08-16`: it combines current active status
with an exclusive `item.create_timestamp < 2026-08-17T00:00:00Z` filter. It is
not an immutable August 16 snapshot and cannot reconstruct later updates,
archives, or deletes. Referenced inactive Project/Asset/Region rows remain in
the transport so they receive item-level dispositions; nullable `region_id`
values are preserved and rejected as `missing_region_link`.

`source_snapshot_sha256` uses `realbooks-rehab-snapshot-c14n.v1`. Its canonical
JSON envelope includes `schema_version`, `catalog_version`, `source_system`, the
canonicalization version, cohort name/query/cutoff, `snapshot_as_of`, and every
UID-sorted canonical table array. It excludes its own digest field,
`exported_at`, source identities, scope-review sidecars, and unit assertions.
The separate `taxonomy_snapshot_sha256` uses
`realbooks-rehab-taxonomy-c14n.v1` over sorted category UID/name/display name
and property UID/category link/name/display name/cost type/unit; it excludes
cohort rows, timestamps, descriptions, and `typical_cost`. The byte-level
private-file `transport_sha256` is computed separately, avoiding self-reference.

`scripts/build_realbooks_uid_crosswalk_candidates.py` consumes only a
hash-verified private export and the tracked 56-scope catalog. It writes a
scope-to-canonical-UID candidate table and item review queue under ignored
private/processed paths, both mode `0600`. Exact normalized-label matches are
still `quarantined`, confidence/reviewer fields stay blank, ambiguous or
unmatched cases remain explicit, and the builder can never emit `approved`.

## Current evidence boundary

The local working copy contains ignored privacy-safe historical aggregates
reporting 613 items and 116 calculations plus an untracked 164-label-pair review
log. Those source artifacts are unavailable in a clean clone. The tracked
checkout contains only their governed safe claims/results; it does not contain
private rows or canonical UIDs. During the 2026-08-18 audit, authorized
development-database canonical exports,
UID candidate queues, and row-level reconciliations were generated only under
gitignored private/processed paths. Their hashes and aggregate dispositions are
recorded in the ingestion manifest.

The committed production crosswalk remains intentionally header-only. For the
development-database reconstruction that reproduces the 613/116 count gate,
the strict adapter produced 607 rejected and 6 unmatched records, with no
admissions. Name-only candidate discovery found 474 items with a possible
scope/property UID pair and left all of them quarantined for review; 139 were
unmatched. Those candidate results are development discovery evidence, not
approved production identity. All 6 historical records that reached the
mapping gate also had null quantity, so mapping review alone cannot make them comparable or
admissible. The source rows, reviewer queue, and reconciliation rows
must remain uncommitted.
