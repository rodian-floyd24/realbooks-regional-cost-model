from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd
import pytest
from realbooks_cost_model.governance.median_artifact import VerifiedMedianArtifact
from pydantic import ValidationError

from realbooks_cost_model.pricing.scope_catalog import (
    DEFAULT_SCOPE_CATALOG_PATH,
    GeographyAdjustment,
    ScopeEstimateRequest,
    build_scope_catalog_request_record,
    build_scope_feedback_observations,
    build_scope_review_queue,
    estimate_scope_cost,
    load_scope_catalog,
)
from realbooks_cost_model.pricing.scope_evidence import (
    DEFAULT_REALBOOKS_AGGREGATES_PATH,
    DEFAULT_SYNTHETIC_AGGREGATES_PATH,
    DEFAULT_SYNTHETIC_SCOPE_PATH,
    build_realbooks_scope_aggregates,
    load_geography_profiles,
    resolve_scope_geography,
)
from realbooks_cost_model.pricing.construction_taxonomy import (
    build_median_price_table,
    construction_family_for,
    construction_subcategory_for,
    geography_construction_rule,
    select_median_price,
)


def _feedback_row(
    request_id: str,
    *,
    scope_id: str = "kitchen__full_replacement",
    amount: float | None = 9000.0,
    amount_type: str = "final_paid_amount",
    quantity: float = 1.0,
    unit: str = "job",
    review_status: str = "unreviewed",
    human_override: float | None = None,
    property_id: str | None = "prop_fixture",
    **overrides,
) -> dict[str, object]:
    row: dict[str, object] = {
        "estimate_request_id": request_id,
        "input_scope_fields": json.dumps(
            {
                "scope_id": scope_id,
                "geography": {"profile_id": "state:FL"},
            }
        ),
        "actual_amount": amount,
        "actual_amount_type": amount_type,
        "outcome_status": "completed",
        "quantity": quantity,
        "unit": unit,
        "review_status": review_status,
        "human_override": human_override,
        "property_id": property_id,
        "project_id": None,
        "record_origin": "live_request",
        "is_fixture": False,
        "is_synthetic": False,
        "is_backfilled_prediction": False,
    }
    row.update(overrides)
    return row


def test_catalog_is_traceable_scope_first_and_extensible(tmp_path) -> None:
    catalog = load_scope_catalog()
    assert catalog.version == "faster-freedom-scope-catalog.v2"
    assert len(catalog.entries) == 56
    assert catalog.categories() == [
        "Kitchen",
        "Bathroom",
        "Basement/Foundation",
        "Paint",
        "Flooring",
        "Mechanical",
        "Plumbing",
        "Electrical",
        "Millwork and Trim",
        "Garage",
        "Exterior",
        "Miscellaneous",
    ]
    kitchen = catalog.get("kitchen__countertops_granite")
    assert kitchen.component == "Countertops - Granite"
    assert kitchen.material_class == "granite"
    assert kitchen.labor_trade == "general_contractor"
    assert kitchen.square_footage_role == "not_used"
    paint = catalog.get("paint__ceilings_walls_doors_trim")
    assert paint.unit == "sqft"
    assert paint.square_footage_role == "direct_scope_quantity"
    assert paint.operation == "painting"
    assert paint.work_action == "maintenance"
    service_cable = catalog.get("electrical__panel_service_cable")
    assert service_cable.work_action == "new_installation"
    water_heater = catalog.get("mechanical__water_heater")
    assert water_heater.labor_trade == "plumber"
    assert (
        water_heater.metadata["scope_classification_method"]
        == "rule_based_inference_from_category_and_scope_label"
    )
    assert all(
        entry.source_role == "static_catalog_prior"
        for entry in catalog.entries.values()
    )
    assert all(
        entry.metadata["realbooks_proxy_eligible_for_dynamic_weight"] is False
        for entry in catalog.entries.values()
    )
    assert all(
        0 <= float(entry.metadata["labor_share_prior"]) <= 1
        for entry in catalog.entries.values()
    )

    frame = pd.read_csv(DEFAULT_SCOPE_CATALOG_PATH)
    frame["future_supplier_tier"] = "not_collected"
    extended_path = tmp_path / "extended.csv"
    frame.to_csv(extended_path, index=False)
    extended = load_scope_catalog(extended_path)
    assert (
        extended.get("kitchen__full_replacement").metadata[
            "future_supplier_tier"
        ]
        == "not_collected"
    )


def test_static_catalog_estimate_uses_quantity_only_when_scope_requires_it() -> None:
    catalog = load_scope_catalog()
    kitchen = estimate_scope_cost(
        ScopeEstimateRequest(
            scope_id="kitchen__full_replacement", quantity=1, unit="job"
        ),
        catalog,
    )
    assert kitchen.static_total == 8000.0
    assert kitchen.estimated_total == 8000.0
    assert kitchen.credibility_weight == 0.0
    assert kitchen.geography_multiplier == 1.0
    assert not kitchen.geography_used
    assert kitchen.feedback.finalized_outcomes == 0

    paint = estimate_scope_cost(
        ScopeEstimateRequest(
            scope_id="paint__ceilings_walls_doors_trim",
            quantity=1000,
            unit="sqft",
        ),
        catalog,
    )
    assert paint.static_unit_cost == 4.0
    assert paint.static_total == 4000.0
    with pytest.raises(ValueError, match="requires unit='sqft'"):
        estimate_scope_cost(
            ScopeEstimateRequest(
                scope_id="paint__ceilings_walls_doors_trim",
                quantity=1000,
                unit="job",
            ),
            catalog,
        )


def test_finalized_outcomes_earn_weight_and_manual_adjustments_are_capped() -> None:
    catalog = load_scope_catalog()
    final_rows = [
        _feedback_row(f"er_final_{index}", amount=amount)
        for index, amount in enumerate([8500, 8750, 9000, 9250, 9500])
    ]
    final_only = estimate_scope_cost(
        ScopeEstimateRequest(
            scope_id="kitchen__full_replacement", quantity=1, unit="job"
        ),
        catalog,
        pd.DataFrame(final_rows),
    )
    assert final_only.feedback.finalized_outcomes == 5
    assert final_only.feedback.effective_n == 5.0
    assert final_only.feedback.observed_unit_cost == 9000.0
    assert final_only.credibility_weight == pytest.approx(5 / 30)
    assert final_only.estimated_total == pytest.approx(8166.6666667)

    manual_rows = [
        _feedback_row(
            f"er_manual_{index}",
            amount=None,
            amount_type="final_paid_amount",
            human_override=10000.0,
            property_id=None,
        )
        for index in range(20)
    ]
    with_manual = estimate_scope_cost(
        ScopeEstimateRequest(
            scope_id="kitchen__full_replacement", quantity=1, unit="job"
        ),
        catalog,
        pd.DataFrame(final_rows + manual_rows),
    )
    assert with_manual.feedback.manual_adjustments == 20
    assert with_manual.feedback.manual_effective_n == 1.25
    assert with_manual.feedback.documented_effective_n == 5.0
    assert with_manual.feedback.effective_n == 6.25
    assert with_manual.estimated_total > final_only.estimated_total
    assert with_manual.estimated_total < 9000.0


def test_anomalies_wait_for_human_review_and_nonoperational_rows_never_count() -> None:
    catalog = load_scope_catalog()
    anomaly = _feedback_row("er_anomaly", amount=100000.0)
    observations = build_scope_feedback_observations(
        pd.DataFrame([anomaly]), catalog
    )
    assert len(observations) == 1
    assert observations[0].review_required
    assert not observations[0].included
    assert "extreme_static_prior_ratio" in observations[0].review_reasons
    queue = build_scope_review_queue(pd.DataFrame([anomaly]), catalog)
    assert list(queue["estimate_request_id"]) == ["er_anomaly"]

    verified = dict(anomaly, review_status="verified")
    verified_observation = build_scope_feedback_observations(
        pd.DataFrame([verified]), catalog
    )[0]
    assert verified_observation.included

    synthetic = dict(
        verified,
        estimate_request_id="er_synthetic",
        is_synthetic=True,
    )
    synthetic_observation = build_scope_feedback_observations(
        pd.DataFrame([synthetic]), catalog
    )[0]
    assert not synthetic_observation.included
    assert "non_operational_record" in synthetic_observation.review_reasons

    unlinked = _feedback_row("er_unlinked", amount=9000.0, property_id=None)
    unlinked_observation = build_scope_feedback_observations(
        pd.DataFrame([unlinked]), catalog
    )[0]
    assert not unlinked_observation.included
    assert (
        "missing_stable_property_or_project_linkage"
        in unlinked_observation.review_reasons
    )
    unlinked_verified = dict(unlinked, review_status="verified")
    assert not build_scope_feedback_observations(
        pd.DataFrame([unlinked_verified]), catalog
    )[0].included


def test_broad_region_adjustment_requires_explicit_validation() -> None:
    catalog = load_scope_catalog()
    with pytest.raises(ValidationError, match="validated_broad_region"):
        GeographyAdjustment(multiplier=1.2)
    with pytest.raises(ValidationError, match="validation reference"):
        GeographyAdjustment(multiplier=1.2, status="validated_broad_region")

    estimate = estimate_scope_cost(
        ScopeEstimateRequest(
            scope_id="kitchen__full_replacement",
            quantity=1,
            unit="job",
            geography=GeographyAdjustment(
                multiplier=1.2,
                status="validated_broad_region",
                validation_reference="governed-hard-split-review-001",
            ),
        ),
        catalog,
    )
    assert estimate.estimated_total == 9600.0
    assert estimate.geography_used


def test_static_geography_profiles_are_broad_reproducible_and_scope_specific() -> None:
    catalog = load_scope_catalog()
    profiles = load_geography_profiles()
    assert len(profiles) == 56
    assert (
        len(
            [
                item
                for item in profiles.values()
                if item.geography_level == "state"
            ]
        )
        == 51
    )
    assert "state:DC" in profiles
    sarasota = profiles["metro:FL:north-port-sarasota-bradenton"]
    florida = profiles["state:FL"]
    kitchen = catalog.get("kitchen__full_replacement")
    paint = catalog.get("paint__ceilings_walls_doors_trim")
    assert resolve_scope_geography(kitchen, sarasota).multiplier == pytest.approx(1.0)
    assert resolve_scope_geography(kitchen, florida).multiplier == pytest.approx(1.0)
    west_virginia = resolve_scope_geography(kitchen, profiles["state:WV"])
    assert west_virginia.multiplier != pytest.approx(1.0)
    tampa_kitchen = resolve_scope_geography(
        kitchen,
        profiles["metro:FL:tampa-st-petersburg-clearwater"],
    )
    tampa_paint = resolve_scope_geography(
        paint,
        profiles["metro:FL:tampa-st-petersburg-clearwater"],
    )
    assert tampa_kitchen.multiplier != tampa_paint.multiplier


def test_florida_construction_defaults_drive_exact_then_broader_median_fallback() -> None:
    catalog = load_scope_catalog()
    exterior = catalog.get("exterior__vinyl_siding")
    family = construction_family_for(exterior.category, exterior.scope_name)
    rule = geography_construction_rule(
        state="FL",
        construction_family=family,
        catalog_subcategory=construction_subcategory_for(
            exterior.material_class, exterior.scope_id
        ),
    )
    assert family == "exterior_wall_finish"
    assert rule.default_subcategory == "vinyl_siding"
    assert "stucco" in rule.applicable_subcategories

    observations = pd.DataFrame(
        [
            {
                "scope_id": exterior.scope_id,
                "construction_subcategory": "stucco",
                "job_type": "new_installation",
                "normalized_unit_cost": cost,
                "source_role": role,
                "mapping_confidence": confidence,
            }
            for cost, role, confidence in (
                (8.0, "observed_transaction", 1.0),
                (10.0, "finalized_operational_outcome", 1.0),
                (12.0, "external_benchmark_prior", 0.7),
            )
        ]
        + [
            {
                "scope_id": exterior.scope_id,
                "construction_subcategory": "vinyl_siding",
                "job_type": "new_installation",
                "normalized_unit_cost": 6.0,
                "source_role": "static_catalog_prior",
                "mapping_confidence": 1.0,
            }
        ]
    )
    table = build_median_price_table(observations)
    exact = select_median_price(
        table,
        scope_id=exterior.scope_id,
        construction_subcategory="stucco",
        job_type="new_installation",
    )
    assert exact is not None
    assert exact.fallback_level == "exact_scope_subcategory_job"
    assert exact.median_unit_cost == 10.0
    assert exact.observation_count == 3
    assert exact.source_composition == {
        "observed_transaction": 1,
        "finalized_operational_outcome": 1,
        "external_benchmark_prior": 1,
    }

    broader = select_median_price(
        table,
        scope_id=exterior.scope_id,
        construction_subcategory="stucco",
        job_type="repair",
    )
    assert broader is not None
    assert broader.fallback_level == "scope_subcategory"
    assert broader.median_unit_cost == 10.0


def test_estimator_uses_florida_construction_median_before_catalog_fallback() -> None:
    catalog = load_scope_catalog()
    scope_id = "exterior__vinyl_siding"
    observations = pd.DataFrame(
        [
            {
                "scope_id": scope_id,
                "construction_subcategory": "stucco",
                "job_type": "new_installation",
                "normalized_unit_cost": cost,
                "source_role": "observed_transaction",
                "mapping_confidence": 1.0,
            }
            for cost in (8.0, 10.0, 12.0)
        ]
    )
    estimate = estimate_scope_cost(
        ScopeEstimateRequest(
            scope_id=scope_id,
            construction_subcategory="stucco",
            construction_confirmed=True,
            job_type="new_installation",
            quantity=1000,
            unit="sqft",
        ),
        catalog,
        median_price_table=VerifiedMedianArtifact(
            frame=build_median_price_table(observations),
            artifact_version="test-median-artifact", artifact_sha256="0" * 64,
        ),
    )
    assert estimate.construction_family == "exterior_wall_finish"
    assert estimate.construction_subcategory == "stucco"
    assert estimate.job_type == "new_installation"
    assert estimate.starting_price_summary is not None
    assert estimate.starting_price_summary.median_unit_cost == 10.0
    assert estimate.base_static_total == 10000.0


def test_single_scope_path_preserves_unconfirmed_construction_and_missing_job() -> None:
    catalog = load_scope_catalog()
    estimate = estimate_scope_cost(
        ScopeEstimateRequest(
            scope_id="exterior__vinyl_siding", quantity=1000, unit="sqft"
        ),
        catalog,
        median_price_table=None,
    )
    assert estimate.construction_subcategory is None
    assert estimate.job_type is None
    assert estimate.construction_confirmed is False
    assert estimate.construction_suggestion in {"stucco", "vinyl_siding", "concrete_block"}


def test_every_scope_has_a_descriptive_realbooks_proxy_and_exact_synthetic_schema() -> None:
    catalog = load_scope_catalog()
    proxy_rows: list[dict[str, object]] = []
    for index, (service, subcategory) in enumerate(
        sorted(
            {
                (
                    str(entry.metadata["realbooks_proxy_service_category"]),
                    str(entry.metadata["realbooks_proxy_sub_category"]),
                )
                for entry in catalog.entries.values()
            }
        )
    ):
        proxy_rows.append(
            {
                "amount": float(100 + index),
                "service_category": service,
                "sub_category": subcategory,
                "state": "FL",
                "metro_area": "North Port-Sarasota-Bradenton",
                "zip_code": "34293",
                "property_id": f"property_{index}",
                "source_type": "live_transaction",
            }
        )
    realbooks = build_realbooks_scope_aggregates(pd.DataFrame(proxy_rows), catalog)
    overall = realbooks.loc[
        realbooks["geography_profile_id"].eq("all:realbooks")
    ]
    assert len(overall) == 56
    assert overall["scope_id"].nunique() == 56
    assert not overall["eligible_for_dynamic_weight"].any()
    assert set(overall["amount_basis"]) == {"historical_transaction_amount"}

    synthetic = pd.read_csv(DEFAULT_SYNTHETIC_SCOPE_PATH)
    assert synthetic["scope_id"].nunique() == 56
    assert synthetic["geography_profile_id"].nunique() == 56
    assert len(synthetic) == 56 * 56 * 6
    assert not synthetic["eligible_for_dynamic_weight"].any()
    for required in (
        "scope_id",
        "component",
        "work_action",
        "labor_trade",
        "material_class",
        "quantity",
        "unit",
        "labor_total",
        "material_total",
        "geography_profile_id",
    ):
        assert required in synthetic.columns

    synthetic_aggregates = pd.read_csv(DEFAULT_SYNTHETIC_AGGREGATES_PATH)
    assert len(synthetic_aggregates) == 56 * 56
    assert set(synthetic_aggregates["amount_basis"]) == {
        "normalized_unit_cost_per_catalog_basis"
    }
    if DEFAULT_REALBOOKS_AGGREGATES_PATH.exists():
        local_realbooks = pd.read_csv(DEFAULT_REALBOOKS_AGGREGATES_PATH)
        assert (
            local_realbooks.loc[
                local_realbooks["geography_profile_id"].eq("all:realbooks"),
                "scope_id",
            ].nunique()
            == 56
        )


def test_direct_outcomes_only_replace_static_weight_in_the_same_market() -> None:
    catalog = load_scope_catalog()
    rows = pd.DataFrame(
        [
            _feedback_row(
                "er_fl",
                amount=9000.0,
            ),
            _feedback_row(
                "er_wv",
                amount=4000.0,
                input_scope_fields=json.dumps(
                    {
                        "scope_id": "kitchen__full_replacement",
                        "geography": {"profile_id": "state:WV"},
                    }
                ),
            ),
        ]
    )
    florida = estimate_scope_cost(
        ScopeEstimateRequest(
            scope_id="kitchen__full_replacement",
            quantity=1,
            unit="job",
        ),
        catalog,
        rows,
    )
    assert florida.feedback.finalized_outcomes == 1
    assert florida.feedback.observed_unit_cost == 9000.0

    west_virginia = estimate_scope_cost(
        ScopeEstimateRequest(
            scope_id="kitchen__full_replacement",
            quantity=1,
            unit="job",
            geography=GeographyAdjustment(
                profile_id="state:WV",
                profile_name="WV test",
                state="WV",
            ),
        ),
        catalog,
        rows,
    )
    assert west_virginia.feedback.finalized_outcomes == 1
    assert west_virginia.feedback.observed_unit_cost == 4000.0


def test_catalog_estimate_projects_into_immutable_request_store_contract() -> None:
    catalog = load_scope_catalog()
    request = ScopeEstimateRequest(
        scope_id="bathroom__full_replacement",
        quantity=2,
        unit="job",
        location="34293",
        property_id="property_fixture",
        project_id="project_fixture",
    )
    estimate = estimate_scope_cost(request, catalog)
    record = build_scope_catalog_request_record(
        request,
        estimate,
        request_time=datetime(2026, 7, 27, 15, 0, tzinfo=timezone.utc),
        record_origin="fixture",
        is_fixture=True,
    )
    assert record.estimate_returned == 7000.0
    assert record.production_geography_weight == 0.0
    assert record.model_version == "static-geography-scope-credibility.v2"
    assert record.request_property_id == "property_fixture"
    assert json.loads(record.input_scope_fields)["scope_id"] == (
        "bathroom__full_replacement"
    )
