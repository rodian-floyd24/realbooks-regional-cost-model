# RealBooks Regional Rehab-Cost MVP Scope

## Goal

The MVP estimates renovation/project item costs from a user-provided location and item category.

## Primary Data Source

The primary source is internal RealBooks/Aaron historical transaction or project-cost data.

## First Output

The first output is a predicted price estimate for each requested item.

## Geography Strategy

The MVP uses regional cost zones as the main geographic abstraction. If a ZIP-level estimate is too sparse, the estimator falls back to regional zone, county, state, and finally global item/category medians.

## Legal/Data Acquisition Constraint

The MVP must not use scraped, authenticated, private, or restricted third-party data unless explicitly approved. External data may be added later only as approved benchmark or enrichment data.

## Non-Goals

The MVP does not need:

- production UI
- national coverage
- complex ML
- live API integrations
- unapproved scraping
- contractor identity data
