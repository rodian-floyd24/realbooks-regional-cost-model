"""Frozen Stage-0 governance constants (human-confirmed 2026-06-30).

These values were *proposed* in ``docs/archive/reliability_loop/STAGE0_THRESHOLDS.md`` from the measured
per-cell calibration-mass distribution, then **frozen by explicit human approval**
(reliability prompt §2.4 / §6 Stage 0 step 5). Downstream stages — Stage 1
splits and Stage 3 conditional/time-aware intervals — consume these constants
instead of the §6 ``# REVIEW:`` placeholders.

Anti-gaming (§2.4): these are **strengthen-only**. A later stage may raise the
mass gate or keep region-conditional coverage off, but may not loosen them to
make a gate pass. ``tests/test_modeling_contract.py`` guards this.

Re-evaluation trigger: re-run ``scripts/measure_stage0_thresholds.py`` and seek a
new human confirmation when materially more mass accrues (e.g. a second metro's
worth of labor-intensive rows) — see Stage 6.
"""

from __future__ import annotations

CONFIRMED_DATE = "2026-06-30"

# (a) Stage-3 calibration-mass gate: minimum qualified, exchangeable rows required
# to descend to a finer grouping level. Cells below this pool upward.
CALIBRATION_MASS_GATE = 50

# Grouping levels Stage 3 may descend to, coarsest -> finest, each gated by the
# mass gate above. ``scope_x_region`` is intentionally absent (decision b).
ALLOWED_GROUPING_LEVELS: tuple[str, ...] = (
    "global",
    "scope_tier",
    "scope_tier_x_job_size",
)

# (b) Region-conditional coverage is OFF for this dataset: the measured mass does
# not support scope × region intervals (only a few scope-ZIP cells clear high
# thresholds; county variation is degenerate around Sarasota). Stage 3 must not
# promise region-conditional coverage until this is re-measured and re-confirmed.
REGION_CONDITIONAL_COVERAGE_ENABLED = False

# (c) Accepted Stage-1 grouped/temporal validation splits. ``project_held_out`` is
# excluded because ``project_id`` is empty in the K5 export — a DATA limitation,
# not a model limitation. Do not synthesize or fake a project split.
ACCEPTED_GROUPED_SPLITS: tuple[str, ...] = (
    "property_held_out",
    "vendor_held_out",
    "time_held_out",
)
PROJECT_HELD_OUT_AVAILABLE = False

# Window policy (merged Stage 3): freshness yields to mass at conditional levels.
CONDITIONAL_WINDOW_POLICY = "expanding"  # pooled full history for conditional cells
GLOBAL_WINDOW_POLICY = "rolling"          # rolling window affordable only at global level
