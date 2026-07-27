# System Architecture

Date: 2026-07-23

This diagram separates the frozen serving path, the private operational
feedback lane, and research-only challenger infrastructure. There is no
automatic reinforcement learning or automatic retraining loop.

Rendered versions: [`system_architecture.svg`](system_architecture.svg) and
[`system_architecture.png`](system_architecture.png).

## Diagram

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

The Streamlit app routes through
`serving.estimate_service.serve_and_capture`. Individual-expense requests use
the frozen positive-billing artifact. Project/task and recurring-service
choices are descriptive episode summaries with manual review.

Only category and subcategory affect the current point estimate. Optional
scope fields and geography are retained for interpretation and future
evaluation. Geography has production weight `0.0`.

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
