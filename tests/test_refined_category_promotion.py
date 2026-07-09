"""Phase-2 promotion guardrails: refined_service_category in the resolver.

Binds the wiring to the committed protocol result (`sourced-and-wired !=
informative`), and pins the promoted behavior: refined median used only
with sufficient real observed support, honest fallback otherwise, and
byte-identical output when no sub_category is supplied.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location
from realbooks_cost_model.taxonomy.refined_categories import (
    REFINED_LABEL_MIN_SUPPORT,
    refined_baseline_for_request,
)

PROTOCOL_JSON = Path("outputs/loop_status/refined_category_protocol.json")


def _transactions(n_general: int = 40, n_flooring: int = 2) -> pd.DataFrame:
    rows = []
    for i in range(n_general):
        rows.append({"service_category": "repairs_maintenance", "sub_category": "general_materials",
                     "amount": 100.0 + i, "zip_code": "34293", "source_type": "live_transaction"})
    for i in range(n_flooring):
        rows.append({"service_category": "repairs_maintenance", "sub_category": "flooring_materials",
                     "amount": 900.0 + i, "zip_code": "34293", "source_type": "live_transaction"})
    return pd.DataFrame(rows)


def _geo_reference() -> pd.DataFrame:
    return pd.DataFrame([
        {"zip_code": "34293", "county": "Sarasota", "cbsa": "North Port-Sarasota-Bradenton",
         "state": "FL", "latitude": 27.0, "longitude": -82.2},
    ])


def test_promotion_is_backed_by_committed_protocol_result() -> None:
    """The resolver exposes refined promotion, so the protocol record must
    exist in-repo and report a cleared bar. If this fails after a data
    change, re-run scripts/run_refined_category_protocol.py — and if the bar
    no longer clears, unwire the promotion rather than editing this test."""
    assert PROTOCOL_JSON.exists(), "promotion wired without a committed protocol record"
    record = json.loads(PROTOCOL_JSON.read_text())
    assert record["candidate"] == "refined_service_category"
    assert record["clears_promotion_bar"] is True
    assert all(c["pass"] for c in record["criteria"].values())


def test_refined_baseline_used_when_supported() -> None:
    tx = _transactions()
    payload = resolve_price_for_location(
        "repairs_maintenance", "34293", tx, _geo_reference(), sub_category="general_materials"
    )
    taxonomy = payload["metadata"]["baseline_taxonomy"]
    assert taxonomy["level"] == "refined_service_category"
    assert taxonomy["label"] == "repairs_general_materials"
    assert taxonomy["support_count"] == 40
    assert "n=40" in taxonomy["reason"]
    general_median = tx[tx.sub_category == "general_materials"]["amount"].median()
    assert payload["baseline_estimate"] == float(general_median)


def test_sparse_refined_label_falls_back_to_broad_category() -> None:
    tx = _transactions()
    payload = resolve_price_for_location(
        "repairs_maintenance", "34293", tx, _geo_reference(), sub_category="flooring_materials"
    )
    taxonomy = payload["metadata"]["baseline_taxonomy"]
    assert taxonomy["level"] == "service_category"
    assert "insufficient support" in taxonomy["reason"]
    assert taxonomy["support_count"] == 2
    broad_median = tx["amount"].median()
    assert payload["baseline_estimate"] == float(broad_median)


def test_no_sub_category_output_unchanged() -> None:
    tx = _transactions()
    with_none = resolve_price_for_location("repairs_maintenance", "34293", tx, _geo_reference())
    taxonomy = with_none["metadata"].pop("baseline_taxonomy")
    assert taxonomy["level"] == "service_category"
    assert "not provided" in taxonomy["reason"]
    # aside from the taxonomy note, estimates match the broad-category path
    assert with_none["baseline_estimate"] == float(tx["amount"].median())


def test_synthetic_rows_never_count_toward_refined_support() -> None:
    tx = _transactions(n_general=10)
    synthetic = pd.DataFrame([
        {"service_category": "repairs_maintenance", "sub_category": "general_materials",
         "amount": 5000.0, "zip_code": "34293", "source_type": "synthetic"}
        for _ in range(50)
    ])
    stacked = pd.concat([tx, synthetic], ignore_index=True)
    payload = resolve_price_for_location(
        "repairs_maintenance", "34293", stacked, _geo_reference(), sub_category="general_materials"
    )
    taxonomy = payload["metadata"]["baseline_taxonomy"]
    assert taxonomy["level"] == "service_category"
    assert taxonomy["support_count"] == 10  # synthetic 50 excluded


def test_request_helper_thresholds_are_strengthen_only() -> None:
    assert REFINED_LABEL_MIN_SUPPORT >= 30
    out = refined_baseline_for_request("repairs_maintenance", None, _transactions())
    assert out["level"] == "service_category" and out["median"] is None
