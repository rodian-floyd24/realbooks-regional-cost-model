# System Architecture

Date: 2026-08-18

The current pricing candidate uses one canonical source-aware table and one
governed estimator. Insurance, Faster Freedom, K5, and RealBooks are evidence
provenance with distinct financial grains, not competing applications. See
[`unified_pricing_estimator.md`](unified_pricing_estimator.md) for the primary
architecture.

The larger diagram below records the frozen serving path, private operational
feedback lane, and research infrastructure that predate the unified candidate.
Those surfaces remain versioned references and provide no automatic fallback
from the unified calculator. There is no automatic reinforcement learning or
automatic retraining loop.

## Unified candidate summary

```mermaid
flowchart LR
  SOURCES["Insurance + Faster Freedom + K5 + RealBooks"]
  TABLE["One canonical source-aware pricing table"]
  GOVERN["Role · grain · scope · unit · leakage firewalls"]
  MODEL["One estimator artifact with target-aware heads"]
  UI["Fail-closed unified Streamlit calculator"]
  SOURCES --> TABLE --> GOVERN --> MODEL --> UI
```

Rendered versions: [`system_architecture.svg`](system_architecture.svg) and
[`system_architecture.png`](system_architecture.png).

For the smaller July 27 scope-catalog decision flow and technology stack, see
[`scope_catalog_feedback_architecture.md`](scope_catalog_feedback_architecture.md).

## Frozen operational-reference diagram

```mermaid
flowchart TB
  subgraph SOURCES["Governed data roles"]
    K5["RealBooks transactions<br/>preferred observed cost labels"]
    RECEIPTS["Reviewed receipts and invoices<br/>reconciled actual evidence"]
    EXT["External public sources<br/>benchmark/context only"]
    SYNTH["Synthetic rows<br/>scenario priors and stress tests"]
  end

  subgraph DATA["Validated local data lanes"]
    CANON["Canonical positive-billing table<br/>1,202 frozen training rows"]
    REQUESTS["Private request store<br/>immutable prediction lineage"]
    LEDGER["Private outcome-update ledger<br/>append-only corrections"]
    EXTERNAL["Bitemporal external feature store<br/>historical-as-of research"]
  end

  subgraph PILOT["Frozen production pilot"]
    ARTIFACT["Artifact caab2afe37f66d59<br/>category/subcategory partial pooling<br/>paired conformal calibrator"]
    POLICY["Evidence-tier serving policy<br/>estimate · low confidence · category fallback · abstain"]
    GEO["Geography diagnostic<br/>production weight 0.0"]
  end

  subgraph SERVE["Internal planning service"]
    UI["Streamlit interface"]
    REQUEST["EstimateRequest + JobContext"]
    SERVICE["serve_estimate / serve_and_capture"]
    RESPONSE["EstimateResponse<br/>point/range or abstention<br/>support · versions · next action"]
  end

  subgraph MONITOR["Operational monitoring"]
    OUTCOME["Human-confirmed outcome<br/>controlled status and provenance"]
    PROSPECTIVE["Prospective metrics<br/>eligible finalized outcomes only"]
    READINESS["ADR 0014 readiness gates<br/>NOT_READY until data supports review"]
    HUMAN{"Explicit human decision"}
  end

  subgraph RESEARCH["Research only"]
    CHALLENGERS["Scope, geography, external,<br/>and low-capacity challengers"]
    VALIDATION["Property-held-out + future-time<br/>tail, calibration, artifact checks"]
  end

  K5 --> CANON
  RECEIPTS --> CANON
  EXT --> EXTERNAL
  SYNTH -. "never observed truth" .-> CHALLENGERS
  CANON --> ARTIFACT
  ARTIFACT --> SERVICE
  POLICY --> SERVICE
  GEO --> RESPONSE
  UI --> REQUEST --> SERVICE --> RESPONSE --> UI
  SERVICE --> REQUESTS
  REQUESTS --> OUTCOME --> LEDGER
  REQUESTS --> PROSPECTIVE
  LEDGER --> PROSPECTIVE --> READINESS --> HUMAN
  CANON --> CHALLENGERS
  EXTERNAL --> CHALLENGERS
  CHALLENGERS --> VALIDATION --> HUMAN
  HUMAN -. "new versioned ADR/artifact required" .-> ARTIFACT
```

## Serving boundary

The Streamlit app now has two explicit modes. The default scope-catalog mode
routes through `pricing.scope_catalog.estimate_scope_cost`, then projects the
result into the same immutable private request store. The observed-billing
comparison mode routes through `serving.estimate_service.serve_and_capture`
and retains the frozen positive-billing artifact.

In the catalog mode, the predefined component/action and its declared quantity
unit affect the allowance. Square footage is used only for explicitly
per-square-foot scopes. A static state or broad Florida-market benchmark
initializes the catalog side; ZIPs within that profile receive the same price.
Only direct same-scope, same-market finalized outcomes can gradually replace
the static weight. Historical RealBooks proxies and exact-schema synthetic
scenarios remain display-only.

In the frozen pilot, only category and subcategory affect the point estimate;
geography retains production weight `0.0`.

## Feedback is data collection, not automatic training

Every genuine served request captures its original prediction and versions.
Later human-confirmed evidence updates that request atomically and appends an
audit entry. Quotes and approvals remain distinct from finalized costs.

Prospective metrics use only eligible finalized outcomes. Reaching an ADR 0014
gate permits review; it does not start retraining or authorize promotion.

## Research boundary

External benchmarks, permits, geography, synthetic rows, and newly collected
scope may support governed challenger experiments. They do not enter the
production point model by availability alone.

A challenger must use request-time information, construct features within
training folds, improve property-held-out and future-time performance, avoid
material tail/calibration regression, reproduce offline behavior in the
service artifact, and receive an explicit human promotion decision.

## Storage summary

| Store | Contents | Git policy |
|---|---|---|
| `data/raw/` | Authorized private source workbooks | Ignored; never commit |
| `data/processed/` | Generated cleaned/modeling inputs | Ignored unless explicitly governed |
| `data/reference/` | Stable nonprivate crosswalks and fixtures | Tracked |
| `data/reference/faster_freedom_scope_catalog.csv` | Curated static scope prior and source lineage | Tracked |
| `data/reference/scope_geography_profiles.csv` | Static state/metro benchmark profiles | Tracked |
| `data/synthetic/faster_freedom_scope_synthetic_v1*` | Exact-schema research scenarios and aggregates | Tracked; never observed truth |
| `outputs/canonical_expenses/faster_freedom_scope_realbooks_aggregates.csv` | Private descriptive old-taxonomy scope proxies | Ignored; regenerate locally |
| `outputs/canonical_expenses/` | Canonical private transaction outputs | Ignored |
| `outputs/estimate_requests/` | Live requests, outcomes, and private audit ledger | Ignored |
| `artifacts/positive_billing_estimator.json` | Frozen pilot artifact | Tracked and drift-checked |
| `reports/` | Aggregate decision evidence | Tracked only when privacy-safe |

## Libraries

- pandas/numpy: tables and numerical transforms;
- pydantic/pandera: request, outcome, and frame contracts;
- scikit-learn/scipy/LightGBM: retrospective research and calibration;
- Streamlit: internal planning interface;
- pytest: offline behavior and governance verification;
- geopandas/shapely and provider adapters: optional geographic research.

## Regenerate rendered diagrams

```bash
dot -Tsvg docs/architecture/system_architecture.dot \
  -o docs/architecture/system_architecture.svg
dot -Tpng -Gdpi=150 docs/architecture/system_architecture.dot \
  -o docs/architecture/system_architecture.png
```
