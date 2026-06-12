# Angie’s List / Contractor Pricing Research

## Purpose

This document defines a careful research approach for Angie’s List, Angi, and similar contractor-pricing sources. The goal is to understand whether homeowner-oriented pricing data can help the RealBooks regional rehab-cost estimation prototype as a benchmark, prior, or sparse-region fallback.

External homeowner-oriented pricing data should not be treated as ground truth for investor rehab work. Homeowner pricing often reflects retail service calls, smaller project sizes, consumer-grade vendor behavior, and premium contractor margins. RealBooks live transaction data should eventually be the preferred supervised source because it reflects actual investor behavior, property strategy, vendor relationships, and local execution conditions.

For the prototype, external contractor-pricing data is best treated as a benchmark or high-side prior rather than the target label.

Angi-style data may be useful as an external retail-pricing benchmark, but automated scraping should not be performed without explicit approval. The MVP will begin with manual collection of public, high-level pricing ranges and will treat those values as benchmark priors rather than ground-truth RealBooks investor costs.

## State-Level Variance Use

Angi-style benchmark rows can be used to estimate broad state/category variance
to some degree. This is most defensible when multiple approved public benchmark
rows exist for the same service category across states, or when state-scoped
rows can be compared against a national cost-guide row for the same scope.

This signal should be treated as weak retail-pricing context:

- use it for state-level variance, sanity checks, or upper-bound context;
- do not count it as RealBooks transaction support;
- do not treat city pages as ZIP- or city-level pricing validation unless the
  source clearly reports local pricing methodology;
- downweight duplicate article/FAQ values that appear across multiple city
  pages because they may reflect generic national guidance rather than local
  contractor-market estimates.

## Possible Collection Methods

### 1. Manual Sampling

Manual sampling is the safest first research method. A reviewer records a small number of visible pricing examples into a template without automation.

Use manual sampling to answer early questions:

- Which service categories appear to have visible pricing?
- Are prices shown as ranges, medians, national estimates, local estimates, or quote-dependent values?
- Is ZIP-level or city-level geography visible?
- Are notes needed to explain what each price represents?

Manual sampling should avoid copying large volumes of content or collecting anything behind restricted access.

Rows collected through this workflow should be marked with `source_type = external_benchmark` and used only as prior or high-side reference data.

### 2. Playwright-Assisted Scraping

Playwright-assisted collection may be useful later for repeatable browser workflows, but only after legal and compliance approval. It should not bypass access controls or imitate users in ways that violate terms of service.

This method should remain optional. The core prototype must not depend on scraping to run tests.

### 3. RPA / Manual-Assisted Extraction

RPA or manual-assisted extraction can support human-reviewed collection from approved sources. This method is useful when the source requires judgment, has inconsistent page layouts, or needs reviewer notes.

The preferred workflow is:

1. Human reviewer opens approved source pages.
2. RPA helps copy allowed visible fields into a local template.
3. Reviewer confirms each row before saving.
4. The resulting CSV is stored as research input only if approved.

This method should not bypass paywalls, authentication restrictions, or technical controls.

## Recommended Fields

Collect only the fields needed for benchmark research:

| Field | Purpose |
| --- | --- |
| `service_category` | Broad rehab or repair category, such as roofing, painting, flooring, plumbing, electrical, HVAC, or landscaping. |
| `sub_category` | More specific work type, such as interior paint or vinyl plank flooring. |
| `city` | Local market name shown or selected in the source. |
| `state` | Two-letter state abbreviation. |
| `zip_code` | ZIP code as a string when available; preserve leading zeros. |
| `reported_low_price` | Lower reported or observed price bound. |
| `reported_median_price` | Central estimate, median, midpoint, or typical value when provided. |
| `reported_high_price` | Upper reported or observed price bound. |
| `source_name` | Name of the source, such as Angi, approved vendor source, or manual benchmark source. |
| `source_type` | Source classification; use `external_benchmark` for approved public benchmark rows. |
| `source_url` | URL of the source page, if allowed to store. |
| `collection_date` | Date the row was collected. |
| `notes` | Caveats, scope notes, unit assumptions, or source wording needed for interpretation. |

## Research Questions

- Which rehab categories are available from approved contractor-pricing sources?
- Are prices reported as fixed job totals, ranges, hourly labor, materials, or cost per square foot?
- What geographic resolution is available: ZIP, city, county, metro, or state?
- How frequently are prices updated?
- Are source prices representative of investor-grade rehab work, retail homeowner work, or premium contractor work?
- Can source data be used for benchmarking without becoming the supervised learning target?

## How This Data Can Improve Model Training

Approved external pricing can later support:

- seed priors before enough RealBooks transactions exist
- high-side boundaries for retail homeowner pricing
- sparse-region fallbacks where ZIP or county sample sizes are low
- sanity checks against RealBooks live transactions
- regional labor and material benchmarks
- category-level fallback estimates
- trend features when collection dates are comparable

## Modeling Caveat

External pricing should be credibility-weighted below RealBooks live transaction data once sufficient transaction volume exists. It may help initialize estimates, flag implausible predictions, or stabilize sparse regions, but it should not override validated RealBooks historical observations without evidence.

## Manual Collection Template

Use the generated CSV template at:

```text
outputs/tables/angies_list_manual_collection_template.csv
```

The template is intentionally empty. It contains headers only and no scraped or real pricing data.
