# ADR 0021: Approve Florida county pricing-zone identity

- Status: Accepted
- Date: 2026-08-17
- Decision owner: Raymond Odian-Floyd
- Supersedes: the pending stakeholder-review status in ADR 0019 and ADR 0020

## Decision

Approve the existing seven-zone assignment of all 67 Florida counties as the
business-owned geographic layer used by the rehab calculator. The approved
artifact is `florida-county-pricing-zones.v2`.

Approval applies to county-to-zone identity only. It does not certify a local
price premium or discount. Every local zone multiplier remains exactly `1.00`
until scope-aligned contractor bids, approved contracts, and documentary
final-paid outcomes support a separately versioned pricing decision.

The active calculation order for Florida is:

1. resolve ZIP to county with the active HUD-USPS artifact;
2. attach the approved Florida zone ID and display name;
3. apply the official Florida state labor/material benchmark; and
4. apply the neutral local zone factor of `1.00`.

`property-product-contract.v6`, `property-estimate.v6`, and
`geographic-precedence.v3` govern new estimates. Historical snapshots retain
their recorded earlier policies.

## Evidence boundary

The approval relies on complete, unique county coverage, official county
identity checks, stable zone IDs, deterministic HUD-USPS resolution, and an
explicit review of CBSA alignment exceptions. Those facts support operational
grouping. They do not establish local rehab-cost accuracy.

Local multipliers may change only through a new governed artifact that records
scope coverage, bid/contract/final-paid evidence, count and dollar
reconciliation, held-out comparison, reviewer, rationale, and effective date.

## Consequences

- The calculator may call the seven assignments **approved Florida zones**.
- Estimate lineage records zone approval and local pricing-evidence status.
- The interface previews the approved zone before calculation.
- No allowance changes merely because the assignment was approved; Florida
  remains the exact state anchor and local-zone factor remains `1.00`.

