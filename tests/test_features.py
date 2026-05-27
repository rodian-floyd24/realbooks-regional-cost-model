import pandas as pd

from realbooks_cost_model.features.build_features import add_region_id, basic_cleaning


def test_basic_cleaning_drops_missing_and_negative_amounts():
    df = pd.DataFrame(
        [
            {"amount": 100, "category": " Paint "},
            {"amount": None, "category": "Flooring"},
            {"amount": -25, "category": "Plumbing"},
        ]
    )

    cleaned = basic_cleaning(df)

    assert len(cleaned) == 1
    assert cleaned.iloc[0]["amount"] == 100
    assert cleaned.iloc[0]["category"] == "paint"


def test_basic_cleaning_preserves_missing_optional_text_values():
    df = pd.DataFrame(
        [
            {
                "amount": 100,
                "category": "Paint",
                "subcategory": None,
                "vendor": None,
            }
        ]
    )

    cleaned = basic_cleaning(df)

    assert pd.isna(cleaned.iloc[0]["subcategory"])
    assert pd.isna(cleaned.iloc[0]["vendor"])


def test_add_region_id_uses_static_region_strategy():
    df = pd.DataFrame(
        [
            {
                "amount": 100,
                "category": "paint",
                "state": "FL",
                "county": "Manatee",
                "zip_code": "34205",
            }
        ]
    )

    with_region = add_region_id(df)

    assert with_region.iloc[0]["region_id"] == "FL_ZIP_34205"
