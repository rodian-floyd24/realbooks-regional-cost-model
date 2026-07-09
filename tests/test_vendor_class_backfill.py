"""ADR 0011 ETL guardrails: the five conditions, mechanically."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from realbooks_cost_model.data.transaction_schema import PurchaseChannel
from realbooks_cost_model.ingestion.vendor_class_backfill import (
    apply_vendor_class_backfill,
    backfill_summary,
    classify_vendor,
    vendor_class,
)


def test_retail_chains_classify_high_confidence() -> None:
    for vid in ("vendor_lowes", "vendor_home_depot", "vendor_ace_hardware"):
        assert vendor_class(vid) is PurchaseChannel.retail_materials


def test_trade_companies_classify_as_contracted_service() -> None:
    for vid in ("vendor_untouchable_landscaping", "vendor_abc_southwest_plumbing",
                "vendor_drm_electrical", "vendor_bowersox_heating_and_air"):
        assert vendor_class(vid) is PurchaseChannel.contracted_service


def test_utilities_government_and_persons_stay_unknown() -> None:
    for vid in ("vendor_florida_power_and_light", "vendor_comcast_xfinity",
                "vendor_charlotte_county_water_service", "vendor_city_of_venice",
                "vendor_sarasota_county", "vendor_luis_orbea",
                "vendor_rogerio_carneiro_da_fonseca", "vendor_unknown", None, ""):
        assert vendor_class(vid) is PurchaseChannel.unknown, vid


def test_ambiguity_below_threshold_never_forced() -> None:
    cls, conf = classify_vendor("vendor_luis_orbea")
    assert conf < 0.9
    # even a lenient caller cannot force a class the rules did not assign
    assert vendor_class("vendor_luis_orbea", threshold=0.4) is PurchaseChannel.unknown


def _frame() -> pd.DataFrame:
    return pd.DataFrame({
        "vendor_id": ["vendor_lowes", "vendor_drm_electrical",
                      "vendor_luis_orbea", "vendor_home_depot"],
        "amount": [100.0, 200.0, 300.0, 400.0],
    })


def test_backfill_stamps_class_and_provenance() -> None:
    out = apply_vendor_class_backfill(_frame())
    assert list(out["purchase_channel"]) == [
        "retail_materials", "contracted_service", "unknown", "retail_materials"]
    assert list(out["purchase_channel_source"]) == [
        "vendor_class_backfill", "vendor_class_backfill",
        "operator_entered", "vendor_class_backfill"]  # unclassified row untouched


def test_backfill_never_overwrites_operator_answers() -> None:
    frame = _frame()
    frame["purchase_channel"] = ["contracted_service", "unknown", "unknown", "unknown"]
    frame["purchase_channel_source"] = ["operator_entered"] * 4
    out = apply_vendor_class_backfill(frame)
    # row 0: operator said contracted_service for a Lowe's row — preserved
    assert out.loc[0, "purchase_channel"] == "contracted_service"
    assert out.loc[0, "purchase_channel_source"] == "operator_entered"
    # row 1: operator left unknown -> ETL may fill
    assert out.loc[1, "purchase_channel"] == "contracted_service"
    assert out.loc[1, "purchase_channel_source"] == "vendor_class_backfill"


def test_etl_refuses_without_accepted_adr(tmp_path) -> None:
    missing = tmp_path / "no_adr.md"
    with pytest.raises(PermissionError):
        apply_vendor_class_backfill(_frame(), adr_path=missing)
    proposed = tmp_path / "proposed.md"
    proposed.write_text("- **Status:** Proposed — draft\n", encoding="utf-8")
    with pytest.raises(PermissionError):
        apply_vendor_class_backfill(_frame(), adr_path=proposed)


def test_summary_is_aggregate_only() -> None:
    out = apply_vendor_class_backfill(_frame())
    summary = backfill_summary(out)
    assert summary["rows_backfilled"] == 3
    assert summary["backfilled_by_class"] == {"retail_materials": 2, "contracted_service": 1}
    assert "vendor" not in str(summary)  # no vendor identities exported
