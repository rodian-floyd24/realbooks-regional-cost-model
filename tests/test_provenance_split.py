"""Phase-5 guardrails: provenance-split validation reporting."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.evaluation import provenance_split as ps


def _frame(n_operator: int, n_backfill: int, backfill_shift: float = 1.0) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    rows = [{"amount": float(a), ps.SOURCE_COLUMN: ps.OPERATOR}
            for a in rng.lognormal(5, 0.4, n_operator)]
    rows += [{"amount": float(a * backfill_shift), ps.SOURCE_COLUMN: ps.BACKFILL}
             for a in rng.lognormal(5, 0.4, n_backfill)]
    return pd.DataFrame(rows)


def test_missing_source_column_defaults_to_operator() -> None:
    report = ps.provenance_split_report(pd.DataFrame({"amount": [10.0] * 30}))
    assert report[ps.OPERATOR]["n"] == 30
    assert report[ps.BACKFILL]["n"] == 0
    assert report["comparison"] == ps.UNDERPOWERED
    assert report["needed_to_compare"][ps.BACKFILL] == ps.DEFAULT_MIN_N


def test_underpowered_until_both_strata_reach_min_n() -> None:
    report = ps.provenance_split_report(_frame(100, 10))
    assert report["comparison"] == ps.UNDERPOWERED
    assert report["needed_to_compare"][ps.BACKFILL] == 15


def test_comparison_computed_when_both_powered() -> None:
    report = ps.provenance_split_report(_frame(100, 40))
    assert report["comparison"] != ps.UNDERPOWERED
    assert report["comparison"]["within_tolerance"] is True


def test_divergent_backfill_flagged_beyond_tolerance() -> None:
    report = ps.provenance_split_report(_frame(100, 40, backfill_shift=1.6))
    assert report["comparison"]["within_tolerance"] is False
    assert "down-weight or drop" in report["comparison"]["action_if_beyond"]


def test_uncontrolled_source_value_raises() -> None:
    frame = pd.DataFrame({"amount": [10.0] * 30, ps.SOURCE_COLUMN: ["model_inferred"] * 30})
    with pytest.raises(ValueError, match="uncontrolled"):
        ps.provenance_split_report(frame)


def test_interval_coverage_is_out_of_fold_and_sane() -> None:
    summary = ps.summarize_interval(_frame(500, 0))
    assert summary["n"] == 500
    assert 0.6 <= summary["coverage"] <= 0.95  # 80% nominal, honest out-of-fold


def test_unanswered_rows_never_fabricate_an_operator_stratum() -> None:
    """Schema-default rows (source=operator_entered, channel=unknown) carry
    no channel answer; they must not count toward the operator stratum
    (ADR 0011 condition-4 contrast is between ANSWERED rows)."""
    frame = _frame(0, 40)
    unanswered = pd.DataFrame({
        "amount": [100.0] * 400,
        ps.SOURCE_COLUMN: [ps.OPERATOR] * 400,
    })
    frame["purchase_channel"] = "retail_materials"
    unanswered["purchase_channel"] = "unknown"
    report = ps.provenance_split_report(pd.concat([frame, unanswered], ignore_index=True))
    assert report[ps.OPERATOR]["n"] == 0
    assert report[ps.BACKFILL]["n"] == 40
    assert report["excluded_unanswered_rows"] == 400
    assert report["comparison"] == ps.UNDERPOWERED
