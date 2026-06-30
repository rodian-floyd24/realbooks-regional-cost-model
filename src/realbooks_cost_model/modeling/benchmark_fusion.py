"""Stage 4 — benchmark fusion (reliability loop §6).

External benchmarks enter as **priors / fallback bounds / reconciliation layers**,
never as observed training rows. The fusion is a credibility blend on the internal
mass: ``fused = w·internal + (1−w)·benchmark`` with ``w = n/(n+k)``. As internal
mass ``n`` grows, the benchmark pull ``(1−w)`` decays to zero — benchmarks augment
a thin cell and step aside once the cell is well-supported.

Invariants honored:
- **§3.5 / boundary guard.** No benchmark row ever joins the observed-transaction
  training set; `assert_no_benchmark_in_training` enforces it (reusing
  `seed_roles.is_external_seed_prior` + `data/provenance`).
- **Cost To Renovate stays a state-level sanity bound**, never training data — the
  priors here are FL state-level medians (`geo_granularity = state`,
  `eligible_for_training_truth = False`).
- **Benchmarks augment, never gate.** With benchmarks removed the model still runs
  (fusion reduces to the internal estimate).

The **internal-minus-benchmark residual series** per scope is the reconciliation /
drift signal: a large, persistent gap flags either a real local price difference
or a taxonomy-mapping problem for human review.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from realbooks_cost_model.evaluation import stage1_baseline as s1
from realbooks_cost_model.modeling.credibility import credibility_weight
from realbooks_cost_model.models.credibility import ENGINEERING_PRIOR_K

BENCHMARK_K = ENGINEERING_PRIOR_K  # reuse the engineering credibility prior (25)
DEFAULT_BENCHMARK_PATH = "data/processed/external_seed_costs.csv"

# Reconciliation: when internal and benchmark differ by more than this ratio the
# residual almost certainly reflects a scope-SEMANTICS mismatch (the benchmark is a
# project-total renovation cost; K5 rows are line-item expenses), not a local price
# signal. Such scopes are flagged for human reconciliation, not auto-corrected.
RECON_RATIO_FLAG_THRESHOLD = 5.0

# K5 expense-category vocabulary -> benchmark taxonomy_category, for the obvious
# overlaps only. Unmapped scopes (accounting buckets like repairs_maintenance /
# utilities / contractor_labor) fall back to the global benchmark median.
# REVIEW: hand-mapped; widen/curate as the taxonomies are reconciled.
K5_TO_BENCHMARK_CATEGORY: dict[str, str] = {
    "hvac": "hvac",
    "plumbing": "plumbing",
    "electrical": "electrical",
    "landscaping": "landscaping_grading",
    "pool_service": "pool_spa",
    "fencing": "fencing_deck_patio",
}


@dataclass
class BenchmarkPriors:
    per_scope: dict[str, float]      # K5 scope -> FL benchmark prior (mapped)
    global_prior: float              # median FL benchmark value (terminal fallback)
    source_name: str = "external_seed_prior"
    geography_precision: str = "state"  # CtR is state-level, a sanity bound

    def prior_for(self, scope: str) -> float | None:
        if scope in self.per_scope:
            return self.per_scope[scope]
        return self.global_prior


# ---------------------------------------------------------------------------
# Loading (benchmarks only; provably not training data)
# ---------------------------------------------------------------------------
def load_benchmark_priors(path: str | Path = DEFAULT_BENCHMARK_PATH) -> BenchmarkPriors | None:
    """Load FL benchmark priors. Returns None if the seed file is absent.

    Refuses to load anything marked ``eligible_for_training_truth``: these are
    priors, not observations.
    """
    p = Path(path)
    if not p.exists():
        return None
    seed = pd.read_csv(p)
    if "eligible_for_training_truth" in seed.columns:
        if seed["eligible_for_training_truth"].astype(str).str.lower().isin(("true", "1")).any():
            raise ValueError(
                "external_seed_costs contains rows flagged eligible_for_training_truth=True; "
                "benchmarks must never be training-eligible (invariant §3.5)."
            )
    value = pd.to_numeric(seed["value"], errors="coerce")
    by_cat = seed.assign(_v=value).dropna(subset=["_v"]).groupby("taxonomy_category")["_v"].median()
    per_scope = {
        k5: float(by_cat[bench])
        for k5, bench in K5_TO_BENCHMARK_CATEGORY.items()
        if bench in by_cat.index
    }
    return BenchmarkPriors(per_scope=per_scope, global_prior=float(value.median()))


# ---------------------------------------------------------------------------
# Boundary guard (§3.5)
# ---------------------------------------------------------------------------
def assert_no_benchmark_in_training(df: pd.DataFrame) -> None:
    """Raise if any benchmark/prior row is present in an observed-training frame.

    Column-based guard only — this canonical ``modeling`` module must not import the
    additive ``seed`` layer (repo governance: the seed package stays opt-in). The
    benchmark-labeling vocabulary checked here matches ``seed_roles`` /
    ``data/provenance`` (``evidence_role=external_seed_prior``, ``cost_role`` in
    {benchmark_prior, scope_structure_prior}, any ``benchmark`` source_type).
    """
    offenders = 0
    if "evidence_role" in df.columns:
        offenders += int(df["evidence_role"].astype(str).eq("external_seed_prior").sum())
    if "cost_role" in df.columns:
        offenders += int(
            df["cost_role"].astype(str).isin(("benchmark_prior", "scope_structure_prior")).sum()
        )
    if "source_type" in df.columns:
        offenders += int(df["source_type"].astype(str).str.contains("benchmark", case=False, na=False).sum())
    if offenders > 0:
        raise ValueError(
            f"{offenders} benchmark/prior row(s) found in the observed-transaction training "
            "frame; benchmarks are priors/bounds only and may never be training rows (§3.5)."
        )


# ---------------------------------------------------------------------------
# Fusion
# ---------------------------------------------------------------------------
@dataclass
class FusedEstimate:
    point: float
    weight_internal: float
    benchmark_prior: float | None
    internal_estimate: float
    source: str  # "internal_only" | "fused" | "benchmark_fallback"


def fuse_estimate(
    internal_estimate: float | None,
    internal_n: int,
    scope: str,
    priors: BenchmarkPriors | None,
    *,
    k: float = BENCHMARK_K,
) -> FusedEstimate:
    """Blend an internal estimate with the benchmark prior by internal mass.

    - benchmarks removed (``priors is None``) -> internal estimate, unchanged.
    - internal estimate missing (unseen scope) -> benchmark fallback.
    - otherwise fused = w·internal + (1−w)·benchmark, w = n/(n+k).
    """
    if priors is None:
        if internal_estimate is None:
            raise ValueError("no internal estimate and benchmarks removed: nothing to serve")
        return FusedEstimate(float(internal_estimate), 1.0, None, float(internal_estimate), "internal_only")

    bench = priors.prior_for(scope)
    if internal_estimate is None:
        return FusedEstimate(float(bench), 0.0, float(bench), float("nan"), "benchmark_fallback")

    w = credibility_weight(internal_n, k)
    fused = w * float(internal_estimate) + (1.0 - w) * float(bench)
    return FusedEstimate(float(fused), float(w), float(bench), float(internal_estimate), "fused")


# ---------------------------------------------------------------------------
# Reconciliation residual series (internal − benchmark, per scope)
# ---------------------------------------------------------------------------
def internal_minus_benchmark_residuals(
    internal_by_scope: dict[str, tuple[float, int]], priors: BenchmarkPriors | None
) -> pd.DataFrame:
    """Per-scope internal vs benchmark reconciliation signal."""
    rows = []
    for scope, (median, n) in sorted(internal_by_scope.items()):
        bench = priors.prior_for(scope) if priors else None
        residual = (median - bench) if bench is not None else float("nan")
        if bench is not None and bench > 0 and median > 0:
            ratio = max(median, bench) / min(median, bench)
            recon_flag = "review_scale_mismatch" if ratio > RECON_RATIO_FLAG_THRESHOLD else "ok"
        else:
            recon_flag = "no_benchmark"
        rows.append(
            {
                "scope_tier": scope,
                "n_internal": int(n),
                "internal_median": float(median),
                "benchmark_prior": (float(bench) if bench is not None else float("nan")),
                "internal_minus_benchmark": float(residual),
                "residual_pct_of_benchmark": (
                    float(residual / bench * 100.0) if bench else float("nan")
                ),
                "benchmark_mapped": bool(priors and scope in priors.per_scope),
                "reconciliation_flag": recon_flag,
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
@dataclass
class Stage4Result:
    benchmarks_used: bool
    fused_by_scope: pd.DataFrame
    residuals: pd.DataFrame
    n_rows: int
    warnings: list[str] = field(default_factory=list)


def _internal_scope_medians(work: pd.DataFrame) -> dict[str, tuple[float, int]]:
    grp = work.groupby(s1.CATEGORY_KEY)[s1.COST_KEY]
    return {str(scope): (float(grp.median()[scope]), int(grp.size()[scope])) for scope in grp.median().index}


def run_stage4(
    df: pd.DataFrame, *, benchmark_path: str | Path | None = DEFAULT_BENCHMARK_PATH
) -> Stage4Result:
    """Fuse internal scope medians with benchmark priors; emit the residual series.

    ``benchmark_path=None`` removes benchmarks entirely — the model still runs
    (fusion reduces to the internal estimate).
    """
    work = s1.prepare_stage1_frame(df)
    assert_no_benchmark_in_training(work)  # §3.5

    priors = load_benchmark_priors(benchmark_path) if benchmark_path is not None else None
    internal = _internal_scope_medians(work)

    rows = []
    for scope, (median, n) in sorted(internal.items()):
        fused = fuse_estimate(median, n, scope, priors)
        rows.append(
            {
                "scope_tier": scope,
                "n_internal": n,
                "internal_estimate": median,
                "fused_estimate": fused.point,
                "weight_internal": fused.weight_internal,
                "benchmark_prior": (fused.benchmark_prior if fused.benchmark_prior is not None else float("nan")),
                "benchmark_pull": (1.0 - fused.weight_internal) if priors else 0.0,
                "source": fused.source,
            }
        )
    fused_by_scope = pd.DataFrame(rows)
    residuals = internal_minus_benchmark_residuals(internal, priors)

    warnings = []
    if priors is None:
        warnings.append("Benchmarks REMOVED: fusion reduced to internal estimates (model still runs).")
    else:
        unmapped = [s for s in internal if s not in priors.per_scope]
        warnings.append(
            f"{len(unmapped)} scopes use the GLOBAL benchmark prior (no taxonomy mapping): "
            f"{sorted(unmapped)[:8]}{'…' if len(unmapped) > 8 else ''}"
        )
        warnings.append("Cost To Renovate priors are FL state-level sanity bounds, never training rows.")
        flagged = residuals.loc[residuals["reconciliation_flag"] == "review_scale_mismatch", "scope_tier"].tolist()
        if flagged:
            warnings.append(
                f"REVIEW: {len(flagged)} scope(s) flagged review_scale_mismatch "
                f"({sorted(flagged)[:8]}): the benchmark is a PROJECT-TOTAL renovation cost while "
                "K5 rows are line-item expenses, so the blended point for thin scopes is NOT a "
                "production estimate — benchmark serves as a bound / reconciliation signal here, "
                "not a point prior. Curate K5_TO_BENCHMARK_CATEGORY before any production use."
            )

    return Stage4Result(
        benchmarks_used=priors is not None,
        fused_by_scope=fused_by_scope,
        residuals=residuals,
        n_rows=int(len(work)),
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def _md(df: pd.DataFrame, cols: list[str]) -> str:
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for _, row in df.iterrows():
        cells = [
            (f"{row[c]:,.2f}" if isinstance(row[c], (float, np.floating)) and np.isfinite(row[c])
             else ("n/a" if isinstance(row[c], (float, np.floating)) else str(row[c])))
            for c in cols
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def write_stage4_report(result: Stage4Result, output_dir: str | Path) -> dict[str, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    report_path = out / "stage4_benchmark_fusion_summary.md"
    residuals_path = out / "stage4_internal_minus_benchmark_residuals.csv"
    result.residuals.to_csv(residuals_path, index=False)

    content = f"""# Stage 4 — Benchmark Fusion

Benchmarks as **priors / fallback bounds / reconciliation layers** — never
training rows. Fusion: `fused = w·internal + (1−w)·benchmark`, `w = n/(n+{BENCHMARK_K})`;
benchmark pull `(1−w)` decays as internal mass grows. Benchmarks used:
**{result.benchmarks_used}** ({result.n_rows:,} internal rows).

## Fused estimates by scope (benchmark pull shrinks with internal mass)

{_md(result.fused_by_scope, ["scope_tier", "n_internal", "internal_estimate", "benchmark_prior", "fused_estimate", "weight_internal", "benchmark_pull", "source"])}

## Internal − benchmark reconciliation residuals (per scope)

{_md(result.residuals, ["scope_tier", "n_internal", "internal_median", "benchmark_prior", "internal_minus_benchmark", "residual_pct_of_benchmark", "benchmark_mapped", "reconciliation_flag"])}

A large, persistent residual flags either a genuine local price difference or a
taxonomy-mapping issue for human reconciliation — not an automatic correction.

## Warnings
{chr(10).join(f"- {w}" for w in result.warnings)}
"""
    report_path.write_text(content)
    return {"report": report_path, "residuals": residuals_path}
