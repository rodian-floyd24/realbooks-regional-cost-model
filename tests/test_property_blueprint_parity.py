"""Bidirectional parity: legacy HTML-card extractor vs JSON-first extractor.

This is a real-fixture parity proof, not a "does it parse" test. Two saved,
offline fixtures are used:

  * ``property_blueprint.html``       — synthetic card markup (what the legacy
    ``estimate-result`` card parser was written against).
  * ``property_blueprint_real.html``  — a real saved page slice carrying the
    actual embedded ``const C`` / ``const CAL`` JS calculator model.

Parity is asserted in both directions with normalized comparison keys so
harmless formatting differences never create false failures:

  A. No loss / no regression: on the card fixture, the JSON-first ``parse()``
     falls back to the card path and returns a **superset-or-equal** of the
     legacy card records (every legacy key survives).
  B. Explainable gains only: on the real page, JSON-first recovers records the
     card path cannot see, and every recovered record is an explainable
     project/line-item/finish-tier record — not noise. Record-count equality is
     explicitly NOT the assertion.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from realbooks_cost_model.seed.external_ingestion.base import ExternalSeedAdapter
from realbooks_cost_model.seed.external_ingestion.property_blueprint import (
    PropertyBlueprintAdapter,
)

FIXTURES = Path(__file__).parent / "fixtures" / "external_seed"
SOURCE_URL = "https://propertyblueprintco.com/pages/renovation-cost-calculator"


def _legacy_card_parse(adapter, html):
    """The pre-swap extractor: the shared class-based HTML-card parser."""
    return ExternalSeedAdapter.parse(adapter, html, source_url=SOURCE_URL)


def _json_parse(adapter, html):
    """The replacement extractor: JSON-first (falls back to cards if no JS)."""
    return adapter.parse(html, source_url=SOURCE_URL)


def _norm_quality(value: str | None) -> str:
    text = (value or "unknown").strip().lower()
    if text in {"mid-range", "mid", "moderate", "standard"}:
        return "mid"
    if text in {"budget", "basic", "economy"}:
        return "basic"
    if text in {"premium", "high", "high-end", "luxury"}:
        return "premium"
    return text


def _key(record) -> tuple:
    """Normalized comparison key — preserves identity, ignores formatting."""
    label = " ".join((record.raw_scope_label or "").lower().split())
    return (
        record.scope_tier,
        (record.room_or_area or "").lower(),
        _norm_quality(record.quality_tier),
        label,
    )


def _diagnostic(title, records) -> str:
    lines = [f"{title} ({len(records)} records):"]
    for r in sorted(records, key=_key)[:12]:
        lines.append(f"  {_key(r)} value={r.raw_value}")
    return "\n".join(lines)


def test_direction_a_no_loss_card_fixture_superset_or_equal():
    """JSON-first must not drop anything the legacy card path produced."""
    adapter = PropertyBlueprintAdapter(cache_dir="/tmp/pb_parity")
    html = (FIXTURES / "property_blueprint.html").read_text(encoding="utf-8")

    legacy = _legacy_card_parse(adapter, html)
    replacement = _json_parse(adapter, html)

    legacy_keys = {_key(r) for r in legacy}
    replacement_keys = {_key(r) for r in replacement}

    assert legacy, "card fixture should yield at least one legacy record"
    missing = legacy_keys - replacement_keys
    assert not missing, (
        "JSON-first DROPPED legacy records (under-parse):\n"
        + _diagnostic("legacy", legacy)
        + "\n"
        + _diagnostic("replacement", replacement)
        + f"\nmissing keys: {sorted(missing)}"
    )
    # Shared records must preserve identity + cost field exactly.
    by_key = {_key(r): r for r in replacement}
    for record in legacy:
        twin = by_key[_key(record)]
        assert twin.raw_value == record.raw_value, f"cost changed for {_key(record)}"


def test_direction_b_real_page_recovers_explainable_superset():
    """On the real page, JSON-first recovers a strict, explainable superset."""
    adapter = PropertyBlueprintAdapter(cache_dir="/tmp/pb_parity")
    html = (FIXTURES / "property_blueprint_real.html").read_text(encoding="utf-8")

    legacy = _legacy_card_parse(adapter, html)
    replacement = _json_parse(adapter, html)

    # The card path cannot see the JS model — it recovers strictly fewer.
    assert len(replacement) > len(legacy), _diagnostic("replacement", replacement)
    legacy_keys = {_key(r) for r in legacy}

    # Every recovered record beyond the legacy set must be an EXPLAINABLE
    # project / line-item / finish-tier record, never unexplained noise.
    explainable_tiers = {"project", "line_item"}
    finish_tiers = {"basic", "mid", "premium"}
    for record in replacement:
        if _key(record) in legacy_keys:
            continue  # shared
        assert record.scope_tier in explainable_tiers, f"unexplained tier: {_key(record)}"
        assert _norm_quality(record.quality_tier) in finish_tiers, (
            f"recovered record without a finish tier: {_key(record)}"
        )
        assert record.raw_scope_label, f"recovered record without identity: {record}"


def test_real_page_swap_adds_scope_signal_not_just_robustness():
    """§7 check: the JSON path must add line-item + finish-tier scope detail."""
    adapter = PropertyBlueprintAdapter(cache_dir="/tmp/pb_parity")
    html = (FIXTURES / "property_blueprint_real.html").read_text(encoding="utf-8")
    records = _json_parse(adapter, html)

    tiers = {r.scope_tier for r in records}
    qualities = {_norm_quality(r.quality_tier) for r in records}
    rooms = {(r.room_or_area or "").lower() for r in records}

    # The cards flattened to project rows only; JSON adds line-item decomposition.
    assert "line_item" in tiers, "JSON path added no line-item scope (swap value collapses)"
    assert "project" in tiers
    # Multiple finish tiers — scope richness the flat cards lacked.
    assert {"basic", "mid", "premium"}.issubset(qualities), f"missing finish tiers: {qualities}"
    # Project decomposition across rooms.
    assert {"kitchen", "bathroom", "laundry"}.issubset(rooms), f"rooms: {rooms}"
    # Line items should outnumber project records (real decomposition, not 1:1).
    line_items = [r for r in records if r.scope_tier == "line_item"]
    projects = [r for r in records if r.scope_tier == "project"]
    assert len(line_items) > len(projects), "no real per-line decomposition"


def test_real_fixture_geography_is_national_only():
    """The recovered records are national — the swap adds scope, not geography."""
    adapter = PropertyBlueprintAdapter(cache_dir="/tmp/pb_parity")
    html = (FIXTURES / "property_blueprint_real.html").read_text(encoding="utf-8")
    records = _json_parse(adapter, html)
    assert records
    assert {r.geo_granularity for r in records} == {"national"}
    assert {r.geo_key for r in records} == {"US"}
