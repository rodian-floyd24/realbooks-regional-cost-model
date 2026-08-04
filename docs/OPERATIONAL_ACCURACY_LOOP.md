# Operational accuracy loop

## Frozen version contract

The accepted baseline is recorded in `data/reference/property_estimator_product_contract.json`. Each estimate, CSV export, and operational snapshot carries the calculation, taxonomy, catalog, median artifact, contingency, application, and product-contract versions. Older snapshots retain their original versions.

## Capture sequence

The authoritative stored sequence is immutable estimate snapshot → contractor
document draft and normalized lines → submitted document → accepted-bid event
→ append-only change orders → reviewed line outcomes → terminal final outcome
→ read-only comparison. Documents reconcile at a versioned one-cent tolerance;
exceptions require reasoned reviewer approval. File-byte and UTF-8-text hashes
have distinct labels. Ambiguous lump sums remain unmapped.

Every write has an authenticated actor. Estimators prepare estimates and
documents; reviewers own acceptance, reconciliation resolution, approved
change orders, accounting resolution, and line review. Administrators may
inspect governance but cannot promote artifacts merely by role. Demo actors
write only explicit demo-origin, gate-ineligible evidence. Manual entry is
labeled **Unsaved what-if comparison** and never enters evidence.

Production-stack review is permitted, not automatically authorized, when
concurrent operators, role workflows, operational-scale documents, mobile use,
deep links, notifications, external integration, or a multi-instance durable
database becomes necessary.

1. Calculate a prospective estimate with stable property and project identifiers.
2. Capture it before reviewing project outcomes. Selected scopes preserve construction and job type, quantity/unit, finish level, inspection completeness, evidence role, fallback, and explicit missing values.
3. Normalize bids to the 56-scope taxonomy only where the mapping is defensible. Keep the document reference, contractor token, original description, labor/material treatment, tax, markup, permits, exclusions, and mapping confidence. Leave ambiguous lump sums unmapped.
4. Append accepted bid, approved change orders, invoices, completion state, final paid amount, final quantities, and variance cause. Approved scope growth is removed from the comparable final amount when diagnosing original-scope pricing error.

The default local store is `outputs/property_operations/property_learning.sqlite`. It follows the repository's ignored-output convention and contains no private aggregate artifact committed to source control.

Only `prospective_live` records may count toward gates. Eligible estimates are
deduplicated by stable property/project pair; comparable bids require a positive
mapped line and are counted by project; completed outcomes require a positive
final paid amount and are counted by independent property. Demo, fixture,
synthetic, backfill, zero-dollar, partial, cancelled, and ambiguous records are
excluded. Set `REALBOOKS_OPERATIONAL_LEARNING_STORE` to a separate temporary
database for demonstrations.

Original contractor document text is private operational evidence. It is stored
only inside the ignored local operational database, is never written to the
median artifact, CSV/PDF aggregate reports, tracked reference manifests, or
committed fixtures, and must not be copied into review documentation.

Construction medians are loaded only when the CSV SHA-256 matches its manifest,
every governed input is present and hashed, and the manifest is production
eligible. The frozen July 31 v1 file is retained as research lineage but is not
served because external and reviewed operational inputs were absent. Until a
complete artifact is built, estimates visibly record
`catalog-fallback.no-median-artifact`.

Reviewed outcomes never mutate an existing median artifact. A rebuild requires
a new artifact version, a recorded promotion decision naming that version, a
new content hash and input manifest, and the ordinary human promotion process.
The frozen research-only v1 version cannot be overwritten.

## Prospective evaluation

The evaluation service calculates median absolute error, WAPE, signed error, underestimation rate, P90/P95 absolute tail error, low/high coverage, and range width. It supports grouping by line, category, property, evidence level, scope, and construction type, plus catalog, hierarchy, confirmed-construction, bid, and override comparisons.

Planning dispersion is not called calibrated uncertainty. Coverage is unavailable until comparable completed outcomes exist. Estimates, bids, and finals retain distinct provenance.

## Governance gates

| Gate | Requirement | Permitted result |
| --- | ---: | --- |
| Intake validation | 25 complete prospective estimates | Evaluate workflow completeness |
| Bid comparison | 20 projects with comparable bids | Measure estimate-to-bid error |
| Early outcomes | 15 completed projects | Diagnostic analysis only |
| Calibration candidate | 30+ independently linked completed properties | Test interval calibration |
| Accuracy claim | Larger, stable, multi-market prospective sample and Raymond's decision | Consider an external claim |

These thresholds are governance gates, not permanent statistical laws. Passing them never auto-promotes evidence. Promotion additionally requires comparable scope/quantity, real property/project linkage, temporal validity, resolved accounting, enough independent properties, and prospective improvement over the current fallback.
