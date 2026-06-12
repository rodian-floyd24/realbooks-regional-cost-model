"""k / min-support sensitivity analysis for the geographic evaluation layer.

Question: does geography look useful only under fragile parameter settings,
or is the conclusion stable across reasonable credibility priors (k) and
minimum-support thresholds?

Scope and guardrails
--------------------
- This sweeps the **additive evaluation framework**
  (``evaluation.statistical_validation``), which applies a *uniform*
  ``min_support`` across geography tiers. The canonical resolver uses
  *per-level* thresholds (``pricing.geographic_pricing_resolution
  .DEFAULT_MIN_SUPPORT_CONFIG``: zip=10, nearest_zip=10, zone=15, county=20,
  cbsa=25, state=30). The sweep does NOT modify the resolver or its defaults;
  the difference is documented here and in the report.
- No setting promotes Candidate C or any candidate pricing zone. The output
  never contains a 'canonical' or 'validated' zone status.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd

from realbooks_cost_model.evaluation import statistical_validation as sv

DEFAULT_K_VALUES: tuple[int, ...] = (10, 25, 50)
DEFAULT_MIN_SUPPORT_VALUES: tuple[int, ...] = (5, 10, 25)

# Mirrors the resolver's confidence labeling thresholds (read-only copy for
# diagnostics; the resolver itself is not imported or modified here).
CREDIBILITY_LABELS = ("high", "medium", "low", "none")

# The resolver's per-level thresholds, restated for documentation in reports.
RESOLVER_PER_LEVEL_THRESHOLDS = {
    "zip": 10, "nearest_zip": 10, "zone": 15, "county": 20, "cbsa": 25, "state": 30,
}


def credibility_label(weight: float, support_count: int) -> str:
    """Label a credibility weight like the resolver's confidence buckets."""
    if weight >= 0.65 and support_count >= 25:
        return "high"
    if weight >= 0.35:
        return "medium"
    if weight > 0:
        return "low"
    return "none"


@dataclass(frozen=True)
class SensitivityConfig:
    k_values: tuple[int, ...] = DEFAULT_K_VALUES
    min_support_values: tuple[int, ...] = DEFAULT_MIN_SUPPORT_VALUES
    n_splits: int = 30
    test_size: float = 0.20
    seed: int = 42
    n_bootstrap: int = 500


@dataclass
class SensitivityResult:
    summary: pd.DataFrame
    fallback_distribution: pd.DataFrame
    credibility_distribution: pd.DataFrame
    conclusion_stable: bool
    conclusion: str
    warnings: list[str] = field(default_factory=list)
    config: SensitivityConfig = field(default_factory=SensitivityConfig)


def run_support_sensitivity(df: pd.DataFrame, config: SensitivityConfig | None = None) -> SensitivityResult:
    """Run the full k x min-support sweep and aggregate diagnostics."""
    config = config or SensitivityConfig()
    mapping = sv.infer_column_mapping(df)

    summary_rows: list[dict[str, Any]] = []
    fallback_rows: list[dict[str, Any]] = []
    credibility_rows: list[dict[str, Any]] = []
    warnings: list[str] = []

    for k in config.k_values:
        for min_support in config.min_support_values:
            run_config = sv.ValidationConfig(
                n_splits=config.n_splits, test_size=config.test_size, seed=config.seed,
                k=int(k), min_support=int(min_support), n_bootstrap=config.n_bootstrap,
            )
            result = sv.run_validation(df, mapping, run_config)
            warnings.extend(f"k={k},min_support={min_support}: {w}" for w in result.warnings)
            residuals = result.residuals

            cred_paired = result.paired.get(sv.MODEL_CREDIBILITY, {})
            geo_paired = result.paired.get(sv.MODEL_GEO, {})
            geo_rows = residuals["selected_tier"] != "service_category"
            labels = [
                credibility_label(float(w), int(s))
                for w, s in zip(residuals["credibility_weight"], residuals["support_count"])
            ]
            label_series = pd.Series(labels, dtype="object")

            summary_rows.append({
                "k": int(k),
                "min_support": int(min_support),
                "n_rows_evaluated": int(len(residuals)),
                "mae_category_baseline": float(residuals[f"abs_error_{sv.MODEL_CATEGORY}"].mean()),
                "mae_geographic_fallback": float(residuals[f"abs_error_{sv.MODEL_GEO}"].mean()),
                "mae_credibility_weighted": float(residuals[f"abs_error_{sv.MODEL_CREDIBILITY}"].mean()),
                "credibility_mae_improvement_vs_baseline": float(cred_paired.get("mean_improvement", float("nan"))),
                "credibility_ci_low": float(cred_paired.get("bootstrap_ci_low", float("nan"))),
                "credibility_ci_high": float(cred_paired.get("bootstrap_ci_high", float("nan"))),
                "geo_mae_improvement_vs_baseline": float(geo_paired.get("mean_improvement", float("nan"))),
                "geo_ci_low": float(geo_paired.get("bootstrap_ci_low", float("nan"))),
                "geo_coverage_pct": float(geo_rows.mean() * 100.0),
                "avg_credibility_weight": float(residuals["credibility_weight"].mean()),
                "credibility_beats_baseline": bool(
                    np.isfinite(cred_paired.get("bootstrap_ci_low", float("nan")))
                    and cred_paired.get("bootstrap_ci_low", -1) > 0
                ),
                "geography_beats_baseline": bool(
                    np.isfinite(geo_paired.get("bootstrap_ci_low", float("nan")))
                    and geo_paired.get("bootstrap_ci_low", -1) > 0
                ),
            })

            tier_share = residuals["selected_tier"].value_counts(normalize=True) * 100.0
            for tier, share in tier_share.items():
                fallback_rows.append({
                    "k": int(k), "min_support": int(min_support),
                    "selected_tier": str(tier), "share_pct": float(share),
                })
            label_share = label_series.value_counts(normalize=True) * 100.0
            for label in CREDIBILITY_LABELS:
                credibility_rows.append({
                    "k": int(k), "min_support": int(min_support),
                    "credibility_label": label,
                    "share_pct": float(label_share.get(label, 0.0)),
                })

    summary = pd.DataFrame(summary_rows)
    fallback_distribution = pd.DataFrame(fallback_rows)
    credibility_distribution = pd.DataFrame(credibility_rows)
    stable, conclusion = summarize_stability(summary)
    return SensitivityResult(
        summary=summary, fallback_distribution=fallback_distribution,
        credibility_distribution=credibility_distribution,
        conclusion_stable=stable, conclusion=conclusion,
        warnings=sorted(set(warnings)), config=config,
    )


def summarize_stability(summary: pd.DataFrame) -> tuple[bool, str]:
    """Is the qualitative conclusion the same across every k/min-support setting?"""
    cred_flags = summary["credibility_beats_baseline"].tolist()
    geo_flags = summary["geography_beats_baseline"].tolist()
    stable = len(set(cred_flags)) <= 1 and len(set(geo_flags)) <= 1
    n_cred = int(np.sum(cred_flags))
    n_geo = int(np.sum(geo_flags))
    total = len(summary)

    if stable and n_cred == 0 and n_geo == 0:
        conclusion = (
            f"STABLE NEGATIVE: under all {total} k/min-support settings, neither the geographic "
            "fallback nor the credibility-weighted model beats the service-category baseline "
            "(bootstrap 95% CI never sits above zero). Geography's weakness is not an artifact "
            "of one parameter choice; the conservative baseline stands."
        )
    elif stable and n_cred == total and n_geo == total:
        conclusion = (
            f"STABLE POSITIVE: under all {total} settings the geographic models beat the baseline. "
            "This still does not promote any zone — promotion requires grouped validation and human review."
        )
    else:
        conclusion = (
            f"FRAGILE / MIXED: the geographic models beat the baseline under {max(n_cred, n_geo)} of "
            f"{total} settings only. Any apparent geographic lift is parameter-dependent and must not "
            "be used to justify zone promotion."
        )
    return stable, conclusion


# ---------------------------------------------------------------------------
# Report writers
# ---------------------------------------------------------------------------
def write_sensitivity_csvs(result: SensitivityResult, output_dir: str | Path) -> dict[str, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "summary": out / "support_sensitivity_summary.csv",
        "fallback_distribution": out / "support_sensitivity_fallback_distribution.csv",
        "credibility_distribution": out / "support_sensitivity_credibility_distribution.csv",
    }
    result.summary.to_csv(paths["summary"], index=False)
    result.fallback_distribution.to_csv(paths["fallback_distribution"], index=False)
    result.credibility_distribution.to_csv(paths["credibility_distribution"], index=False)
    return paths


def _md(df: pd.DataFrame, columns: list[str], floatfmt: int = 2, max_rows: int | None = None) -> str:
    view = df[columns] if max_rows is None else df[columns].head(max_rows)
    lines = ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    for _, row in view.iterrows():
        cells = []
        for value in (row[c] for c in columns):
            if isinstance(value, (float, np.floating)):
                cells.append("n/a" if not np.isfinite(value) else f"{value:,.{floatfmt}f}")
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def write_sensitivity_summary(result: SensitivityResult, output_dir: str | Path, run_command: str = "") -> Path:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    cfg = result.config

    summary_cols = ["k", "min_support", "n_rows_evaluated", "mae_category_baseline",
                    "mae_geographic_fallback", "mae_credibility_weighted",
                    "credibility_mae_improvement_vs_baseline", "credibility_ci_low", "credibility_ci_high",
                    "geo_coverage_pct", "avg_credibility_weight",
                    "credibility_beats_baseline", "geography_beats_baseline"]

    fallback_pivot = result.fallback_distribution.pivot_table(
        index=["k", "min_support"], columns="selected_tier", values="share_pct", fill_value=0.0
    ).reset_index()
    cred_pivot = result.credibility_distribution.pivot_table(
        index=["k", "min_support"], columns="credibility_label", values="share_pct", fill_value=0.0
    ).reset_index()

    thresholds = ", ".join(f"{level}={value}" for level, value in RESOLVER_PER_LEVEL_THRESHOLDS.items())

    content = f"""# k / Min-Support Sensitivity Analysis — Summary

_Auditable MVP · directional estimates · provisional zones · engineering prior sweep · nothing here is validated or promoted._

## Key question

Does geography become materially useful only under fragile parameter settings,
or is the conclusion stable across credibility priors k ∈ {list(cfg.k_values)}
and uniform min-support thresholds ∈ {list(cfg.min_support_values)}?

## Conclusion

**{'STABLE' if result.conclusion_stable else 'NOT STABLE'}** — {result.conclusion}

## Scope note: uniform vs per-level thresholds

This sweep varies a **uniform** min-support inside the additive evaluation
framework. The canonical resolver keeps its own **per-level** thresholds
({thresholds}); those defaults were **not** modified by this analysis, and the
resolver/demo behavior is unchanged.

## MAE and coverage by setting

({cfg.n_splits} repeated splits per setting, test size {cfg.test_size:.0%}, seed {cfg.seed};
`credibility_beats_baseline` requires the bootstrap 95% CI of the paired improvement to sit above zero.)

{_md(result.summary, summary_cols)}

## Fallback-tier distribution by setting (% of evaluated rows)

{_md(fallback_pivot, list(fallback_pivot.columns))}

## Credibility-label distribution by setting (% of evaluated rows)

{_md(cred_pivot, list(cred_pivot.columns))}

## Guardrails

- No setting promotes Candidate C or any candidate pricing zone; statuses
  stronger than 'provisional/experimental' do not appear in this analysis.
- Resolver fallback order and per-level thresholds are unchanged.
- Provider/listing geography and administrative crosswalk checks remain non-pricing.

Warnings: {('; '.join(result.warnings) if result.warnings else 'none.')}

---

_Run command:_ `{run_command or 'python scripts/evaluate_support_sensitivity.py'}`
"""
    path = out / "support_sensitivity_summary.md"
    path.write_text(content)
    return path
