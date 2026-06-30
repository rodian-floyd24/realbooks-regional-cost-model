"""Stage 3 — conditional AND time-aware intervals, mass-gated (reliability §6).

Replaces Stage 2's single global width with **Mondrian (group-conditional) split
conformal**, where the grouping granularity is chosen by available calibration
mass and freshness and conditionality are governed by **one** mass gate — not two
independent gates.

Design choices, all tied to confirmed Stage-0 governance:

- **Grouping descent** ``global → scope_tier → scope_tier×job_size``. A row uses
  the finest cell whose calibration mass clears ``gov.CALIBRATION_MASS_GATE`` (50,
  human-confirmed); under-mass cells **pool upward** (documented per row via the
  ``interval_level`` column). ``scope×region`` is intentionally absent — Stage 0
  measured it as non-viable and the human froze region-conditional coverage OFF.
- **Window policy (merged).** Conditional cells use an **expanding/pooled** window
  (full history) because per-cell recent mass is tiny; the **global** cell may use
  a **rolling** window when recent mass alone clears the gate. The window is never
  narrowed below the mass its grouping requires — the **joint** gate, asserted.
- **Drift is load-bearing.** ``recent_vs_historical_coverage_delta`` drives
  ``exchangeability_flag``; a ``FAIL`` fires the ``fallback_action`` (widen +
  route-to-human) and is logged. A synthetic price-regime shift must trip this.
- **Promotion-gating coverage regression.** A new artifact is promotable only if
  it still covers a **frozen historical holdout** at nominal AND its per-scope /
  per-job_size coverage is acceptable. Versioning without this gate is rejected.

CQR is the alternative to Mondrian here; Mondrian split conformal is used because
the Stage-1 estimator is a median (not a quantile regressor), and group-conditional
widths are the most honest way to spend this book's scarce, lumpy mass.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from realbooks_cost_model.data import modeling_contract as mc
from realbooks_cost_model.data import stage0_governance as gov
from realbooks_cost_model.evaluation import stage1_baseline as s1
from realbooks_cost_model.modeling import calibration_artifact as ca
from realbooks_cost_model.modeling import provisional_intervals as s2

GATE = gov.CALIBRATION_MASS_GATE  # 50, human-confirmed
DEFAULT_COVERAGE_LEVEL = 0.90
SEED = s1.SEED
MODEL_VERSION = "stage3-mondrian-conformal.v1"

# Promotion / coverage tolerances.
PROMO_COVERAGE_TOL = 0.07          # holdout & per-cell may fall this far below nominal
MIN_CELL_TEST_N = 20               # per-cell coverage only judged when this many test rows
FALLBACK_WIDEN_FACTOR = 1.5        # how much a FAIL widens intervals before serving

# Window policy (from governance): conditional = expanding; global may be rolling.
ROLLING_WINDOW_QUARTERS = 2

# Grouping levels, FINEST -> COARSEST (descent order). region intentionally absent.
LEVEL_SIZE = "scope_tier_x_job_size"
LEVEL_SCOPE = "scope_tier"
LEVEL_GLOBAL = "global"
HIERARCHY = (LEVEL_SIZE, LEVEL_SCOPE, LEVEL_GLOBAL)


def _cell_key(category: str, job_size: str, level: str) -> tuple:
    if level == LEVEL_GLOBAL:
        return ("__global__",)
    if level == LEVEL_SCOPE:
        return (category,)
    return (category, job_size)


# ---------------------------------------------------------------------------
# Mondrian conformal model
# ---------------------------------------------------------------------------
@dataclass
class WidthInfo:
    width: float
    n: int
    window_start: str | None
    window_end: str | None
    window_policy: str  # "expanding" | "rolling"


@dataclass
class ConditionalConformalModel:
    baseline: s1.BaselineModel
    widths: dict[tuple[str, tuple], WidthInfo]
    coverage_level: float
    gate: int
    model_version: str = MODEL_VERSION
    widened: bool = False

    # -- fitting ----------------------------------------------------------
    @classmethod
    def fit(
        cls,
        proper_train: pd.DataFrame,
        calibration: pd.DataFrame,
        *,
        coverage_level: float = DEFAULT_COVERAGE_LEVEL,
        gate: int = GATE,
    ) -> "ConditionalConformalModel":
        baseline = s1.fit_baseline(proper_train)
        cal = calibration.copy()
        cal_pred = s1.predict_baseline(baseline, cal)
        cal["_residual"] = np.abs(cal[s1.COST_KEY].to_numpy() - cal_pred)
        dates = pd.to_datetime(cal.get("_date"), errors="coerce") if "_date" in cal else pd.Series(pd.NaT, index=cal.index)
        cal["_date_parsed"] = dates

        widths: dict[tuple[str, tuple], WidthInfo] = {}

        # Conditional levels: expanding window (full calibration history).
        for level in (LEVEL_SIZE, LEVEL_SCOPE):
            keys = (
                cal.apply(lambda r: _cell_key(str(r[s1.CATEGORY_KEY]), str(r[mc.JOB_SIZE_COLUMN]), level), axis=1)
                if level == LEVEL_SIZE
                else cal[s1.CATEGORY_KEY].map(lambda c: _cell_key(str(c), "", level))
            )
            cal["_cellkey"] = list(keys)
            for key, grp in cal.groupby("_cellkey"):
                if len(grp) < gate:
                    continue  # under-mass -> pool upward (documented at predict time)
                width = s2.conformal_quantile(grp["_residual"].to_numpy(), coverage_level)
                gd = grp["_date_parsed"].dropna()
                widths[(level, key)] = WidthInfo(
                    width=width, n=int(len(grp)),
                    window_start=(gd.min().date().isoformat() if not gd.empty else None),
                    window_end=(gd.max().date().isoformat() if not gd.empty else None),
                    window_policy="expanding",
                )

        # Global cell: rolling window if recent mass alone clears the gate, else expanding.
        gd_all = cal["_date_parsed"].dropna()
        global_residuals = cal["_residual"].to_numpy()
        policy, wstart, wend = "expanding", (gd_all.min().date().isoformat() if not gd_all.empty else None), (gd_all.max().date().isoformat() if not gd_all.empty else None)
        if not gd_all.empty:
            cutoff = gd_all.max() - pd.DateOffset(months=3 * ROLLING_WINDOW_QUARTERS)
            recent = cal[cal["_date_parsed"] >= cutoff]
            if len(recent) >= gate:  # joint gate: rolling only if it still clears mass
                global_residuals = recent["_residual"].to_numpy()
                policy = "rolling"
                wstart = recent["_date_parsed"].min().date().isoformat()
        widths[(LEVEL_GLOBAL, ("__global__",))] = WidthInfo(
            width=s2.conformal_quantile(global_residuals, coverage_level),
            n=int(len(global_residuals)), window_start=wstart, window_end=wend, window_policy=policy,
        )
        return cls(baseline=baseline, widths=widths, coverage_level=coverage_level, gate=gate)

    # -- prediction -------------------------------------------------------
    def _width_and_level(self, category: str, job_size: str) -> tuple[float, str]:
        for level in HIERARCHY:  # finest -> coarsest
            key = _cell_key(category, job_size, level)
            info = self.widths.get((level, key))
            if info is not None:
                return info.width * (FALLBACK_WIDEN_FACTOR if self.widened else 1.0), level
        info = self.widths[(LEVEL_GLOBAL, ("__global__",))]
        return info.width * (FALLBACK_WIDEN_FACTOR if self.widened else 1.0), LEVEL_GLOBAL

    def predict_intervals(self, frame: pd.DataFrame) -> pd.DataFrame:
        point = s1.predict_baseline(self.baseline, frame)
        widths, levels = [], []
        for cat, js in zip(frame[s1.CATEGORY_KEY].astype(str), frame[mc.JOB_SIZE_COLUMN].astype(str)):
            w, lvl = self._width_and_level(cat, js)
            widths.append(w)
            levels.append(lvl)
        widths = np.asarray(widths)
        out = frame.copy()
        out["point_estimate"] = point
        out["interval_lower"] = np.clip(point - widths, 0.0, None)
        out["interval_upper"] = point + widths
        out["interval_level"] = levels  # documents the pooled-upward level per row
        out["interval_label"] = "conditional_time_aware"
        return out

    # -- guards / mutation ------------------------------------------------
    def assert_joint_mass_gate(self) -> None:
        """No used cell was fitted on fewer than ``gate`` in-window rows (joint gate)."""
        for (level, key), info in self.widths.items():
            if info.n < self.gate:
                raise AssertionError(
                    f"joint mass gate violated: {level}/{key} fitted on {info.n} < {self.gate} "
                    f"rows (window={info.window_policy})"
                )

    @property
    def levels_used(self) -> set[str]:
        return {level for (level, _key) in self.widths}

    def widen_for_fallback(self) -> "ConditionalConformalModel":
        self.widened = True
        return self


# ---------------------------------------------------------------------------
# Drift assessment + fallback (load-bearing §5 drift fields)
# ---------------------------------------------------------------------------
@dataclass
class DriftOutcome:
    delta: float | None
    flag: str
    fallback_fired: bool
    fallback_action: str


def assess_exchangeability(recent_coverage: float | None, historical_coverage: float | None) -> tuple[float | None, str]:
    """delta = recent - historical coverage; flag via the §5 tolerances."""
    if recent_coverage is None or historical_coverage is None:
        return None, ca.classify_exchangeability(None)
    delta = recent_coverage - historical_coverage
    return delta, ca.classify_exchangeability(delta)


def maybe_fire_fallback(model: ConditionalConformalModel, flag: str) -> DriftOutcome:
    """On FAIL, widen intervals and route-to-human; log the action. Never silent."""
    if flag == ca.FLAG_FAIL:
        model.widen_for_fallback()
        return DriftOutcome(delta=None, flag=flag, fallback_fired=True, fallback_action=ca.DEFAULT_FALLBACK_ACTION)
    return DriftOutcome(delta=None, flag=flag, fallback_fired=False, fallback_action=ca.DEFAULT_FALLBACK_ACTION)


# ---------------------------------------------------------------------------
# Promotion gate (coverage regression vs frozen historical holdout)
# ---------------------------------------------------------------------------
@dataclass
class PromotionDecision:
    promotable: bool
    holdout_coverage: float
    reasons: list[str]


def evaluate_promotion(
    holdout_coverage: float,
    by_scope_tier: pd.DataFrame,
    by_job_size: pd.DataFrame,
    coverage_level: float,
) -> PromotionDecision:
    """Per-scope AND per-job_size coverage with acceptable width — not just global.

    A candidate is promotable only if (a) it still covers the frozen historical
    holdout within tolerance of nominal, and (b) no sufficiently-supported scope or
    job_size cell under-covers by more than the tolerance.
    """
    reasons: list[str] = []
    floor = coverage_level - PROMO_COVERAGE_TOL
    if holdout_coverage < floor:
        reasons.append(
            f"frozen historical holdout coverage {holdout_coverage:.3f} < floor {floor:.3f} "
            "(coverage regression) — promotion REJECTED"
        )
    for label, frame, col in (("scope_tier", by_scope_tier, "scope_tier"), ("job_size", by_job_size, "job_size")):
        judged = frame[frame["n"] >= MIN_CELL_TEST_N]
        under = judged[judged["coverage"] < floor]
        for _, row in under.iterrows():
            reasons.append(
                f"{label}={row[col]} under-covers ({row['coverage']:.3f} < {floor:.3f}, n={int(row['n'])})"
            )
    return PromotionDecision(promotable=not reasons, holdout_coverage=holdout_coverage, reasons=reasons)


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
@dataclass
class Stage3Result:
    overall_coverage: float
    coverage_level: float
    by_scope_tier: pd.DataFrame
    by_job_size: pd.DataFrame
    by_quarter: pd.DataFrame
    artifact: ca.CalibrationArtifact
    promotion: PromotionDecision
    drift: DriftOutcome
    model: ConditionalConformalModel
    levels_used: set[str]
    n_holdout: int
    n_train: int
    n_calibration: int
    n_test: int
    warnings: list[str] = field(default_factory=list)


def _prepare(df: pd.DataFrame) -> pd.DataFrame:
    return s2._prepare(df)  # adds _cost, _category, job_size, _date


def _temporal_partition(work: pd.DataFrame, seed: int) -> dict[str, pd.DataFrame]:
    """Frozen historical holdout (earliest 15%) + fit pool + recent test (latest 25%).

    Calibration is HISTORICAL and test is RECENT so drift is detectable and the
    window policy is exercised. The fit pool is randomly split into proper-train /
    calibration to keep the conformal calibration set exchangeable within-era.
    """
    dated = work.dropna(subset=["_date"]).sort_values("_date").reset_index(drop=True)
    n = len(dated)
    h_end = int(n * 0.15)
    t_start = int(n * 0.75)
    holdout = dated.iloc[:h_end]
    test = dated.iloc[t_start:]
    fit_pool = dated.iloc[h_end:t_start]
    rng = np.random.RandomState(seed)
    perm = rng.permutation(len(fit_pool))
    cut = int(len(fit_pool) * 0.6)
    proper_train = fit_pool.iloc[perm[:cut]]
    calibration = fit_pool.iloc[perm[cut:]]
    return {"holdout": holdout, "proper_train": proper_train, "calibration": calibration, "test": test}


def run_stage3(
    df: pd.DataFrame, *, coverage_level: float = DEFAULT_COVERAGE_LEVEL, seed: int = SEED, gate: int = GATE
) -> Stage3Result:
    work = _prepare(df)
    parts = _temporal_partition(work, seed)
    model = ConditionalConformalModel.fit(
        parts["proper_train"], parts["calibration"], coverage_level=coverage_level, gate=gate
    )
    model.assert_joint_mass_gate()  # acceptance: joint gate, not two independent gates

    test_iv = model.predict_intervals(parts["test"])
    holdout_iv = model.predict_intervals(parts["holdout"])

    overall = s2.empirical_coverage(test_iv)
    by_scope = s2.coverage_by(test_iv, s1.CATEGORY_KEY).rename(columns={s1.CATEGORY_KEY: "scope_tier"})
    by_size = s2.coverage_by(test_iv, mc.JOB_SIZE_COLUMN)

    # Coverage by quarter (time-aware monitoring).
    tq = test_iv.copy()
    tq["_quarter"] = pd.to_datetime(tq["_date"], errors="coerce").dt.to_period("Q").astype(str)
    by_quarter = s2.coverage_by(tq, "_quarter")

    # Drift: recent (test) vs historical (frozen holdout) coverage.
    holdout_cov = s2.empirical_coverage(holdout_iv)
    delta, flag = assess_exchangeability(overall, holdout_cov)
    drift = maybe_fire_fallback(model, flag)
    drift.delta = delta
    if drift.fallback_fired:
        # Re-score with widened intervals so the served artifact reflects the fallback.
        test_iv = model.predict_intervals(parts["test"])
        overall = s2.empirical_coverage(test_iv)
        by_scope = s2.coverage_by(test_iv, s1.CATEGORY_KEY).rename(columns={s1.CATEGORY_KEY: "scope_tier"})
        by_size = s2.coverage_by(test_iv, mc.JOB_SIZE_COLUMN)
        holdout_iv = model.predict_intervals(parts["holdout"])
        holdout_cov = s2.empirical_coverage(holdout_iv)

    promotion = evaluate_promotion(holdout_cov, by_scope, by_size, coverage_level)

    cal_dates = pd.to_datetime(parts["calibration"]["_date"], errors="coerce").dropna()
    finest_used = next((lvl for lvl in HIERARCHY if lvl in model.levels_used), LEVEL_GLOBAL)
    artifact = ca.CalibrationArtifact(
        calibration_window_start=(cal_dates.min().date().isoformat() if not cal_dates.empty else None),
        calibration_window_end=(cal_dates.max().date().isoformat() if not cal_dates.empty else None),
        n_calibration_rows=int(len(parts["calibration"])),
        grouping_strategy=finest_used,
        coverage_level=coverage_level,
        model_version=MODEL_VERSION,
        feature_version=s1.FEATURE_VERSION,
        recent_vs_historical_coverage_delta=delta,
        exchangeability_flag=flag,
        fallback_action=drift.fallback_action,
        label="conditional_time_aware",
    )

    warnings: list[str] = []
    pooled_scopes = [
        c for c in work[s1.CATEGORY_KEY].unique()
        if (LEVEL_SCOPE, _cell_key(str(c), "", LEVEL_SCOPE)) not in model.widths
    ]
    warnings.append(
        f"{len(pooled_scopes)} scope_tier cells pooled upward to global (mass < {gate}): "
        f"{sorted(map(str, pooled_scopes))[:8]}{'…' if len(pooled_scopes) > 8 else ''}"
    )
    warnings.append(f"levels with any mass-gated cell: {sorted(model.levels_used)}")
    warnings.append("scope×region intentionally NOT built (Stage-0 froze region-conditional OFF).")
    if not drift.fallback_fired and flag != ca.FLAG_PASS:
        warnings.append(f"exchangeability flag={flag} (no FAIL fallback, monitor).")
    if drift.fallback_fired:
        warnings.append(f"DRIFT FALLBACK FIRED: flag=FAIL, action={drift.fallback_action}, intervals widened ×{FALLBACK_WIDEN_FACTOR}.")

    return Stage3Result(
        overall_coverage=overall, coverage_level=coverage_level, by_scope_tier=by_scope,
        by_job_size=by_size, by_quarter=by_quarter, artifact=artifact, promotion=promotion,
        drift=drift, model=model, levels_used=model.levels_used,
        n_holdout=int(len(parts["holdout"])), n_train=int(len(parts["proper_train"])),
        n_calibration=int(len(parts["calibration"])), n_test=int(len(parts["test"])),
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


def write_stage3_report(result: Stage3Result, output_dir: str | Path) -> dict[str, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    report_path = out / "stage3_conditional_intervals_summary.md"
    artifact_path = out / "stage3_calibration_artifact.json"
    artifact_path.write_text(result.artifact.to_json())

    content = f"""# Stage 3 — Conditional & Time-Aware Intervals (mass-gated)

Mondrian split conformal; grouping descends `global → scope_tier →
scope_tier×job_size` only where calibration mass ≥ **{GATE}** (confirmed gate).
scope×region intentionally OFF. Partition holdout/train/cal/test =
{result.n_holdout}/{result.n_train}/{result.n_calibration}/{result.n_test}
(frozen historical holdout, historical calibration, recent test).

Levels with mass-gated cells: **{sorted(result.levels_used)}**. Artifact grouping
strategy (finest used): **{result.artifact.grouping_strategy}**.

## Coverage (promotion is per-scope AND per-job_size, not just global)

- Overall recent-test coverage: **{result.overall_coverage:.4f}** (nominal {result.coverage_level:.2f}).

### By scope_tier
{_md(result.by_scope_tier, ["scope_tier", "n", "coverage", "mean_width", "median_actual"])}

### By job_size
{_md(result.by_job_size, ["job_size", "n", "coverage", "mean_width", "median_actual"])}

### By quarter (time-aware)
{_md(result.by_quarter, ["_quarter", "n", "coverage", "mean_width"])}

## Drift / exchangeability (load-bearing)

- recent_vs_historical_coverage_delta: **{result.drift.delta}**
- exchangeability_flag: **{result.artifact.exchangeability_flag}**
- fallback fired: **{result.drift.fallback_fired}** (action: `{result.drift.fallback_action}`)

## Promotion gate (coverage regression vs frozen historical holdout)

- frozen historical holdout coverage: **{result.promotion.holdout_coverage:.4f}**
- **promotable: {result.promotion.promotable}**
{chr(10).join(f"  - {r}" for r in result.promotion.reasons) if result.promotion.reasons else "  - all promotion criteria met"}

## §5 calibration artifact

```json
{result.artifact.to_json()}
```

## Warnings
{chr(10).join(f"- {w}" for w in result.warnings)}
"""
    report_path.write_text(content)
    return {"report": report_path, "artifact": artifact_path}
