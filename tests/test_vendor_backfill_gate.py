"""Phase-4 guardrails: the vendor-class backfill gate is CLOSED (verified no-op).

Operator instruction (promotion & provenance loop run, 2026-07-08/09): the
agent must not author/accept the backfill ADR and must not create or set
`enable_vendor_class_backfill`. These tests verify the path is a structural
no-op and keep it that way until a named human approval is recorded:

1. no backfill feature flag exists anywhere in src/;
2. nothing in src/ writes the `vendor_class_backfill` provenance value —
   it may appear only as vocabulary (enum / pandera literal / docstrings);
3. the canonical estimator is vendor-blind: removing vendor identifier
   columns from the transactions frame cannot change any estimate;
4. the loop status record says the gate is closed.

If a future change makes one of these fail, that is the gate OPENING — do
not weaken this test; record the named human approval first.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pandas as pd

from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location

SRC = Path("src")
STATUS_JSON = Path("outputs/loop_status/promotion_provenance.json")

# Files where the *vocabulary* may legitimately mention the value.
VOCABULARY_FILES = {
    Path("src/realbooks_cost_model/data/transaction_schema.py"),
    Path("src/realbooks_cost_model/data/modeling_contract.py"),
}


def test_no_backfill_feature_flag_exists() -> None:
    hits = [p for p in SRC.rglob("*.py") if "enable_vendor_class_backfill" in p.read_text(encoding="utf-8")]
    assert not hits, f"backfill flag appeared while the gate is closed: {hits}"


def test_nothing_writes_vendor_class_backfill() -> None:
    """The provenance value may be *named* in vocabulary files but never
    assigned/produced elsewhere in src/."""
    offenders = []
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "vendor_class_backfill" not in text:
            continue
        if path in VOCABULARY_FILES:
            continue
        # allow pure-docstring/comment mentions; flag any code usage
        tree = ast.parse(text)
        code_mentions = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and node.value == "vendor_class_backfill"
        ]
        if code_mentions:
            offenders.append((str(path), code_mentions))
    assert not offenders, f"vendor_class_backfill produced outside vocabulary: {offenders}"


def _tx_with_vendors() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"service_category": "plumbing", "sub_category": None, "amount": 100.0 + i,
             "zip_code": "34293", "source_type": "live_transaction",
             "vendor_id": f"vendor_{i % 3}", "vendor_name": f"Vendor {i % 3}"}
            for i in range(30)
        ]
    )


def _geo_reference() -> pd.DataFrame:
    return pd.DataFrame([
        {"zip_code": "34293", "county": "Sarasota", "cbsa": "North Port-Sarasota-Bradenton",
         "state": "FL", "latitude": 27.0, "longitude": -82.2},
    ])


def test_canonical_estimator_is_vendor_blind() -> None:
    tx = _tx_with_vendors()
    with_vendor = resolve_price_for_location("plumbing", "34293", tx, _geo_reference())
    without_vendor = resolve_price_for_location(
        "plumbing", "34293", tx.drop(columns=["vendor_id", "vendor_name"]), _geo_reference()
    )
    for key in ("final_estimate", "baseline_estimate", "local_estimate",
                "support_count", "credibility_weight", "selected_geo_level"):
        assert with_vendor[key] == without_vendor[key], key


def test_gate_recorded_closed_in_loop_status() -> None:
    record = json.loads(STATUS_JSON.read_text())
    phase4 = record["phases"]["phase4_backfill_gate"]
    assert phase4["status"] in {"GATE_CLOSED", "PENDING"}
    assert phase4["status"] != "BACKFILL_APPROVED", (
        "BACKFILL_APPROVED requires a named human signer recorded in an "
        "approved ADR — the agent must never write this status itself."
    )
