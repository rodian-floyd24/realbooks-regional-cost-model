# Synthetic Training Arms — Evaluation Report

Seed: 20260707 · Test: 342 real rows, project-grouped held-out (25% of projects) · Estimator: service-category (weighted) median · Evaluation data: REAL ONLY (ADR 0010).

| Arm | MAE | Small-job MAE | Large-job MAE | Promotable vs A? |
|---|---|---|---|---|
| A (real only — baseline) | 2,933 | 2,232 | 7,612 | — (baseline) |
| B (synthetic only — diagnostic) | 3,685 | 1,468 | 10,159 | diagnostic only (never promotable) |
| C (real + synthetic, weight 0.25) | 2,963 | 2,145 | 7,775 | NO — MAE does not improve; large-job MAE worsens |
| D (real + synthetic, weight 1.0) | 3,071 | 1,928 | 8,275 | NO — MAE does not improve; large-job MAE worsens; category collapse: plumbing_repair MAE worsens >10% |

## Per-category MAE

| Category | A | B | C | D |
|---|---|---|---|---|
| drywall_install | 2,688 | nan | 2,688 | 2,688 |
| flooring_install | 2,169 | 2,207 | 2,184 | 2,195 |
| hvac_replacement | 5,315 | 6,369 | 5,382 | 5,672 |
| painting | 2,531 | nan | 2,531 | 2,531 |
| plumbing_repair | 1,731 | 2,199 | 1,797 | 2,013 |

Promotion criteria: MAE improves vs real-only; small-job and large-job MAE do not worsen; no category MAE worsens >10%; synthetic rows remain traceable and removable (enforced by `synthetic=true` labels and separate storage).

Arm B is diagnostic only and can never be promoted regardless of score.
