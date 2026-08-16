# Component geography research contract

Status: `research_only_not_serving`

Version: `component-geography-research.v1`

The frozen property estimator continues to apply exactly one governed geography
scalar. This contract defines the proposed research form without activating it:

\[
\hat C_g = \hat L M_{L,g} + \hat M M_{M,g} + \hat E M_{E,g}
\]

`labor`, `material`, and `other` shares must each appear exactly once and sum to
1.00. Each multiplier is tied to exactly one component and records its baseline
geography, target geography, source, source year, effective date, version, and
validation status. The preview output preserves both each component amount and
its evidence lineage.

## Evidence lanes

- Labor: a trade-weighted local wage ratio such as BLS OEWS, with the selected
  trades and weights frozen and reviewed. Wage ratios are not installed-price
  observations and omit self-employed labor.
- Material: a source that actually supports spatial material differences. A
  wage series must never be reused as a material proxy. National PPI is suitable
  for temporal escalation, not local spatial precision.
- Other: equipment, permits, disposal, overhead, and profit. Use identity 1.00
  until each component has direct supporting evidence; do not infer a residual
  local factor.
- Shares: linked bids and final-paid outcomes are preferred. Catalog shares are
  engineering assumptions and remain explicitly unvalidated.

## Promotion gate

The serving estimator does not import the research module. Activation requires
all of the following in a new calculation version: component-share evidence,
source and licensing review, property-held-out prospective improvement over the
single-scalar baseline, stable calibration by scope and geography, documented
failure/fallback behavior, and a human promotion decision. Until then, preview
results are diagnostics and cannot be represented as prices.
