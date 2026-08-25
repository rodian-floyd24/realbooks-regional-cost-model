# Scope mapping governance v2 progress

Status: `NOT_PROMOTED_MANUAL_REVIEW_REQUIRED`.

The current source artifacts reproduce 11,518
Insurance families across 11,649 source rows. The
historical v1 mapping retains 3
rule-approved exact families and 110
candidate families remain pending governed human sign-off. There are still
0 human-reviewed decision records and
0 active human-reviewed exact approvals.

## Aggregate progress

| State | Families |
|---|---:|
| Historical rule-approved exact | 3 |
| Quarantined | 11,515 |
| Pending human sign-off | 110 |
| Human decision records | 0 |
| Current human-reviewed families | 0 |
| Active human exact approvals | 0 |
| Active human rejections | 0 |
| Active human deferrals | 0 |
| Expired final v2 decisions | 0 |
| Future final v2 decisions | 0 |
| Stale-bound final v2 decisions | 0 |
| Proposed component relationships | 1 |
| Proposed assembly candidates | 8 |
| Proposed rejected | 100 |
| Proposed deferred | 1 |
| Unreviewed | 11,405 |
| Unit compatibility blockers | 10,581 |
| Action compatibility blockers | 9,625 |
| Grain/relationship blockers | 3,571 |

The proposed component, assembly, rejected, and deferred counts are from the
existing semantic candidate compilation; they are not human decisions.
`component_of` and `assembly_candidate` remain non-pricing relationships and
cannot imply unit conversion, component summation, or all-in truth.

## Workflow and serving boundary

Use `python scripts/review_insurance_scope_family.py --family <opaque-family-id>`
to inspect one local family. The CLI is read-only and prints immutable source,
candidate, compatibility, normalization, lineage, and downstream-impact
fields. Decisions live in a separate append-only private input and bind the
exact family, variant, effective interval, source version/hashes, candidate,
and compatibility result. A non-empty ledger is accepted only when the operator
independently supplies its current decision-set digest through
`REALBOOKS_SCOPE_DECISION_SET_SHA256`; neither the ledger nor its tracked
aggregate state can authorize its own current digest. An absent variable trusts
only the canonical empty decision set and therefore fails closed for any
non-empty or missing expected ledger.

Any accepted decision-set change marks the configured mapping, canonical
evidence, estimator/evaluation, release, public bundle, and deployment
attestation dependencies stale. It never rebuilds or promotes them
automatically. The accepted release remains `unified-pricing-release.2026-08-19.v2`.
Its tracked-input fingerprint includes the new display-only configuration and
loader, but no model, head, mapping decision, or production promotion changed.

The calculator's category order, display labels, stable-scope presentation
rules, and allowlisted display metadata now load from
`calculator_presentation_taxonomy.v2.json`. Pricing identities and serving
semantics remain stable scope IDs.

Quorum counts independent families, properties, projects, and markets—not
duplicated rows, repeated snapshots, or component children. Meeting a quorum
is necessary evidence for its stated use and never automatic approval.

This report is aggregate-only. It contains no source-family examples, private
rows, reviewer identifiers, or absolute local paths.
