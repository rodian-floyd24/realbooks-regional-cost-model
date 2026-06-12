# Data Audit Report

**Source File:** `aaron_transactions_original.csv`
**Total Rows:** 1400
**Total Columns:** 9

## Column Quality Summary

| Column | Missing Count | Missing % | Unique Count |
|--------|---------------|-----------|--------------|
| `transaction_id` | 0 | 0.0% | 1400 |
| `project_name` | 0 | 0.0% | 389 |
| `date` | 0 | 0.0% | 714 |
| `vendor_name` | 0 | 0.0% | 50 |
| `description` | 0 | 0.0% | 43 |
| `amount` | 25 | 1.79% | 1372 |
| `location_zip` | 266 | 19.0% | 23 |
| `location_city` | 306 | 21.86% | 2 |
| `state_cd` | 0 | 0.0% | 2 |

## Identifiers and Duplicates
- **Transaction ID uniqueness:** 1400 unique IDs out of 1400 rows.
- **Duplicate rows:** 0 full-row duplicates.

## Amount Analysis
- **Parsable amounts:** 1375 / 1400
- **Min:** $34.04
- **Median:** $3137.75
- **Mean:** $4517.87
- **Max:** $67118.87
- **Outliers (> 95th percentile):** 69 records

## Key Findings for Canonical Pipeline
1. **Cost format:** Costs contain missing values and symbols (`$`) that need cleaning.
2. **Geographic sparsity:** `location_zip` is missing or invalid (e.g. `""`, `"FL"`, `"0"`) for a noticeable percentage of records, requiring regional/county fallback.
3. **Item names:** Descriptions are highly varied and combine project-level notes with item names (e.g., "vinyl plank for main house"). A mapping step to canonical categories is required.
