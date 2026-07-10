# Demo Briefing for Ray — Explaining the RealBooks Cost Model (2026-06-09)

How to present the model confidently to Aaron, Michael, Olga, and your advisor —
without overclaiming. Keep it **demo-safe**: auditable MVP, provisional zones,
engineering priors, directional estimates.

## The 60-second version

"We built an auditable MVP that estimates rehab costs from Aaron's real K5 2023
transactions. You give it a location and a service category; it returns a
directional estimate plus the evidence behind it — how many comparable
transactions it found, which geography it used, how much it trusted local data
versus the category baseline, a confidence label, and warnings. When local data
is thin, it falls back gracefully and tells you it did. It never invents data,
and provider/listing geography is used only as a diagnostic, never to set price."

## What the demo shows (K5-only app)

`streamlit run app/demo_streamlit_app.py` — runs **only** on Aaron's cleaned K5
transactions (no synthetic data). For a chosen ZIP + service category it shows:
the directional estimate, low/high range, **support count**, **fallback path**,
**credibility weight**, **confidence**, and **warnings**, plus an "Aaron's
dataset" overview (transaction count, categories, ZIPs, zones, date range) and
quick-select buttons for the best-supported real combinations.

Estimator: the transparent **grouped-median** estimator (category → ZIP → zone →
county → state → global fallback, with an `n/(n+25)` credibility weight). Chosen
because it runs directly on Aaron's data and matches its reality.

## The data, honestly

1,169 cleaned K5 2023 records, Sarasota County FL. Median transaction $138, mean
$599, max $15,000 (right-skewed). Top categories: repairs/maintenance,
landscaping, utilities, contractor labor. Most ZIP×category cells are sparse
(fewer than 25 records). The strongest simple baseline so far is the
service/region-category median (MAE ≈ $424). **Geography does not yet clearly beat
the category baseline** — which is exactly why zones stay provisional.

## Language to USE
- "Auditable MVP," "directional estimate," "provisional zones," "engineering
  prior (k=25), not a learned credibility parameter."
- "Support count," "credibility-weighted fallback," "service-category baseline is
  the conservative fallback," "provider geography is diagnostic-only."
- "The model avoids overclaiming when local support is sparse."

## Language to AVOID
- "Validated zones," "the model learned market prices," "production-ready,"
  "accurate to the dollar," "AI pricing engine," "statistically validated
  credibility." None are supported by current evidence.

## Which estimator for which audience
- **Aaron's K5 demo (now):** grouped-median on K5 — reliable, transparent, no extra plumbing. (Decided.)
- **Long-term MVP direction:** the canonical `pricing.resolve_price_for_location` resolver — fuller audit trail and fallback trace — once a ZIP geo-reference with coordinates is assembled for the nearest-ZIP step.

## Top 5 likely stakeholder questions

1. **"Can I trust a ZIP-level number?"** — Only when support is high; the model
   shows the support count and lowers the credibility weight (and confidence)
   when it's thin, falling back to broader geography or the category baseline.

2. **"Are the Sarasota zones real?"** — They're **provisional hypotheses**, not
   validated. Validating them needs enough per-zone support **and** holdout error
   showing the zone grouping beats the category baseline. We're not there yet.

3. **"Why not just use machine learning / a Random Forest?"** — The data is small
   and sparse; transparent median + credibility fallback is more explainable and
   currently competitive. A RandomForest exists only as an offline benchmark, not
   the estimate path. (Suitability analysis: tree models "experimental only until
   grouped validation proves generalization.")

4. **"What happens when a ZIP has no data?"** — It inherits from the nearest
   credible ZIP within range, then zone/county/CBSA/state, then the
   service-category baseline — and every step is recorded in the fallback trace
   with a reason.

5. **"Can we use Angie's List / external pricing?"** — Only as a **manually
   collected prior/benchmark** (we have a validated schema for it), never scraped,
   and it never overrides observed transaction evidence. Provider/listing
   geography is diagnostic-only and is blocked from affecting price.

## What to put on screen (and what not to)
- Show: estimate + support count + fallback path + credibility weight + confidence + warnings; the dataset overview.
- Don't show: raw private transaction rows beyond Aaron's own data; anything implying validated/production status. Notes are already redacted in the cleaned file.

## One honest sentence to close
"It's an auditable MVP on real K5 data: it gives a directional estimate with its
evidence and limits attached, and it's structured so we can validate geography
and add personalization as more data arrives."
