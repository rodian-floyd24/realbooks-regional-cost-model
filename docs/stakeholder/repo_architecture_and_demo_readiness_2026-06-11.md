# RealBooks Regional Cost Model: Architecture, Decisions, And Demo Readiness

Date: 2026-06-11  
Demo target: 2026-06-12  
Audience: engineering, data science, and stakeholder demo prep

## Executive Summary

This repository is an auditable research/prototype system for estimating rehab
costs by service category and geography. The strongest current product story is
not "we built a black-box pricing model." It is:

1. RealBooks can normalize and audit transaction evidence.
2. It can preserve ZIP codes and geographic provenance safely.
3. It can produce transparent median-based estimates with support counts.
4. It can show when geography is credible, sparse, or only provisional.
5. It has a clear path from today's K5 demo toward a canonical resolver.

The current modeling conclusion is conservative: service-category baselines are
still the strongest primary method, and geographic zones remain provisional or
experimental until they improve holdout validation. That is a strength for the
demo if framed correctly: the prototype avoids overclaiming precision and shows
the audit trail RealBooks would need before geography can influence real
investor-facing estimates.

## Current Repository Shape

The codebase is organized around a Python package, deterministic tests,
supporting scripts, reference data, generated reports, and a Streamlit demo.

| Area | Role | Status |
| --- | --- | --- |
| `src/realbooks_cost_model/pricing/` | Canonical geographic pricing resolver and output contract. | Canonical direction |
| `src/realbooks_cost_model/geo/` | ZIP normalization, provisional zones, crosswalks, distance, provider geography, zone governance. | Support plus experiments |
| `src/realbooks_cost_model/models/` | K5 baseline estimator, credibility helpers, prediction result objects. | Support/evaluation |
| `src/realbooks_cost_model/modeling/` | Legacy grouped-median and seed/external/live prototype estimators. | Legacy/demo support |
| `src/realbooks_cost_model/data/` | Schemas, validators, loaders, audit helpers, transaction/reference contracts. | Support |
| `src/realbooks_cost_model/pipelines/` | Raw-to-processed and modeling-dataset preparation. | Support |
| `src/realbooks_cost_model/evaluation/` | Grouped validation, statistical validation, support sensitivity, zone evaluation. | Offline evidence |
| `src/realbooks_cost_model/analysis/` | K5 EDA and category refinement studies. | Offline analysis |
| `src/realbooks_cost_model/external/` | Manual external benchmark intake schemas/templates. | Support, no scraping |
| `src/realbooks_cost_model/reporting/` | Demo result formatting. | Demo support |
| `app/` | Streamlit K5 demo. | Demo |
| `scripts/` | Data prep, audits, validation, estimates, briefing generation. | Support/demo |
| `docs/` | ADRs, architecture, methodology, planning, stakeholder docs. | Governance |
| `reports/` | Generated evidence artifacts and tables. | Evidence/output |
| `data/reference/`, `data/templates/` | Small stable non-private reference/template files. | Versionable support |
| `data/raw/`, `data/processed/`, `data/private/` | Local private/generated data areas. | Must remain governed/ignored |

The package is intentionally not a production pipeline yet. Its strongest
engineering qualities are traceability, deterministic test coverage, and
explicit guardrails around ZIP handling, private data, external benchmark data,
and provisional geography.

## Primary Estimation Surfaces

### 1. Canonical Resolver

Canonical import:

```python
from realbooks_cost_model.pricing import resolve_price_for_location
```

This is the production-direction resolver. It accepts a service category, ZIP,
transaction-level evidence, and a geographic reference table. It builds support
diagnostics internally and returns an auditable payload containing:

- normalized ZIP
- selected geography level
- selected geography ID/label
- assignment method
- support count
- baseline estimate
- local estimate
- final credibility-weighted estimate
- credibility weight
- confidence label
- warnings
- fallback trace
- geography metadata
- provider geography diagnostics

The fallback hierarchy is:

1. exact ZIP
2. nearest credible ZIP
3. candidate/provisional zone
4. county
5. CBSA
6. state
7. service-category baseline

Each geographic level must meet support thresholds and variance guardrails. If
local geography is not credible, the resolver falls back toward the
service-category baseline rather than pretending a sparse geography is precise.

### 2. K5 Baseline/Evaluation Layer

The `models/` package contains the K5 baseline estimator and associated
credibility helpers. This layer is valuable for diagnostics, scripts, and
validation reports. It should not be framed as the final quote-resolution API,
but it is legitimate evidence for why the MVP starts with simple baselines.

### 3. Legacy/Demo Grouped-Median Layer

The Streamlit app currently uses:

```python
from realbooks_cost_model.modeling.grouped_estimator import GroupedMedianEstimator
```

This is documented as legacy/prototype support. It is still useful for the K5
demo because it works directly from the cleaned K5 transaction CSV and produces
a transparent grouped median estimate with a fallback path. The tradeoff is that
the app is not demonstrating the canonical `pricing.resolve_price_for_location`
surface yet.

For June 12, 2026, that is acceptable if the demo script says:

"This screen is the K5 MVP illustration. The canonical resolver is already
separated in `pricing/` for the production-direction API."

## Data Flow

The current data flow is:

```mermaid
flowchart TD
    A["Raw K5 workbook or transaction export"] --> B["prepare_k5_historical_transactions"]
    B --> C["Cleaned CSV in data/processed"]
    C --> D["Schema and validator checks"]
    D --> E["Service/category and ZIP normalization"]
    E --> F["Provisional region-zone assignment"]
    F --> G["EDA and validation reports"]
    G --> H["Demo app or estimator CLI"]
    C --> I["Canonical resolver inputs with geo reference"]
    I --> J["Support table and fallback trace"]
    J --> K["Credibility-weighted estimate"]
```

The Streamlit app currently reads:

```text
data/processed/k5_2023_historical_transactions_cleaned.csv
```

Expected fields include amount, service category, ZIP, transaction date,
property/project/vendor identifiers, source type, cost unit, property type,
city/county/state, provisional region zone, and sparse-cell flags.

The local processed K5 file observed during this review had:

- 1,169 transactions
- 16 service categories
- 7 ZIP codes
- 4 provisional zones
- transaction dates from 2023-01-03 through 2023-12-31

## Core Architecture Decisions

### Decision 1: Keep ZIP Codes As Strings

ZIP codes are identifiers, not numeric quantities. The repo correctly normalizes
ZIPs through helpers and tests leading-zero preservation. Integer ZIP inputs can
be padded, ZIP+4 values can be reduced to five digits, and floats are rejected.

This is a hard product requirement because treating ZIPs as integers would
silently corrupt locations such as `03301`.

### Decision 2: Start With Interpretable Baselines

The project deliberately starts with medians, fallback hierarchies, support
counts, and credibility weighting. This is the right decision for the current
data volume. It also gives the stakeholder demo a credible answer to "why not
use ML immediately?"

The answer: the baseline is easier to audit and is currently stronger
out-of-sample than unvalidated geographic subdivisions.

### Decision 3: Geography Is Evidence-Gated

The code distinguishes administrative geographic consistency from pricing
validation. ZIP/county/CBSA crosswalks can confirm that a location is mapped
correctly, but they do not prove a region has a distinct price level.

The zone registry documents this explicitly:

- provisional Sarasota vocabularies are not final pricing markets
- Candidate C is experimental
- diagnostic clusters are diagnostic only
- provider/listing geography is market-supply context only
- the only canonical pricing fallback is the service-category baseline

This is one of the strongest governance decisions in the repo.

### Decision 4: Provider Geography Cannot Price Jobs

Provider/listing geography is diagnostic only. It can describe supplier or
contractor market context, but it must never affect support counts, selected
geography, credibility weight, or final estimate. The pricing support code
actively rejects pricing-like provider columns.

This prevents a common modeling error: confusing vendor address or service-area
marketing geography with the location and cost behavior of the actual job.

### Decision 5: Seed And External Benchmark Data Are Priors

External data and seed pricing are not treated as ground truth. The repo
contains manual-collection templates and schemas, but current guardrails forbid
scraping live websites or bypassing access controls.

This is important for legal/compliance reasons and for modeling quality:
external benchmarks should stabilize sparse cells, not override verified
RealBooks transaction evidence.

### Decision 6: Keep Experimental Zones Fenced

The repo contains clustering and zone-design experiments, but they are kept out
of the canonical resolver and demo pricing path unless validation promotes them.
That is the correct separation for a prototype. It allows research without
letting exploratory results accidentally become product claims.

### Decision 7: Separate Demo Simplicity From Canonical API Direction

The Streamlit app optimizes for showing Aaron's K5 transaction evidence quickly.
The canonical resolver optimizes for long-term pricing API governance. These
are related but not identical.

The app should make that distinction visible enough that a stakeholder does not
walk away believing the legacy grouped-median surface is the final product API.

## Testing And Verification Observed

Before the local macOS file-provider issue described below, the full suite
completed successfully:

```text
718 passed in 425.67s
```

The app-focused tests also passed after the initial Streamlit session-state
warning fix:

```text
5 passed
```

The edited app file currently passes syntax compilation:

```bash
python -m py_compile app/demo_streamlit_app.py
```

Later broad verification became blocked because many source files were marked
`compressed,dataless` by macOS and returned no bytes to Python/shell reads. This
is a local workspace materialization problem, not a modeling-code conclusion.
Affected examples observed included `src/realbooks_cost_model/geo/zones.py`,
`src/realbooks_cost_model/geo/zipcodes.py`, and
`src/realbooks_cost_model/models/__init__.py`.

Before final demo rehearsal, those files must be materialized locally and the
standard commands must be rerun:

```bash
pytest -q
python -m compileall src tests
```

## Streamlit App Review

App path:

```text
app/demo_streamlit_app.py
```

Run command:

```bash
streamlit run app/demo_streamlit_app.py
```

### What Works Well

- The app is explicitly K5-only and avoids synthetic fallback data.
- It shows dataset coverage before asking for an estimate.
- It gives best-supported quick-select scenarios based on actual K5 support.
- It displays predicted estimate, low/high estimate, support level, support
  count, credibility weight, fallback path, warnings, and raw JSON.
- It includes plain-language explainers for the three-tier model, geography
  validation, and recommended execution path.
- It tells the correct caveat story: MVP, not production forecasting; zones are
  provisional; credibility weights are engineering priors.

### Demo Issues Fixed In This Review

1. Quick-select created a visible Streamlit session-state warning.
   The app was setting `service_category_select` manually while also giving the
   selectbox a default value. The selector now uses the canonical
   `service_category` state without the duplicate widget key.

2. The advanced CSV path was too prominent for stakeholders.
   The path input now lives under an `Advanced data source` sidebar expander.

3. Unreadable or empty CSV input could show a raw pandas stack trace.
   The loader now catches `EmptyDataError`, `ParserError`, and `OSError` and
   falls back to the app's clean missing-data message.

4. The low/high range used a hyphen between currency values.
   It now renders as "`$x to $y`", which is clearer in Streamlit.

### Remaining Demo Recommendations For June 12, 2026

Priority 0 - must do before demo:

- Materialize all dataless source files in the local workspace.
- Rerun `pytest -q` and `python -m compileall src tests`.
- Start Streamlit from a fresh terminal and confirm no raw stack traces.
- Keep the raw/private data files out of any screen share unless needed.
- Do not expand `Advanced data source` during stakeholder demo.

Priority 1 - high-impact demo polish:

- Start by clicking `repairs_maintenance - 34293 (n=281)` because it is the
  strongest support scenario observed in the app.
- Narrate the result as an observed K5 median with support and fallback, not a
  final production quote.
- Open `Geographic Validation` and emphasize that geography is deliberately
  provisional until it beats the service-category baseline in holdout tests.
- Use the raw JSON expander only for a technical audience.
- Keep the message focused on auditability: "we can show what evidence was
  used, how much support it had, and why the model did or did not trust local
  geography."

Priority 2 - worthwhile after the demo:

- Add a small "Demo script" panel or doc-linked checklist with the exact
  recommended click path.
- Show the selected service category and ZIP in the estimate result header.
- Add a compact support interpretation such as "65 matching ZIP/category
  observations".
- Consider hiding Streamlit's default Deploy/Stop controls for recorded or
  external demo contexts where possible.
- Add a canonical-resolver demo tab once `pricing.resolve_price_for_location`
  can consume the same K5 processed/reference data cleanly.

## Suggested Demo Script

1. Open the app and point to the dataset coverage:
   "This is Aaron's 2023 K5 transaction history only: no synthetic fallback."

2. Click the strongest quick-select scenario:
   "`repairs_maintenance - 34293` has the most support, so it is the cleanest
   first example."

3. Run the estimate:
   "The output is a transparent median estimate. The important part is not only
   the dollar amount; it is the support count, fallback path, credibility
   weight, and warnings."

4. Explain support:
   "If ZIP-level evidence is strong enough, we use it. If not, the system falls
   back through broader geography and eventually to the service-category
   baseline."

5. Open Geographic Validation:
   "We are not claiming Sarasota zones are final. Geography must earn its way
   into pricing through holdout validation."

6. Close with product direction:
   "The MVP proves the auditable estimation pattern. Future work is better
   transaction coverage, calibrated credibility, and production integration
   through the canonical resolver."

## Future Work

### Near-Term Engineering

- Resolve local dataless file materialization so tests and app launches are
  reliable.
- Add a smoke test that imports the Streamlit app and runs `estimate_k5_query`
  on the top supported scenario.
- Add a CLI or fixture that verifies the K5 processed CSV has required columns,
  nonzero rows, and ZIPs loaded as strings.
- Add a small demo-readiness script that runs app tests, data file checks, and
  key report existence checks in one command.
- Move app-specific UI text into constants so stakeholder language can be
  reviewed without reading code.

### Modeling And Validation

- Calibrate credibility constants from empirical holdout error rather than only
  engineering priors.
- Continue service-category baseline validation as the primary benchmark.
- Promote geography only if it improves held-out error after controlling for
  service mix and support.
- Add prediction interval calibration and coverage reporting.
- Expand residual analysis to identify whether scope fields explain more error
  than geography.

### Data And Schema

- Keep ZIP fields as strings across every ingestion path.
- Add stronger checks for transaction date, amount, service category, cost unit,
  source type, and sparse-cell flags.
- Keep raw data in `data/raw/`, processed outputs in `data/processed/`, and
  stable reference files in `data/reference/`.
- Keep external benchmark collection manual and documented until legal review
  supports any automated collection.
- Add manifest metadata for processed data snapshot date, row count, source
  workbook, and generation command.

### Product Integration

- Build a canonical resolver-backed demo path using
  `pricing.resolve_price_for_location`.
- Preserve the K5 grouped-median app as a simple stakeholder illustration, but
  label it clearly as the K5 MVP demo.
- Design an API response contract around estimate, evidence, confidence,
  warnings, and fallback trace.
- Add investor personalization only after the regional baseline is stable.
- Avoid paid infrastructure until the prototype has clear production pull.

### Governance

- Keep ADRs for zone vocabulary decisions and estimator-surface changes.
- Maintain the zone registry as the source of truth for what is provisional,
  experimental, diagnostic, or canonical.
- Require a report artifact before any candidate zone can be promoted.
- Add a pre-demo/pre-commit checklist that checks private data is not exposed.
- Do not allow provider/listing geography to affect pricing.

## Risks To Communicate Clearly

- The current estimates are directional, not production quotes.
- Provisional zones are not statistically validated pricing zones.
- The K5 dataset is geographically and temporally narrow.
- Sparse service/ZIP cells can look more precise than they are unless support
  warnings are emphasized.
- Raw/private files exist locally and should not be committed or screen-shared
  casually.
- Local macOS file-provider state can break imports if files are dataless.

## Recommended Positioning

The best tomorrow-demo positioning is:

"This is a transparent cost-estimation prototype grounded in real K5 transaction
history. It does not overclaim. It shows the estimate, the support behind it,
the geographic fallback path, and the warnings. The architecture already
separates the demo layer from the canonical resolver we would use for a future
productized RealBooks workflow."

