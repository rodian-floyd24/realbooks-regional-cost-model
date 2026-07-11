"""Stage 2 contract-hardening tests for the v2 reliability loop."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from realbooks_cost_model.data import modeling_contract as mc
from realbooks_cost_model.evaluation import grouped_validation as gv
from realbooks_cost_model.features import geography_mechanisms as gm

CANONICAL_CSV = Path("data/processed/k5_canonical_transactions.csv")
OEWS_CSV = Path(gm.OEWS_INDEX_PATH)

requires_private_data = pytest.mark.skipif(
    not (CANONICAL_CSV.exists() and OEWS_CSV.exists()),
    reason="gitignored processed data not present (CI checkout)",
)


def _frame() -> pd.DataFrame:
    return pd.read_csv(CANONICAL_CSV, dtype={"zip_code": str})


def test_modeling_schema_is_reviewable_pandera_object():
    schema = mc.modeling_frame_schema()
    assert schema.name == "canonical_modeling_frame_stage0"
    assert mc.COST_COLUMN in schema.columns
    assert mc.JOB_SIZE_COLUMN in schema.columns
    assert len(schema.checks) >= 4


@requires_private_data
def test_real_index_informativeness_statuses_are_explicit():
    registry = gm.build_geography_mechanisms(_frame())
    profiles = {p.name: p for p in registry.profiles}

    assert profiles["labor_cost_index"].information_status == gm.LOAD_BEARING
    assert profiles["labor_cost_index"].informative_group_count == 3

    assert profiles["demand_pressure_index"].information_status == gm.LOAD_BEARING
    assert profiles["demand_pressure_index"].informative_group_count >= 3

    assert profiles["material_cost_index"].information_status == gm.NON_LOAD_BEARING
    assert profiles["material_cost_index"].informative_group_count == 1
    # 2026-07-10: the provisional PPI seed was replaced by the published BLS
    # series (next-steps loop item A4), lifting the data-driven fence to
    # BUILT. The status returns to BUILT_PROVISIONAL if any provisional row
    # reappears in the seed CSV. NON_LOAD_BEARING above is unchanged: K5 is
    # single-year, so the index still carries no cross-group information.
    assert profiles["material_cost_index"].build_status == gm.BUILT


def test_constant_index_is_non_load_bearing():
    df = pd.DataFrame(
        {
            "_category": ["a", "a", "b", "b", "c", "c"],
            "constant_index": [1.0] * 6,
        }
    )
    result = gm.classify_index_informativeness(df, "constant_index")
    assert result.information_status == gm.NON_LOAD_BEARING
    assert result.informative_group_count == 0
    assert result.overall_distinct_values == 1


def test_cross_frame_disjointness_stays_in_pytest():
    df = pd.DataFrame({"property_id": ["a", "a", "b", "b", "c", "c"]})
    gv.assert_group_disjoint(df["property_id"], [0, 1, 2, 3], [4, 5])

