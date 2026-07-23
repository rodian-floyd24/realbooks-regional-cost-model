from __future__ import annotations

import pandas as pd
import pytest

from realbooks_cost_model.features.geography_mechanisms import (
    build_labor_cost_index,
    build_material_cost_index,
)


def test_unresolved_oews_does_not_become_neutral_one(tmp_path):
    oews_path = tmp_path / "oews.csv"
    pd.DataFrame(
        [
            {
                "metro": "North Port-Sarasota-Bradenton",
                "item_category": "hvac_replacement",
                "labor_index": 1.0,
            }
        ]
    ).to_csv(oews_path, index=False)
    frame = pd.DataFrame(
        {
            "_category": ["hvac", "hvac"],
            "metro_area": [
                "North Port-Sarasota-Bradenton",
                "Unresolved Metro",
            ],
        }
    )

    values, profile = build_labor_cost_index(frame, oews_path=oews_path)

    assert values.iloc[0] == 1.0
    assert pd.isna(values.iloc[1])
    assert profile.missingness_pct == pytest.approx(50.0)


def test_unavailable_ppi_period_does_not_become_neutral_one(tmp_path):
    ppi_path = tmp_path / "ppi.csv"
    pd.DataFrame(
        [{"year": 2023, "base_year": 2023, "ppi_index": 100.0, "provisional": False}]
    ).to_csv(ppi_path, index=False)
    frame = pd.DataFrame(
        {"_date": pd.to_datetime(["2023-01-01", "2022-01-01"])}
    )

    values, profile = build_material_cost_index(frame, ppi_path=ppi_path)

    assert values.iloc[0] == 1.0
    assert pd.isna(values.iloc[1])
    assert profile.missingness_pct == pytest.approx(50.0)
