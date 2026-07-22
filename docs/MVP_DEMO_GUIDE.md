# MVP Demo Guide

## Current demo semantics (2026-07-22)

The result screen shows, in order: interpreted scope; point and calibrated
predictive interval; support/fallback evidence; validation findings; zero-
weight geography diagnostics; a separately labeled historical P10–P90 range;
decision guidance; and outcome recording. Say plainly: “This estimates the
amount of a positive billing event for the interpreted scope. It does not
predict whether work occurs or a full project total.” Project and recurring
choices show descriptive history and require manual review.

The evidence section names the artifact-derived evidence tier, parent fallback
reason, pooling weight, and support. A broad-interval warning asks for more
specific scope but explicitly says those fields do not guarantee a different
current prediction. The outcome section can locate a saved request, review its
immutable original prediction/version, record decision and censoring status,
and attach documented later evidence atomically.

Plain-language walkthrough for Aaron, Michael, and Olga. ~10 minutes.

## What the demo shows

A user enters a **location** (ZIP or address) and a **repair/remodel item**
(service category). RealBooks returns a **predicted cost** with honesty
diagnostics: how many real transactions support it, how confident we are,
and exactly which fallback produced it. All numbers come from Aaron's K5
2023 transaction history — nothing is scraped or invented.

## 1. Setup (once)

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# place the private K5 workbook in data/raw/ (never committed), then:
python scripts/prepare_k5_historical_transactions.py
```

## 2. The core estimate (no internet needed)

```bash
python scripts/estimate_k5_cost.py --service-category repairs_maintenance --zip-code 34231
```

Read the output with them:
- **estimate** — credibility-blended cost for that category near that ZIP;
- **support count** — how many real K5 transactions back it;
- **confidence / credibility weight** — engineering prior `n/(n+k)`, shrinks
  thin local data toward the category baseline;
- **fallback trace** — if ZIP-level data is thin, the system walks
  nearest credible ZIP → zone → county → state → category baseline and says
  exactly which step it used and why.

The browser version of the same flow:

```bash
streamlit run app/demo_streamlit_app.py
```

## 3. Location enrichment (new — live APIs, optional)

```bash
python scripts/enrich_location.py --address "1660 Ringling Blvd, Sarasota, FL 34236"
```

This calls free public services live (Census geocoder, Sarasota/Manatee
county GIS, FEMA flood maps, OpenStreetMap suppliers) and prints: canonical
address, county/census identity, the parcel (year built, size, zoning), the
FEMA flood zone, and how far the nearest Home Depot/Lowe's is.

**The honest part to say out loud:** these facts are *context about the
property*, not prices. When enrichment is attached to an estimate, the
estimate does not change — the context rides along with explicit warnings
("available but not validated for pricing") until our own evaluation proves
any of it improves accuracy. That evaluation bar is in
`docs/EVALUATION_PROTOCOL.md`.

## 4. What we tell stakeholders about geography

Our out-of-sample testing keeps showing that **broad service-category
medians beat premature geographic zones** on today's data volume. So ZIP
pricing exists as the foundation and walking-fallback structure, county/
parcel/flood/supplier context is collected and carried, and *no geographic
zone is claimed validated*. When data volume grows (more transactions, more
counties, scope fields), the same harness re-tests automatically — promotion
requires evidence, not enthusiasm.

## 5. If something fails

- Missing cleaned dataset → run step 1's prepare script (needs the private
  workbook locally).
- Enrichment timeouts → fine; every provider degrades to a warning and the
  estimate still works. The demo never depends on an external API.
