# Codex Instructions

This repository is a local prototype for RealBooks regional rehab-cost estimation.

## Working Principles

- Keep the first implementation simple, explainable, and testable.
- Prefer small modules under `src/realbooks_cost_model/`.
- Do not turn this into a notebook-only workflow.
- Keep raw data immutable and out of Git.
- Do not add external scraping or vendor integrations without explicit approval.
- Document assumptions when real data is unavailable.
- Add focused tests for schema, cleaning, region assignment, modeling, and evaluation behavior.

## Current Priority

Build toward a baseline pipeline:

1. Validate transaction records.
2. Clean amounts and category fields.
3. Assign static regions.
4. Train a baseline model.
5. Evaluate overall and by region/category.

Avoid production service scaffolding until the data shape and baseline quality are clearer.
