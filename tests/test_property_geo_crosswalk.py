"""Property geo crosswalk: coverage, valid FL ZIPs, and honest nulls."""
import os
import re

import pandas as pd
import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(__file__))
CROSSWALK = os.path.join(REPO_ROOT, "data", "reference", "property_geo_crosswalk.csv")
EXPENSE = os.path.join(REPO_ROOT, "data", "processed", "k5_expense_reports_transactions.csv")
ZILLOW = os.path.join(REPO_ROOT, "data", "external", "zillow_zhvi_fl_by_zip.csv")

ZIP5 = re.compile(r"^\d{5}$")


def _fl_zip_set() -> set[str]:
    if not os.path.exists(ZILLOW):
        return set()
    return set(pd.read_csv(ZILLOW, dtype={"zip_code": "string"})["zip_code"].astype(str))


def test_crosswalk_covers_every_expense_property():
    cw = pd.read_csv(CROSSWALK, dtype={"property_id": "string"})
    if os.path.exists(EXPENSE):
        exp = pd.read_csv(EXPENSE, dtype={"property_id": "string"})
        assert set(exp["property_id"].unique()) <= set(cw["property_id"])
    # 12 known properties, with at least the high-confidence anchors resolved.
    assert len(cw) == 12
    assert (cw["geo_confidence"] == "high").sum() >= 5


def test_resolved_rows_have_valid_5digit_fl_zip_and_county():
    cw = pd.read_csv(CROSSWALK, dtype={"zip_code": "string"})
    resolved = cw[cw["zip_code"].notna()]
    assert len(resolved) == 11
    fl = _fl_zip_set()
    for _, r in resolved.iterrows():
        z = str(r["zip_code"])
        assert ZIP5.match(z), f"{r['property_id']} has non-5-digit ZIP {z!r}"
        assert z[:2] in {"32", "33", "34"}, f"{z} is not an FL prefix"
        if fl:
            assert z in fl, f"{z} not a known FL ZIP"
        assert pd.notna(r["county"]) and r["state"] == "FL"
        assert r["geo_confidence"] in {"high", "medium"}


def test_unresolved_rows_are_null_not_guessed():
    cw = pd.read_csv(CROSSWALK, dtype={"zip_code": "string"})
    unresolved = cw[cw["geo_confidence"] == "none"]
    assert set(unresolved["property_id"]) == {"sarasota"}
    assert unresolved["zip_code"].isna().all()
    assert unresolved["county"].isna().all()


@pytest.mark.skipif(not os.path.exists(EXPENSE), reason="expense transactions not generated")
def test_enriched_transactions_have_zips_for_resolved_and_preserve_amounts():
    exp = pd.read_csv(EXPENSE, dtype={"zip_code": "string", "property_id": "string"})
    # Amount total unchanged by enrichment.
    assert round(exp["amount"].sum(), 2) == 18525.16
    fl = _fl_zip_set()
    with_zip = exp[exp["zip_code"].notna()]
    assert len(with_zip) == 84
    for z in with_zip["zip_code"].astype(str).unique():
        assert ZIP5.match(z) and (not fl or z in fl)
    # Resolved rows now region-assign by ZIP, not just state.
    assert (with_zip["geo_basis"] == "k5_property_crosswalk").all()
    # The remaining ambiguous property stays null (no fabrication).
    assert exp.loc[exp["property_id"] == "sarasota", "zip_code"].isna().all()
