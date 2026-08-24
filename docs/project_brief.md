# Project Brief

## Objective

Build a clean local prototype for estimating regional rehab and repair costs for RealBooks investors.
The first version should be explainable, testable, and useful for learning from actual transaction data.

The prototype should answer one narrow question first:

> Given a rehab expense record with location and category context, what is a reasonable expected cost?

## Current Scope

The starter project is focused on a local baseline pipeline:

1. Load historical transaction-like records.
2. Validate required fields.
3. Clean amounts and category text.
4. Assign a static `region_id`.
5. Build simple categorical features.
6. Train a baseline regression model.
7. Report overall and subgroup error.

This is not a production service yet. Avoid service scaffolding, background jobs, model registries, or external scraping until the data shape and baseline performance are understood.

## Current Repository Shape

- `src/realbooks_cost_model/data/`: canonical transaction schema.
- `src/realbooks_cost_model/features/`: cleaning and feature-prep helpers.
- `src/realbooks_cost_model/regions/`: static geographic region assignment.
- `src/realbooks_cost_model/models/`: baseline model training.
- `src/realbooks_cost_model/evaluation/`: reserved for metric and reporting helpers.
- `src/realbooks_cost_model/personalization/`: disabled-by-default, same-account research challenger; current real support is zero and production personalization is not implemented.
- `tests/`: focused unit tests.
- `data/`: local data folders; contents are intentionally ignored by Git.

## First Modeling Assumptions

- `amount` is the initial target variable.
- Negative amounts are excluded from first-pass modeling.
- Missing amounts are excluded from first-pass modeling.
- ZIP-level region is preferred when available.
- County is the fallback when ZIP is unavailable.
- Metro area is the fallback when county is unavailable.
- State is the final fallback.
- External data should not be scraped or ingested until the source is approved.

## Next Three Implementation Tasks

1. Define and test the canonical transaction schema against a small synthetic fixture that reflects likely RealBooks fields.
2. Add an end-to-end CSV pipeline that reads raw records, validates them, cleans them, assigns `region_id`, and writes a processed dataset.
3. Add evaluation helpers that report MAE, RMSE, median absolute error, and bias overall plus grouped by `region_id` and `category`.

## Open Questions

- What is the actual historical RealBooks transaction schema?
- Are locations attached to properties, transactions, projects, or all three?
- Should refunds, credits, chargebacks, and transfers be excluded or modeled separately?
- Which expense categories should count as rehab or repair costs?
- What Florida regional level is most useful for product decisions: ZIP, county, metro, or market cluster?
- Which external pricing data sources are approved for use?
