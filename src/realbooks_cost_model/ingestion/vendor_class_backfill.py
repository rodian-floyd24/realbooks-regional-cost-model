"""Vendor-class backfill ETL — the ONE producer permitted by ADR 0011.

ADR 0011 (Accepted, Raymond, 2026-07-09) allows historical vendor-class
backfill of ``purchase_channel`` as a temporary bridge, under five binding
conditions. This module implements them:

1. **Estimator firewall.** The vendor→class map lives here and only here.
   Vendor identity never enters an estimator feature frame (the resolver is
   separately proven vendor-blind).
2. **Coarse class only; ambiguity → unknown.** Rules below a stated
   confidence threshold yield ``unknown`` — never a forced class. Utility
   bills, government fees, and individual persons are ``unknown`` by rule:
   the vocabulary does not fit them.
3. **Mandatory provenance.** Every row this ETL classifies carries
   ``purchase_channel_source="vendor_class_backfill"``. The AST guard in
   ``tests/test_vendor_backfill_gate.py`` permits exactly this module.
4. **Temporary-bridge semantics.** Once ``operator_entered`` rows reach
   >= 25 per class, the provenance split is re-run; median divergence > 15%
   down-weights or drops backfilled rows (``evaluation/provenance_split.py``).
5. **Named approval.** ``apply_vendor_class_backfill`` refuses to run unless
   ADR 0011's status line reads Accepted — governance is checked at runtime,
   not assumed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from realbooks_cost_model.data.transaction_schema import (
    PurchaseChannel,
    PurchaseChannelSource,
)

ADR_PATH = Path("docs/adr/0011-historical-vendor-class-backfill-governance.md")
CONFIDENCE_THRESHOLD = 0.90

# Exact-match retail building-supply / general-retail chains (pseudonymized ids).
_RETAIL_EXACT = frozenset({
    "vendor_lowes", "vendor_lowe_s", "vendor_home_depot", "vendor_ace_hardware",
    "vendor_floor_and_decor", "vendor_amazon", "vendor_harbor_freight",
    "vendor_walmart", "vendor_target", "vendor_costco", "vendor_sams_club",
})
_RETAIL_CONFIDENCE = 0.95

# Utility / government tokens: bills and fees, not rehab purchases — the
# purchase_channel vocabulary does not fit them, so they are `unknown` BY RULE
# (checked before service tokens: "water_service" must not read as a service).
_UTILITY_TOKENS = ("power", "light", "water", "xfinity", "comcast", "utility",
                   "county", "city_of", "waste", "gas_co")

# Trade/service tokens in a company-style vendor name.
_SERVICE_TOKENS = ("landscaping", "plumbing", "electrical", "heating", "hvac",
                   "roofing", "contracting", "construction", "pool", "pest",
                   "bugs", "painting", "remodeling", "handyman", "services")
_SERVICE_CONFIDENCE = 0.90

_TOKEN_SPLIT = re.compile(r"[^a-z0-9]+")


def classify_vendor(vendor_id: object) -> tuple[PurchaseChannel, float]:
    """Rule-based coarse class + confidence for one pseudonymized vendor id."""
    vid = str(vendor_id).strip().lower() if vendor_id is not None else ""
    if not vid or vid == "vendor_unknown":
        return PurchaseChannel.unknown, 0.0
    if vid in _RETAIL_EXACT:
        return PurchaseChannel.retail_materials, _RETAIL_CONFIDENCE
    if any(tok in vid for tok in _UTILITY_TOKENS):
        return PurchaseChannel.unknown, 0.95  # confidently NOT in-vocabulary
    tokens = set(_TOKEN_SPLIT.split(vid))
    if any(tok in tokens for tok in _SERVICE_TOKENS):
        return PurchaseChannel.contracted_service, _SERVICE_CONFIDENCE
    # individual persons / unrecognized companies: below threshold by design
    return PurchaseChannel.unknown, 0.5


def vendor_class(vendor_id: object, threshold: float = CONFIDENCE_THRESHOLD) -> PurchaseChannel:
    """ADR 0011 condition 2: below-threshold classifications are unknown."""
    cls, confidence = classify_vendor(vendor_id)
    return cls if confidence >= threshold else PurchaseChannel.unknown


def _assert_adr_accepted(adr_path: Path = ADR_PATH) -> None:
    """ADR 0011 condition 5, enforced at runtime: no acceptance, no ETL."""
    if not adr_path.exists():
        raise PermissionError(f"ADR 0011 not found at {adr_path}; backfill is not authorized.")
    status_lines = [
        line
        for line in adr_path.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("- **Status:**")
    ]
    if not status_lines or "Accepted" not in status_lines[0]:
        raise PermissionError(
            "ADR 0011 status is not Accepted; vendor-class backfill is not authorized."
        )


def apply_vendor_class_backfill(
    df: pd.DataFrame,
    vendor_col: str = "vendor_id",
    threshold: float = CONFIDENCE_THRESHOLD,
    adr_path: Path = ADR_PATH,
) -> pd.DataFrame:
    """Return a copy with backfilled ``purchase_channel`` (+ provenance).

    Only rows that (a) have no operator-entered non-unknown value already and
    (b) classify at or above ``threshold`` are stamped — and those rows carry
    ``purchase_channel_source="vendor_class_backfill"``. Everything else is
    untouched: no forced classes, no overwritten operator answers.
    """
    _assert_adr_accepted(adr_path)
    out = df.copy()
    if "purchase_channel" not in out.columns:
        out["purchase_channel"] = PurchaseChannel.unknown.value
    if "purchase_channel_source" not in out.columns:
        out["purchase_channel_source"] = PurchaseChannelSource.operator_entered.value

    operator_answered = (
        (out["purchase_channel_source"] == PurchaseChannelSource.operator_entered.value)
        & (out["purchase_channel"] != PurchaseChannel.unknown.value)
    )
    # Work in plain value-strings inside the frame: pandas versions differ in
    # whether str-Enum instances survive Series construction (newer pandas
    # coerces them to str, which broke `.value` access in CI).
    classes = out[vendor_col].map(lambda v: vendor_class(v, threshold).value)
    classified = classes != PurchaseChannel.unknown.value
    to_fill = classified & ~operator_answered

    out.loc[to_fill, "purchase_channel"] = classes[to_fill]
    out.loc[to_fill, "purchase_channel_source"] = PurchaseChannelSource.vendor_class_backfill.value
    return out


def backfill_summary(df: pd.DataFrame) -> dict[str, object]:
    """Aggregate-only summary (no vendor identities exported)."""
    backfilled = df[df["purchase_channel_source"] == PurchaseChannelSource.vendor_class_backfill.value]
    return {
        "rows_total": int(len(df)),
        "rows_backfilled": int(len(backfilled)),
        "rows_unknown_after_backfill": int((df["purchase_channel"] == "unknown").sum()),
        "backfilled_by_class": {str(k): int(v) for k, v in
                                backfilled["purchase_channel"].value_counts().items()},
        "confidence_threshold": CONFIDENCE_THRESHOLD,
    }
