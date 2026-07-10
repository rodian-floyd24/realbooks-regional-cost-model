# Modeling Hardening Phase — Summary (2026-06-10)

_Auditable MVP · directional estimates · provisional zones · nothing here is
validated or promoted. The objective of this phase was not to make the model
look better, but to make it harder to fool._

## What changed

Four additive layers, no disruptive refactors:

1. **Service-subcategory taxonomy** — controlled labels for the two broad,
   noisy categories (`repairs_maintenance`, `contractor_labor`) plus a
   deterministic keyword-based assignment helper that proposes labels for
   manual review (never a trained classifier, never auto-truth).
2. **Optional job-scope schema fields** — `service_subcategory`, `scope_unit`,
   `scope_quantity`, `job_complexity`, `property_type`, `finish_level`,
   `urgency`, `labor_hours`, `material_cost`, `labor_cost`,
   `repair_or_replace`, `interior_or_exterior`, `occupied_status` — all
   optional (old rows pass unchanged), controlled vocabularies enforced when
   present.
3. **Grouped validation** — property-held-out, vendor-held-out, time-held-out,
   ZIP-held-out (grouped K-fold), alongside the random split for an explicit
   optimism-gap comparison.
4. **k / min-support sensitivity analysis** — k ∈ {10, 25, 50} ×
   min-support ∈ {5, 10, 25} sweep of the additive evaluation layer.

### Files added

| area | files |
| --- | --- |
| taxonomy | `src/realbooks_cost_model/taxonomy/__init__.py`, `src/realbooks_cost_model/taxonomy/service_taxonomy.py` |
| evaluation | `src/realbooks_cost_model/evaluation/grouped_validation.py`, `src/realbooks_cost_model/evaluation/support_sensitivity.py` |
| scripts | `scripts/evaluate_grouped_validation.py`, `scripts/evaluate_support_sensitivity.py`, `scripts/report_service_taxonomy_inventory.py` |
| tests | `tests/test_service_taxonomy.py`, `tests/test_job_scope_fields.py`, `tests/test_grouped_validation.py`, `tests/test_support_sensitivity.py` |
| docs | `docs/methodology/service_taxonomy.md`, `docs/methodology/job_scope_fields.md`, `docs/methodology/grouped_validation.md`, `docs/methodology/support_sensitivity_analysis.md`, this file |

### Files modified (additively)

- `src/realbooks_cost_model/data/transaction_schema.py` — optional job-scope
  fields + controlled-vocabulary validation on `CanonicalTransaction`.
- `src/realbooks_cost_model/schema.py` — `JOB_SCOPE_COLUMNS` appended to
  `CANONICAL_COLUMNS`; vocabularies re-exported.
- `docs/methodology/data_dictionary.md` — job-scope field section appended.

### Commands added

```bash
python scripts/report_service_taxonomy_inventory.py   # category dispersion + proposal coverage
python scripts/evaluate_grouped_validation.py         # property/vendor/time/ZIP held-out comparison
python scripts/evaluate_support_sensitivity.py        # k x min-support sweep
```

## Preliminary results (K5 2023, 1,169 cleaned rows, 7 ZIPs, 28 properties, 93 vendors)

### 1. Taxonomy inventory (`reports/service_taxonomy_inventory.md`)

- `repairs_maintenance`: n=533, median ≈ $102, CV ≈ 2.27, IQR ≈ $320 — **split first**.
- `contractor_labor`: n=165, median ≈ $1,425, CV ≈ 1.17, IQR ≈ $1,624 — **split first**.
- `landscaping` (CV 2.93) and `hvac` (CV 2.10) are also high-dispersion;
  landscaping's CV is driven by a recurring-$120 lawn service plus a few large
  projects, i.e. a recurring/project mix, not a taxonomy failure.
- Keyword-proposal coverage is honest and low: **96.6% of `repairs_maintenance`
  and 76.4% of `contractor_labor` rows stay `unassigned`**, because the cleaned
  data has no usable free text (notes are redacted; `general_materials`
  big-box purchases and multi-trade `general_contractor` invoices carry no
  trade signal). The helper refuses to guess; richer text/scope capture is a
  data-collection problem, not a rules problem.

### 2. Grouped validation (`reports/grouped_validation_summary.md`)

Subcategory median vs the category baseline (MAE improvement, positive = better):

| mode | category MAE | subcategory MAE | subcat improvement | geo fallback improvement | credibility (experimental) improvement |
| --- | --- | --- | --- | --- | --- |
| random_80_20 | $446.49 | $405.24 | **+9.2%** | −2.1% | −0.4% |
| property_held_out | $440.96 | $416.52 | **+5.5%** | −6.2% | −1.1% |
| vendor_held_out | $1,349.95 | $1,330.82 | **+1.4%** | −0.6% | −0.2% |
| time_held_out | $507.31 | $454.42 | **+10.4%** | −2.3% | −1.2% |
| zip_held_out | $451.57 | $432.38 | **+4.3%** | −1.8% | −0.4% |

Findings, stated plainly:

- **Subcategory refinement beats the category baseline under every mode,
  including the leakage-free ones.** Largest gains in `contractor_labor`
  (+8.2% MAE) and `repairs_maintenance` (+4.2%); `plumbing` gets *worse*
  (−23%, n=12 — sparse-label noise, exactly why the taxonomy collapses sparse
  labels in production use).
- **Geography never beats the category baseline in any mode** (−0.6% to −6.2%).
  After subcategory control, the picture does not improve: geographic MAE is
  worse than subcategory MAE for every major category.
- **Vendor-held-out exposes heavy vendor dependence**: category-baseline MAE
  triples to ≈$1,350 when whole vendors are held out, and the *global* median
  beats the category median there. Much of what looks like "category signal"
  in random splits is actually memorized vendor price levels (e.g. one vendor
  supplies most recurring landscaping rows). This is the strongest argument in
  the phase for collecting vendor IDs and scope fields.
- Optimism gap vs random split is modest for property/ZIP/time and extreme for
  vendor mode.
- 29 ZIP × category cells remain under-supported (n < 10); see
  `reports/grouped_validation_undersupported_cells.csv`.

### 3. Sensitivity analysis (`reports/support_sensitivity_summary.md`)

**STABLE NEGATIVE.** Under all 9 k/min-support combinations, neither the
geographic fallback nor the credibility-weighted model beats the
service-category baseline (paired-improvement bootstrap 95% CI never sits above
zero; best case k=50/min=25 at +$0.30 MAE, CI [−1.26, +1.84]). Geography's
weakness is **not** an artifact of one parameter choice. Coverage moves
(98% → 90% as min-support rises 5 → 25) but the conclusion does not.

The sweep varies a uniform min-support in the evaluation layer only; the
canonical resolver's per-level thresholds (zip=10, zone=15, county=20, cbsa=25,
state=30) are documented and verified unchanged by tests.

## Validation methods added

- Grouped K-fold by property / vendor / ZIP with leakage assertions
  (`assert_group_disjoint` raises on overlap).
- Strict chronological time-held-out split (max train date < min test date).
- Safe MAPE (actual ≥ $1 only, qualifying-row count reported), support
  coverage, and full row-drop accounting.
- Deterministic seeds everywhere; metrics reproduce exactly.

## Guardrail statement

- **Candidate C was not promoted** and remains experimental/non-canonical.
- **Resolver fallback order was not changed**; `DEFAULT_MIN_SUPPORT_CONFIG` is
  byte-identical (test-enforced).
- **Demo selection logic was not changed.**
- **Provider/listing geography remains non-pricing** (diagnostic/market-supply
  context only).
- **Administrative crosswalk validation remains non-pricing validation.**
- New `service_subcategory`/job-scope/`candidate_pricing_zone`/`vendor_base_zip`
  fields do not affect canonical resolver estimates (test-enforced byte-equal
  payload check).

## Current limitations

- Single market (Sarasota/Charlotte County, FL), single year (2023), 7 ZIPs —
  nothing here generalizes nationally.
- Subcategory coverage relies on the existing `sub_category` column; the
  keyword helper can label only a small minority of rows until free-text or
  scope fields are collected.
- The time-held-out mode has one fold (one year of data); seasonal effects are
  unmeasurable.
- Vendor-held-out error is dominated by a few high-volume vendors; with 93
  vendors the fold variance is high.
- Job-scope fields exist in the schema but contain no data yet; their value is
  prospective.

## Next data-collection priorities

1. **Job-scope fields at entry time** — `service_subcategory` (reviewed),
   `scope_unit` + `scope_quantity`, `urgency`, `repair_or_replace`. These are
   the cheapest path to better estimates given the evidence above.
2. **More transactions in under-supported ZIPs** (29 sparse ZIP × category
   cells) before any geographic claim is re-tested.
3. **Balanced subcategory coverage** — especially splitting the
   `general_materials` (478 rows) and `general_contractor` (122 rows) buckets.
4. **Property IDs and vendor IDs on every record** (already complete in K5 —
   keep it that way) so grouped validation stays possible.
5. **Transaction dates on every record** for multi-period time-held-out testing.

## Verification

- `python -m compileall src tests scripts` — clean.
- New test files (`test_service_taxonomy.py`, `test_job_scope_fields.py`,
  `test_grouped_validation.py`, `test_support_sensitivity.py`) — all passing
  (86 tests).
- Full suite: passes except two pre-existing issues unrelated to this phase:
  `tests/test_demo_streamlit_app.py` (streamlit not installed in the local
  venv) and one assertion in the untracked in-progress resolver-hardening work
  (`test_resolver_hardening.py::test_baseline_interval_is_wider_than_strong_zip_interval`),
  which predates this phase and was deliberately left untouched (resolver code
  is out of scope for this additive phase).
- Four report tests initially failed on a missing `tabulate` package (pandas
  `to_markdown` optional dependency used by pre-existing report writers);
  installing it fixed all four, and `tabulate>=0.9` was added to
  `requirements.txt` / `pyproject.toml`.

## Bottom line

Service-taxonomy refinement is the higher-value lever right now: it improves
out-of-sample error under honest, leakage-free validation, while geography does
not — under any parameter setting tested. Geography stays provisional until it
beats these baselines under grouped validation.

**Classification: MVP-grade and statistically honest, but not production-ready.**
