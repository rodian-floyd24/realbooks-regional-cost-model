# MVP Demo Guide

## Current demo semantics (2026-07-27)

The app opens on **Predefined scope catalog**, the July 27 meeting direction.
Choose a component/action from the Faster Freedom catalog, enter its declared
quantity, and calculate an internal allowance. The screen explains:

- the component, work action, labor trade, material class, and physical scope;
- whether square footage is an actual scope unit or intentionally unused;
- the static-catalog and observed-outcome weights;
- finalized, quote, and manual evidence precedence;
- pending anomaly-review records;
- zero nearby-geography influence; and
- the immutable request ID for later outcome linkage.

The catalog is a static planning prior, not a customer quote. With no eligible
finalized outcomes its observed weight is 0%. As real outcomes accumulate,
the weight becomes `n_eff/(n_eff+25)`.

Switch to **Observed billing pilot** for the frozen category/subcategory
demonstration described below.

The result screen shows, in order: interpreted scope; product status and,
when available, point and calibrated predictive interval; support/fallback
evidence; validation findings; zero-
weight geography diagnostics; a separately labeled historical P10–P90 range;
decision guidance; and outcome recording. Say plainly: “This estimates the
amount of a positive billing event for the interpreted scope. It does not
predict whether work occurs or a full project total.” Project and recurring
choices show descriptive history and require manual review.

The strongest current production tier is a supported subcategory. A sparse
recognized child is visibly `LOW_CONFIDENCE_PLANNING_ESTIMATE`; an unknown
child under a known category is a `CATEGORY_LEVEL_PLANNING_ESTIMATE`. An
unknown parent is `ABSTAIN_INSUFFICIENT_EVIDENCE`: the app renders “Estimate
unavailable,” no normal estimate card, and no validated number or interval.
Any global historical median appears only as
`DESCRIPTIVE_REFERENCE_NOT_A_VALIDATED_ESTIMATE`.

The evidence section names the artifact-derived evidence tier, exact fallback
reason, pooling weight, support, and `NORMAL`/`BROAD`/`VERY_BROAD` interval
severity. Broad intervals are common. Optional scope fields are collected for
interpretation and future learning and may not change the current estimate,
which uses only category and subcategory. The outcome section can locate a
saved request, review its immutable original prediction/version, record
decision and censoring status, and attach documented later evidence atomically.

The pilot is frozen as `positive-billing-pilot-caab2afe37f66d59.v1`.
Prospective status is currently `NO_PROSPECTIVE_OUTCOMES_AVAILABLE` because
the genuine live store has zero requests and zero finalized actuals after
app-test traffic was quarantined. ADR 0014 governs these serving and
prospective-pilot semantics.

Plain-language walkthrough for Aaron, Michael, and Olga. ~10 minutes.

## What the demo shows

A user enters a **location** (ZIP or plain city) and a **repair/remodel item**
(service category). RealBooks returns a **planning estimate when the governed
evidence policy allows one**, otherwise it abstains. Every response includes
honesty diagnostics: support, confidence, interval severity, and exact
fallback reason. All estimate numbers come from the frozen K5/receipt-promoted
billing artifact; nothing is scraped or invented at request time.

## 1. Setup (once)

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# place the private K5 workbook in data/raw/ (never committed), then:
python scripts/prepare_k5_historical_transactions.py \
  --input data/raw/K5_Investments_2023_historical_transactions.xlsx \
  --output data/processed/k5_2023_historical_transactions_cleaned.csv \
  --report reports/k5_2023_data_quality_summary.md
```

## 2. The core estimate (no internet needed)

```bash
REALBOOKS_ESTIMATE_REQUEST_STORE=/tmp/realbooks_demo_requests.csv \
  streamlit run app/demo_streamlit_app.py
```

Use an isolated request store for demonstrations so app testing never enters
the genuine prospective lane.

Read the result with them:

- **product status** — supported, low-confidence partial pool, category-level
  fallback, or abstention;
- **predictive interval** — the calibrated range, distinct from historical
  P10–P90;
- **support and pooling** — artifact-fitted evidence behind the category and
  subcategory;
- **interval severity** — `NORMAL`, `BROAD`, or `VERY_BROAD`;
- **fallback trace** — the exact category/subcategory routing reason;
- **geography diagnostic** — visible context with production weight `0.0`.

The General Contractor scenario is a supported-subcategory planning estimate
near $1,594 with a $154–$9,098 interval and `VERY_BROAD` severity. Handyman is
a low-confidence partial pool. Neither is a quote. An unrecognized parent
category abstains and shows no validated number.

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
medians beat premature geographic zones** on today's data volume. The current
positive-billing estimator is therefore invariant across ZIPs and reports
geography only as a zero-weight diagnostic. The older walking geographic
fallback resolver remains available for research and compatibility, but it is
not the Streamlit estimator. County/parcel/flood/supplier context remains
research-only, and *no geographic zone is claimed validated*. When data volume
grows, the governed harness can re-test named mechanisms—promotion requires
evidence, not enthusiasm.

## 5. If something fails

- Missing cleaned dataset → run step 1's prepare script (needs the private
  workbook locally).
- Enrichment timeouts → fine; every provider degrades to a warning and the
  estimate still works. The demo never depends on an external API.
