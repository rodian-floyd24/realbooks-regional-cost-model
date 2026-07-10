# Sarasota County Pricing Zones

## Purpose

This document defines first-pass Sarasota County pricing-zone hypotheses for the RealBooks regional rehab-cost estimation prototype. The goal is to create a business-interpretable regional structure for early rehab-cost estimation, ZIP-code inheritance, and later clustering validation.

These zones are provisional MVP hypotheses, not final statistical results. Aaron's working expectation is that Sarasota County likely does not require separate pricing logic for every ZIP code at the start. Several larger cost-similar zones may be sufficient until RealBooks has enough validated transaction volume to justify finer segmentation.

No live pricing, scraped data, credentials, or private client data are included.

## Design Principles

- Keep the zones understandable to product, operations, and market experts.
- Preserve ZIP codes as strings.
- Use zones as priors or reporting cuts, not final model output.
- Validate assumptions before making them production logic.
- Avoid overfitting the project to Sarasota-only behavior.

## Provisional Zone Definitions

The code implementation lives in:

```text
src/realbooks_cost_model/geo/zones.py
```

The ZIP mappings below are provisional placeholders and must be verified against authoritative ZIP boundary data before production use.

### 1. Central Sarasota / Lakewood Ranch-adjacent

Purpose:

Capture central and higher-density areas with relatively strong supplier and contractor access.

Provisional ZIPs:

```text
34232, 34233, 34235, 34237, 34239, 34240, 34241, 34243
```

Expected cost behavior:

This zone is expected to sit near the county baseline, with relatively strong labor access and less coastal-premium pressure than barrier island areas. Lakewood Ranch-adjacent assignment is approximate and may include Manatee County overlap.

Assumptions:

- ZIP mappings are provisional.
- Contractor and supplier access is assumed to be stronger than remote southern areas.
- County-crossing or adjacent-market effects need verification.

### 2. Coastal / Premium Barrier Island

Purpose:

Capture coastal, island, waterfront, and premium-finish areas where labor, access, finish expectations, and logistics may increase costs.

Provisional ZIPs:

```text
34228, 34236, 34242
```

Expected cost behavior:

This zone may run above county baseline for many trades because of premium property context, higher finish expectations, coastal conditions, access constraints, and permitting complexity.

Assumptions:

- Coastal premium is a hypothesis, not a measured conclusion.
- Finish quality may explain some observed cost difference.
- Flood exposure, access, and permitting should be tested before using this as production logic.

### 3. Venice / Osprey / Nokomis

Purpose:

Capture southern/central Sarasota County areas that may have moderate pricing and different contractor/supplier access from central Sarasota.

Provisional ZIPs:

```text
34229, 34275, 34285, 34292, 34293
```

Expected cost behavior:

This zone may be moderately above or near county baseline depending on trade, property age, coastal proximity, and finish level. It may need finer separation after RealBooks transaction data and permit activity are reviewed.

Assumptions:

- Venice, Osprey, and Nokomis are grouped as a first-pass simplification.
- Coastal proximity may matter within this group.
- Supplier and contractor access may differ from central Sarasota.

### 4. North Port / Englewood / Southern Sarasota County

Purpose:

Capture more remote southern areas where travel time, contractor availability, and supplier access may differ from central Sarasota.

Provisional ZIPs:

```text
34223, 34224, 34286, 34287, 34288, 34289, 34291
```

Expected cost behavior:

This zone may be near or below county baseline for some finish-sensitive work, while travel time, contractor availability, and supplier distance may push certain categories higher.

Assumptions:

- Englewood ZIPs may cross county boundaries and require verification.
- Lower median home values may reduce finish expectations in some contexts.
- Travel time and trade availability may increase selected category costs.

## Validation Plan

These zones should later be validated using:

- supplier proximity
- Home Depot / Lowe's proximity
- contractor density
- observed RealBooks rehab costs
- permit activity
- drive-time distance
- median home value
- coastal/premium-market indicator

Validation should compare zone-level estimates against observed transaction error by category. If zones do not reduce error or improve interpretability, they should be revised or removed.

## Open Questions

- Which ZIP codes should be grouped together for practical rehab-cost estimation?
- Are coastal ZIPs materially different from inland ZIPs after controlling for property type and project category?
- Is supplier proximity measurable from approved public or licensed sources?
- How should sparse ZIP-level samples inherit from county, zone, or metro baselines?
- When should dynamic clustering replace or supplement manually defined zones?
