# Property Estimate Persistence

Property estimates use a local SQLite database under the ignored
`outputs/property_estimates/` lane. Schema migration version 3 contains:

- `schema_migrations`;
- immutable `property_estimate_snapshots`; and
- `property_estimate_heads`, which points to the latest snapshot and name; and
- `property_estimate_override_events`, keyed by a stable override-event ID so
  repeated snapshots or renames cannot duplicate one user edit.

Save and rename create new snapshots. Duplicate creates a new property estimate
identity. Opening returns the stored calculation unchanged. Recalculation under
a newer catalog or median artifact requires an explicit user action; the old
snapshot remains readable for audit.

Snapshots preserve scope rows, notes, overrides and provenance, contingency,
photos, evidence roles, and all calculation versions. No external service or
private artifact is committed.

Each snapshot also stores indexed state code, county FIPS, and stable
pricing-zone ID beside the immutable JSON. Reviewed v1/v2→v3 migrations
backfill those identity columns and unique override events without
recalculating the snapshot. A copied estimate marks inherited adjustments as
`copied_override`; it is not confused with a new manual judgment. Unknown,
unversioned, and future schema versions fail closed.
