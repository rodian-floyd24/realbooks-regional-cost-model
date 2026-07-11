# RealBooks Regional Rehab-Cost Estimation Strategy

## 1. Executive Summary

RealBooks needs a dynamic regional rehab-cost estimation system that can support acquisition, renovation, budgeting, and budget-vs-actual workflows. The first version should be explainable and deterministic, not a black-box forecasting system.

Static national rehab calculators are insufficient because rehab costs vary materially by geography, labor availability, supplier proximity, material availability, permitting friction, property condition, finish quality, and investor preference. A single national table cannot reliably answer what a specific project should cost in Sarasota, a coastal ZIP code, or another local market.

The recommended MVP is seed calculator data plus approved external benchmark data, provisional Sarasota County pricing zones, ZIP-code inheritance, and credibility-weighted blending. This creates a practical path from initial assumptions to local evidence without requiring a full production ML platform.

As RealBooks accumulates validated live transaction data, that live data should increasingly dominate estimates. Seed and external benchmark data should stabilize early estimates and sparse areas, but reliable RealBooks transaction history should become the preferred evidence source as sample size grows.

## 2. Business Problem

Remote real estate investors face a knowledge gap when estimating rehab costs in unfamiliar markets. They may know the scope of work, but not the local contractor economics, supplier access, permitting conditions, labor availability, or finish expectations that affect actual cost.

Local contractor relationships, supplier proximity, labor-market depth, material availability, and property context create meaningful price differences. Two similar rehab scopes can price differently across ZIP codes or zones because the execution environment is different.

A useful RealBooks model must estimate costs by region and category while remaining explainable. The system should help users understand not only the estimate, but also whether it came from seed assumptions, external benchmarks, nearby ZIP inheritance, live transaction data, or a blend of those sources.

## 3. Cost Drivers

### Geography

Geography affects labor rates, contractor availability, travel time, permitting complexity, property values, coastal exposure, and market expectations. Even within one county, barrier-island, central, suburban, and southern/inland areas may behave differently.

### Material Availability

Material availability affects project costs when supplies are scarce, specialized, delayed, or distant from the job site. Categories such as roofing, flooring, windows, HVAC, cabinetry, and finish materials may be sensitive to local availability.

### Labor-Market Availability

Labor availability drives both price and schedule risk. A deep contractor market can reduce job minimums and bid pressure. Sparse contractor coverage, high seasonal demand, or specialized trades can increase costs even when material prices are stable.

### Supplier Proximity

Supplier proximity affects delivery fees, crew travel time, contractor willingness to bid, and project logistics. For the MVP, simple geographic distance and manually defined zones can approximate this. Later versions can add Home Depot / Lowe's proximity, supplier counts, and drive-time distance.

### Investor Preference And Finish Quality

Investors do not all buy the same scope or finish level. Some optimize for budget turns, some prefer durable mid-grade rental finishes, and others target premium resale outcomes. Finish quality can explain large cost differences within the same service category.

### Data Maturity

The model should behave differently when data is sparse versus mature. Early estimates may rely on seed data, external benchmarks, and nearby ZIP inheritance. As RealBooks live transaction data grows, validated local evidence should receive more weight.

## 4. Data Layers

### Seed Calculator Data

Seed calculator data provides the initial baseline for common rehab categories. It is useful for early coverage, demos, and sparse areas, but it should not remain the dominant source after validated live data becomes available.

### External Benchmark Data

External benchmark data, such as Angie’s List-style homeowner pricing, can help as a seed prior, high-side boundary, sparse-region fallback, sanity check, or regional labor/material benchmark.

This data is not ground truth. It likely reflects retail homeowner pricing, not investor rehab pricing, and must be weighted accordingly.

### Live RealBooks Transaction Data

Live RealBooks transaction data should become the preferred evidence source after sufficient validation and sample size. It reflects actual investor spending, category behavior, vendor patterns, and local execution conditions.

Before it drives estimates, live data needs schema validation, category normalization, duplicate handling, outlier review, ZIP preservation, and subgroup evaluation.

### Receipt/OCR-Derived Line-Item Data

Receipt and OCR-derived line items may eventually improve category-level granularity. This data should be treated cautiously because extraction errors, misclassified items, missing context, and inconsistent receipt formats can create noise.

### Future Investor-Specific Personalization Data

Investor-specific history can later adjust regional estimates for contractor network, finish quality, project strategy, DIY labor, property class, and risk tolerance. Personalization should come after the regional baseline is stable and measurable.

## 5. Regionalization Strategy

The initial Sarasota County pricing zones are provisional hypotheses, not final model output. They are business-readable starting points that help the MVP reason about central Sarasota, coastal premium areas, Venice/Osprey/Nokomis, and North Port/Englewood/southern Sarasota County.

ZIP-code inheritance handles sparse ZIPs by borrowing information from nearby ZIPs with usable data or known zone assignments. This gives the model a deterministic fallback when a target ZIP lacks direct observations.

Clustering utilities are exploratory. Early-stage clustering should rely mostly on geography because observed RealBooks cost data will be sparse. Later-stage clustering can add observed cost behavior, material-cost indicators, labor-cost indicators, and transaction counts.

ZIP code is an identifier, not a numeric feature. It should be preserved as a string and should never enter a model or clustering matrix as a number.

## 6. Credibility Weighting: Seed Data vs. Live Data

The core modeling question is:

> When should RealBooks trust live local transaction data more than initial seed data?

The MVP answer is simple credibility weighting:

```text
w(n) = n / (n + k)
```

Where:

- `n` is the number of reliable live observations for the relevant zone/ZIP and rehab category.
- `k` controls how much evidence is needed before live data dominates.
- `w(n)` is the live-data weight.

Interpretation:

- When `n = 0`, seed/prior data dominates.
- When `n = k`, prior and live data are weighted equally.
- When `n` is large, live RealBooks transaction data dominates.

External benchmark data may be blended into the prior with a small weight:

```text
C_prior = (1 - external_weight) * C_seed + external_weight * C_external
```

The final MVP estimate can then be written as:

```text
C[z, k] = w(n[z, k]) * C_live[z, k] + (1 - w(n[z, k])) * C_prior[z, k]
```

Where:

- `z` is the pricing zone or ZIP code.
- `k` is the rehab category or line item.
- `C_live` is the validated RealBooks live transaction estimate.
- `C_prior` is the seed/external blended prior.

This is an MVP credibility model, not the final statistical model. Later versions may use Bayesian hierarchical models, empirical Bayes credibility, reliability-adjusted observations, confidence intervals, or investor-level personalization.

## 7. Execution Path A — Static Baseline Tables

Description:

Path A creates static category-by-region baseline tables from seed calculator data and approved external benchmarks. The system uses a fallback hierarchy such as ZIP to county to metro/state.

Pros:

- Fastest to implement.
- Easy to explain to product and operations teams.
- Deterministic and simple to test.
- Useful before meaningful live transaction volume exists.

Cons:

- Too static for long-term learning.
- Can hide local variation inside broad regions.
- May over-rely on seed or external benchmark assumptions.
- Does not naturally adapt as RealBooks transaction volume grows.

Best use case:

Use Path A as the initial seed layer and fallback when live data is sparse.

Risk level:

Low implementation risk, moderate modeling risk if treated as the final answer.

## 8. Execution Path B — ZIP Inheritance And Provisional Pricing Zones

Description:

Path B adds local geography by using provisional pricing zones and nearest-neighbor ZIP inheritance. Sparse ZIPs can borrow estimates from nearby ZIPs or larger business-readable zones.

Pros:

- Practical MVP balance of explainability and local specificity.
- Handles sparse ZIPs without overfitting every ZIP code.
- Easy to review with market experts.
- Supports Sarasota hypotheses while remaining extensible to other markets.

Cons:

- Manually defined zones can encode incorrect assumptions.
- ZIP proximity does not always mean similar contractor economics.
- County-crossing ZIPs require careful handling.
- Zones need validation against observed RealBooks costs.

Best use case:

Use Path B as the recommended MVP foundation, especially for Sarasota County and other early markets where transaction data is limited.

Risk level:

Moderate implementation risk, lower strategic risk than Path A because it can evolve as data improves.

## 9. Execution Path C — Dynamic Clustering And Credibility Weighting

Description:

Path C uses clustering and credibility weighting to consolidate ZIP codes into cost-similar regions. Early clustering can use geography. Later clustering can add observed rehab-cost behavior, supplier proximity, labor/material indicators, and transaction counts.

Pros:

- Directionally aligned with a mature adaptive model.
- Can discover market patterns that manual zones miss.
- Supports partial pooling across similar ZIPs or zones.
- Improves as validated live data grows.

Cons:

- Premature if live data is sparse or noisy.
- Harder to explain than manually defined zones.
- Can overfit if ZIP-level samples are thin.
- Requires careful validation before product use.

Best use case:

Use Path C after the MVP has working zones, inheritance, credibility weighting, and enough live transaction data to validate clusters.

Risk level:

Higher near-term risk, good long-term direction.

## 10. Recommended MVP Path

The direct recommendation is: Path B plus credibility weighting is the best MVP.

Path A is useful as a seed/fallback layer, but it is too static as a long-term strategy. Path C is directionally correct, but premature before RealBooks has enough validated live transaction data. Path B gives RealBooks a practical middle ground: interpretable zones, ZIP inheritance, and a clear path to live-data learning.

Recommended sequence:

1. Start with seed calculator data.
2. Add approved external benchmark/manual collection data as a small prior and sanity check.
3. Use provisional Sarasota pricing zones as business-readable hypotheses.
4. Use ZIP inheritance for sparse areas.
5. Apply credibility weighting to blend seed/prior and live costs.
6. Validate with RealBooks transaction data.
7. Add clustering and personalization only after enough data exists.

This path is explainable, testable, and compatible with future service integration without introducing unnecessary infrastructure too early.

## 11. Risks And Mitigations

| Risk | Mitigation |
| --- | --- |
| Sparse local data | Use seed priors, provisional zones, ZIP inheritance, and credibility weighting until live sample sizes improve. |
| Bad external benchmark data | Treat external homeowner pricing as benchmark/high-side prior, not ground truth. Down-weight it once live data exists. |
| Overfitting ZIP-level estimates | Use geographic inheritance and zones before training independent ZIP-level estimates. Report sample counts. |
| Incorrect receipt/OCR extraction | Validate OCR fields, require human review for early samples, and track extraction confidence. |
| Investor preference heterogeneity | Delay personalization until the regional baseline is stable. Later model investor adjustments separately. |
| Compliance risk from scraping | Do not scrape without terms-of-service review and explicit approval. Do not bypass access controls or store restricted data. |
| Premature infrastructure complexity | Stay open-source-first and local-prototype-friendly until scale or product integration requires heavier tools. |

## 12. Two-Week Implementation Roadmap

### Week 1

- Repository structure and project documentation.
- Core schemas for seed, external benchmark, ZIP reference, and rehab observations.
- Angie’s List/external benchmark research document and manual collection template.
- Provisional Sarasota County pricing zones.
- ZIP normalization, distance utilities, and nearest-neighbor inheritance.

### Week 2

- ZIP-code clustering utilities for exploratory pricing-region consolidation.
- Credibility-weighted estimator and diagnostic result object.
- Professional strategy document for Aaron review.
- Technology evaluation document.
- Presentation outline covering the problem, options, and recommended MVP path.

## 13. Open Questions For Aaron, Michael, And Olga

- What fields exist in the historical transaction and receipt data?
- Are receipt images or PDFs available for OCR testing?
- Which rehab categories are highest priority for the first estimator?
- Which markets should follow Sarasota after the first prototype?
- What external data collection methods are approved?
- How should investor-specific preferences and finish quality be represented?
- What is the expected product integration point for the estimator?
- What sample size or confidence threshold should be required before live data overrides seed assumptions in product-facing workflows?
