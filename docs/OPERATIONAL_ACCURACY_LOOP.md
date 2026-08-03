# Operational accuracy loop

## Frozen version contract

The accepted baseline is recorded in `data/reference/property_estimator_product_contract.json`. Each estimate, CSV export, and operational snapshot carries the calculation, taxonomy, catalog, median artifact, contingency, application, and product-contract versions. Older snapshots retain their original versions.

## Capture sequence

1. Calculate a prospective estimate with stable property and project identifiers.
2. Capture it before reviewing project outcomes. Selected scopes preserve construction and job type, quantity/unit, finish level, inspection completeness, evidence role, fallback, and explicit missing values.
3. Normalize bids to the 56-scope taxonomy only where the mapping is defensible. Keep the document reference, contractor token, original description, labor/material treatment, tax, markup, permits, exclusions, and mapping confidence. Leave ambiguous lump sums unmapped.
4. Append accepted bid, approved change orders, invoices, completion state, final paid amount, final quantities, and variance cause. Approved scope growth is removed from the comparable final amount when diagnosing original-scope pricing error.

The default local store is `outputs/property_operations/property_learning.sqlite`. It follows the repository's ignored-output convention and contains no private aggregate artifact committed to source control.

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
