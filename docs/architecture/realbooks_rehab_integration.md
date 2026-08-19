# RealBooks rehab integration architecture

## Boundary

Aaron's `Data_Model_Reference_2026-06-11.md` defines the canonical shared
SQLAlchemy/MariaDB schema. This repository does not redefine those ORM models.
It accepts a transport-neutral export, validates the production relationships,
and creates estimator inputs behind a governed adapter.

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
Each approved mapping's `source_hash` must equal the canonical export hash
from which its production UIDs and labels were reviewed; otherwise ingestion
fails closed.

## Validation and dispositions

The adapter in `src/realbooks_cost_model/integration/realbooks_rehab.py`
requires positive integer production identifiers, stable project-to-asset and
calculation-to-project links, tenant equality through `account_id`, active
parents (`delete_timestamp IS NULL AND is_archived = 0`), an existing active
region, item-to-calculation linkage, property-to-category linkage, and a unit
derived from `RehabProperty.unit`. It never manufactures identifiers or turns
missing values into zero.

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

## Current evidence boundary

The checkout contains privacy-safe aggregates reporting 613 active items and
116 active calculations, plus a 164-label-pair review log. It does not contain
the authorized row-level export or production `RehabCategory.uid` and
`RehabProperty.uid` values. Consequently the canonical crosswalk is
intentionally header-only and the manifest reports row-level reconciliation as
blocked. Run the documented private reconciliation command only with an
authorized export; the source and resulting private rows remain ignored.
