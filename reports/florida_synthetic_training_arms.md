# Synthetic Training Arms — Evaluation Report (v3 Florida vintage)

Seed: 20260707 · Synthetic vintage: `florida_synthetic_rehab_v3.csv` (478 evaluable rows after taxonomy join) · Test: 342 real rows, project-grouped held-out (25% of projects) · Estimator: service-category (weighted) median · Evaluation data: REAL ONLY (ADR 0010).

| Arm | MAE | Small-job MAE | Large-job MAE | Promotable vs A? |
|---|---|---|---|---|
| A (real only — baseline) | 2,933 | 2,232 | 7,612 | — (baseline) |
| B (synthetic only — diagnostic) | 3,335 | 1,335 | 9,260 | diagnostic only (never promotable) |
| C (real + synthetic, weight 0.25) | 2,981 | 2,037 | 7,922 | NO — MAE does not improve; large-job MAE worsens |
| D (real + synthetic, weight 1.0) | 3,127 | 1,738 | 8,522 | NO — MAE does not improve; large-job MAE worsens; category collapse: plumbing_repair MAE worsens >10% |

## Per-category MAE

| Category | A | B | C | D |
|---|---|---|---|---|
| drywall_install | 2,688 | 2,816 | 2,690 | 2,696 |
| flooring_install | 2,169 | 2,168 | 2,169 | 2,169 |
| hvac_replacement | 5,315 | 6,473 | 5,445 | 5,836 |
| painting | 2,531 | 2,586 | 2,534 | 2,535 |
| plumbing_repair | 1,731 | 2,319 | 1,828 | 2,129 |

Promotion criteria: MAE improves vs real-only; small-job and large-job MAE do not worsen; no category MAE worsens >10%; synthetic rows remain traceable and removable (enforced by `synthetic=true` labels and separate storage).

Arm B is diagnostic only and can never be promoted regardless of score.
