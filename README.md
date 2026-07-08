# RealBooks Regional Cost Model

Auditable MVP for estimating real-estate rehab/repair costs by service category
and geography, built on Aaron's K5 2023 Sarasota transaction history
(1,169 cleaned source records; all current row counts and what each one means
live in [data/DATA_SNAPSHOT.md](data/DATA_SNAPSHOT.md)). Florida-first,
ZIP-based static pricing now, with an
evidence-gated path toward dynamic clustering once data supports it. The likely
product connection is the Dollar Bill AI general contractor workflow inside
RealBooks.

The current-state model card — what the estimator is, what the data supports,
and the binding no-promotion / data-first policies — is
[docs/MODEL_CARD.md](docs/MODEL_CARD.md).
The original planning brief lives in [docs/project_brief.md](docs/project_brief.md);
a guided tour of the codebase is in [docs/archive/repo_learning_guide.md](docs/archive/repo_learning_guide.md).
The system architecture diagram (data flow, feedback loops, storage, serving) is
in [docs/architecture/system_architecture.md](docs/architecture/system_architecture.md).

---

## Important geography terminology note

Administrative crosswalk consistency is not pricing validation. ZIP/county/CBSA
checks confirm that observed geography aligns with reference geography; they do
not prove that a zone is a valid pricing market. All current pricing zones remain
provisional or experimental unless explicitly promoted through evidence-gated
validation. No regional pricing zone is currently statistically validated.
Candidate C remains experimental; diagnostic clusters remain diagnostic only.
Current estimates are directional, and credibility weights are engineering
priors. Legacy report labels such as `validated_exact` / `validated_with_warning`
mean administrative crosswalk consistency only, not pricing validation. See
`docs/architecture/geography_safety_guards.md` and `src/realbooks_cost_model/geo/zone_registry.py`.

---

## 1. What the project does

Given a service category and a location (ZIP), the estimator resolves the most
credible cost estimate it can defend: it walks a documented geographic fallback
hierarchy (ZIP → nearest credible ZIP → zone → county → CBSA → state →
service-category baseline), enforces minimum support at every tier, blends the
local estimate toward the category baseline with a credibility weight, and
returns support counts, confidence, warnings, and a full fallback trace.

## 2. Current modeling conclusion (read this first)

- The **service-category baseline remains the strongest method** out-of-sample.
- **Geography remains experimental.** No pricing zone is statistically
  validated; zone vocabularies are provisional.
- **Static ZIP logic exists as the MVP foundation**, exactly as the assignment's
  phase-1 strategy requires.
- **Dynamic clustering is a next-step research path, not canonical.** Candidate
  zones (including "Candidate C") have not met the promotion criteria; see
  `reports/zone_candidate_evaluation_summary.md`.
- Credibility weights are engineering priors, not learned parameters; estimates
  are directional, not production quotes.

## 3. Canonical Estimator Surface

The canonical quote/resolution path is:

```python
from realbooks_cost_model.pricing import resolve_price_for_location
```

`realbooks_cost_model.resolve_price_for_location` is also exposed as a lazy
top-level convenience import. `models/` is baseline/evaluation support, and
`modeling/` is legacy/prototype compatibility. See
`docs/architecture/estimator_surface.md`.

### Canonical vs. experimental map

| Layer | Status | Notes |
|---|---|---|
| `pricing/` — `resolve_price_for_location` | **Canonical** | The one auditable estimation path |
| `data/`, `taxonomy/`, `geo/` (schemas, crosswalks, registry, validation) | Canonical support | Zone *vocabularies* are provisional; the registry records status |
| `models/` — K5 baseline estimator, credibility | Support | Powers the K5 CLI and demo |
| `modeling/` — 3-tier blend, grouped median | Legacy/support | Documented non-canonical (ADR 0001) |
| `models/baseline.py` (RandomForest) | **Experimental** | Fenced; never used for quotes |
| `geo/clustering.py`, `geo/zone_design.py`, `geo/candidate_pricing_zones.py`, `analysis/` | **Experimental** | Zone-candidate research and diagnostics |
| `synthetic/` + `data/synthetic/` | **Scenario prior** | Labeled synthetic coverage/cold-start data (ADR 0010); never production ground truth, never evaluation data, currently in no training path |
| `app/`, `examples/` | Demo | Illustrations, not production |

## 4. Install

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

## 5. Run tests

```bash
pytest -q
python -m compileall src tests
```

## 6. Run the main demo

```bash
streamlit run app/demo_streamlit_app.py     # K5-only demo UI
python examples/demo_realbooks_mvp_estimator.py
python scripts/estimate_k5_cost.py \
  --input data/processed/k5_2023_historical_transactions_cleaned.csv \
  --service-category repairs_maintenance --zip-code 34231
```

The demo requires the cleaned K5 dataset at
`data/processed/k5_2023_historical_transactions_cleaned.csv` (regenerate it via
`scripts/prepare_k5_historical_transactions.py` with the private workbook in
`data/raw/`).

## 7. Regenerate key reports

See `docs/methodology/artifact_governance.md` for the full policy and command
list. Most-used:

```bash
python scripts/run_k5_eda.py
python scripts/validate_statistical_performance.py
python scripts/validate_geographic_pricing_resolution.py
python scripts/evaluate_zone_candidates.py
python scripts/generate_expert_demo_briefing.py
```

Synthetic scenario-prior lane (deterministic; see `data/synthetic/README.md`
and ADR 0010):

```bash
python scripts/generate_synthetic_training_data.py   # regenerate (byte-identical)
python scripts/verify_synthetic_data.py              # group-review checks
python scripts/evaluate_synthetic_training_arms.py   # promotion rule (real-only eval)
```

Markdown summaries under `reports/` are tracked as decision evidence;
CSV/JSON/figure outputs are regenerated, never hand-edited.

## 8. Data Hygiene and Private Artifacts

Raw client data, processed transaction outputs, exported workbooks, PDFs, and
local CSV handoff files must stay in ignored locations such as `data/raw/`,
`data/processed/`, `data/interim/`, `data/external/`, `data/private/`,
`reports/` (non-markdown outputs), `outputs/`, or `archive/`.

- Do not commit private transaction workbooks
  (`K5_Investments_2023_historical_transactions.xlsx`, `BRRRS Calculator (1).xlsx`).
- Put raw private data in `data/raw/`; meeting notes and personal exports in
  `data/private/`; superseded local artifacts in `archive/`.
- Put generated processed outputs in `data/processed/` or `reports/`.
- Root-level spreadsheet, CSV, and PDF artifacts are gitignored to prevent
  accidental commits.
- Reference templates in `data/reference/` and `data/templates/` are tracked
  when they contain no private client/user data.

Before review or commit, run the automated hygiene check:

```bash
python scripts/check_artifact_governance.py
```

To audit a local raw transaction CSV without hard-coded machine paths, run:

```bash
python scripts/audit_transactions.py --current data/raw/aaron_transactions_original.csv --output reports/data_audit.md --summary-output reports/data_quality_summary.csv
```

To compare a current curated CSV against a historical CSV export, pass
`--historical` (both files must be CSV; workbook inputs are rejected by the
audit CLI):

```bash
python scripts/audit_transactions.py \
  --current data/raw/current_transactions.csv \
  --historical data/raw/historical_transactions.csv \
  --output reports/data_audit.md \
  --summary-output reports/data_quality_summary.csv \
  --json-output reports/data_audit.json
```

Record matching uses `transaction_id` when available, then `invoice_id` or
`receipt_id`, then a conservative composite key from service/category, ZIP,
observed cost, and transaction date. If no reliable key exists, the audit
reports schema and row-count drift without claiming exact record-level
reconciliation.

## 9. Where things live

- `src/realbooks_cost_model/` — package code (see table above)
- `tests/` — the suite that pins all behavior
- `scripts/` — report/evaluation CLIs
- `docs/` — `architecture/`, `adr/`, `methodology/`, `stakeholder/`,
  `reports/` (engineering phase reports), `planning/`
- `data/templates/`, `data/reference/` — tracked templates and small reference files
- `data/synthetic/` — labeled synthetic scenario priors (tracked; ADR 0010)
- `reports/` — generated evidence (markdown tracked, tables/figures regenerated)

## 10. Data rules

- ZIP codes are identifiers, **strings always** (leading zeros preserved).
- Live scraping of legally accessible public sources is allowed and encouraged
  (rate-limited, provenance-stamped, `benchmark_prior` role only — see
  `AGENTS.md` Data Policy); manual-collection templates remain available for
  sources that resist automation.
- Provider/listing geography is diagnostic and never changes a price.
- New data must pass validation before it can influence any estimate.
- See `AGENTS.md` for the full guardrail list.
