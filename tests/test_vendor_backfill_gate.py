"""Vendor-class backfill gate guardrails (ADR 0011 enforcement).

History: the gate was CLOSED as a verified structural no-op
(promotion & provenance loop, 2026-07-08/09). On 2026-07-09 ADR 0011 was
**Accepted** — Outcome A, allow-under-strict-conditions — and this
test was amended in the SAME change (ADR 0011 condition 5). The amended
enforcement:

1. no backfill feature flag exists anywhere in src/ (the recording
   mechanism is the ADR status + this test, never a flag);
2. exactly ONE producer of `vendor_class_backfill` provenance is permitted:
   `ingestion/vendor_class_backfill.py` (ADR 0011 condition 3) — any other
   producer still fails this test;
3. the canonical estimator remains vendor-blind (ADR 0011 condition 1);
4. the producer allowance is valid only while ADR 0011's status is
   Accepted — if the ADR is ever reverted, the allowance dies with it.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pandas as pd

from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location

SRC = Path("src")
STATUS_JSON = Path("outputs/loop_status/promotion_provenance.json")

BACKFILL_VALUE = "vendor_class_backfill"
SOURCE_FIELD = "purchase_channel_source"

# ADR 0011 condition 3: the reviewed ETL module and nothing else.
ADR_0011 = Path("docs/adr/0011-historical-vendor-class-backfill-governance.md")
ALLOWED_PRODUCER = Path("src/realbooks_cost_model/ingestion/vendor_class_backfill.py")


def test_no_backfill_feature_flag_exists() -> None:
    hits = [p for p in SRC.rglob("*.py") if "enable_vendor_class_backfill" in p.read_text(encoding="utf-8")]
    assert not hits, f"backfill flag appeared while the gate is closed: {hits}"


def _produces_backfill(tree: ast.AST) -> list[int]:
    """Line numbers where code ASSIGNS the backfill value to
    purchase_channel_source — i.e., produces backfilled provenance. Naming
    the value (enum vocabulary, pandera isin lists, stratum constants used
    to READ it, count-of-zero report keys) is allowed; producing it is not."""
    hits: list[int] = []
    for node in ast.walk(tree):
        # purchase_channel_source = "vendor_class_backfill" / obj.purchase_channel_source = ...
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            value = node.value
            names = []
            for t in targets:
                if isinstance(t, ast.Name):
                    names.append(t.id)
                elif isinstance(t, ast.Attribute):
                    names.append(t.attr)
                elif isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant):
                    names.append(str(t.slice.value))
            if (
                any(SOURCE_FIELD == n for n in names)
                and isinstance(value, ast.Constant)
                and value.value == BACKFILL_VALUE
            ):
                hits.append(node.lineno)
        # fn(purchase_channel_source="vendor_class_backfill")
        if isinstance(node, ast.keyword) and node.arg == SOURCE_FIELD:
            if isinstance(node.value, ast.Constant) and node.value.value == BACKFILL_VALUE:
                hits.append(node.value.lineno)
        # {"purchase_channel_source": "vendor_class_backfill"}
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if (
                    isinstance(k, ast.Constant) and k.value == SOURCE_FIELD
                    and isinstance(v, ast.Constant) and v.value == BACKFILL_VALUE
                ):
                    hits.append(v.lineno)
    return hits


def test_only_the_adr_0011_etl_produces_backfill() -> None:
    """Exactly one producer of backfilled provenance is permitted — the
    ADR-0011-reviewed ETL module. Any other producer fails. The enum member
    definition in transaction_schema.py is the single vocabulary anchor."""
    offenders = []
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if BACKFILL_VALUE not in text:
            continue
        if path == ALLOWED_PRODUCER:
            continue  # ADR 0011 condition 3: the one reviewed producer
        hits = _produces_backfill(ast.parse(text))
        if path.name == "transaction_schema.py":
            # the enum member `vendor_class_backfill = "vendor_class_backfill"`
            # is vocabulary, not production; nothing else is allowed even there
            hits = [h for h in hits if "PurchaseChannelSource" not in text.splitlines()[h - 1]]
        if hits:
            offenders.append((str(path), hits))
    assert not offenders, f"backfilled provenance produced outside the ADR 0011 ETL: {offenders}"


def test_producer_allowance_requires_accepted_adr() -> None:
    """The ALLOWED_PRODUCER exemption above is valid only while ADR 0011 is
    Accepted. If the ADR is reverted or removed, this test fails and the
    exemption must be deleted in the same change."""
    assert ADR_0011.exists(), "ADR 0011 missing but its producer allowance is live"
    status = [
        line
        for line in ADR_0011.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("- **Status:**")
    ][0]
    assert "Accepted" in status, (
        "ADR 0011 is not Accepted; remove the ALLOWED_PRODUCER exemption and "
        "the ETL module, or restore the accepted status via a reviewed change."
    )
    assert ALLOWED_PRODUCER.exists()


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
