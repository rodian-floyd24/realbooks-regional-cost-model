"""ZHVI as a time-aligned, capped contextual covariate (never a multiplier/target)."""
import pandas as pd
import pytest

from realbooks_cost_model.external.zhvi import attach_zhvi_covariate


def _monthly() -> pd.DataFrame:
    # 00001 is a luxury outlier (>> statewide median). 00002 *moves relative to
    # the field* over time so the time-aligned ratio is not constant. 00003/00004
    # are flat anchors that set the statewide median.
    trajectory = {
        "2023-01": {"00001": 1_000_000, "00002": 80_000, "00003": 100_000, "00004": 120_000},
        "2023-06": {"00001": 1_000_000, "00002": 110_000, "00003": 100_000, "00004": 120_000},
        "2024-01": {"00001": 1_000_000, "00002": 200_000, "00003": 100_000, "00004": 120_000},
    }
    rows = [
        {"zip_code": z, "month": m, "zhvi": v}
        for m, zips in trajectory.items()
        for z, v in zips.items()
    ]
    df = pd.DataFrame(rows)
    df["month"] = pd.to_datetime(df["month"] + "-01")
    return df


def test_covariate_respects_cap_bounds():
    df = pd.DataFrame(
        {"zip_code": ["00001", "00002"], "project_date": ["2023-06-15", "2023-06-15"]}
    )
    out = attach_zhvi_covariate(df, monthly=_monthly(), cap=(0.5, 2.5))
    assert out["zhvi_index"].min() >= 0.5
    assert out["zhvi_index"].max() <= 2.5
    # The luxury ZIP's raw ratio exceeds the cap and is flagged.
    lux = out.loc[out["zip_code"] == "00001"].iloc[0]
    assert lux["zhvi_index_raw"] > 2.5
    assert bool(lux["zhvi_index_capped"]) is True
    assert lux["zhvi_index"] == 2.5


def test_time_alignment_changes_value_by_month():
    df = pd.DataFrame(
        {"zip_code": ["00002", "00002"], "project_date": ["2023-01-10", "2024-01-10"]}
    )
    out = attach_zhvi_covariate(df, monthly=_monthly(), cap=(0.1, 5.0))
    # Same ZIP, different months -> the as-of ZHVI ratio differs.
    assert out.loc[0, "zhvi_index_raw"] != out.loc[1, "zhvi_index_raw"]


def test_unknown_zip_is_imputed_neutral():
    df = pd.DataFrame({"zip_code": ["99999"], "project_date": ["2023-06-15"]})
    out = attach_zhvi_covariate(df, monthly=_monthly())
    assert out.loc[0, "zhvi_index"] == 1.0
    assert bool(out.loc[0, "zhvi_index_imputed"]) is True


def test_cap_must_straddle_one():
    df = pd.DataFrame({"zip_code": ["00002"], "project_date": ["2023-06-15"]})
    with pytest.raises(ValueError):
        attach_zhvi_covariate(df, monthly=_monthly(), cap=(1.1, 2.0))
