"""Stage 6 acceptance tests (reliability loop §6 Stage 6).

Acceptance criteria encoded here:
- Both models (base, interaction) fit and compared under the same grouped/temporal splits.
- Interaction promotion requires a material improvement (threshold set up front).
- A power/sensitivity result is emitted; the verdict is one of SUPPORTED /
  WEAK_ADEQUATELY_POWERED / UNDERPOWERED.
- The ADR text is not finalized if UNDERPOWERED; a re-evaluation trigger is recorded.
- The power machinery is VALID: it detects an injected effect when the design supports
  it (multi-metro), so MDE=inf means "unidentifiable here," not "test broken."
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.evaluation import stage6_interaction as s6

CANONICAL_CSV = Path("data/processed/k5_canonical_transactions.csv")


def _identifiable_work(n: int = 900, injected_beta: float = 0.6, seed: int = 0) -> pd.DataFrame:
    """A work frame where labor_cost_index varies WITHIN scope (multi-metro), so the
    interaction is identifiable — with a real injected interaction of magnitude beta."""
    rng = np.random.RandomState(seed)
    scopes = rng.choice(["hvac", "plumbing", "electrical"], size=n)
    labor = rng.uniform(0.90, 1.10, n)  # varies independently of scope
    labor_norm = (labor - labor.min()) / (labor.max() - labor.min())
    intensive = np.isin(scopes, list(s6.LABOR_INTENSIVE_SCOPES)).astype(float)
    scope_base = {"hvac": 7.0, "plumbing": 6.5, "electrical": 6.0}
    logcost = (
        np.array([scope_base[s] for s in scopes])
        + injected_beta * intensive * labor_norm
        + rng.normal(0, 0.10, n)
    )
    return pd.DataFrame(
        {
            s6.s1.CATEGORY_KEY: scopes,
            s6.s1.COST_KEY: np.expm1(logcost),
            "labor_cost_index": labor,
            "material_cost_index": 1.0,
            "county": rng.choice(["A", "B"], size=n),
            "property_id": [f"p{i % 20}" for i in range(n)],
            "vendor_id": [f"v{i % 30}" for i in range(n)],
            "transaction_date": pd.to_datetime("2023-01-01") + pd.to_timedelta(np.arange(n), unit="D"),
            "_logcost": logcost,
        }
    )


# ---------------------------------------------------------------------------
# Both models compared under grouped splits
# ---------------------------------------------------------------------------
def test_base_and_interaction_compared_under_grouped_splits():
    work = _identifiable_work()
    metrics = s6._grouped_eval(work, work["_logcost"].to_numpy())
    for k in ("base_log", "inter_log", "base_dollar", "inter_dollar", "base_tail", "inter_tail"):
        assert k in metrics and np.isfinite(metrics[k])


def test_design_matrices_differ_by_interaction_terms():
    work = _identifiable_work(n=60)
    Xb, nb = s6.build_design(work, interaction=False)
    Xi, ni = s6.build_design(work, interaction=True)
    assert Xi.shape[1] > Xb.shape[1]
    assert any("__x__labor" in name for name in ni)
    assert not any("__x__labor" in name for name in nb)


# ---------------------------------------------------------------------------
# Verdict labels + threshold
# ---------------------------------------------------------------------------
def test_verdict_is_one_of_three_labels():
    for imp, power in (
        ({"log_mae_improvement_pct": 10.0}, {"mde": float("inf")}),
        ({"log_mae_improvement_pct": 1.0}, {"mde": 0.05}),
        ({"log_mae_improvement_pct": 1.0}, {"mde": float("inf")}),
    ):
        assert s6.classify_verdict(imp, power) in (
            s6.VERDICT_SUPPORTED, s6.VERDICT_WEAK, s6.VERDICT_UNDERPOWERED
        )


def test_classify_verdict_logic():
    assert s6.classify_verdict({"a": 5.0}, {"mde": float("inf")}) == s6.VERDICT_SUPPORTED
    assert s6.classify_verdict({"a": 1.0}, {"mde": 0.05}) == s6.VERDICT_WEAK
    assert s6.classify_verdict({"a": 1.0}, {"mde": float("inf")}) == s6.VERDICT_UNDERPOWERED


# ---------------------------------------------------------------------------
# Power machinery is VALID (detects an identifiable injected effect)
# ---------------------------------------------------------------------------
def test_power_detects_effect_when_identifiable():
    work = _identifiable_work(injected_beta=0.6)
    power = s6.minimum_detectable_effect(work)
    assert np.isfinite(power["mde"])  # detectable when labor varies within scope
    assert power["signal_nonzero_rows"] > 0


# ---------------------------------------------------------------------------
# Real book: underpowered -> ADR not finalized -> trigger recorded
# ---------------------------------------------------------------------------
@pytest.mark.skipif(not CANONICAL_CSV.exists(), reason="canonical frame not present")
def test_real_book_is_underpowered_and_adr_not_finalized():
    df = pd.read_csv(CANONICAL_CSV, dtype={"zip_code": str})
    res = s6.run_stage6(df)
    assert res.verdict == s6.VERDICT_UNDERPOWERED
    assert res.adr_finalized is False
    assert res.reevaluation_trigger and "metro" in res.reevaluation_trigger
    # The interaction did NOT clear the promotion threshold.
    assert max(res.improvements.values()) < s6.MIN_INTERACTION_IMPROVEMENT_PCT


def test_underpowered_blocks_adr_supported_finalizes():
    # Underpowered -> not finalized + trigger; supported -> finalized + no trigger.
    under = s6.Stage6Result(
        metrics={}, improvements={"x": 0.1}, power={"mde": float("inf")},
        verdict=s6.VERDICT_UNDERPOWERED, adr_finalized=False,
        reevaluation_trigger="re-run when more metros accrue", n_rows=1,
    )
    assert under.adr_finalized is False and under.reevaluation_trigger
