---
name: realbooks-credibility-estimation
description: Use when implementing, reviewing, or explaining RealBooks credibility-weighted cost estimation, support thresholds, baseline blending, and sparse-data estimates.
---

# RealBooks Credibility Estimation Skill

## Purpose

Use this skill when working on credibility-weighted pricing for sparse RealBooks transaction data.

The model should blend local evidence with a broader baseline when local evidence is limited.

## Core Formula

Use the MVP credibility form:

```text
w = n / (n + k)
```

where:

- `w` = credibility weight
- `n` = local support count or effective sample size
- `k` = engineering prior / credibility constant

Then:

```text
final_estimate = w * local_estimate + (1 - w) * baseline_estimate
```

## Interpretation

As support count increases, local evidence receives more weight.

When support is low, baseline remains dominant.

This is an engineering credibility model, not a learned actuarial credibility parameter unless calibrated.

## Required Validation

For all credibility functions:

- support_count must be nonnegative.
- min_support or k must be positive.
- cost values must be finite.
- cost values must be nonnegative.
- booleans must not be accepted as numeric values.
- credibility weight must be bounded between 0 and 1.

## Optional Penalties

Apply penalties when appropriate:

- High coefficient of variation.
- Stale transaction data.
- Weak source mix.
- Sparse vendor/property/project diversity.

Any penalty must be documented and tested.

## Baseline Choices

Acceptable baselines:

- global median
- service-category median
- subcategory median
- county/category median
- state/category median
- external benchmark prior, if approved

For the MVP, service-category median is usually the safest default baseline.

## Warning Rules

Add warnings when:

- local support is below threshold.
- coefficient of variation is high.
- data is stale.
- local estimate is unavailable.
- final estimate is mostly baseline-driven.
- synthetic data is involved.

## Output Explanation

When explaining a credibility estimate, include:

1. Local support count.
2. Local estimate.
3. Baseline estimate.
4. Credibility weight.
5. Final blended estimate.
6. Warning or confidence label.

## Do Not Overclaim

Do not say:

- statistically proven
- market-accurate
- production-calibrated

Say:

- credibility-weighted
- support-adjusted
- MVP estimate
- directional estimate
- auditable fallback estimate
