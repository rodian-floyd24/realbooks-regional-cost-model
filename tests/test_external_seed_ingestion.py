"""Offline tests for external renovation-cost seed ingestion."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path
import urllib.error

import pytest

from realbooks_cost_model.seed.external_ingestion import http
from realbooks_cost_model.seed.external_ingestion.cost_to_renovate import (
    CostToRenovateAdapter,
)
from realbooks_cost_model.seed.external_ingestion.house_remodel_cost import (
    HouseRemodelCostAdapter,
)
from realbooks_cost_model.seed.external_ingestion.models import RawEstimate
from realbooks_cost_model.seed.external_ingestion.property_blueprint import (
    PropertyBlueprintAdapter,
)
from realbooks_cost_model.seed.external_ingestion.storage import upsert_records


FIXTURES = Path(__file__).parent / "fixtures" / "external_seed"
RETRIEVED_AT = datetime(2026, 6, 20, 12, 0, tzinfo=timezone.utc)


def _fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_property_blueprint_parse_crosswalk_scope_and_leading_zero_zip(tmp_path):
    adapter = PropertyBlueprintAdapter(cache_dir=tmp_path)
    raw = adapter.parse(
        _fixture("property_blueprint.html"),
        source_url="https://example.test/property-blueprint-result",
    )
    records = adapter.validate(raw, retrieved_at=RETRIEVED_AT)

    assert len(raw) == 2
    assert adapter.stats.records_dropped == 1
    assert [record.geo_key for record in records] == ["01234", "01234"]
    assert records[0].taxonomy_category == "kitchen"
    assert records[0].quality_tier == "standard"
    assert records[0].room_or_area == "kitchen"
    assert records[0].unit == "job"
    assert records[1].taxonomy_category == "cabinets_countertops"
    assert records[1].scope_tier == "line_item"
    assert records[1].unit == "sqft"
    assert records[1].cost_component == "material"


def test_house_remodel_cost_preserves_city_and_normalizes_unit(tmp_path):
    adapter = HouseRemodelCostAdapter(cache_dir=tmp_path)
    raw = adapter.parse(
        _fixture("house_remodel_cost.html"),
        source_url="https://example.test/house-remodel-result",
    )
    record = adapter.validate(raw, retrieved_at=RETRIEVED_AT)[0]

    assert record.geo_key == "Sarasota, FL"
    assert record.geo_granularity == "city"
    assert record.taxonomy_category == "roofing"
    assert record.taxonomy_node == "roof_replacement"
    assert record.value == 6.5
    assert record.unit == "sqft"


def test_cost_to_renovate_range_becomes_low_resolution_regional_midpoint(tmp_path):
    adapter = CostToRenovateAdapter(cache_dir=tmp_path)
    raw = adapter.parse(
        _fixture("cost_to_renovate.html"),
        source_url="https://example.test/cost-to-renovate-result",
    )
    record = adapter.validate(raw, retrieved_at=RETRIEVED_AT)[0]

    assert record.geo_key == "South Atlantic"
    assert record.geo_granularity == "regional"
    assert record.scope_tier == "regional_headline"
    assert record.low_scope_resolution is True
    assert record.value == 3000.0
    assert record.taxonomy_node == "interior_painting"


def test_record_hash_identity_excludes_price_and_retrieval_time(tmp_path):
    adapter = PropertyBlueprintAdapter(cache_dir=tmp_path)
    raw = RawEstimate(
        source_url="https://example.test/result",
        raw_scope_label="Interior painting",
        raw_value="$2,000",
        raw_unit="per job",
        geo_key="34236",
        geo_granularity="zip",
        category_hint="Painting & Walls",
    )
    first = adapter.normalize(raw, retrieved_at=RETRIEVED_AT)
    changed = adapter.normalize(
        raw.model_copy(update={"raw_value": "$2,500"}),
        retrieved_at=datetime(2026, 7, 1, tzinfo=timezone.utc),
    )

    assert changed.record_hash == first.record_hash
    assert changed.value != first.value


def test_upsert_is_idempotent_and_updates_changed_price(tmp_path):
    adapter = PropertyBlueprintAdapter(cache_dir=tmp_path)
    raw = RawEstimate(
        source_url="https://example.test/result",
        raw_scope_label="Interior painting",
        raw_value="$2,000",
        geo_key="34236",
        geo_granularity="zip",
        category_hint="Painting & Walls",
    )
    first = adapter.normalize(raw, retrieved_at=RETRIEVED_AT)
    output = tmp_path / "external_seeds.csv"

    assert upsert_records(output, [first]) == (1, 0)
    assert upsert_records(output, [first]) == (0, 1)
    changed = adapter.normalize(
        raw.model_copy(update={"raw_value": "$2,500"}), retrieved_at=RETRIEVED_AT
    )
    assert upsert_records(output, [changed]) == (0, 1)

    with output.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["value"] == "2500.0"


def test_fetch_caches_raw_html_and_reparse_does_not_hit_network(tmp_path, monkeypatch):
    calls = 0

    class Headers:
        @staticmethod
        def get_content_charset():
            return "utf-8"

    class Response:
        headers = Headers()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        @staticmethod
        def read():
            return b"<html>cached</html>"

    def fake_urlopen(request, timeout):
        nonlocal calls
        calls += 1
        return Response()

    monkeypatch.setattr(http, "_wait", lambda *args, **kwargs: None)
    monkeypatch.setattr(http.urllib.request, "urlopen", fake_urlopen)
    first = http.fetch_text(
        "https://example.test/results", cache_dir=tmp_path, rate_key="test"
    )
    second = http.fetch_text(
        "https://example.test/results", cache_dir=tmp_path, rate_key="test"
    )

    assert calls == 1
    assert first.from_cache is False
    assert second.from_cache is True
    assert second.text == "<html>cached</html>"
    assert second.retrieved_at == first.retrieved_at


def test_fetch_does_not_retry_4xx(tmp_path, monkeypatch):
    calls = 0

    def reject(request, timeout):
        nonlocal calls
        calls += 1
        raise urllib.error.HTTPError(request.full_url, 403, "blocked", {}, None)

    monkeypatch.setattr(http, "_wait", lambda *args, **kwargs: None)
    monkeypatch.setattr(http.urllib.request, "urlopen", reject)
    with pytest.raises(http.FetchSkipped, match="HTTP 403"):
        http.fetch_text(
            "https://example.test/blocked",
            cache_dir=tmp_path,
            rate_key="test",
            retries=5,
        )
    assert calls == 1


def test_property_blueprint_live_model_preserves_projects_and_line_items(tmp_path):
    adapter = PropertyBlueprintAdapter(cache_dir=tmp_path)
    raw = adapter.parse(
        _fixture("property_blueprint_live_shape.html"),
        source_url="https://example.test/property-blueprint-live",
    )
    records = adapter.validate(raw, retrieved_at=RETRIEVED_AT)

    assert len(records) == 6
    assert {record.scope_tier for record in records} == {"project", "line_item"}
    electrical = next(record for record in records if record.raw_scope_label == "Electrical")
    assert electrical.taxonomy_node == "wiring_outlets_switches"
    assert electrical.room_or_area == "laundry"
    assert "source category share" in (electrical.source_context or "")


def test_house_remodel_live_ranges_are_scope_preserving_national_records(tmp_path):
    adapter = HouseRemodelCostAdapter(cache_dir=tmp_path)
    raw = adapter.parse(
        _fixture("house_remodel_cost_live_shape.html"),
        source_url="https://example.test/house-remodel-live",
    )
    records = adapter.validate(raw, retrieved_at=RETRIEVED_AT)

    assert len(records) == 2
    assert {record.geo_granularity for record in records} == {"national"}
    roof = next(record for record in records if "Roof" in record.raw_scope_label)
    assert roof.value == 6165.0
    assert roof.taxonomy_node == "roof_replacement"


def test_cost_to_renovate_live_payload_uses_state_factor_not_fake_zip(tmp_path):
    adapter = CostToRenovateAdapter(cache_dir=tmp_path, target_state="FL")
    raw = adapter.parse(
        _fixture("cost_to_renovate_live_shape.html"),
        source_url="https://example.test/cost-by-zip/",
    )
    record = adapter.validate(raw, retrieved_at=RETRIEVED_AT)[0]

    assert record.value == 9200.0
    assert record.geo_key == "FL"
    assert record.geo_granularity == "state"
    assert "0.92" in (record.source_context or "")
