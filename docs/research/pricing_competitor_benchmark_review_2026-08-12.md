# Pricing competitor and benchmark review

**Research date:** 2026-08-12

**CostToRenovate live-calculator recheck:** 2026-08-13

**Decision status:** implementation input; not evidence that RealBooks is more
accurate than competitors

**Target price basis:** investor-delivery rehabilitation allowance. Public
homeowner-market costs are benchmark priors and challenge tests, not automatic
catalog replacements.

## Executive finding

RealBooks can credibly provide a better estimating workflow through transparent
scope quantities, versioned price lineage, visible geography fallbacks,
property-wide rollups, overlap warnings, and prospective outcome capture.
Pricing accuracy itself is not yet demonstrated: the current catalog is a
St. Louis/Midwest investor rule-of-thumb prior transferred to a Sarasota policy
anchor without a validated market bridge, and there are no completed linked
RealBooks outcomes in the operational evaluation store.

The nearest product competitor is CostToRenovate. Homewyse is the strongest
public narrow-unit-cost challenge source, while Angi/HomeAdvisor publishes the
strongest claim to broad homeowner-paid cost coverage. Fixr is useful for
scope-tier plausibility. Houzz and RemodelingCalculator are secondary checks
because their public calculation provenance is either stale or broad-region
rather than truly ZIP-specific.

## Competitor comparison

| Product | Useful behavior | Public pricing signal | Limitation RealBooks should beat |
|---|---|---|---|
| [CostToRenovate](https://www.costtorenovate.com/calculators/renovation-cost-estimator/) | Multi-project basket, quantities, budget/mid/premium tiers, metro or state selector, printable rollup | Its July 2026 multi-project calculator shows a full kitchen at $12,000 budget / $32,000 mid-range / $75,000 premium; its separate homepage/project headline remains $27,000 average and $14,500–$41,500 | Compiled guidance rather than its own observed transactions; distinct surfaces return different scope/tier summaries; row-level source/version record is not returned with an estimate |
| [Homewyse](https://www.homewyse.com/services/cost_to_paint_home.html) | Natural unit quantities, detailed labor/material/supply/equipment rows, inclusions and exclusions | May 2026 whole-home painting $4.79–$9.04/sqft | One task at a time; basic-condition assumptions; GC supervision, permits, tax, and adjacent work excluded |
| [Angi/HomeAdvisor](https://www.angi.com/standards/about-our-cost-data-page.htm) | Broad project guides and ZIP-based local context | Claims more than two million reported costs across 400+ project types; 2026 kitchen average $26,941 | Proprietary aggregation; detailed scope normalization and local-cell support are not returned |
| [Fixr](https://www.fixr.com/info/methodology) | Readable scope tiers and component guidance | 2026 broad kitchen headline $15,000–$45,000 / average $27,000; the narrower full-component mid-range tier is $25,000–$60,000 / average $40,000; bathroom $6,000–$18,000 / average $12,000 | Nominal local flow is address-gated; published guides are deliberately national-like; compare a catalog basket only with the matching tier |
| [Houzz](https://www.houzz.com/remodeling-costs/kitchen) | Attractive material-choice workflow and percentile range | Public kitchen headline $26,500 | Kitchen calculator cites a 2019 cost database; opaque and counterintuitive location behavior in live checks |
| [RemodelingCalculator](https://www.remodelingcalculator.org/) | Free multi-trade form with low/mid/high output | Kitchen $6,841 / $13,625 / $28,450; bathroom $3,908 / $11,362 / $25,749 | ZIP appearance is backed by nine broad regional adjustments; no reproducible versioned source dataset |
| [Home Depot project calculators](https://www.homedepot.com/c/project_calculators) and [Lowe's paint calculator](https://www.lowes.com/n/calculators/paint-calculator/) | Detailed takeoff and material-quantity UX | Product quantity and labor-hour context | Purchase/takeoff tools, not installed regional rehab-price estimators |

## Current catalog challenge results

The following is a scope plausibility check using the checked-in
undated CostToRenovate workbook project prior multiplied by that workbook's
source-native Florida index of 0.92. This checked-in prior is distinct from the
July 2026 live multi-project calculator above. It is not an apples-to-apples accuracy test: the catalog targets
investor delivery and public guides generally target homeowner retail.

| Comparable scope | Catalog prior | Florida public benchmark | Catalog difference |
|---|---:|---:|---:|
| Full kitchen | $8,000 | $24,840 | -67.8% |
| Full bathroom | $3,500 | $11,040 | -68.3% |
| Furnace | $2,000 | $4,140 | -51.7% |
| Electrical panel | $800 | $1,840 | -56.5% |
| Window/opening | $300 | $690 | -56.5% |
| Water heater | $1,500 | $1,104 | +35.9% |

These gaps trigger inclusion and local-bid review. They must not be averaged
away without reconciling demolition, disposal, material tier, tax, permits,
overhead, profit, warranty, and exact quantities.

## Strong public calibration sources

- [BLS OEWS May 2025](https://www.bls.gov/oes/tables.htm) is the preferred
  spatial labor source. Trade-specific target-area wages should be compared to
  the same Sarasota-area trade basket. It measures employee wages, not
  contractor billable rates.
- [BLS Sarasota occupational wages](https://www.bls.gov/regions/southeast/news-release/occupationalemploymentandwages_northport.htm)
  provide the clearest public Sarasota/Manatee labor reference. The published
  construction/extraction mean is $26.79/hour, versus $31.42 nationally.
- [BLS residential maintenance and repair goods PPI](https://data.bls.gov/timeseries/WPUIP2321001)
  is a temporal material index. It is not an absolute price or a local
  geography factor.
- [BLS construction ECI](https://fred.stlouisfed.org/series/ECICONWAG/) is the
  preferred broad temporal labor escalation index.
- [DOE/NLR REMDB](https://data.openei.org/submissions/8336) supplies modeled
  low/mid/high energy-measure costs and is useful for HVAC, water heating,
  envelope, windows, insulation, lighting, and appliances.
- [Census/HUD 2023 AHS](https://www.census.gov/programs-surveys/ahs/data.2023.html)
  is the strongest open observed-spend benchmark when completed non-DIY jobs
  and survey weights are handled correctly.
- [Gordian's public Q2 2026 report](https://www.gordian.com/uploads/2026/05/BDC-Gordian-Q2-2026-Construction-Costs-Insights-Report-FINAL.pdf)
  demonstrates why one geographic scalar is structurally weak: material and
  installation indices move differently. Detailed RSMeans data remain paid and
  must not be scraped or reproduced.

## Implemented calculator advantages

The 2026-08-12 pricing hardening work adds:

1. Separate frozen base, finish-adjusted, and geography-adjusted allowances.
2. Standard finish as an exact identity; economy/premium affect only the
   material-share engineering prior and are labeled provisional.
3. A source-stamped public market guardrail that never overwrites the catalog.
4. Florida-rebased state fallback math (`state index / Florida index`) and no
   hidden line-level geographic compounding.
5. Explicit disclosure that the default ZIP crosswalk is a small prototype
   subset, including ZIP/state mismatch warnings.
6. Bundle/component overlap warnings and distinct quick-mode bathroom scope.
7. Selected geography, multiplier, source, fallback, finish factor, market
   reference, and complete pricing versions in UI and exports.

## Prospective superiority scorecard

Do not use “more accurate” or “better pricing” externally until held-out linked
contractor bids and final-paid outcomes satisfy a predeclared scorecard. Compare
identical scope cards against competitors and track:

- median signed percentage error and underestimation rate;
- median absolute error, median absolute percentage error, and WAPE;
- P80 range coverage and normalized range width;
- error by scope, finish, geography, fallback, and evidence role;
- benchmark divergence and human correction rate;
- completion time and percentage of estimates with complete provenance;
- scope-overlap/double-count prevention rate.

A result outside every comparable benchmark by roughly 15–20% should enter
human review, not be automatically blended. RealBooks finalized outcomes should
eventually dominate public priors through governed credibility weighting.
