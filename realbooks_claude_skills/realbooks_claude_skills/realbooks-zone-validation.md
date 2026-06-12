---
name: realbooks-zone-validation
description: Use when validating whether RealBooks geographic zones are legitimate pricing zones rather than arbitrary or provisional mappings.
---

# RealBooks Zone Validation Skill

## Purpose

Use this skill when evaluating whether candidate geographic zones should be treated as legitimate pricing zones.

The central distinction:

- A defined zone is a mapping.
- A validated zone is an evidence-supported pricing segment.

Do not call zones validated unless they pass statistical, geographic, and business-review checks.

## Zone Validation Criteria

A candidate zone should be evaluated on:

1. Transaction support.
2. Service-category support.
3. Cost variance.
4. Geographic coherence.
5. ZIP/county/CBSA consistency.
6. Out-of-sample error.
7. Improvement over service-category baseline.
8. Stability across time.
9. Concentration by vendor/project/property.
10. Human-review plausibility.

## Minimum Support Checks

For each zone:

- Total transaction count.
- Transaction count by service category.
- Number of ZIPs represented.
- Number of unique properties.
- Number of unique projects.
- Number of unique vendors.
- Most recent transaction date.
- Oldest transaction date.

Flag zones dominated by one project, property, or vendor.

## Statistical Checks

Compute:

- Median cost.
- Mean cost.
- Standard deviation.
- IQR.
- Coefficient of variation.
- Category-adjusted residual median.
- Log-cost residual median.
- Outlier concentration.
- Error versus service-category baseline.

High variance or low support should prevent validation.

## Geographic Checks

Verify:

- ZIPs belong coherently to the intended area.
- Multi-county ZIPs are flagged.
- County and CBSA boundaries are respected or explicitly explained.
- Zone is not a purely arbitrary label.
- Nearby ZIP inheritance does not cross unreasonable market boundaries.

## Model-Performance Checks

Compare:

- Service-category baseline.
- County/category median.
- Zone/category median.
- Credibility-weighted zone/category median.

A zone should not be promoted if it performs worse than the service-category baseline without a business reason.

## Zone Status Labels

Use these labels:

- validated
- provisionally_supported
- weak_support
- high_variance
- needs_human_review
- rejected

## Output Format

When reviewing zones, return:

```text
Zone validation result:
[zone_id]

Status:
[validated/provisionally_supported/etc.]

Evidence:
- Support:
- Variance:
- Geography:
- Error performance:
- Concentration risk:

Decision:
[Keep, merge, split, relabel, or reject.]

Demo-safe wording:
[Exact language to use.]
```

## Demo-Safe Rule

If the service-category median still performs best, state:

"The geographic zones remain provisional. Current evidence suggests service category is still the strongest baseline, while geography should be used cautiously through credibility-weighted fallback logic."
