# ADR 0024: Separate geography identity from market-price evidence

- Status: Accepted for research
- Date: 2026-08-24

## Decision

RealBooks represents geography using three separate, versioned concepts:

1. `geographic_identity` resolves a five-character ZIP against the governed crosswalk, retains every weighted county/CBSA/state membership, validates the complete 1.0 allocation and selected state at the governed 0.01 threshold through one resolver shared by every supported calculator/estimator path, and always has price factor 1.0. As-of resolution fails closed unless both validity bounds are complete, parseable, and contain the requested date.
2. `provisional_benchmark_overlay` is the existing rebased state table. It remains an undated external benchmark used for the legacy research comparison, is not observed outcome truth, and cannot promote a learned effect.
3. `learned_market_effect` is a labor/nonlabor challenger fit only from compatible, reviewed final-paid operational outcomes. It is `NOT_READY`, has weight 0.0, and applies factors 1.0 while real eligible support is zero.

The governed identity source remains the hash-bound `prototype_static_subset` (9 memberships and 7 ZIPs). It is not an official national HUD-USPS snapshot. The tracked HUD acquisition manifest records that credentials were unavailable and no authenticated request was made; replacement is blocked rather than fabricated.

## Evaluation and promotion

Time normalization precedes baseline residual calculation. Eligibility excludes synthetic, censored, anomalous, non-final, scope-growth, incompatible-unit/basis/component, administrative, provider, crosswalk, and benchmark records. Safety flags use strict, fail-closed boolean parsing. Repeated lines and documents collapse to equal-weight tenant/property/project/family/component outcome units before factor, uncertainty, concentration, and direction calculations. Labor and nonlabor candidates remain separate.

Evaluation requires the exact fit inputs plus a strict future holdout with no shared property, project, document, family, vendor, market, or ZIP identity. Its digest binds canonical values for every eligibility, identity, component, amount, baseline, normalization, version, and date field used by fit or split—not record IDs alone. It reports central, weighted, signed, underestimation, tail, missingness, grouped-support, direction, and cap behavior. Sparse effects shrink to 1.0.

This work can produce a reviewer packet, never a production decision. Promotion would require all machine-readable thresholds, improved central error, non-degraded p95, and a separate reviewer-approved hash-bound decision. No provisional benchmark can substitute for outcomes.

## Consequences

Calculator responses, notes, CSV/PDF exports, UI copy, and lineage name the three concepts explicitly. County factors remain exactly 1.0. The current governed serving result is preserved, including the explicitly provisional state research overlay; no learned geography factor affects price.
