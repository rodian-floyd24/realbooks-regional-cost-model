# RealBooks Regional Cost Model Executive Proposal

## Objective

RealBooks should estimate rehab costs from location plus item/service category by combining Seed Data, Live Transaction Data, support-aware ZIP/geography fallback, and eventually investor personalization. The current goal is an auditable MVP foundation, not production forecasting software.

## Current MVP Status

The current demo shows a user-facing estimator contract: ZIP + service category -> estimate, low/high range where available, support count, fallback path, credibility weight, warnings, and raw JSON. Synthetic demo data is used by default. Cleaned K5 / RealBooks historical transaction data can be used from processed, validated files only.

Implemented MVP capabilities include ZIP preservation, schema validation, provisional Sarasota pricing-zone assignment, Sparse ZIP Inheritance, support-aware fallback, and credibility-weighted estimates. The output is explainable enough for demo review with Aaron and Michael.

## Three-Tier Model

Level 1: Seed Data. Initial calculator assumptions, engineering priors, and approved benchmark values provide a starting point when transaction support is limited.

Level 2: Live Transaction Data. Validated RealBooks/K5 observations should increasingly outweigh seed or fallback assumptions as support count grows. This is the Credibility Transition.

Level 3: Personalization. A disabled-by-default research design now specifies same-account eligibility and evaluation, but investor-specific production adjustments remain future work. Personalization must wait until the regional baseline is stable and enough investor-level history exists to avoid noisy, overfit adjustments.

## Recommended Path

Path B: ZIP inheritance + provisional pricing zones + credibility weighting using an open-source Python stack.

This path fits the current data volume and keeps the MVP explainable. It supports Seed Collapse when local ZIP support is weak, routes sparse cases through broader or nearby credible geography, and keeps the Service-Category Baseline available as the conservative primary benchmark.

## Why Path B Is Recommended

Static ZIP tables alone are simple, but sparse ZIPs can be unstable and may overclaim precision. Dynamic clustering or advanced ML could become useful later, but it is premature with limited validated transaction support and would be harder to explain in a kickoff-stage MVP.

Path B is the practical middle ground. It is open-source first, auditable, compatible with pandas/scikit-learn-style workflows, and can be measured with holdout validation before geography is promoted as a true pricing signal.

## Geographic Validation Status

Current Sarasota zones are provisional. The existing validation work checks ZIP, county, and CBSA relationships and compares geographic grouping strategies against service-category medians.

Current validation indicates the Service-Category Baseline remains the strongest primary benchmark. Geography is useful as a support-aware fallback and validation feature, but current zones should not be treated as final pricing zones until they improve holdout validation.

Dynamic clustering should wait until there is more validated transaction support across ZIPs, categories, and projects.

## Data Strategy

RealBooks live transaction data should become the preferred source once there is enough validated support. K5/historical transaction ingestion should continue with audit checks for row-count deltas, schema drift, changed records, weak keys, and limitations.

External data should remain benchmark or prior information, not ground truth. Processed and validated files should be separated from raw private data, and ZIP codes must remain strings throughout the workflow.

## External Source / Angi Position

Angi/public data may be useful as diagnostic Seed Data or benchmark context, but it should remain diagnostic unless legal and business approval authorizes broader use. The MVP should not scrape live websites, bypass access controls, or introduce paid data dependencies without approval.

## Next Steps

1. Harden baseline and holdout evaluation metrics.
2. Continue K5/RealBooks transaction ingestion and audit reporting.
3. Strengthen ZIP/county/CBSA validation and zone diagnostics.
4. Keep Path B as the current MVP direction.
5. Delay dynamic clustering until transaction support is broader.
6. Delay personalization until the regional baseline is stable.
7. Keep the demo open-source first and presentation-ready without claiming production readiness.
