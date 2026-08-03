# Property Estimate Persistence

Property estimates use a local SQLite database under the ignored
`outputs/property_estimates/` lane. Schema migration version 1 contains:

- `schema_migrations`;
- immutable `property_estimate_snapshots`; and
- `property_estimate_heads`, which points to the latest snapshot and name.

Save and rename create new snapshots. Duplicate creates a new property estimate
identity. Opening returns the stored calculation unchanged. Recalculation under
a newer catalog or median artifact requires an explicit user action; the old
snapshot remains readable for audit.

Snapshots preserve scope rows, notes, overrides and provenance, contingency,
photos, evidence roles, and all calculation versions. No external service or
private artifact is committed.

