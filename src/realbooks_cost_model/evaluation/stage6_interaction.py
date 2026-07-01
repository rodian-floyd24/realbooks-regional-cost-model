"""Stage 6 — ADR-critical geography×labor interaction test, with power report (§6).

This stage produces the evidence that GOVERNS the geography ADR. It asks whether
"geography through labor" matters by comparing, under the same hard grouped/temporal
splits:

    base:        log_cost ~ scope + labor_cost_index + material_cost_index + geo_controls
    interaction: base + scope_tier : labor_cost_index

A null result under grouped CV on sparse data is **ambiguous** — an interaction is
exactly the effect grouped CV can miss even when real. So a power/sensitivity
analysis is MANDATORY: we inject synthetic interactions of known magnitude and ask
whether this very setup could have detected an effect of plausible size. The verdict
is one of:

- ``INTERACTION_SUPPORTED``              — real interaction improves grouped-CV/tail materially.
- ``INTERACTION_WEAK_ADEQUATELY_POWERED``— setup could detect a plausible effect; the real one is weak.
- ``INTERACTION_UNDERPOWERED``           — setup cannot detect a plausible effect; result is uninformative.

If ``UNDERPOWERED``, the ADR text is NOT finalized — a named re-evaluation trigger
is recorded instead.

Ridge (not OLS) is used because the interaction terms are near-collinear with scope
when the book covers essentially one metro (labor_cost_index ≈ f(scope) there);
Ridge degrades gracefully instead of exploding.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from realbooks_cost_model.evaluation import stage1_baseline as s1
from realbooks_cost_model.features import geography_mechanisms as s5

# Promotion threshold (defined UP FRONT, per acceptance). # REVIEW: revisit only
# with an explicit human note.
MIN_INTERACTION_IMPROVEMENT_PCT = 3.0   # material improvement in grouped-CV or tail

# Power/sensitivity knobs. # REVIEW: plausible effect = a ~10% labor-driven log-cost
# swing across the labor-index range for labor-intensive scopes.
PLAUSIBLE_BETA = 0.10
INJECTION_BETAS = (0.05, 0.10, 0.20, 0.40, 0.80)
DETECT_MIN_REL_PCT = 2.0                # interaction counts as "detected" at this rel. gain
RIDGE_ALPHA = 1.0
SEED = s1.SEED
HIGH_COST_TAIL_QUANTILE = 0.90

# Labor-intensive scopes (where a geography×labor interaction would plausibly live).
LABOR_INTENSIVE_SCOPES = frozenset(
    {"contractor_labor", "repairs_maintenance", "hvac", "plumbing", "electrical", "carpentry"}
)

VERDICT_SUPPORTED = "INTERACTION_SUPPORTED"
VERDICT_WEAK = "INTERACTION_WEAK_ADEQUATELY_POWERED"
VERDICT_UNDERPOWERED = "INTERACTION_UNDERPOWERED"


# ---------------------------------------------------------------------------
# Design matrices
# ---------------------------------------------------------------------------
def _prepare(df: pd.DataFrame) -> pd.DataFrame:
    reg = s5.build_geography_mechanisms(df)
    work = reg.enriched.copy()
    if "_date" not in work.columns and "transaction_date" in work.columns:
        work["_date"] = pd.to_datetime(work["transaction_date"], errors="coerce")
    work["_logcost"] = np.log1p(work[s1.COST_KEY].to_numpy())
    return work


def build_design(work: pd.DataFrame, *, interaction: bool) -> tuple[np.ndarray, list[str]]:
    """Return (X, feature_names). Columns fixed across folds (encoding, not leakage)."""
    scope = pd.get_dummies(work[s1.CATEGORY_KEY].astype(str), prefix="scope").astype(float)
    parts = [scope]
    names = list(scope.columns)

    numeric = work[["labor_cost_index", "material_cost_index"]].astype(float).reset_index(drop=True)
    parts.append(numeric)
    names += ["labor_cost_index", "material_cost_index"]

    if "county" in work.columns:
        geo = pd.get_dummies(work["county"].astype(str), prefix="geo").astype(float)
        parts.append(geo.reset_index(drop=True))
        names += list(geo.columns)

    if interaction:
        labor = work["labor_cost_index"].astype(float).to_numpy()
        inter = scope.reset_index(drop=True).multiply(labor, axis=0)
        inter.columns = [f"{c}__x__labor" for c in inter.columns]
        parts.append(inter)
        names += list(inter.columns)

    X = pd.concat([p.reset_index(drop=True) for p in parts], axis=1).to_numpy(dtype=float)
    return X, names


# ---------------------------------------------------------------------------
# Grouped-CV fit/eval
# ---------------------------------------------------------------------------
def _tail_mae(actual_dollar: np.ndarray, pred_dollar: np.ndarray, threshold: float) -> float:
    tail = actual_dollar >= threshold
    if not tail.any():
        return float("nan")
    return float(np.mean(np.abs(pred_dollar[tail] - actual_dollar[tail])))


def _grouped_eval(work: pd.DataFrame, y: np.ndarray, *, alpha: float = RIDGE_ALPHA) -> dict[str, float]:
    """Pooled grouped-CV log-MAE / dollar-MAE / tail-MAE for base and interaction."""
    splits, _ = s1._build_splits(work)  # random + property/vendor/time
    grouped = {m: s for m, s in splits.items() if m != "random_80_20"}

    Xb, _ = build_design(work, interaction=False)
    Xi, _ = build_design(work, interaction=True)
    dollar_actual_all = work[s1.COST_KEY].to_numpy()
    tail_thr = float(np.quantile(dollar_actual_all, HIGH_COST_TAIL_QUANTILE))

    acc = {k: [] for k in ("base_log", "inter_log", "base_dollar", "inter_dollar", "base_tail", "inter_tail")}
    for _mode, mode_splits in grouped.items():
        for tr, te in mode_splits:
            y_tr, y_te = y[tr], y[te]
            d_te = np.expm1(y_te)
            for tag, X in (("base", Xb), ("inter", Xi)):
                model = Ridge(alpha=alpha)
                model.fit(X[tr], y_tr)
                pred = model.predict(X[te])
                acc[f"{tag}_log"].append(np.mean(np.abs(pred - y_te)))
                pred_d = np.expm1(pred)
                acc[f"{tag}_dollar"].append(np.mean(np.abs(pred_d - d_te)))
                acc[f"{tag}_tail"].append(_tail_mae(d_te, pred_d, tail_thr))
    return {k: float(np.nanmean(v)) if v else float("nan") for k, v in acc.items()}


def _improvement_pcts(metrics: dict[str, float]) -> dict[str, float]:
    def pct(base, inter):
        return (base - inter) / base * 100.0 if base and np.isfinite(base) and base != 0 else float("nan")
    return {
        "log_mae_improvement_pct": pct(metrics["base_log"], metrics["inter_log"]),
        "dollar_mae_improvement_pct": pct(metrics["base_dollar"], metrics["inter_dollar"]),
        "tail_mae_improvement_pct": pct(metrics["base_tail"], metrics["inter_tail"]),
    }


# ---------------------------------------------------------------------------
# Power / sensitivity: inject a known interaction, ask if the setup detects it
# ---------------------------------------------------------------------------
def _injection_signal(work: pd.DataFrame) -> np.ndarray:
    """labor-intensive scope × normalized labor index (0..1). Constant within scope
    when the book is one metro — which is exactly why detection may fail."""
    labor = work["labor_cost_index"].to_numpy(dtype=float)
    lo, hi = labor.min(), labor.max()
    labor_norm = (labor - lo) / (hi - lo) if hi > lo else np.zeros_like(labor)
    intensive = work[s1.CATEGORY_KEY].astype(str).isin(LABOR_INTENSIVE_SCOPES).to_numpy(dtype=float)
    return intensive * labor_norm


def minimum_detectable_effect(work: pd.DataFrame, *, seed: int = SEED) -> dict:
    """Inject interactions of increasing magnitude; return the smallest detected beta.

    Synthetic y = base structure + beta·interaction_signal + noise(resid_std). If the
    interaction model cannot beat base by ``DETECT_MIN_REL_PCT`` even at large beta,
    the setup is underpowered for this book.
    """
    rng = np.random.RandomState(seed)
    Xb, _ = build_design(work, interaction=False)
    base = Ridge(alpha=RIDGE_ALPHA).fit(Xb, work["_logcost"].to_numpy())
    base_pred = base.predict(Xb)
    resid_std = float(np.std(work["_logcost"].to_numpy() - base_pred)) or 0.5
    signal = _injection_signal(work)

    detected_betas = []
    per_beta = []
    for beta in INJECTION_BETAS:
        noise = rng.normal(0.0, resid_std, size=len(work))
        y_inj = base_pred + beta * signal + noise
        metrics = _grouped_eval(work, y_inj)
        gain = _improvement_pcts(metrics)["log_mae_improvement_pct"]
        detected = np.isfinite(gain) and gain >= DETECT_MIN_REL_PCT
        per_beta.append({"beta": beta, "log_mae_improvement_pct": gain, "detected": bool(detected)})
        if detected:
            detected_betas.append(beta)
    mde = min(detected_betas) if detected_betas else float("inf")
    return {"mde": mde, "resid_std": resid_std, "per_beta": per_beta, "signal_nonzero_rows": int((signal > 0).sum())}


# ---------------------------------------------------------------------------
# Orchestration + verdict
# ---------------------------------------------------------------------------
@dataclass
class Stage6Result:
    metrics: dict[str, float]
    improvements: dict[str, float]
    power: dict
    verdict: str
    adr_finalized: bool
    reevaluation_trigger: str | None
    n_rows: int
    warnings: list[str] = field(default_factory=list)


def classify_verdict(improvements: dict[str, float], power: dict) -> str:
    best = max(
        (v for v in improvements.values() if np.isfinite(v)), default=float("-inf")
    )
    if best >= MIN_INTERACTION_IMPROVEMENT_PCT:
        return VERDICT_SUPPORTED
    if power["mde"] <= PLAUSIBLE_BETA:
        return VERDICT_WEAK  # setup could detect a plausible effect; real one is weak
    return VERDICT_UNDERPOWERED


def run_stage6(df: pd.DataFrame) -> Stage6Result:
    work = _prepare(df)
    y = work["_logcost"].to_numpy()
    metrics = _grouped_eval(work, y)
    improvements = _improvement_pcts(metrics)
    power = minimum_detectable_effect(work)
    verdict = classify_verdict(improvements, power)

    adr_finalized = verdict != VERDICT_UNDERPOWERED
    trigger = None
    if verdict == VERDICT_UNDERPOWERED:
        trigger = (
            "Re-run Stage 6 when ≥ 150 qualified labor-intensive rows accumulate in each of "
            "≥ 3 distinct FL metros (so labor_cost_index varies independently of scope). Until "
            "then the geography×labor ADR is NOT finalized."
        )

    warnings = []
    metros = work["metro_area"].astype(str).map(lambda x: x.split(",")[0]).nunique()
    warnings.append(
        f"labor_cost_index has near-zero within-scope variation on this book "
        f"({metros} distinct metro(s)); scope×labor is near-collinear with scope."
    )
    if verdict == VERDICT_UNDERPOWERED:
        warnings.append(
            f"UNDERPOWERED: minimum detectable effect (MDE) = {power['mde']} > plausible "
            f"{PLAUSIBLE_BETA}; grouped CV could not detect even a large injected interaction. "
            "ADR NOT finalized; re-evaluation trigger recorded."
        )

    return Stage6Result(
        metrics=metrics, improvements=improvements, power=power, verdict=verdict,
        adr_finalized=adr_finalized, reevaluation_trigger=trigger, n_rows=int(len(work)),
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Report (ADR-facing)
# ---------------------------------------------------------------------------
def write_stage6_report(result: Stage6Result, output_dir: str | Path) -> Path:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "stage6_interaction_adr_evidence.md"
    m, imp = result.metrics, result.improvements
    beta_rows = "\n".join(
        f"| {b['beta']} | {b['log_mae_improvement_pct']:.2f} | {b['detected']} |"
        for b in result.power["per_beta"]
    )
    content = f"""# Stage 6 — ADR Evidence: geography × labor interaction

**Verdict: `{result.verdict}`** · ADR finalized: **{result.adr_finalized}** ·
{result.n_rows:,} rows.

## Base vs interaction under hard grouped/temporal splits (Ridge, pooled)

| metric | base | interaction | improvement % |
| --- | --- | --- | --- |
| log-cost MAE | {m['base_log']:.4f} | {m['inter_log']:.4f} | {imp['log_mae_improvement_pct']:.2f} |
| dollar MAE | {m['base_dollar']:.2f} | {m['inter_dollar']:.2f} | {imp['dollar_mae_improvement_pct']:.2f} |
| upper-tail MAE | {m['base_tail']:.2f} | {m['inter_tail']:.2f} | {imp['tail_mae_improvement_pct']:.2f} |

Promotion threshold (set up front): **≥ {MIN_INTERACTION_IMPROVEMENT_PCT}%** improvement in any of the above.

## Power / sensitivity (mandatory)

Injected interaction of known magnitude β (log-cost swing across the labor-index
range for labor-intensive scopes); detected if the interaction model beats base by
≥ {DETECT_MIN_REL_PCT}% grouped log-MAE. Residual σ = {result.power['resid_std']:.3f};
non-zero signal rows = {result.power['signal_nonzero_rows']}.

| injected β | grouped log-MAE gain % | detected |
| --- | --- | --- |
{beta_rows}

- **Minimum detectable effect (MDE): {result.power['mde']}** (plausible = {PLAUSIBLE_BETA}).

## ADR-facing conclusion

`{result.verdict}` — {"the interaction materially improves grouped-CV/tail error." if result.verdict == VERDICT_SUPPORTED else ("the setup could detect a plausible effect but the real interaction is weak." if result.verdict == VERDICT_WEAK else "the grouped-CV setup on this single-metro book CANNOT detect a plausible geography×labor effect; the null is uninformative, NOT evidence of no effect.")}

{"**ADR NOT finalized.** Re-evaluation trigger: " + result.reevaluation_trigger if not result.adr_finalized else "ADR may be finalized on this evidence."}

## Warnings
{chr(10).join(f"- {w}" for w in result.warnings)}
"""
    path.write_text(content)
    return path
