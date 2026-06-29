# RealBooks Regional Cost Model

A reproducible, explainable pipeline for estimating residential **rehab/repair
costs by geography** for real-estate investors, and for safely fusing external
benchmark data with internal RealBooks transactions.

The work here emphasizes **data integrity over model complexity**: deterministic
matching, explicit provenance, leakage guards, and honest evaluation. Every
derived dataset is regenerable from a script, and every modeling claim is backed
by a held-out experiment with confidence intervals.

---

## 1. What this repository does

1. **Defines a canonical transaction schema** and a small, tested cleaning →
   region-assignment → feature pipeline (the supervised baseline).
2. **Integrates external regional cost data** — Cost To Renovate priors, BLS OEWS
   construction wages, and Zillow ZHVI — behind provenance and eligibility guards
   so benchmark data can never leak into supervised truth.
3. **Parses primary-source expense reports** (Expensify PDFs) into transactions,
   reconciles them against existing transactions, and produces a **deduplicated,
   multi-year canonical dataset** with full source lineage.
4. **Evaluates whether external geography improves predictions** under grouped /
   property / vendor / time held-out validation, and gates any spend on paid data
   (RSMeans / Xactware) on that evidence.
5. **Exposes one end-to-end estimate contract** — `location + service + scope →
   estimate + range + credibility` — fit directly on the reconciled canonical
   dataset, for both the Projects feature and the AI agents. See
   [docs/estimate_contract.md](docs/estimate_contract.md).

---

## 2. Repository structure

```
realbooks-regional-cost-model/
├── src/realbooks_cost_model/
│   ├── data/             # canonical transaction schema (pydantic) + loaders
│   ├── features/         # conservative cleaning, static region assignment
│   ├── regions/          # static region-id logic (ZIP → county → metro → state)
│   ├── models/           # baseline RandomForest regressor
│   ├── external/         # Cost To Renovate priors + leakage guards, BLS labor
│   │                     #   index, time-aligned/capped ZHVI covariate, manifest
│   ├── reconciliation/   # expense ↔ transaction dedup + duplicate diagnostics
│   ├── estimation/       # canonical schema adapters + end-to-end estimate contract
│   ├── taxonomy.py       # refine broad categories → service_type + labor/material
│   ├── temporal.py       # deflate nominal amounts to constant dollars (CPI-U)
│   ├── experiments/      # external-feature ablation, property/vendor/time holdout
│   ├── pipelines/        # training-dataset builder (guarded)
│   └── evaluation/, personalization/   # reserved for future layers
├── scripts/              # reproducible data collection / parsing / reconciliation
├── data/
│   ├── reference/        # VERSION-CONTROLLED curated data: priors, crosswalks,
│   │                     #   service→occupation map, approval manifest, source hashes
│   └── raw|interim|processed|external/   # local & gitignored (regenerable / private)
├── reports/              # durable Markdown reports (TRACKED — evidence for §5);
│                         #   regenerable CSV tables under reports/tables/ are ignored
├── docs/                 # project brief, modeling plan, data dictionary,
│                         #   external-data integration + expense-ingestion notes
├── tests/                # 129 tests + sanitized reconciliation & estimation fixtures
├── pyproject.toml, requirements.txt
```

What is version-controlled vs. local:

- **Tracked**: source, tests, scripts, curated `data/reference/` (priors,
  crosswalks, approval manifest, source-file hashes), and the durable
  `reports/*.md` that back the results in §5.
- **Gitignored (regenerable or private)**: raw/processed/external/private data,
  `reports/tables/` bulk exports, caches, and the local `.env`.

---

## 3. Quickstart

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"          # or: pip install -r requirements.txt
pytest -q                         # 129 tests (CI runs these on every push/PR)
```

Reproduce the data pipeline (scripts are idempotent and ordered):

```bash
# External benchmark data
python scripts/build_reference_priors.py            # Cost To Renovate 239 + 50 priors
python scripts/collect_zillow_zhvi_fl.py            # ZHVI by ZIP + monthly series
BLS_API_KEY=... python scripts/collect_bls_oews_fl_construction.py   # OEWS, resumable
python scripts/collect_price_index.py               # BLS CPI-U monthly (temporal deflator)

# Internal expense reports → reconciled canonical dataset
python scripts/build_source_manifest.py             # SHA-256 of raw inputs (provenance)
python scripts/parse_expense_reports.py             # PDFs → transactions (reconciled to totals)
python scripts/build_property_geo_crosswalk.py      # property alias → ZIP/county
python scripts/enrich_expense_geo.py                # attach geography
python scripts/reconcile_expense_transactions.py    # ledger + canonical dataset + report

# Experiments
python -m realbooks_cost_model.experiments.external_feature_ablation
python scripts/rerun_holdout_with_expenses.py

# Estimate contract (fit the deterministic estimator on the canonical dataset)
python -m realbooks_cost_model.estimation.build
```

A free [BLS API key](https://data.bls.gov/registrationEngine/) goes in a local
`.env` (`BLS_API_KEY=...`); it is gitignored.

---

## 4. Data integrity by design

- **Provenance everywhere.** External datasets carry `source_name`, `source_url`,
  `collection_date`, and role/eligibility flags. An approval manifest
  (`data/reference/external_data_manifest.csv`) records license terms and
  allowed usage for every external source; a governance test fails if any
  published dataset is unprovenanced or unapproved.
- **Benchmark data is never truth.** Cost To Renovate is national priors + one
  state multiplier (its 119,500-row "by ZIP" grid is a Cartesian product with no
  sub-state signal). A guard (`external.cost_to_renovate.enforce_truth_eligible`)
  rejects it from training, support counts, resolver geography, and evaluation;
  it is consumed only through the prior layer.
- **No fabricated geography.** Property aliases are resolved against authoritative
  internal records; ambiguous cases are left null and flagged, not guessed.
- **Deduplication before training.** Parsed expense rows are reconciled against
  existing transactions so each economic event is counted once; pipelines consume
  the canonical dataset, never `pd.concat([k5, expense_rows])`.
- **Nominal truth preserved.** Reconciliation keeps original amounts and both
  purchase (`receipt_date`) and bank-posting (`posting_date`) dates; CPI/PPI
  normalization is deferred to the modeling layer.

---

## 5. Key results

**External-feature ablation** (RandomForest, grouped CV by project, bootstrap CIs):
no external geographic feature earned promotion — the BLS labor index is neutral
and the ZHVI covariate credibly *worsens* held-out MAE. The same holds under
property-, vendor-, and time-held-out validation. **Decision: paid sources
(RSMeans / Xactware) are not justified yet** on the current data. See
[docs/external_data_integration.md](docs/external_data_integration.md).

**Expense reconciliation** (88 parsed rows, $18,525.16, 14 reports):

| status | rows | dollars | treatment |
|---|--:|--:|---|
| `exact_existing` | 1 | $136.75 | enrich existing (independent date/vendor match) |
| `probable_existing` | 4 | $5,649.77 | withheld for review (incl. the $5,500 well: report-fingerprint only) |
| `unique_to_current_k5_extract` | 77 | $11,076.36 | appended, minus 44 withheld as duplicates |
| `aggregate_only` | 2 | $1,168.76 | reconciliation only, excluded from training |
| `unresolved` | 4 | $493.52 | excluded |

Canonical dataset: **1,169 → 1,202** rows (multi-year 2022–2023). One exact
duplicate is enriched in place ($136.75, not re-added); fingerprint-only matches
(incl. the $5,500 Aqua-Pro well) are held for review; and **44 extract-unique
rows are withheld** by the duplicate diagnostics as non-exact duplicates of
existing K5 charges (group-sum split receipts + a tax/rounding match), so only 33
of the 77 extract-unique rows are appended as new truth. See
[docs/expense_report_ingestion.md](docs/expense_report_ingestion.md).

---

## 6. Documentation

| Doc | Contents |
|---|---|
| [docs/project_brief.md](docs/project_brief.md) | Objective and scope |
| [docs/modeling_plan.md](docs/modeling_plan.md) | Baseline modeling sequence and evaluation plan |
| [docs/data_dictionary.md](docs/data_dictionary.md) | Canonical transaction field definitions |
| [docs/external_data_integration.md](docs/external_data_integration.md) | Cost To Renovate / BLS / ZHVI integration, guards, ablation, paid-source gate |
| [docs/expense_report_ingestion.md](docs/expense_report_ingestion.md) | PDF parsing, geocoding, reconciliation, lineage |
| [docs/estimate_contract.md](docs/estimate_contract.md) | End-to-end `location + service → estimate + range + credibility` contract |
| [docs/service_taxonomy.md](docs/service_taxonomy.md) | Refining broad categories into `service_type` + labor/material/job-size |
| [docs/temporal_normalization.md](docs/temporal_normalization.md) | CPI-U deflator: nominal → constant dollars at the modeling layer |

---

## 7. Scope and next steps

This is a research/prototype codebase, not a production service. The supervised
data is geographically concentrated (largely Sarasota/Tampa FL), so geographic
contrast is limited by the data, not only the features.

**Done since the review:** duplicate diagnostics beyond exact property+amount
(tax/rounding, split receipts, refunds, many-to-one — see the reconciliation
report and [diagnostics.py](src/realbooks_cost_model/reconciliation/diagnostics.py)),
now **acted on** — high-confidence duplicates are withheld from the canonical
dataset, not just flagged; a service-taxonomy refactor that splits the broad
`repairs_maintenance` / `contractor_labor` categories into finer `service_type` +
labor/material cohorts ([docs/service_taxonomy.md](docs/service_taxonomy.md)); and
quantity/unit ingestion through the canonical schema (room/system reserved) so the
taxonomy's structured dimensions flow end-to-end; and temporal normalization of
2022/2023 nominal costs to constant dollars via a governed BLS CPI-U deflator
([docs/temporal_normalization.md](docs/temporal_normalization.md), opt-in at the
modeling layer).

Prioritized next steps:

1. **More geographically diverse transactions** to make the geography experiment
   conclusive; revisit paid sources only if a free feature then earns promotion.
2. **Populate room/system** at ingestion (no source carries them yet) so those
   reserved dimensions become active inputs.
3. **A construction-specific deflator** (PPI inputs to construction) as an
   alternative to economy-wide CPI-U, once a longer transaction history exists.
