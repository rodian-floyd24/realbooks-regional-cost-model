# Dynamic Regional Rehab Cost Estimation for RealBooks

## Slide 1: Title

- Dynamic Regional Rehab Cost Estimation for RealBooks
- Subtitle: Problem Definition, Data Strategy, and MVP Execution Plan
- Presenter: Raymond Odian-Floyd
- Date: [Insert date]

**Speaker notes:**  
Frame this as a practical MVP strategy for review with Aaron. The purpose is to align on the business problem, technical direction, execution paths, and recommended first build.

---

## Slide 2: Core Business Problem

- Remote investors struggle to estimate rehab costs in unfamiliar markets.
- Rehab costs vary by geography, labor availability, supplier access, material availability, and investor preference.
- Static national calculators miss local cost structure.
- RealBooks can reduce the investor learning curve by building a regional adaptive cost-estimation layer.

**Speaker notes:**  
The goal is not just a calculator. The goal is a system that starts with reasonable priors and learns from RealBooks data over time.

---

## Slide 3: Why Costs Vary By Region

- Local material availability affects price.
- Labor markets differ by contractor density and skill availability.
- Supplier proximity and shipping costs matter.
- Coastal or premium markets may have higher finish expectations and access/logistics costs.
- Investor behavior changes actual realized costs.

**Speaker notes:**  
Keep this practical. Examples include regional material availability, drywall labor variation, and premium coastal finishes. These are the reasons a single national price table is not enough.

---

## Slide 4: Data Layers

- Seed calculator data.
- External benchmark data, such as approved Angie’s List-style manual collection.
- Live RealBooks transaction data.
- Receipt/OCR-derived line-item data.
- Future investor-specific personalization data.

**Speaker notes:**  
External benchmark data is not ground truth. It is a prior or benchmark. Live RealBooks transaction data becomes the preferred evidence source once sample size and validation are sufficient.

---

## Slide 5: Initial Sarasota County Pricing-Zone Hypothesis

- Central Sarasota / Lakewood Ranch-adjacent.
- Coastal / Premium Barrier Island.
- Venice / Osprey / Nokomis.
- North Port / Englewood / Southern Sarasota County.
- These zones are provisional hypotheses, not final production zones.

**Speaker notes:**  
The point is to avoid overfitting every ZIP code before enough data exists. These zones create an interpretable starting structure that can later be validated or replaced.

---

## Slide 6: Sparse ZIP Problem And Geographic Inheritance

- Many ZIP codes will not have enough live transaction data at first.
- The MVP needs a fallback method.
- ZIPs without data can inherit from nearest ZIPs or provisional zones.
- ZIP codes are identifiers, not numeric model features.
- Inheritance should be replaced or refined as observed cost data grows.

**Speaker notes:**  
This is the practical bridge between seed data and live local data. It gives RealBooks a deterministic fallback while the transaction dataset matures.

---

## Slide 7: Key Modeling Question — When Do We Trust Live Data?

- Seed data is useful before live data exists.
- Live RealBooks data should dominate after enough observations accumulate.
- Use credibility weighting: `w(n) = n / (n + k)`.
- `n` = number of reliable live observations.
- `k` = evidence threshold controlling how quickly live data dominates.

**Speaker notes:**  
When `n = 0`, the model uses the prior. When `n = k`, prior and live data are weighted equally. When `n` is large, live data dominates.

---

## Slide 8: Execution Path A — Static Baseline Tables

- Description: manually defined region/category tables.
- Pros: fastest, simplest, explainable.
- Cons: not adaptive, high manual maintenance, weak personalization.
- Best use case: earliest seed baseline.
- Risk level: low implementation risk, high long-term product limitation.

**Speaker notes:**  
Path A is useful as the first seed layer, but it should not be the long-term strategy. It does not learn naturally from RealBooks live transaction data.

---

## Slide 9: Execution Path B — ZIP Inheritance + Provisional Zones

- Description: use seed data, external benchmarks, Sarasota zones, and nearest-neighbor ZIP inheritance.
- Pros: explainable, handles sparse data, practical for MVP.
- Cons: still approximate; distance may not equal cost similarity.
- Best use case: first RealBooks MVP.
- Risk level: moderate but manageable.

**Speaker notes:**  
This is the recommended MVP path. It is more adaptive than static tables but still explainable enough for product review and early validation.

---

## Slide 10: Execution Path C — Dynamic Clustering + Credibility Weighting

- Description: cluster ZIPs into cost-similar regions and blend seed, external, and live data.
- Pros: scalable, adaptive, statistically stronger later.
- Cons: premature if live data is sparse; requires validation.
- Best use case: second-stage model after enough RealBooks data accumulates.
- Risk level: higher early-stage risk, lower long-term limitation.

**Speaker notes:**  
Path C is directionally correct, but it should come after the data quality and regional baseline are proven. Clustering output should be treated as exploratory until validated.

---

## Slide 11: Recommended MVP Path

- Start with seed calculator data.
- Add approved external benchmark/manual collection template.
- Use provisional Sarasota pricing zones.
- Use ZIP inheritance for sparse areas.
- Apply credibility weighting as live data accumulates.
- Add clustering and personalization later after validation.

**Speaker notes:**  
Be direct: Path B plus credibility weighting is the best MVP. Path A is too static long-term. Path C is directionally correct but premature as the starting point.

---

## Slide 12: Next Steps And Open Questions

- Confirm available historical transaction and receipt fields.
- Confirm approved external data-collection methods.
- Identify highest-priority rehab categories.
- Validate Sarasota pricing-zone assumptions.
- Decide next market after Sarasota.
- Clarify product integration point.
- Determine how investor preferences should be represented.

**Speaker notes:**  
End with concrete questions for Aaron, Michael, and Olga. The next decision is not more infrastructure; it is confirming the data shape, approved collection methods, category priorities, and product integration point.
