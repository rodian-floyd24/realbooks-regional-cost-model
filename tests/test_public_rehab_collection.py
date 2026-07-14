from __future__ import annotations

import csv
import urllib.error
from pathlib import Path

import pytest

from realbooks_cost_model.external.public_web import (
    blocker_reason,
    load_public_resources,
    robots_policy,
)
from realbooks_cost_model.external.remdb import normalize_machine_read_row
from realbooks_cost_model.external.source_catalog import get_candidate_sources
from realbooks_cost_model.external.source_provenance import CostRole, TrainingEligibility


REGISTRY = "data/reference/public_rehab_web_sources.csv"
NORMALIZED = Path("data/external/remdb_retrofit_benchmarks.csv")


def _remdb_row() -> list[object]:
    row: list[object] = [None] * 32
    row[0:4] = ["Air Source Heat Pump", "Centrally ducted", "Example", "2023$"]
    row[4:11] = [100, 200, 300, "Cooling Capacity", "Tons", 2, 4]
    row[11:18] = [10, 20, 30, "SEER1", "Unitless", 14, 18]
    row[18:25] = [1000, 2000, 3000, 1.2, 1.5, 100, 200]
    row[26:31] = [20, "Local wages", "1, 2", "High SS", "Publisher note"]
    return row


def test_registry_is_explicit_public_allowlist_and_never_training_truth():
    resources = load_public_resources(REGISTRY)
    assert len(resources) == 4
    assert {resource.source_id for resource in resources} == {"doe_nlr_remdb"}
    for resource in resources:
        assert resource.automation_allowed is True
        assert resource.requires_credentials is False
        assert resource.terms_status == "documented_public"
        assert resource.eligible_for_training_truth is False
        assert resource.resource_domain in resource.allowed_domains


def test_robots_404_means_no_published_rules(monkeypatch):
    def missing(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 404, "not found", {}, None)

    monkeypatch.setattr("urllib.request.urlopen", missing)
    decision = robots_policy("https://example.test/public-data", default_delay_seconds=3)
    assert decision.allowed is True
    assert decision.status == "not_published_404"
    assert decision.crawl_delay_seconds == 3


def test_robots_non_404_failure_fails_closed(monkeypatch):
    def forbidden(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 403, "forbidden", {}, None)

    monkeypatch.setattr("urllib.request.urlopen", forbidden)
    decision = robots_policy("https://example.test/public-data")
    assert decision.allowed is False
    assert decision.status == "http_403_fail_closed"


def test_robots_429_retries_then_still_fails_closed(monkeypatch):
    calls = 0

    def throttled(request, timeout):
        nonlocal calls
        calls += 1
        raise urllib.error.HTTPError(request.full_url, 429, "limited", {}, None)

    monkeypatch.setattr("urllib.request.urlopen", throttled)
    monkeypatch.setattr("time.sleep", lambda *_: None)
    decision = robots_policy("https://example.test/public-data", retries=2)
    assert calls == 3
    assert decision.allowed is False
    assert decision.status == "http_429_fail_closed"


@pytest.mark.parametrize(
    "title,body,html,expected",
    [
        ("Checking", "Verify you are human", "", "captcha_or_access_challenge"),
        ("Public data", "Download workbook", "<main>data</main>", None),
    ],
)
def test_access_challenges_are_detected_not_solved(title, body, html, expected):
    assert blocker_reason(
        url="https://example.test/data", title=title, body_text=body, html=html
    ) == expected


def test_remdb_reference_scenario_preserves_all_cost_controls_and_roles():
    record = normalize_machine_read_row(
        _remdb_row(),
        retrieved_at="2026-07-14T12:00:00Z",
        source_artifact="REMDB.xlsx",
        source_artifact_sha256="a" * 64,
    )
    assert record["metric_1_reference_value"] == 3
    assert record["metric_2_reference_value"] == 16
    assert record["reference_material_low"] == 1460
    assert record["reference_material_mid"] == 2920
    assert record["reference_material_high"] == 4380
    assert record["reference_retrofit_low"] == 2390
    assert record["reference_retrofit_mid"] == 4580
    assert record["reference_retrofit_high"] == 6770
    assert record["installation_multiplier_retrofit"] == 1.5
    assert record["installation_adder_retrofit"] == 200
    assert record["publisher_data_source_ids"] == "1, 2"
    assert record["calculated_not_observed"] is True
    assert record["eligible_for_training_truth"] is False
    assert record["eligible_for_geo_support"] is False
    assert record["cost_role"] == "benchmark_prior"


def test_remdb_catalog_role_is_benchmark_only():
    source = next(
        source for source in get_candidate_sources() if source.source_id == "doe_nlr_remdb"
    )
    assert source.cost_role == CostRole.BENCHMARK_PRIOR
    assert source.training_eligibility == TrainingEligibility.ELIGIBLE_BENCHMARK_ONLY


def test_tracked_remdb_output_uses_every_machine_read_row_and_never_truth():
    with NORMALIZED.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 133
    assert len({(row["component_name"], row["component_class"]) for row in rows}) == 133
    assert len({row["component_name"] for row in rows}) == 44
    assert {row["eligible_for_training_truth"] for row in rows} == {"False"}
    assert {row["eligible_for_geo_support"] for row in rows} == {"False"}
    assert {row["cost_role"] for row in rows} == {"benchmark_prior"}
    assert all(row["publisher_data_source_ids"] for row in rows)
    assert sum(row["reference_quantile_order_valid"] == "False" for row in rows) == 1
