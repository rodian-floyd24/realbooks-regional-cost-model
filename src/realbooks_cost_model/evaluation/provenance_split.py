"""Phase-5 provenance-split validation (promotion & provenance loop).

Reports validation results **separately** for operator-entered vs backfilled
rows. This is what keeps the (currently gated, Phase 4) vendor-class bridge
honest: if a proxy ever distorts estimates, the split is where it shows up.
A cross-stratum comparison is only computed once BOTH strata reach
``min_n`` — otherwise the report says UNDERPOWERED and records what it
would take, feeding the backfill re-evaluation trigger.

Rows without a ``purchase_channel_source`` column are operator-entered by
construction: the record boundary defaults the field, and nothing may write
``vendor_class_backfill`` while the gate is closed.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

SOURCE_COLUMN = "purchase_channel_source"
OPERATOR = "operator_entered"
BACKFILL = "vendor_class_backfill"
DEFAULT_MIN_N = 25          # protocol support constant
DEFAULT_TOLERANCE = 0.15    # relative median divergence that triggers review
UNDERPOWERED = "UNDERPOWERED"
_N_FOLDS = 5
_SEED = 42


def summarize_interval(g: pd.DataFrame, cost_col: str = "amount") -> dict[str, Any]:
    """Per-stratum summary: n, median, empirical 80% interval, held-out coverage.

    Coverage is honest (out-of-fold): the [q10, q90] interval is fit on the
    other folds and coverage measured on the held-out fold, then averaged.
    """
    costs = pd.to_numeric(g[cost_col], errors="coerce").dropna()
    costs = costs[costs >= 0].reset_index(drop=True)
    n = int(len(costs))
    if n == 0:
        return {"n": 0, "median": None, "interval": None, "coverage": None}
    q10, q90 = (float(x) for x in np.quantile(costs, [0.10, 0.90]))
    coverage = None
    if n >= _N_FOLDS * 2:
        rng = np.random.default_rng(_SEED)
        fold = rng.integers(0, _N_FOLDS, size=n)
        rates = []
        for f in range(_N_FOLDS):
            train, test = costs[fold != f], costs[fold == f]
            if train.empty or test.empty:
                continue
            lo, hi = np.quantile(train, [0.10, 0.90])
            rates.append(float(((test >= lo) & (test <= hi)).mean()))
        coverage = round(float(np.mean(rates)), 3) if rates else None
    return {"n": n, "median": float(costs.median()),
            "interval": [round(q10, 2), round(q90, 2)], "coverage": coverage}


def compare(strata: dict[str, dict[str, Any]], tolerance: float = DEFAULT_TOLERANCE) -> dict[str, Any]:
    """Operator-vs-backfill divergence, computed only when both are powered."""
    op, bf = strata[OPERATOR], strata[BACKFILL]
    divergence = abs(bf["median"] - op["median"]) / op["median"] if op["median"] else float("inf")
    return {
        "median_divergence_pct": round(divergence * 100, 2),
        "tolerance_pct": tolerance * 100,
        "within_tolerance": divergence <= tolerance,
        "action_if_beyond": "down-weight or drop backfilled rows (re-evaluation trigger)",
    }


def provenance_split_report(df: pd.DataFrame, min_n: int = DEFAULT_MIN_N,
                            cost_col: str = "amount",
                            tolerance: float = DEFAULT_TOLERANCE) -> dict[str, Any]:
    work = df.copy()
    if SOURCE_COLUMN not in work.columns:
        work[SOURCE_COLUMN] = OPERATOR  # record-boundary default; gate closed
    work[SOURCE_COLUMN] = work[SOURCE_COLUMN].fillna(OPERATOR)

    # The operator-vs-backfill contrast (ADR 0011 condition 4) is between
    # ANSWERED rows: a row whose purchase_channel is `unknown` carries no
    # channel answer — counting schema-default rows as "operator entered"
    # would fabricate an operator stratum. Excluded rows are reported.
    excluded_unanswered = 0
    if "purchase_channel" in work.columns:
        unanswered = work["purchase_channel"].fillna("unknown").astype(str) == "unknown"
        excluded_unanswered = int(unanswered.sum())
        work = work[~unanswered]

    out: dict[str, Any] = {}
    for src in (OPERATOR, BACKFILL):
        out[src] = summarize_interval(work[work[SOURCE_COLUMN] == src], cost_col)
    extra = set(work[SOURCE_COLUMN].unique()) - {OPERATOR, BACKFILL}
    if extra:
        raise ValueError(f"uncontrolled {SOURCE_COLUMN} values: {sorted(extra)}")

    both_ready = all(out[s]["n"] >= min_n for s in (OPERATOR, BACKFILL))
    out["comparison"] = compare(out, tolerance) if both_ready else UNDERPOWERED
    out["min_n"] = min_n
    out["excluded_unanswered_rows"] = excluded_unanswered
    if not both_ready:
        out["needed_to_compare"] = {
            s: max(0, min_n - out[s]["n"]) for s in (OPERATOR, BACKFILL)
        }
    return out
