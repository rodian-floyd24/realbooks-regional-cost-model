---
name: realbooks-external-benchmark-compliance
description: Use when working with Angie’s List, public cost benchmarks, Redfin, ATTOM, RentCast, or any external real-estate/cost data source for RealBooks.
---

# RealBooks External Benchmark Compliance Skill

## Purpose

Use this skill whenever external benchmark data is discussed, collected, modeled, or stored.

The rule: public visibility does not automatically mean RealBooks has the right to scrape, store, transform, or commercially use the data.

## Approved MVP Posture

For now, prefer:

- Manual collection templates.
- Human-reviewed benchmark entries.
- Source attribution.
- Collection dates.
- Low/median/high public price summaries.
- No private account data.
- No copied webpage body content.
- No contractor identities unless approved.
- No automated scraping unless legal/business approval exists.

## External Benchmark Fields

Recommended fields:

- service_category
- sub_category
- city
- state
- zip_code
- reported_low_price
- reported_median_price
- reported_high_price
- source_name
- source_type
- source_url
- collection_date
- notes

## Validation Rules

Require:

- service_category.
- source_name.
- collection_date.
- at least one reported price field.
- nonnegative prices.
- low <= median <= high when all are present.
- state normalized when present.
- ZIP normalized when present.

Require geographic context unless explicitly national benchmark.

## Forbidden Collection

Do not collect:

- Login-gated content.
- Private account data.
- Personal data.
- Copied full page text.
- Contractor identities.
- Reviews copied verbatim.
- Scraped datasets without approval.
- Data prohibited by terms of service.

## Provider/Listing Data

Provider geography may be used for diagnostics only.

It must not produce:

- final price
- price estimate
- local cost factor
- automatic zone assignment
- region price coefficient

## Output Language

Use:

- external benchmark
- manual benchmark
- source-attributed
- human-reviewed
- compliance-gated

Avoid:

- scraped Angie’s List data
- free public data
- we can use it because it is online

## Recommendation Format

When asked about an external source, return:

1. What the source could contribute.
2. What data fields are useful.
3. Compliance risks.
4. Safe MVP collection method.
5. What approval is needed before automation.
