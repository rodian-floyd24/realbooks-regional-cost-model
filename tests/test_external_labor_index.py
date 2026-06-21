"""Category-mapped labor index: per-category (not universal) and imputation-safe."""
import pandas as pd

from realbooks_cost_model.external.labor_index import (
    NEUTRAL_INDEX,
    attach_labor_index,
    build_category_labor_index,
)


def _oews() -> pd.DataFrame:
    # Two metros; plumbers cheaper in metro B, painters pricier in metro B.
    return pd.DataFrame(
        [
            {"soc_code": "47-2152", "metro": "Metro A", "annual_mean_wage": 60000},
            {"soc_code": "47-2152", "metro": "Metro B", "annual_mean_wage": 50000},
            {"soc_code": "47-2141", "metro": "Metro A", "annual_mean_wage": 40000},
            {"soc_code": "47-2141", "metro": "Metro B", "annual_mean_wage": 50000},
        ]
    )


def _crosswalk() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"item_category": "plumbing_repair", "soc_code": "47-2152", "weight": 1.0},
            {"item_category": "painting", "soc_code": "47-2141", "weight": 1.0},
        ]
    )


def test_index_is_per_category_not_universal():
    idx = build_category_labor_index(_oews(), _crosswalk())
    a = idx[idx["metro"] == "Metro A"].set_index("item_category")["labor_index"]
    # Same metro, different categories => different indices (no single multiplier).
    assert a["plumbing_repair"] != a["painting"]
    assert a["plumbing_repair"] > 1.0  # plumbers pricier than avg in Metro A
    assert a["painting"] < 1.0         # painters cheaper than avg in Metro A


def test_index_centered_near_one_per_category():
    idx = build_category_labor_index(_oews(), _crosswalk())
    means = idx.groupby("item_category")["labor_index"].mean()
    assert means.round(4).eq(1.0).all()


def test_attach_imputes_neutral_for_unknown_zip():
    df = pd.DataFrame(
        {"item_category": ["plumbing_repair", "painting"], "zip_code": ["11111", "22222"]}
    )
    idx = build_category_labor_index(_oews(), _crosswalk())
    out = attach_labor_index(
        df,
        index_table=idx,
        zip_to_metro={"11111": "Metro A", "22222": "Unknown Metro"},
    )
    # ZIP in a known metro -> real index; ZIP in a metro with no wage -> neutral + flag.
    assert out.loc[0, "bls_labor_index"] != NEUTRAL_INDEX
    assert out.loc[0, "bls_labor_index_imputed"] is False or out.loc[0, "bls_labor_index_imputed"] == False
    assert out.loc[1, "bls_labor_index"] == NEUTRAL_INDEX
    assert bool(out.loc[1, "bls_labor_index_imputed"]) is True
