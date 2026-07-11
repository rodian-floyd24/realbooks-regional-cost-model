# Candidate Zone Promotion Workflow

Candidate pricing zones start as `experimental`. They are not canonical because
they look plausible on a map. They become pricing features only after
category-specific evidence shows they improve cost estimation.

## Stages

| Status | Meaning |
| --- | --- |
| `experimental` | Default. Diagnostic feature only. |
| `under_review` | Enough evidence exists to review, but one or more gates are incomplete. |
| `provisionally_validated` | Category-specific evidence passes the first promotion gates. Resolver use requires explicit enablement. |
| `canonical_validated` | Reserved for repeated successful evaluations, stable behavior, review, and change control. |
| `insufficient_support` | Not enough zone-service observations. |
| `rejected` | Validation failed or worsened performance. |
| `retired` | Previously tracked zone is no longer supported or valid. |

## Required Evidence

Promotion checks include:

- total zone support
- zone-service support
- vendor count
- property/job count
- top-vendor share
- time span
- out-of-sample MAE improvement over service-category median
- grouped validation availability and performance
- temporal stability
- documented business explanation

The default thresholds live in `geo/zone_promotion_policy.py`.

## Why Category-Specific

Geography may matter for exterior painting while not mattering for plumbing or
general repairs. Every validation result is keyed by zone, service category,
optional subcategory, candidate-zone version, and evaluation version.

## Resolver Use

Experimental, under-review, insufficient-support, rejected, and retired zones are
diagnostic only. Provisionally validated zones may be used only when explicitly
enabled. Canonical validated zones may be used as a real zone fallback after ZIP
and nearest-ZIP support are sparse.
