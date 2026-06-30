"""Stage 2 — provisional marginal intervals (scaffold only; reliability §6).

Wrap the Stage-1 honest baseline in **split conformal** to get *marginal* coverage,
emit the §5 calibration artifact, and label everything ``provisional_marginal``.

This is deliberately a blunt instrument. A single global conformal width is
**too wide for small jobs and too narrow for large ones**; Stage 2's job is to
*expose* that by reporting coverage broken down by ``scope_tier`` and ``job_size``
— not to hide it. Nothing here is conditionally reliable, and the code says so.

Conditional/time-aware intervals are Stage 3, governed by the confirmed mass gate.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from realbooks_cost_model.data import modeling_contract as mc
from realbooks_cost_model.evaluation import stage1_baseline as s1
from realbooks_cost_model.modeling import calibration_artifact as ca

INTERVAL_LABEL = "provisional_marginal"
DEFAULT_COVERAGE_LEVEL = 0.90
COVERAGE_TOLERANCE = 0.05  # |empirical - nominal| must be within this for the gate
SEED = s1.SEED
MODEL_VERSION = "stage2-split-conformal.v1"

DATE_CANDIDATES = ("canonical_event_date", "transaction_date", "project_date", "date")


# ---------------------------------------------------------------------------
# Split conformal
# ---------------------------------------------------------------------------
def conformal_quantile(residuals: np.ndarray, coverage_level: float) -> float:
    """Finite-sample split-conformal width: the adjusted quantile of |residual|.

    Uses the standard ``ceil((n+1)(1-alpha))/n`` level so the marginal coverage
    guarantee holds. Falls back to the max score when the adjusted level exceeds 1.
    """
    scores = np.sort(np.abs(np.asarray(residuals, dtype=float)))
    n = scores.size
    if n == 0:
        return float("nan")
    level = np.ceil((n + 1) * coverage_level) / n
    if level >= 1.0:
        return float(scores[-1])
    return float(np.quantile(scores, level, method="higher"))


@dataclass
class ProvisionalIntervalModel:
    baseline: s1.BaselineModel
    width: float
    coverage_level: float
    label: str = INTERVAL_LABEL
    model_version: str = MODEL_VERSION


def fit_provisional_intervals(
    proper_train: pd.DataFrame,
    calibration: pd.DataFrame,
    *,
    coverage_level: float = DEFAULT_COVERAGE_LEVEL,
) -> ProvisionalIntervalModel:
    """Fit baseline on proper-train, set the conformal width on the calibration set."""
    baseline = s1.fit_baseline(proper_train)
    cal_pred = s1.predict_baseline(baseline, calibration)
    residuals = calibration[s1.COST_KEY].to_numpy() - cal_pred
    width = conformal_quantile(residuals, coverage_level)
    return ProvisionalIntervalModel(baseline=baseline, width=width, coverage_level=coverage_level)


def predict_intervals(model: ProvisionalIntervalModel, frame: pd.DataFrame) -> pd.DataFrame:
    """Return point + ``provisional_marginal`` lower/upper (lower clamped at 0)."""
    point = s1.predict_baseline(model.baseline, frame)
    lower = np.clip(point - model.width, 0.0, None)
    upper = point + model.width
    out = frame.copy()
    out["point_estimate"] = point
    out["interval_lower"] = lower
    out["interval_upper"] = upper
    out["interval_label"] = model.label  # provisional_marginal on every row
    return out


def _covered(frame: pd.DataFrame) -> np.ndarray:
    y = frame[s1.COST_KEY].to_numpy()
    return (y >= frame["interval_lower"].to_numpy()) & (y <= frame["interval_upper"].to_numpy())


def empirical_coverage(frame: pd.DataFrame) -> float:
    cov = _covered(frame)
    return float(np.mean(cov)) if cov.size else float("nan")


def coverage_by(frame: pd.DataFrame, column: str) -> pd.DataFrame:
    """Per-segment coverage + mean interval width (to expose the blunt instrument)."""
    rows = []
    work = frame.copy()
    work["_covered"] = _covered(work)
    work["_width"] = work["interval_upper"].to_numpy() - work["interval_lower"].to_numpy()
    for value, seg in work.groupby(column):
        rows.append(
            {
                column: value,
                "n": int(len(seg)),
                "coverage": float(seg["_covered"].mean()),
                "mean_width": float(seg["_width"].mean()),
                "median_actual": float(seg[s1.COST_KEY].median()),
            }
        )
    return pd.DataFrame(rows).sort_values("median_actual").reset_index(drop=True)


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
@dataclass
class Stage2Result:
    overall_coverage: float
    coverage_level: float
    by_scope_tier: pd.DataFrame
    by_job_size: pd.DataFrame
    artifact: ca.CalibrationArtifact
    test_with_intervals: pd.DataFrame
    n_proper_train: int
    n_calibration: int
    n_test: int
    warnings: list[str] = field(default_factory=list)

    @property
    def within_tolerance(self) -> bool:
        return abs(self.overall_coverage - self.coverage_level) <= COVERAGE_TOLERANCE


def _prepare(df: pd.DataFrame) -> pd.DataFrame:
    work = s1.prepare_stage1_frame(df)
    # scope_tier == service_category == _category (already present as _category).
    work[mc.JOB_SIZE_COLUMN] = mc.derive_job_size(work).to_numpy()
    date_col = next((c for c in DATE_CANDIDATES if c in work.columns), None)
    work["_date"] = pd.to_datetime(work[date_col], errors="coerce") if date_col else pd.NaT
    return work


def _three_way_split(
    work: pd.DataFrame, seed: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Random 50/25/25 proper-train / calibration / test (marginal exchangeability)."""
    rng = np.random.RandomState(seed)
    idx = rng.permutation(len(work))
    n = len(work)
    n_tr, n_cal = n // 2, n // 4
    return idx[:n_tr], idx[n_tr : n_tr + n_cal], idx[n_tr + n_cal :]


def _drift_delta(test_iv: pd.DataFrame, coverage_level: float) -> float | None:
    """Recent-vs-historical coverage delta on the test set (split by median date)."""
    dated = test_iv.dropna(subset=["_date"])
    if dated["_date"].nunique() < 2 or len(dated) < 8:
        return None
    cutoff = dated["_date"].median()
    hist = dated[dated["_date"] <= cutoff]
    recent = dated[dated["_date"] > cutoff]
    if hist.empty or recent.empty:
        return None
    return empirical_coverage(recent) - empirical_coverage(hist)


def run_stage2(
    df: pd.DataFrame, *, coverage_level: float = DEFAULT_COVERAGE_LEVEL, seed: int = SEED
) -> Stage2Result:
    work = _prepare(df)
    tr_idx, cal_idx, te_idx = _three_way_split(work, seed)
    proper_train, calibration, test = work.iloc[tr_idx], work.iloc[cal_idx], work.iloc[te_idx]

    model = fit_provisional_intervals(proper_train, calibration, coverage_level=coverage_level)
    test_iv = predict_intervals(model, test)

    overall = empirical_coverage(test_iv)
    by_scope = coverage_by(test_iv, s1.CATEGORY_KEY).rename(columns={s1.CATEGORY_KEY: "scope_tier"})
    by_size = coverage_by(test_iv, mc.JOB_SIZE_COLUMN)

    cal_dates = calibration["_date"].dropna()
    delta = _drift_delta(test_iv, coverage_level)
    flag = ca.classify_exchangeability(delta)
    artifact = ca.CalibrationArtifact(
        calibration_window_start=(cal_dates.min().date().isoformat() if not cal_dates.empty else None),
        calibration_window_end=(cal_dates.max().date().isoformat() if not cal_dates.empty else None),
        n_calibration_rows=int(len(calibration)),
        grouping_strategy="global",  # Stage 2 is marginal/global by design
        coverage_level=coverage_level,
        model_version=MODEL_VERSION,
        feature_version=s1.FEATURE_VERSION,
        recent_vs_historical_coverage_delta=delta,
        exchangeability_flag=flag,
        fallback_action=ca.DEFAULT_FALLBACK_ACTION,
        label=INTERVAL_LABEL,
    )

    warnings = [
        "Stage 2 intervals are PROVISIONAL and MARGINAL (global split conformal). "
        "They are NOT conditionally reliable: a single global width is too wide for "
        "small jobs and too narrow for large jobs — see the by-scope_tier and "
        "by-job_size coverage tables.",
    ]
    return Stage2Result(
        overall_coverage=overall,
        coverage_level=coverage_level,
        by_scope_tier=by_scope,
        by_job_size=by_size,
        artifact=artifact,
        test_with_intervals=test_iv,
        n_proper_train=int(len(proper_train)),
        n_calibration=int(len(calibration)),
        n_test=int(len(test)),
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def _md(df: pd.DataFrame, cols: list[str]) -> str:
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for _, row in df.iterrows():
        cells = [
            (f"{row[c]:,.4f}" if isinstance(row[c], (float, np.floating)) and np.isfinite(row[c]) else str(row[c]))
            for c in cols
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def write_stage2_report(result: Stage2Result, output_dir: str | Path) -> dict[str, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    report_path = out / "stage2_provisional_intervals_summary.md"
    artifact_path = out / "stage2_calibration_artifact.json"
    artifact_path.write_text(result.artifact.to_json())

    content = f"""# Stage 2 — Provisional Marginal Intervals (scaffold only)

**Label: `{INTERVAL_LABEL}` — these intervals are NOT conditionally reliable.**

Global split-conformal wrap of the Stage-1 baseline. Nominal coverage
**{result.coverage_level:.0%}**; split sizes proper-train/calibration/test =
{result.n_proper_train}/{result.n_calibration}/{result.n_test}.

## Marginal coverage (the only thing Stage 2 promises)

- Empirical global coverage on held-out test: **{result.overall_coverage:.4f}**
  (nominal {result.coverage_level:.2f}; within ±{COVERAGE_TOLERANCE} tolerance:
  **{result.within_tolerance}**).

## Coverage by scope_tier (reported to EXPOSE failure, not gated)

{_md(result.by_scope_tier, ["scope_tier", "n", "coverage", "mean_width", "median_actual"])}

## Coverage by job_size (the blunt-instrument signature)

{_md(result.by_job_size, ["job_size", "n", "coverage", "mean_width", "median_actual"])}

A single global width over-covers small jobs (coverage near 1.0, width far larger
than the job) and under-covers large jobs (coverage below nominal). That gap is
exactly what Stage 3's conditional, mass-gated intervals must close.

## §5 calibration artifact

```json
{result.artifact.to_json()}
```

## Warnings

{chr(10).join(f"- {w}" for w in result.warnings)}
"""
    report_path.write_text(content)
    return {"report": report_path, "artifact": artifact_path}
