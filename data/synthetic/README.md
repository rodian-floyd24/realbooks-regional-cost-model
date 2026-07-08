# Synthetic Scenario-Prior Data (ADR 0010)

Everything in this directory is **synthetic**. It exists for coverage, demos,
cold-start scenarios, and stress tests — nothing else.

Rules (binding, see [ADR 0010](../../docs/adr/0010-synthetic-data-scenario-prior.md)):

1. **Scenario priors, not transaction truth.** Every row is a parametric
   extrapolation of national priors and state multipliers, never an
   observation. `model_role=synthetic_scenario_prior` on every row.
2. **Never production ground truth.** Synthetic rows never enter
   `data/processed/` or `outputs/canonical_expenses/`, never pass through the
   reconciliation/promotion path, and are structurally rejected by the
   modeling contract (`source_type='synthetic'` is not an allowed source type).
3. **Never evaluation data.** Model evaluation is real-only (project-grouped
   held-out splits). Synthetic rows may enter *training* only as an experiment
   arm, and only if that arm beats the real-only baseline on held-out real
   data (`scripts/evaluate_synthetic_training_arms.py`). As of the last run,
   no arm has (see `reports/synthetic_training_arms.md`).
4. **Always labeled, always removable.** `synthetic=true` is enforced at the
   pydantic type level (`extra="forbid"`, so receipt-evidence labels cannot
   even be attached); whole-dollar amounts keep synthetic rows visually and
   structurally distinct from receipt-style real amounts.
5. **Scenario-prior resolver fallback only.** The pricing resolver may use
   these rows only when zero real support exists for a category, only when
   the frame is passed explicitly (`synthetic_scenario_priors=`), and the
   result is always labeled `estimate_source=synthetic_scenario_prior`,
   `confidence=low`, planning-range only — never a quote. Synthetic rows
   never enter support counts, credibility weights, or geography validation
   (`exclude_non_observed_sources`).

Verdict (see `docs/methodology/ml_readiness_real_modeling_table.md`):
**synthetic data is good engineering data and weak ML training data.** Good
for coverage, demo fallback, stress testing, schema validation, feature
simulation. Not allowed for default training, evaluation, accuracy claims,
geography validation, credibility weighting, or production quotes. The next
serious ML improvement is a cleaner real modeling table with scope fields
(quantity, unit, finish level) and strict provenance — not a fancier model.

Files:

| File | Contents |
|---|---|
| `synthetic_transactions_v2.csv` | Synthetic transactions (job grain) |
| `synthetic_receipt_lines_v2.csv` | Labor/material/permit lines, reconcile to the cent |
| `manifest.json` | Seed, formula, bounds, tier plan — full generation provenance |

Regenerate (deterministic, same seed → byte-identical):

```bash
python scripts/generate_synthetic_training_data.py
python scripts/verify_synthetic_data.py            # group-review report
python scripts/evaluate_synthetic_training_arms.py # promotion-rule check
```
