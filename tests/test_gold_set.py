from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from realbooks_cost_model.data.gold_set import (
    GoldSetObservation,
    blank_gold_set_frame,
    gold_set_readiness,
    load_gold_set,
)


FIXTURE = Path("tests/fixtures/gold_set/reviewed_rehab_gold_set.synthetic.v1.csv")


def test_blank_intake_has_headers_and_synthetic_fixture_is_never_loaded_by_default() -> None:
    assert blank_gold_set_frame().empty
    assert load_gold_set(FIXTURE) == []
    loaded = load_gold_set(FIXTURE, include_synthetic=True)
    assert len(loaded) == 1
    assert loaded[0].zip_code == "34236"
    readiness = gold_set_readiness(loaded, priority_scope_ids=["electrical__panel"])
    assert readiness.iloc[0]["reviewed_final_paid_jobs"] == 0
    assert readiness.iloc[0]["status"] == "NOT_READY"


def test_final_paid_reconciliation_fails_closed() -> None:
    payload = pd.read_csv(FIXTURE, dtype=str).iloc[0].to_dict()
    payload = {key: (None if pd.isna(value) else value) for key, value in payload.items()}
    payload["total_final_paid"] = "999"
    with pytest.raises(ValueError, match="does not reconcile"):
        GoldSetObservation.model_validate(payload)
