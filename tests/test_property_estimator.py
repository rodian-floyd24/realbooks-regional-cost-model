from __future__ import annotations

import csv
import io
import json
import sqlite3
from datetime import datetime, timezone

import pandas as pd
import pytest
from realbooks_cost_model.governance.median_artifact import VerifiedMedianArtifact

from realbooks_cost_model.pricing.construction_taxonomy import build_median_price_table
from realbooks_cost_model.pricing.property_estimator import (
    InspectionCompleteness,
    PhotoReference,
    PropertyComparison,
    PropertyEstimate,
    PropertyEstimateInput,
    PropertyEstimateStore,
    QuickEstimateAnswers,
    ScopeAmountComparison,
    ScopeLineInput,
    UnderwritingInput,
    add_scope,
    build_quick_scope_basket,
    calculate_property_estimate,
    calculate_underwriting,
    duplicate_scope,
    edit_scope,
    property_estimate_csv,
    remove_scope,
    reorder_scope,
)
from realbooks_cost_model.pricing.scope_catalog import load_scope_catalog
from realbooks_cost_model.pricing.property_exports import write_property_estimate_pdf


def _median_table() -> VerifiedMedianArtifact:
    rows = []
    examples = {
        "kitchen__full_replacement": ("kitchen__full_replacement__unspecified", "full_replacement", [7000, 8000, 9000]),
        "bathroom__vanity_toilet_mirror_light": ("bathroom__vanity_toilet_mirror_light__unspecified", "new_installation", [2500, 3000, 3500]),
        "flooring__luxury_vinyl_plank": ("luxury_vinyl_plank", "new_installation", [3, 4, 5]),
        "paint__ceilings_walls_doors_trim": ("paint", "maintenance", [3, 4, 5]),
        "mechanical__furnace_and_ac": ("hvac_equipment", "new_installation", [6000, 7000, 8000]),
        "exterior__roof_tear_off": ("roofing", "full_replacement", [4, 5, 6]),
    }
    for scope_id, (subcategory, job_type, costs) in examples.items():
        for cost in costs:
            rows.append(
                {
                    "scope_id": scope_id,
                    "construction_subcategory": subcategory,
                    "job_type": job_type,
                    "normalized_unit_cost": cost,
                    "source_role": "observed_transaction",
                    "mapping_confidence": 1.0,
                }
            )
    return VerifiedMedianArtifact(
        frame=build_median_price_table(pd.DataFrame(rows)),
        artifact_version="test-median-artifact",
        artifact_sha256="0" * 64,
    )


def _example_lines() -> list[ScopeLineInput]:
    return [
        ScopeLineInput(scope_id="kitchen__full_replacement", construction_subcategory="kitchen__full_replacement__unspecified", construction_confirmed=True, job_type="full_replacement", quantity=1, unit="job"),
        ScopeLineInput(scope_id="bathroom__vanity_toilet_mirror_light", construction_subcategory="bathroom__vanity_toilet_mirror_light__unspecified", construction_confirmed=True, job_type="new_installation", quantity=2, unit="job"),
        ScopeLineInput(scope_id="flooring__luxury_vinyl_plank", construction_subcategory="luxury_vinyl_plank", construction_confirmed=True, job_type="new_installation", quantity=1400, unit="sqft"),
        ScopeLineInput(scope_id="paint__ceilings_walls_doors_trim", construction_subcategory="paint", construction_confirmed=True, job_type="maintenance", quantity=1850, unit="sqft"),
        ScopeLineInput(scope_id="mechanical__furnace_and_ac", construction_subcategory="hvac_equipment", construction_confirmed=True, job_type="new_installation", quantity=1, unit="job"),
        ScopeLineInput(scope_id="exterior__roof_tear_off", construction_subcategory="roofing", construction_confirmed=True, job_type="full_replacement", quantity=1800, unit="sqft"),
    ]


def test_property_estimator_blocks_zip_state_conflict_before_pricing() -> None:
    with pytest.raises(ValueError, match="state_conflict"):
        _estimate(property_zip="34293", state="CA")


def _estimate(**updates):
    payload = {
        "name": "Florida fixture",
        "property_zip": "034293",
        "state": "FL",
        "property_square_feet": 1850,
        "property_year_built": 1980,
        "inspection_completeness": InspectionCompleteness.complete,
        "selected_contingency_rate": 0.15,
        "scope_lines": _example_lines(),
    }
    payload.update(updates)
    return calculate_property_estimate(
        PropertyEstimateInput(**payload),
        catalog=load_scope_catalog(),
        median_price_table=_median_table(),
        now=datetime(2026, 8, 1, tzinfo=timezone.utc),
    )


def test_multiscope_fixture_aggregates_and_square_feet_is_diagnostic_only() -> None:
    estimate = _estimate()
    expected_before = 8000 + 2 * 3000 + 1400 * 4 + 1850 * 4 + 7000 + 1800 * 5
    assert estimate.scope_count == 6
    assert estimate.total_before_contingency == expected_before
    assert estimate.contingency_dollars == pytest.approx(expected_before * 0.15)
    assert estimate.final_planning_allowance == pytest.approx(expected_before * 1.15)
    assert sum(item.final for item in estimate.category_subtotals) == pytest.approx(estimate.final_planning_allowance)
    assert estimate.planning_low == pytest.approx((7200 + 5200 + 4480 + 5920 + 6200 + 7560) * 1.15)
    assert estimate.planning_high == pytest.approx((8800 + 6800 + 6720 + 8880 + 7800 + 10440) * 1.15)
    assert estimate.range_complete
    assert estimate.cost_per_property_square_foot == pytest.approx(estimate.final_planning_allowance / 1850)

    larger_house = _estimate(property_square_feet=3700)
    no_house_size = _estimate(property_square_feet=None)
    assert larger_house.final_planning_allowance == estimate.final_planning_allowance
    assert larger_house.cost_per_property_square_foot == pytest.approx(estimate.cost_per_property_square_foot / 2)
    assert no_house_size.cost_per_property_square_foot is None


def test_duplicate_edit_remove_reorder_and_override_are_separate() -> None:
    lines = _example_lines()[:1]
    lines = add_scope(lines, lines[0].model_copy(update={"line_id": "second"}))
    assert len(lines) == 2
    lines = duplicate_scope(lines, lines[0].line_id)
    assert len(lines) == 3 and len({line.line_id for line in lines}) == 3
    target = lines[1].line_id
    lines = edit_scope(lines, target, quantity=2, manual_override_amount=10000, manual_override_reason="underwriting decision")
    lines = reorder_scope(lines, target, 0)
    assert lines[0].line_id == target and lines[0].quantity == 2
    lines = remove_scope(lines, "second")
    estimate = _estimate(scope_lines=lines, property_square_feet=None)
    overridden = estimate.scope_lines[0]
    assert overridden.resolved_median_allowance == 16000
    assert overridden.manual_override_amount == 10000
    assert overridden.effective_scope_allowance == 10000
    assert overridden.manual_override is not None
    assert overridden.manual_override.original_resolved_amount == 16000


def test_row_contingency_overrides_project_once() -> None:
    lines = _example_lines()[:2]
    lines[0] = lines[0].model_copy(update={"contingency_rate_override": 0.10})
    estimate = _estimate(scope_lines=lines, selected_contingency_rate=0.20)
    assert estimate.scope_lines[0].contingency_amount == 800
    assert estimate.scope_lines[1].contingency_amount == 1200
    assert estimate.contingency_dollars == 2000


def test_hierarchy_unknowns_and_missing_artifact_fallback_are_truthful() -> None:
    catalog = load_scope_catalog()
    table = _median_table()
    exact = _estimate(scope_lines=_example_lines()[:1]).scope_lines[0]
    assert exact.selected_hierarchy_level == "exact_scope_subcategory_job"

    missing_job = _example_lines()[0].model_copy(update={"job_type": None})
    result = calculate_property_estimate(
        PropertyEstimateInput(scope_lines=[missing_job], inspection_completeness="complete"),
        catalog=catalog,
        median_price_table=table,
    ).scope_lines[0]
    assert result.selected_hierarchy_level == "scope_subcategory"

    unconfirmed = _example_lines()[0].model_copy(update={"construction_confirmed": False})
    result = calculate_property_estimate(
        PropertyEstimateInput(scope_lines=[unconfirmed], inspection_completeness="complete"),
        catalog=catalog,
        median_price_table=table,
    ).scope_lines[0]
    assert result.selected_hierarchy_level == "scope"
    assert "unconfirmed" in " ".join(result.warnings).lower()

    fallback = calculate_property_estimate(
        PropertyEstimateInput(scope_lines=[unconfirmed], inspection_completeness="complete"),
        catalog=catalog,
        median_price_table=None,
    ).scope_lines[0]
    assert fallback.selected_hierarchy_level == "static_catalog_prior"
    assert fallback.evidence.evidence_role.value == "catalog_only"

    with pytest.raises(ValueError, match="SHA-verified"):
        calculate_property_estimate(
            PropertyEstimateInput(scope_lines=[unconfirmed], inspection_completeness="complete"),
            catalog=catalog,
            median_price_table=pd.DataFrame({"scope_id": [unconfirmed.scope_id]}),  # type: ignore[arg-type]
        )


def test_geography_suggests_but_zip_never_confirms_or_changes_price() -> None:
    line = _example_lines()[0].model_copy(update={"construction_confirmed": False})
    first = _estimate(scope_lines=[line], property_zip="34293")
    second = _estimate(scope_lines=[line], property_zip="33101")
    assert first.scope_lines[0].construction_confirmed is False
    assert second.scope_lines[0].construction_confirmed is False
    assert first.scope_lines[0].selected_hierarchy_level == "scope"
    assert first.final_planning_allowance == second.final_planning_allowance
    assert first.scope_lines[0].applicable_region_factor == 1.0
    with pytest.raises(ValueError, match="approved_broad_region"):
        ScopeLineInput(
            scope_id="kitchen__full_replacement", quantity=1, unit="job",
            applicable_region_factor=1.1,
        )
    approved = ScopeLineInput(
        scope_id="kitchen__full_replacement", quantity=1, unit="job",
        applicable_region_factor=1.1,
        region_factor_provenance="approved_broad_region:decision-001",
    )
    assert approved.applicable_region_factor == 1.1


def test_contingency_suggestion_policy_is_versioned_and_explained() -> None:
    cosmetic = _estimate(
        property_year_built=2020,
        inspection_completeness="complete",
        selected_contingency_rate=None,
        scope_lines=[_example_lines()[3]],
    )
    assert cosmetic.contingency_policy.suggested_rate == 0.10
    old = _estimate(selected_contingency_rate=None, property_year_built=1950)
    assert old.contingency_policy.suggested_rate == 0.20
    assert old.contingency_policy.suggested_reason


def test_quick_mode_builds_controlled_editable_fixture_rows() -> None:
    lines = build_quick_scope_basket(
        QuickEstimateAnswers(
            kitchen_action="full_replacement",
            bathrooms_to_remodel=2,
            flooring_type="lvp",
            flooring_quantity=1400,
            paint_quantity=1850,
            roof_action="replace",
            roof_quantity=1800,
            hvac_action="replace",
        )
    )
    assert [line.scope_id for line in lines] == [
        "kitchen__full_replacement",
        "bathroom__vanity_toilet_mirror_light",
        "flooring__luxury_vinyl_plank",
        "paint__ceilings_walls_doors_trim",
        "mechanical__furnace_and_ac",
        "exterior__roof_tear_off",
    ]
    assert len({line.line_id for line in lines}) == 6


def test_quick_mode_distinguishes_fixture_refresh_from_full_bath() -> None:
    fixture_only = build_quick_scope_basket(
        QuickEstimateAnswers(bathrooms_to_remodel=1, bathroom_action="fixtures_only")
    )
    full = build_quick_scope_basket(
        QuickEstimateAnswers(bathrooms_to_remodel=1, bathroom_action="full_replacement")
    )

    assert fixture_only[0].scope_id == "bathroom__vanity_toilet_mirror_light"
    assert full[0].scope_id == "bathroom__full_replacement"


def test_finish_adjustment_changes_material_share_only_and_standard_is_identity() -> None:
    line = ScopeLineInput(
        scope_id="kitchen__full_replacement", quantity=1, unit="job"
    )
    catalog = load_scope_catalog()

    def result(finish_level: str):
        return calculate_property_estimate(
            PropertyEstimateInput(
                property_zip="34293",
                state="FL",
                finish_level=finish_level,
                selected_contingency_rate=0,
                scope_lines=[line],
            ),
            catalog=catalog,
        ).scope_lines[0]

    economy = result("economy")
    standard = result("standard")
    premium = result("premium")

    assert standard.finish_factor == 1.0
    assert standard.resolved_median_allowance == standard.base_scope_allowance
    assert economy.finish_factor == pytest.approx(0.45 + 0.55 * 0.85)
    assert premium.finish_factor == pytest.approx(0.45 + 0.55 * 1.25)
    assert economy.normalized_median_unit_cost == standard.normalized_median_unit_cost
    assert premium.quantity == standard.quantity
    assert economy.resolved_median_allowance == pytest.approx(
        standard.base_scope_allowance * economy.finish_factor
    )
    assert premium.resolved_median_allowance == pytest.approx(
        standard.base_scope_allowance * premium.finish_factor
    )

    with pytest.raises(ValueError, match="finish_level"):
        PropertyEstimateInput(finish_level="luxury", scope_lines=[line])


def test_deterministic_geography_ignores_legacy_line_region_factor() -> None:
    line = ScopeLineInput(
        scope_id="kitchen__full_replacement",
        quantity=1,
        unit="job",
        applicable_region_factor=1.10,
        region_factor_provenance="approved_broad_region:legacy-decision",
    )
    estimate = calculate_property_estimate(
        PropertyEstimateInput(
            property_zip="90210",
            state="CA",
            selected_contingency_rate=0,
            scope_lines=[line],
        ),
        catalog=load_scope_catalog(),
    )
    resolved = estimate.scope_lines[0]

    assert resolved.applicable_region_factor == pytest.approx(
        estimate.geographic_adjustment.multiplier
    )
    assert resolved.legacy_line_region_factor_ignored == 1.10
    assert resolved.resolved_median_allowance == pytest.approx(
        resolved.base_scope_allowance * estimate.geographic_adjustment.multiplier
    )
    assert "ignored" in " ".join(resolved.warnings).lower()


def test_bundle_component_overlap_is_visible_not_silently_double_counted() -> None:
    estimate = calculate_property_estimate(
        PropertyEstimateInput(
            selected_contingency_rate=0,
            scope_lines=[
                ScopeLineInput(
                    scope_id="kitchen__full_replacement", quantity=1, unit="job"
                ),
                ScopeLineInput(
                    scope_id="kitchen__appliance_package", quantity=1, unit="job"
                ),
            ],
        ),
        catalog=load_scope_catalog(),
    )

    assert "possible double count" in " ".join(
        estimate.important_warnings
    ).lower()


def test_legacy_snapshot_without_geography_reopens_as_identity_unknown() -> None:
    payload = _estimate().model_dump(mode="json")
    payload.pop("geographic_adjustment")
    payload.pop("market_reference_summary")
    for name in (
        "pricing_policy_version",
        "finish_adjustment_policy_version",
        "geographic_policy_version",
        "market_benchmark_version",
    ):
        payload.pop(name)
    for line in payload["scope_lines"]:
        for name in (
            "finish_level",
            "finish_factor",
            "finish_factor_provenance",
            "finish_adjusted_scope_allowance",
            "basis_quantity",
            "legacy_line_region_factor_ignored",
            "market_benchmark",
        ):
            line.pop(name)

    reopened = PropertyEstimate.model_validate(payload)

    assert reopened.geographic_adjustment.multiplier == 1.0
    assert reopened.geographic_adjustment.geography_level == "legacy_snapshot"
    assert reopened.pricing_policy_version == "legacy-pricing-policy.unrecorded"
    assert reopened.market_benchmark_version == "legacy-market-benchmark.unrecorded"
    assert reopened.scope_lines[0].finish_factor == 1.0
    assert reopened.scope_lines[0].basis_quantity is None


def test_save_reopen_duplicate_rename_and_snapshots_are_immutable(tmp_path) -> None:
    store = PropertyEstimateStore(tmp_path / "estimates.sqlite")
    estimate = _estimate(
        property_zip="34293",
        photos=[PhotoReference(photo_id="photo_safe", caption="Kitchen wall")],
    )
    first_snapshot = store.save(estimate)
    renamed = store.rename(estimate.property_estimate_id, "Renamed")
    assert store.load(estimate.property_estimate_id).name == "Renamed"
    assert store.load(estimate.property_estimate_id, first_snapshot).name == "Florida fixture"
    duplicate = store.duplicate(estimate.property_estimate_id)
    assert duplicate.property_estimate_id != estimate.property_estimate_id
    assert store.load(duplicate.property_estimate_id).scope_lines == renamed.scope_lines
    assert store.load(duplicate.property_estimate_id).photos[0].photo_id == "photo_safe"
    assert store.list_override_deltas() == []
    listed = store.list_estimates()
    assert {row["state_code"] for row in listed} == {"FL"}
    assert {row["county_fips"] for row in listed} == {"12115"}
    assert {row["pricing_zone_id"] for row in listed} == {"fl_southwest"}
    with sqlite3.connect(store.path) as connection:
        columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(property_estimate_snapshots)"
            )
        }
        assert {"state_code", "county_fips", "pricing_zone_id"} <= columns
        assert connection.execute(
            "SELECT MAX(version) FROM schema_migrations"
        ).fetchone()[0] == 3


def test_v1_estimate_store_migration_backfills_geography_identity(tmp_path) -> None:
    estimate = _estimate(
        property_zip="34293",
        state="FL",
        scope_lines=[
            ScopeLineInput(
                scope_id="kitchen__full_replacement",
                quantity=1,
                unit="job",
                manual_override_amount=9000,
                manual_override_reason="local underwriting review",
            )
        ],
    )
    payload = estimate.model_dump(mode="json")
    payload["geographic_adjustment"].pop("pricing_zone_id")
    path = tmp_path / "legacy.sqlite"
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
            CREATE TABLE property_estimate_snapshots(
                snapshot_id TEXT PRIMARY KEY, property_estimate_id TEXT NOT NULL,
                name TEXT NOT NULL, created_at TEXT NOT NULL, snapshot_json TEXT NOT NULL
            );
            CREATE TABLE property_estimate_heads(
                property_estimate_id TEXT PRIMARY KEY, name TEXT NOT NULL,
                snapshot_id TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            INSERT INTO schema_migrations VALUES (1, '2026-08-01T00:00:00+00:00');
            """
        )
        connection.execute(
            "INSERT INTO property_estimate_snapshots VALUES (?, ?, ?, ?, ?)",
            (
                "legacy_snapshot",
                estimate.property_estimate_id,
                estimate.name,
                estimate.created_at.isoformat(),
                json.dumps(payload),
            ),
        )
        connection.execute(
            "INSERT INTO property_estimate_heads VALUES (?, ?, ?, ?)",
            (
                estimate.property_estimate_id,
                estimate.name,
                "legacy_snapshot",
                estimate.updated_at.isoformat(),
            ),
        )

    store = PropertyEstimateStore(path)

    assert store.load(estimate.property_estimate_id).property_zip == "34293"
    assert store.list_estimates()[0]["county_fips"] == "12115"
    assert store.list_estimates()[0]["pricing_zone_id"] == "fl_southwest"
    delta = store.list_override_deltas(estimate.property_estimate_id)[0]
    assert delta["scope_id"] == "kitchen__full_replacement"
    assert delta["original_amount"] == 8000
    assert delta["override_amount"] == 9000
    assert delta["delta_amount"] == 1000
    assert delta["state_code"] == "FL"
    assert delta["county_fips"] == "12115"
    assert delta["pricing_zone_id"] == "fl_southwest"


def test_new_snapshots_store_line_override_deltas_separately(tmp_path) -> None:
    estimate = _estimate(
        property_zip="34293",
        scope_lines=[
            ScopeLineInput(
                scope_id="kitchen__full_replacement",
                quantity=1,
                unit="job",
                manual_override_amount=7500,
                manual_override_reason="written quote review",
            )
        ],
    )
    store = PropertyEstimateStore(tmp_path / "deltas.sqlite")

    snapshot_id = store.save(estimate)
    delta = store.list_override_deltas(estimate.property_estimate_id)[0]

    assert snapshot_id
    assert delta["override_event_id"].startswith("mo_")
    assert delta["original_amount"] == 8000
    assert delta["override_amount"] == 7500
    assert delta["delta_amount"] == -500
    assert delta["reason"] == "written quote review"
    assert delta["amount_basis"] == "line_pre_contingency"
    event_id = delta["override_event_id"]

    store.rename(estimate.property_estimate_id, "Renamed override")
    assert len(store.list_override_deltas(estimate.property_estimate_id)) == 1
    assert store.list_override_deltas(estimate.property_estimate_id)[0][
        "override_event_id"
    ] == event_id

    duplicate = store.duplicate(estimate.property_estimate_id)
    duplicated_rows = store.list_override_deltas(duplicate.property_estimate_id)
    assert len(duplicated_rows) == 1
    assert duplicated_rows[0]["override_event_id"] != event_id
    assert duplicated_rows[0]["provenance"] == "copied_override"


def test_override_event_id_is_idempotent_only_for_exact_payload(tmp_path) -> None:
    estimate = _estimate(
        property_zip=None,
        state="GA",
        scope_lines=[
            ScopeLineInput(
                scope_id="kitchen__full_replacement",
                quantity=1,
                unit="job",
                manual_override_amount=7500,
                manual_override_reason="written quote review",
            )
        ],
    )
    override = estimate.scope_lines[0].manual_override
    assert override is not None
    override.override_event_id = "mo_governed_collision"
    store = PropertyEstimateStore(tmp_path / "event-idempotency.sqlite")

    store.save(estimate)
    store.save(estimate)

    assert len(store.list_override_deltas(estimate.property_estimate_id)) == 1
    conflicting = estimate.model_copy(deep=True)
    conflicting_override = conflicting.scope_lines[0].manual_override
    assert conflicting_override is not None
    conflicting_override.reason = "different governed reason"
    with pytest.raises(ValueError, match="conflicts.*reason"):
        store.save(conflicting)

    with sqlite3.connect(store.path) as connection:
        snapshot_count = connection.execute(
            "SELECT COUNT(*) FROM property_estimate_snapshots"
        ).fetchone()[0]
        stored_reason = connection.execute(
            "SELECT reason FROM property_estimate_override_events "
            "WHERE override_event_id='mo_governed_collision'"
        ).fetchone()[0]
    assert snapshot_count == 2
    assert stored_reason == "written quote review"


def test_v1_migration_rejects_conflicting_override_event_payloads(tmp_path) -> None:
    estimate = _estimate(
        property_zip=None,
        state="GA",
        scope_lines=[
            ScopeLineInput(
                scope_id="kitchen__full_replacement",
                quantity=1,
                unit="job",
                manual_override_amount=7500,
                manual_override_reason="first reviewed reason",
            )
        ],
    )
    override = estimate.scope_lines[0].manual_override
    assert override is not None
    override.override_event_id = "mo_legacy_collision"
    first_payload = estimate.model_dump(mode="json")
    conflicting_payload = json.loads(json.dumps(first_payload))
    conflicting_payload["scope_lines"][0]["manual_override"]["reason"] = (
        "conflicting reviewed reason"
    )
    path = tmp_path / "legacy-collision.sqlite"
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
            CREATE TABLE property_estimate_snapshots(
                snapshot_id TEXT PRIMARY KEY, property_estimate_id TEXT NOT NULL,
                name TEXT NOT NULL, created_at TEXT NOT NULL, snapshot_json TEXT NOT NULL
            );
            CREATE TABLE property_estimate_heads(
                property_estimate_id TEXT PRIMARY KEY, name TEXT NOT NULL,
                snapshot_id TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            INSERT INTO schema_migrations VALUES (1, '2026-08-01T00:00:00+00:00');
            """
        )
        connection.executemany(
            "INSERT INTO property_estimate_snapshots VALUES (?, ?, ?, ?, ?)",
            [
                (
                    "legacy_snapshot_1",
                    estimate.property_estimate_id,
                    estimate.name,
                    estimate.created_at.isoformat(),
                    json.dumps(first_payload),
                ),
                (
                    "legacy_snapshot_2",
                    estimate.property_estimate_id,
                    estimate.name,
                    estimate.updated_at.isoformat(),
                    json.dumps(conflicting_payload),
                ),
            ],
        )
        connection.execute(
            "INSERT INTO property_estimate_heads VALUES (?, ?, ?, ?)",
            (
                estimate.property_estimate_id,
                estimate.name,
                "legacy_snapshot_2",
                estimate.updated_at.isoformat(),
            ),
        )

    with pytest.raises(ValueError, match="conflicts.*reason"):
        PropertyEstimateStore(path)


def test_property_store_rejects_unknown_future_schema_without_mutation(tmp_path) -> None:
    path = tmp_path / "future.sqlite"
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
            INSERT INTO schema_migrations VALUES (99, '2099-01-01T00:00:00+00:00');
            """
        )
    before = path.read_bytes()

    with pytest.raises(ValueError, match="cannot be silently upgraded"):
        PropertyEstimateStore(path)

    assert path.read_bytes() == before


def test_csv_comparison_underwriting_and_photo_metadata_preserve_roles() -> None:
    estimate = _estimate(
        property_zip="34293",
        photos=[PhotoReference(photo_id="photo_1", room_or_system="Kitchen", caption="Cabinets")],
    )
    rows = list(csv.DictReader(io.StringIO(property_estimate_csv(estimate))))
    total = rows[-1]
    assert float(total["effective_scope_allowance"]) == estimate.total_before_contingency
    assert float(total["contingency_amount"]) == estimate.contingency_dollars
    assert float(total["line_final"]) == estimate.final_planning_allowance
    assert "observed_transaction" in rows[0]["source_composition"]
    assert rows[0]["finish_level"] == "standard"
    assert float(rows[0]["finish_factor"]) == 1.0
    assert float(rows[0]["basis_quantity"]) == estimate.scope_lines[0].basis_quantity
    assert rows[0]["selected_geography"] == estimate.geographic_adjustment.selected_geography
    assert rows[0]["pricing_zone_id"] == "fl_southwest"
    assert rows[0]["county_fips"] == "12115"
    assert rows[0]["county_name"] == "Sarasota"
    assert rows[0]["county_state_code"] == "FL"
    assert rows[0]["county_crosswalk_version"] == "prototype_static_subset"
    assert rows[0]["county_resolution_method"] == (
        "prototype_subset_highest_allocation_ratio"
    )
    assert rows[0]["county_ambiguity_flag"] == "False"
    assert rows[0]["geography_source"] == estimate.geographic_adjustment.source
    assert rows[0]["geography_source_url"] == (
        estimate.geographic_adjustment.source_url or ""
    )
    assert rows[0]["geography_validation_status"] == (
        estimate.geographic_adjustment.validation_status
    )
    assert rows[0]["geographic_identity_factor"] == "1.0"
    assert json.loads(rows[0]["geographic_identity_allocations"]) == [
        {
            "allocation_ratio": 1.0,
            "county_fips": "12115",
            "county_name": "Sarasota",
            "state_code": "FL",
        }
    ]
    assert rows[0]["provisional_benchmark_overlay_status"] == (
        "research_comparison_only"
    )
    assert rows[0]["learned_market_effect_status"] == "NOT_READY"
    assert rows[0]["learned_market_effect_weight"] == "0.0"
    assert rows[0]["learned_market_effect_labor_factor"] == "1.0"
    assert rows[0]["learned_market_effect_nonlabor_factor"] == "1.0"
    assert rows[0]["pricing_policy_version"] == estimate.pricing_policy_version

    comparison = PropertyComparison(
        property_estimate_id=estimate.property_estimate_id,
        version_contract={"calculation": estimate.calculation_version},
        scope_amounts=[
            ScopeAmountComparison(
                line_id=estimate.scope_lines[0].line_id,
                scope_id=estimate.scope_lines[0].scope_id,
                catalog_or_median_allowance=8000,
                contractor_bid=9000,
                approved_estimate=8800,
                final_paid_amount=9200,
            )
        ],
    )
    assert comparison.totals()["contractor_bid"] == 9000
    assert comparison.scope_amounts[0].final_paid_amount == 9200
    assert comparison.scope_amounts[0].contractor_bid == 9000

    with pytest.raises(ValueError, match="version mismatch"):
        PropertyComparison(
            property_estimate_id=estimate.property_estimate_id,
            version_contract={"catalog": "v1"},
            compared_version_contracts=[{"catalog": "v2"}],
            scope_amounts=comparison.scope_amounts,
        )

    underwriting = calculate_underwriting(
        estimate,
        UnderwritingInput(
            purchase_price=200000, holding_costs=10000,
            financing_costs=5000, selling_costs=20000, arv=350000,
        ),
    )
    assert underwriting.rehab_allowance == estimate.final_planning_allowance
    assert estimate.scope_lines[0].normalized_median_unit_cost == 8000
    assert estimate.photos[0].model_dump().get("path") is None


def test_pdf_export_reconciles_totals_and_includes_safe_photo_caption(tmp_path) -> None:
    from pypdf import PdfReader

    estimate = _estimate(
        photos=[PhotoReference(photo_id="photo_kitchen", caption="Cabinet condition")]
    )
    path = write_property_estimate_pdf(estimate, tmp_path / "estimate.pdf")
    reader = PdfReader(path)
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "RealBooks Property Rehabilitation Plan" in text
    assert f"${estimate.final_planning_allowance:,.2f}" in text
    assert "Cabinet condition" in text
    assert "not a calibrated property-level predictive interval" in " ".join(text.split())


def test_pdf_export_includes_complete_state_geography_provenance(tmp_path) -> None:
    from pypdf import PdfReader

    estimate = _estimate(state="CA", property_zip="90210")
    path = write_property_estimate_pdf(estimate, tmp_path / "state-estimate.pdf")
    text = " ".join(
        "\n".join(page.extract_text() or "" for page in PdfReader(path).pages).split()
    )

    assert "source year undated_source_workbook" in text
    assert "inflation method none; source-native state index divided by Florida" in text
    assert "effective date 2026-08-12" in text
    assert "validation status provisional benchmark adjustment" in text
    assert (
        "fallback reason Property is outside Florida; provisional state benchmark applied."
        in text
    )


def test_pdf_export_includes_county_resolution_provenance(tmp_path) -> None:
    from pypdf import PdfReader

    estimate = _estimate(property_zip="34293", state="FL")
    path = write_property_estimate_pdf(estimate, tmp_path / "county-estimate.pdf")
    text = " ".join(
        "\n".join(page.extract_text() or "" for page in PdfReader(path).pages).split()
    )

    assert "County resolution: Sarasota (12115), state FL" in text
    assert "crosswalk prototype_static_subset" in text
    assert "method prototype_subset_highest_allocation_ratio" in text
    assert "ambiguous ZIP no" in text
    assert "pricing-zone ID fl_southwest" in text


def test_pdf_export_discloses_nonunit_catalog_basis(tmp_path) -> None:
    from pypdf import PdfReader

    estimate = _estimate(
        scope_lines=[
            ScopeLineInput(
                scope_id="miscellaneous__junk_removal_demo",
                quantity=20,
                unit="cubic_yard",
            )
        ],
        selected_contingency_rate=0,
    )
    path = write_property_estimate_pdf(estimate, tmp_path / "basis-estimate.pdf")
    text = " ".join(
        "\n".join(page.extract_text() or "" for page in PdfReader(path).pages).split()
    )

    assert "20 / 10 cubic_yard" in text
