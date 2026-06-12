---
name: realbooks-data-contract
description: Use when designing, validating, or reviewing RealBooks transaction schemas, collection templates, CSV/XLSX ingestion, required columns, and data-quality rules.
---

# RealBooks Data Contract Skill

## Purpose

Use this skill when working with RealBooks historical transaction data, manual collection templates, schema validation, or data-quality audits.

The core rule: no credible model exists without a stable data contract.

## Canonical Transaction Concepts

A RealBooks transaction record should support:

- Record ID or observation ID.
- Project ID.
- Property ID.
- Vendor ID, if available but leakage-sensitive.
- Service category.
- Subcategory.
- Item name raw.
- ZIP code.
- City.
- County.
- State.
- CBSA, if available or derivable.
- Zone ID, if available or derivable.
- Observed cost.
- Quantity.
- Unit type.
- Unit cost.
- Transaction date.
- Source type.
- Source name.
- Validation status.
- Notes, audit-only.

## Required Minimum Fields

For MVP pricing:

- service_category or item_category
- zip_code
- state
- observed_cost or amount
- source_type
- source_name or equivalent provenance field

If any required field is absent, raise a clear error rather than guessing.

## ZIP Handling

Always preserve ZIP codes as strings.

Rules:

- Normalize integer ZIPs to five-digit strings.
- Preserve leading zeros.
- Strip ZIP+4 suffixes when needed.
- Reject or warn on invalid ZIP formats.
- Normalize both transaction ZIPs and reference ZIPs before joins.

## Cost Handling

Rules:

- Costs must be numeric.
- Costs must be finite.
- Costs must be nonnegative.
- Zero costs should be flagged for review, not blindly dropped unless policy says so.
- Negative costs are invalid for pricing unless explicitly classified as refunds/credits outside the estimator.

## Date Handling

Rules:

- Parse transaction dates using explicit coercion.
- Track missing and invalid dates.
- Use recency only when dates are reliable.
- Do not infer inflation trends from one weak year of data unless documented.

## Source Handling

Acceptable MVP source types:

- internal_realbooks
- external_benchmark
- manual_benchmark
- synthetic_demo

Synthetic data must never be mixed into production estimates.

## Notes Handling

Raw notes are audit-only.

Do not use raw notes in deployable models unless:

1. PII review has been completed.
2. Text extraction rules are documented.
3. Features are prediction-time safe.

## Schema-Review Output

When reviewing a schema, return:

1. Required fields present/missing.
2. Optional fields present/missing.
3. Type risks.
4. ZIP risks.
5. Cost risks.
6. Date risks.
7. Leakage risks.
8. Recommended schema changes.
