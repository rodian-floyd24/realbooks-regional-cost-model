---
name: realbooks-eda-audit
description: Use when running, reviewing, or explaining RealBooks/K5 exploratory data analysis, historical transaction audits, sparsity reports, leakage review, and model-suitability diagnostics.
---

# RealBooks EDA and Audit Skill

## Purpose

Use this skill when analyzing RealBooks/K5 transaction data and determining whether it is suitable for geographic pricing, baseline modeling, or demo use.

## EDA Objectives

The EDA should answer:

1. How many usable records exist?
2. Which columns are missing?
3. Are costs valid?
4. Are ZIP codes valid?
5. Are categories usable?
6. How sparse are ZIP/category cells?
7. Does geography improve estimates?
8. Are there outliers?
9. Is there leakage risk?
10. Is the dataset sufficient for the proposed demo?

## Required Profile Sections

Generate or review:

- Row count.
- Column count.
- Missingness table.
- Duplicate ID count.
- Duplicate-looking transaction count.
- Date range.
- Unique counts by key fields.
- Invalid ZIP count.
- Invalid state count.
- Zero/negative/missing amount count.

## Cost Distribution

Compute:

- Count.
- Sum.
- Mean.
- Median.
- Standard deviation.
- Coefficient of variation.
- Min/max.
- p05, p10, p25, p75, p90, p95, p99.
- Skewness.
- Kurtosis.

Use medians and IQRs prominently because rehab-cost data is usually skewed.

## Sparsity Analysis

Analyze support for:

- service_category x ZIP
- sub_category x ZIP
- service_category x county
- sub_category x county
- service_category x region_zone_id
- sub_category x region_zone_id
- service_category x property_type
- service_category x cost_unit

Classify support:

- high support
- medium support
- low support
- sparse

## Leakage Review

Classify fields as:

- target
- safe at prediction time
- possibly available at prediction time
- potential leakage
- audit only

Potential leakage fields include:

- vendor_id
- project_id
- property_id
- source_type
- notes
- observation_id

## Historical Audit

When comparing current and historical files, report:

- Row-count delta.
- Schema drift.
- Missing required columns.
- New records.
- Removed records.
- Changed records.
- Duplicate key candidates.
- Matching strategy.
- Limitations when no reliable key exists.

## Model-Suitability Conclusion

Return one of:

- ready_for_mvp_baseline
- ready_for_limited_geo_fallback
- insufficient_for_validated_zones
- requires_data_collection
- not_model_ready

## Output Format

Use:

```text
EDA/Audit conclusion:
[status]

Key evidence:
...

Model implications:
...

Data risks:
...

Recommended next actions:
...
```
