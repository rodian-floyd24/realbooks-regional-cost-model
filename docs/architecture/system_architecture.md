# System Architecture

Date: 2026-07-02
Requested in the 2026-07-01 check-in (Aaron): a visual architecture diagram covering
the reinforcement training loop, feedback loops, library frameworks, data storage,
and receipt/invoice integration.

Rendered versions of this diagram: `system_architecture.svg` (docs) and
`system_architecture.png` (slides).

## Terminology note (read first)

"Reinforcement training" here means the **receipt-driven reinforcement loop** —
field receipts and invoices from completed projects flow back through CV parsing,
triage, human review, and reconciliation to become new ground truth that refreshes
the model. It is *not* formal reinforcement learning: there is no reward function,
policy optimization, or agent-environment training loop. The canonical estimation
method remains the service-category median baseline; LightGBM is an experimental
benchmark only.

## Diagram

```mermaid
flowchart TB
  subgraph SOURCES["Real Data Sources"]
    K5["K5 2023 transactions<br/>(Aaron's Excel source of truth,<br/>1,169 cleaned rows)"]
    RCPT["Expensify receipt reports<br/>(receipt images + invoices)"]
    EXT["External benchmarks<br/>Angi cost guide · cost-to-renovate CSVs<br/>ZIP multipliers · BLS OEWS/PPI · Zillow ZHVI"]
  end

  subgraph SYNTH["Synthetic Data Lane (planned — always labeled synthetic)"]
    PR["Prompt collection<br/>(book data model + national averages)"]
    GEN["AI generation<br/>top-50 metro extrapolation"]
    SV{"Group verification gate<br/>(bounds / realism review)"}
    PR --> GEN --> SV
  end

  subgraph INGEST["Ingestion & Validation — pandas · pydantic · openpyxl"]
    CV["CV receipt parse: SKU/parts →<br/>ReportExtraction JSON intermediate"]
    TRIAGE["Receipt triage audit table<br/>ingestion/receipt_triage.py<br/>PII scrub · provenance · needs_manual_review"]
    HR{"Human review<br/>(triage approval)"}
    RECON["Reconciliation & promotion<br/>reconciliation/pipeline.py<br/>dedup vs K5 · ground-truth provenance"]
    XLSX["Workbook & external ingestion<br/>ingestion/xlsx_reader · seed/external_ingestion"]
  end

  subgraph STORE["Data Storage — versioned CSV/JSON artifacts"]
    PROC["data/processed<br/>k5 cleaned · modeling_dataset.csv"]
    REF["data/reference<br/>ZIP/county/CBSA crosswalks · zone mappings"]
    CANON["outputs/canonical_expenses<br/>transactions · receipt_lines · reconciliation"]
    SYNSTORE["Synthetic training store<br/>labeled synthetic=true<br/>EXCLUDED from production data"]
  end

  subgraph TRAIN["Training & Evaluation — scikit-learn · LightGBM · scipy"]
    FEAT["Feature build<br/>pipelines/build_modeling_dataset · features/"]
    BASE["Service-category median baseline<br/>models/ — CANONICAL"]
    LGBM["LightGBM benchmark<br/>experimental only"]
    EVAL{"Evaluation & promotion gates<br/>evaluation/ · out-of-sample tests"}
  end

  subgraph SERVE["Serving — Streamlit demo · CLI"]
    RES["Canonical resolver<br/>pricing.resolve_price_for_location<br/>ZIP → nearest ZIP → zone → county →<br/>CBSA → state → category baseline<br/>+ credibility blend + fallback trace"]
    DEMO["Streamlit demo · estimate_k5_cost.py CLI"]
  end

  FIELD(["Completed rehab projects<br/>(field reality)"])

  K5 --> XLSX
  EXT --> XLSX
  XLSX --> PROC
  XLSX --> REF
  RCPT --> CV --> TRIAGE --> HR --> RECON --> CANON
  PROC -- "K5 dedup basis" --> RECON
  SV -. "labeled synthetic" .-> SYNSTORE

  PROC --> FEAT
  REF --> FEAT
  CANON -- "scope ground truth" --> FEAT
  SYNSTORE -. "training only" .-> FEAT
  FEAT --> BASE
  FEAT -.-> LGBM
  BASE --> EVAL
  LGBM -.-> EVAL
  EVAL -. "promotion gate: only winners serve" .-> BASE

  BASE --> RES
  REF -- "geo fallback hierarchy" --> RES
  RES --> DEMO
  DEMO -- "estimates guide rehab budgets" --> FIELD
  FIELD == "new receipts & invoices (REINFORCEMENT LOOP)" ==> RCPT
```

## The three feedback loops

1. **Receipt reinforcement loop (outer, solid).** Estimates guide rehab budgets on
   real projects; completed projects produce receipts and invoices; CV parsing
   extracts SKUs/parts into a `ReportExtraction` intermediate; the triage table
   (PII-scrubbed, provenance-stamped, defaulting to `needs_manual_review`) goes
   through human review; reconciliation dedups against K5 and promotes rows to
   ground truth in `outputs/canonical_expenses/`; the modeling dataset is rebuilt
   and the baselines refresh. Every pass adds real observations, so estimates
   improve with use.

2. **Evaluation promotion gate (inner).** Candidate methods (LightGBM, zone
   candidates) are compared out-of-sample against the service-category median
   baseline. Only methods that beat the baseline through the documented promotion
   criteria may serve; to date none has, so the baseline remains canonical.

3. **Synthetic verification gate (planned).** Prompt-generated synthetic rows for
   the top-50 metros are group-reviewed for realistic bounds before training, carry
   a `synthetic=true` label at all times, and are excluded from the production data
   store per the 2026-07-01 decision.

## Storage summary

| Store | Contents | Role |
|---|---|---|
| `data/raw/` | Private source workbooks (K5, Angi guide, BRRRS calculator) | Immutable inputs, not committed publicly |
| `data/processed/` | `k5_2023_historical_transactions_cleaned.csv` (1,169 rows), `modeling_dataset.csv` | Cleaned training inputs |
| `data/reference/` | ZIP/county/CBSA crosswalks, zone mappings, rehab category crosswalk | Geo fallback hierarchy + taxonomy |
| `outputs/canonical_expenses/` | `transactions.csv`, `receipt_lines.csv`, reconciliation report | Receipt-derived ground truth |
| `outputs/reports/` | Calibration artifacts, residuals | Evaluation evidence |
| Synthetic training store (planned) | Labeled synthetic rows, top-50 metros | Training baseline only; never production |

## Library frameworks

pandas + numpy (dataframes), pydantic (schema validation), openpyxl (workbook
ingestion), scikit-learn + LightGBM (experimental benchmarks), scipy (statistics),
matplotlib (report figures), Streamlit (demo UI), pytest (two-tier offline test
suite), stdlib `urllib` (geo provider adapters — zero extra HTTP dependencies).

## Regenerating the rendered diagram

```bash
dot -Tsvg docs/architecture/system_architecture.dot -o docs/architecture/system_architecture.svg
dot -Tpng -Gdpi=150 docs/architecture/system_architecture.dot -o docs/architecture/system_architecture.png
```
