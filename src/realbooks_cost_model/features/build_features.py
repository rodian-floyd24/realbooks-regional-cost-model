import pandas as pd

from realbooks_cost_model.regions.static_regions import assign_static_region


def basic_cleaning(df: pd.DataFrame) -> pd.DataFrame:
    """
    Apply first-pass cleaning rules for rehab-cost modeling.

    This function is intentionally conservative:
    - drops missing amounts
    - removes negative amounts
    - standardizes category-like text fields
    """
    df = df.copy()

    if "amount" not in df.columns:
        raise ValueError("Input dataframe must contain an 'amount' column.")

    df = df[df["amount"].notna()]
    df = df[df["amount"] >= 0]

    for col in ["category", "subcategory", "vendor", "state", "county", "metro_area"]:
        if col in df.columns:
            present = df[col].notna()
            df.loc[present, col] = df.loc[present, col].astype(str).str.strip()

    if "category" in df.columns:
        df["category"] = df["category"].str.lower()

    if "subcategory" in df.columns:
        df["subcategory"] = df["subcategory"].str.lower()

    return df


def add_region_id(df: pd.DataFrame) -> pd.DataFrame:
    """Add a static region_id column to the transaction dataframe."""
    df = df.copy()

    required = {"state"}
    missing = required.difference(df.columns)

    if missing:
        raise ValueError(f"Missing required columns for region assignment: {missing}")

    df["region_id"] = df.apply(
        lambda row: assign_static_region(
            state=row.get("state", ""),
            county=row.get("county"),
            zip_code=row.get("zip_code"),
            metro_area=row.get("metro_area"),
        ),
        axis=1,
    )

    return df
