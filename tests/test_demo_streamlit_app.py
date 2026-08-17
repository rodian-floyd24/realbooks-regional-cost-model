"""Stage-3 exit criteria: demo convergence onto the canonical path.

The spec's exit is threefold: (1) zero live `models//modeling/` estimator
callers under app/; (2) the demo's numbers originate from the Stage-2
contract only; (3) the three Stage-2 cases render with honest surfacing.
Plus the design guard: scope leads, geography last.

(This file previously guarded the pre-convergence demo surface —
GroupedMedianEstimator entry points — which Stage 3 removed by mandate.)
"""

from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

# Load by file path: the repo root is not importable as a package on a CI
# checkout (pytest pythonpath is ["src"] only).
_APP_PATH = Path(__file__).resolve().parents[1] / "app" / "demo_streamlit_app.py"
_spec = spec_from_file_location("demo_streamlit_app_converged", _APP_PATH)
assert _spec is not None and _spec.loader is not None
demo = module_from_spec(_spec)
_spec.loader.exec_module(demo)

APP_DIR = Path("app")


def test_zero_bypass_estimator_callers_under_app() -> None:
    """Spec exit: grep for GroupedMedianEstimator (and any models//modeling/
    estimator import) under app/ returns zero live callers."""
    offenders = []
    for path in APP_DIR.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for needle in ("GroupedMedianEstimator",
                       "realbooks_cost_model.modeling",
                       "realbooks_cost_model.models"):
            if needle in text:
                offenders.append((str(path), needle))
    assert not offenders, f"demo bypass reappeared: {offenders}"


def test_docstring_declares_convergence_not_disclaimer() -> None:
    doc = demo.__doc__ or ""
    assert "serialized positive-billing estimator" in doc
    assert "supporting layer, not the canonical" not in doc


def test_current_calculator_exposes_the_three_step_plain_language_flow() -> None:
    text = Path("app/demo_streamlit_app.py").read_text(encoding="utf-8")
    assert "## Add the property" in text
    assert "## Choose the work" in text
    assert "## Review the scope list" in text
    assert "Location applied" in text
    assert "Approved Florida zone" in text


def test_complete_florida_zip_previews_approved_zone_and_neutral_local_factor() -> None:
    preview = demo.property_location_preview("FL", "34293")

    assert preview is not None
    assert "Approved Florida zone: Southwest Florida" in preview
    assert "Sarasota County (12115)" in preview
    assert "local zone factor is 1.000" in preview


def test_incomplete_zip_does_not_show_a_location_preview() -> None:
    assert demo.property_location_preview("FL", "3429") is None


def test_interface_is_allowance_first_and_keeps_financial_stages_distinct() -> None:
    text = Path("app/demo_streamlit_app.py").read_text(encoding="utf-8")
    assert "Validated predictive interval" in text
    assert "Historical descriptive range" in text
    assert "Outcome recording" in text
    assert "not a contractor quote" in text
    assert "system allowance" in text
    assert "contractor bids" in text
    assert "final-paid amounts" in text
    assert '"Calculate planning range"' in text


def test_streamlit_dependency_targets_the_current_supported_release() -> None:
    for path in (Path("pyproject.toml"), Path("requirements.txt")):
        assert "streamlit>=1.60,<2" in path.read_text(encoding="utf-8")


def test_operational_gate_ui_uses_the_complete_stage_chain() -> None:
    text = Path("app/demo_streamlit_app.py").read_text(encoding="utf-8")
    assert "budgets=parsed_budgets" in text
    assert "contracts=parsed_contracts" in text
    assert "budgets=current_budgets" in text
    assert "contracts=current_contracts" in text
    assert '"transition_metrics": version_card.get(' in text


def test_plain_labels_and_currency_are_deterministic() -> None:
    assert demo.humanize("contractor_labor") == "Contractor Labor"
    assert demo.humanize("") == "All work in this category"
    assert demo.outcome_source_label("") == "Select evidence type"
    assert demo.outcome_source_label("final_paid_amount") == "Final Paid Amount"
    assert demo.currency(2485.5) == "$2,486"
    assert demo.markdown_currency(2485.5) == r"\$2,486"
    assert demo.currency(None) == "Unavailable"


def test_operational_event_times_require_an_explicit_utc_offset() -> None:
    parsed = demo._parse_operational_event_time(
        "2026-08-13T14:30:00-04:00", field_name="actual event time"
    )
    assert parsed.isoformat() == "2026-08-13T14:30:00-04:00"

    parsed_z = demo._parse_operational_event_time(
        "2026-08-13T18:30:00Z", field_name="actual event time"
    )
    assert parsed_z.isoformat() == "2026-08-13T18:30:00+00:00"

    for raw in ("", "2026-08-13T14:30:00", "not-a-time"):
        with pytest.raises(ValueError):
            demo._parse_operational_event_time(raw, field_name="actual event time")


def test_legacy_scope_formula_does_not_invent_a_basis_quantity() -> None:
    line = SimpleNamespace(
        basis_quantity=None,
        normalized_median_unit_cost=125.0,
        quantity=2.0,
        construction_factor=1.1,
        finish_factor=1.0,
        applicable_region_factor=0.95,
        resolved_median_allowance=261.25,
    )
    caption = demo._scope_formula_caption(line)
    assert "basis unavailable (legacy snapshot)" in caption
    assert "basis 1" not in caption


def _explicit_bid_line_input(**overrides):
    values = {
        "included": True,
        "original_description": "Replace lower cabinets",
        "amount": 2400.0,
        "amount_basis": "gross_inclusive",
        "candidate_scope_id": "kitchen__full_replacement",
        "quantity": 0.0,
        "unit": "",
        "cost_coverage": "unknown",
        "inclusions_text": "",
        "exclusions_text": "",
        "tax_amount": 0.0,
        "markup_amount": 0.0,
        "permit_amount": 0.0,
        "mapping_confidence": 0.0,
        "mapping_status": "unmapped",
        "mapping_reviewed": False,
    }
    values.update(overrides)
    return values


def test_bid_line_builder_keeps_unentered_mapping_facts_unknown() -> None:
    line = demo._normalized_bid_line_from_explicit_input(
        **_explicit_bid_line_input()
    )
    assert line is not None
    assert line.original_description == "Replace lower cabinets"
    assert line.normalized_scope_id is None
    assert line.quantity is None
    assert line.unit is None
    assert line.labor_material_inclusion.value == "unknown"
    assert line.mapping_confidence == 0
    assert line.mapping_status.value == "unmapped"


def test_bid_line_builder_requires_explicit_review_for_a_scope_mapping() -> None:
    with pytest.raises(ValueError, match="explicit mapping review"):
        demo._normalized_bid_line_from_explicit_input(
            **_explicit_bid_line_input(
                mapping_status="mapped",
                mapping_confidence=0.9,
            )
        )

    line = demo._normalized_bid_line_from_explicit_input(
        **_explicit_bid_line_input(
            mapping_status="mapped",
            mapping_confidence=0.9,
            mapping_reviewed=True,
            quantity=12.0,
            unit="linear_ft",
            cost_coverage="labor_and_material",
        )
    )
    assert line is not None
    assert line.normalized_scope_id == "kitchen__full_replacement"
    assert line.quantity == 12.0
    assert line.unit == "linear_ft"


def test_reviewed_reconciliation_excludes_mixed_and_unresolved_changes() -> None:
    changes = [
        demo.ChangeOrderRecord(
            change_order_id="pricing",
            amount=100,
            cause="pricing_error",
            description="Correction",
        ),
        demo.ChangeOrderRecord(
            change_order_id="mixed",
            amount=200,
            cause="mixed",
            description="Mixed change",
        ),
        demo.ChangeOrderRecord(
            change_order_id="unresolved",
            amount=300,
            cause="unresolved",
            description="Needs classification",
        ),
        demo.ChangeOrderRecord(
            change_order_id="unapproved",
            amount=400,
            approved=False,
            cause="scope_growth",
            description="Not approved",
        ),
    ]
    assert demo._approved_nonpricing_change_order_ids(changes) == [
        "mixed",
        "unresolved",
    ]


def _tx(zip_code: str, n: int, sub: str | None = "general_materials") -> pd.DataFrame:
    return pd.DataFrame([
        {"service_category": "repairs_maintenance", "sub_category": sub,
         "amount": 90.0 + i, "zip_code": zip_code, "county": "Sarasota",
         "metro_area": "North Port-Sarasota-Bradenton", "state": "FL",
         "source_type": "live_transaction"} for i in range(n)
    ])


def _run(tx: pd.DataFrame, tmp_path, **overrides):
    from realbooks_cost_model.data.estimate_requests import EstimateRequestStore
    store = EstimateRequestStore(tmp_path / "capture.csv")
    kwargs = dict(service_category="repairs_maintenance", sub_category="general_materials",
                  room_or_job_type=None, finish_tier=None, quantity=None,
                  purchase_channel="retail_materials", location="34293", store=store)
    kwargs.update(overrides)
    return demo.run_estimate(tx, **kwargs), store


def _require_local_observed_demo_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Skip observed-pilot tests when private generated inputs are unavailable."""

    transactions = demo.load_transactions()
    job_table = demo.load_job_table()
    if transactions is None or job_table is None:
        pytest.skip(
            "observed billing-pilot scenario requires ignored local transaction "
            "and job-table outputs"
        )
    return transactions, job_table


def test_case_a_well_supported_renders_range_and_no_banner(tmp_path) -> None:
    response, store = _run(_tx("34293", 40), tmp_path)
    assert response.fallback_level == "supported_subcategory"
    assert response.range.low is not None and response.range.low < response.range.high
    assert response.manual_review
    assert len(store.load()) == 1  # capture wired: exactly one record


def test_case_b_low_support_flags_review(tmp_path) -> None:
    response, _ = _run(_tx("34293", 6), tmp_path)
    assert response.manual_review
    assert response.support.real_rows == 4
    view = demo.result_view_model(response)
    assert view["manual_review"] is True
    assert "written quote" in str(view["action_title"]).lower()


def test_case_c_geography_is_diagnostic_only(tmp_path) -> None:
    # repairs support lives at 34293; 34240 exists in the data (hence the
    # derived geo reference) only via another category -> county tier serves
    other = pd.DataFrame([{
        "service_category": "landscaping", "sub_category": None, "amount": 120.0,
        "zip_code": "34240", "county": "Sarasota",
        "metro_area": "North Port-Sarasota-Bradenton", "state": "FL",
        "source_type": "live_transaction"}] * 3)
    tx = pd.concat([_tx("34293", 25, sub=None), other], ignore_index=True)
    response, _ = _run(tx, tmp_path, sub_category=None, location="34240")
    same_scope, _ = _run(tx, tmp_path, sub_category=None, location="34293",
                         store=demo.EstimateRequestStore(tmp_path / "same.csv"))
    assert response.predicted_cost == same_scope.predicted_cost
    assert response.geography_diagnostic.production_weight == 0
    assert response.geography_diagnostic.promotion_status == "not_promoted"


def test_geo_reference_derived_from_data_only() -> None:
    ref = demo.build_geo_reference(_tx("34293", 5))
    assert list(ref["zip_code"]) == ["34293"]  # no grid expansion (G2)
    assert set(ref.columns) == {"zip_code", "county_name", "cbsa_name", "state"}


def test_initial_grain_routes_available_categories() -> None:
    transactions, job_table = _require_local_observed_demo_data()
    individual = demo.categories_for_grain(
        transactions, job_table, demo.EstimateGrain.individual_expense
    )
    project = demo.categories_for_grain(
        transactions, job_table, demo.EstimateGrain.project_task
    )
    recurring = demo.categories_for_grain(
        transactions, job_table, demo.EstimateGrain.recurring_service
    )
    assert "contractor_labor" in individual and "utilities" not in individual
    assert "contractor_labor" in project and "utilities" not in project
    assert "utilities" in recurring and "contractor_labor" not in recurring


def _canonical_demo_response(tmp_path, *, sub_category: str, location: str):
    from realbooks_cost_model.data.estimate_requests import EstimateRequestStore

    transactions, job_table = _require_local_observed_demo_data()
    return demo.run_estimate(
        transactions,
        estimate_grain="individual_expense",
        service_category="contractor_labor",
        sub_category=sub_category,
        room_or_job_type=None,
        finish_tier=None,
        quantity=None,
        purchase_channel="unknown",
        location=location,
        job_table=job_table,
        data_snapshot_date="2026-07-14",
        store=EstimateRequestStore(tmp_path / f"{sub_category}.csv"),
    )


def test_general_contractor_demo_scenario_is_frozen(tmp_path) -> None:
    response = _canonical_demo_response(
        tmp_path, sub_category="general_contractor", location="34293"
    )
    assert response.support.real_rows == 106
    assert response.confidence.level == "low"
    assert response.predicted_cost == pytest.approx(1594.2075, rel=1e-5)
    assert response.range.low == pytest.approx(153.71, rel=2e-4)
    assert response.range.high == pytest.approx(9098.01, rel=2e-4)
    assert response.historical_range is not None
    assert response.historical_range.low == pytest.approx(526.725)
    assert any(
        "scope evidence is concentrated" in reason
        for reason in response.manual_review_reasons
    )
    assert response.product_status.value == "PLANNING_ESTIMATE_AVAILABLE"
    assert response.interval_utility.severity == "VERY_BROAD"
    assert not response.decision_guidance.recommend_upper_allowance


def test_handyman_demo_scenario_is_frozen(tmp_path) -> None:
    response = _canonical_demo_response(
        tmp_path, sub_category="handyman", location="34231"
    )
    assert response.support.real_rows == 23
    assert response.confidence.level == "low"
    assert response.predicted_cost == pytest.approx(519.8182, rel=1e-5)
    assert response.range.low == pytest.approx(50.12, rel=2e-4)
    assert response.range.high == pytest.approx(2966.55, rel=2e-4)
    assert response.historical_range is not None
    assert response.historical_range.low == pytest.approx(51.779, rel=1e-5)
    assert any(
        "fewer than 25 positive billing events" in reason
        for reason in response.manual_review_reasons
    )
    assert response.product_status.value == "LOW_CONFIDENCE_PLANNING_ESTIMATE"
    assert response.interval_utility.severity == "VERY_BROAD"
    assert response.estimate_use_tier.value == "written_quote_required"
    assert response.fallback_trace[-1].level == "partially_pooled_subcategory"
    assert response.fallback_trace[-1].decision == "accepted"


def _rendered_text(app_test: AppTest) -> str:
    values = []
    for collection in (
        app_test.markdown,
        app_test.caption,
        app_test.warning,
        app_test.info,
        app_test.code,
    ):
        values.extend(str(element.value) for element in collection)
    return "\n".join(values)


def _drive_line_item_scenario(
    tmp_path,
    monkeypatch,
    *,
    sub_category_label: str,
    location: str,
) -> AppTest:
    _require_local_observed_demo_data()
    store_path = tmp_path / f"apptest-{sub_category_label}.csv"
    monkeypatch.setenv("REALBOOKS_ESTIMATE_REQUEST_STORE", str(store_path))
    app_test = AppTest.from_file(str(_APP_PATH), default_timeout=30).run()
    assert not app_test.exception
    app_test.radio(key="planning_mode").set_value("Observed billing pilot").run()
    assert not app_test.exception
    app_test.selectbox(key="sub_category").select(sub_category_label).run()
    app_test.text_input(key="location").input(location).run()
    app_test.button(key="calculate_estimate").click().run()
    assert not app_test.exception
    return app_test


def test_apptest_property_quick_mode_builds_basket_and_calculates(
    tmp_path, monkeypatch
) -> None:
    store_path = tmp_path / "property-estimates.sqlite"
    monkeypatch.setenv("REALBOOKS_PROPERTY_ESTIMATE_STORE", str(store_path))
    app_test = AppTest.from_file(str(_APP_PATH), default_timeout=30).run()
    assert not app_test.exception
    assert app_test.radio(key="planning_mode").value == "Predefined scope catalog"
    assert app_test.radio(key="property_estimate_mode").value == "quick"
    app_test.selectbox(key="quick_kitchen").select("Full kitchen replacement")
    app_test.number_input(key="quick_bathrooms").set_value(2)
    app_test.selectbox(key="quick_flooring_type").select("Lvp")
    app_test.number_input(key="quick_flooring_quantity").set_value(1400)
    app_test.number_input(key="quick_paint_quantity").set_value(1850)
    app_test.selectbox(key="quick_roof").select("Replace roof")
    app_test.number_input(key="quick_roof_quantity").set_value(1800)
    app_test.selectbox(key="quick_hvac").select("Replace HVAC")
    app_test.button(key="quick_generate_basket").click().run()
    assert not app_test.exception
    assert "Itemized budget basket (6 scopes)" in _rendered_text(app_test)
    app_test.button(key="property_calculate").click().run()
    assert not app_test.exception
    rendered = _rendered_text(app_test)
    assert "Property planning allowance" in rendered
    assert "Largest categories" in rendered
    assert any(
        expander.label == "Evidence, formulas, and versions"
        for expander in app_test.expander
    )
    assert "Synthetic scope scenarios" not in rendered


def test_apptest_captures_frozen_operational_estimate_without_default_evidence(
    tmp_path, monkeypatch
) -> None:
    property_store = tmp_path / "property-estimates.sqlite"
    operational_store = tmp_path / "property-learning-v4.sqlite"
    monkeypatch.setenv("REALBOOKS_PROPERTY_ESTIMATE_STORE", str(property_store))
    monkeypatch.setenv(
        "REALBOOKS_OPERATIONAL_LEARNING_STORE", str(operational_store)
    )
    app_test = AppTest.from_file(str(_APP_PATH), default_timeout=30).run()
    app_test.selectbox(key="quick_kitchen").select("Full kitchen replacement")
    app_test.button(key="quick_generate_basket").click().run()
    app_test.text_input(key="property_id").input("property-apptest")
    app_test.text_input(key="project_id").input("project-apptest")
    app_test.text_input(key="property_zip").input("34293")
    app_test.button(key="property_calculate").click().run()
    assert not app_test.exception
    app_test.button(key="capture_operational_estimate").click().run()
    assert not app_test.exception
    assert app_test.text_input(key="ops_budget_adjusted_at").value == ""
    assert app_test.text_input(key="ops_bid_received_at").value == ""
    assert app_test.text_input(key="ops_contract_approved_at").value == ""
    assert app_test.text_input(key="ops_contract_reviewed_at").value == ""
    assert app_test.text_input(key="ops_final_completed_at").value == ""
    assert app_test.text_input(key="ops_final_reviewed_at").value == ""
    assert app_test.checkbox(key="ops_bid_include_0").value is False
    assert app_test.text_input(key="ops_bid_description_0").value == ""
    assert app_test.text_input(key="ops_bid_unit_0").value == ""
    assert app_test.number_input(key="ops_bid_quantity_0").value == 0
    assert app_test.number_input(key="ops_bid_confidence_0").value == 0
    assert app_test.selectbox(key="ops_bid_coverage_0").value == "unknown"
    assert app_test.selectbox(key="ops_bid_mapping_status_0").value == "unmapped"
    assert app_test.selectbox(key="ops_bid_basis_0").value == ""
    assert app_test.selectbox(key="ops_contract_alignment").value == "unreviewed"
    assert app_test.selectbox(key="ops_final_alignment").value == "unreviewed"
    assert app_test.selectbox(key="ops_final_paid_source").value == ""
    assert app_test.checkbox(key="ops_final_line_include_0").value is False
    assert app_test.text_input(key="ops_final_line_unit_0").value == ""
    from realbooks_cost_model.evaluation.property_operations import (
        OperationalLearningStore,
    )

    store = OperationalLearningStore(operational_store)
    assert len(store.list("estimate")) == 1
    assert store.list("bid") == []
    assert store.list("outcome") == []


def test_apptest_switching_to_detailed_preserves_editable_rows(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv(
        "REALBOOKS_PROPERTY_ESTIMATE_STORE", str(tmp_path / "properties.sqlite")
    )
    app_test = AppTest.from_file(str(_APP_PATH), default_timeout=30).run()
    app_test.selectbox(key="quick_kitchen").select("Full kitchen replacement")
    app_test.button(key="quick_generate_basket").click().run()
    assert "Itemized budget basket (1 scopes)" in _rendered_text(app_test)
    app_test.radio(key="property_estimate_mode").set_value("detailed").run()
    assert not app_test.exception
    assert "Itemized budget basket (1 scopes)" in _rendered_text(app_test)
    assert len(app_test.selectbox(key="property_add_scope").options) >= 1
    app_test.selectbox(key="property_add_category").select("Exterior").run()
    app_test.selectbox(key="property_add_scope").set_value("exterior__vinyl_siding").run()
    assert app_test.checkbox(key="property_add_construction_confirmed").value is False
    app_test.button(key="property_add_scope_button").click().run()
    assert "Itemized budget basket (2 scopes)" in _rendered_text(app_test)
    duplicate_buttons = [button for button in app_test.button if button.label == "Duplicate"]
    duplicate_buttons[0].click().run()
    assert "Itemized budget basket (3 scopes)" in _rendered_text(app_test)
    remove_buttons = [button for button in app_test.button if button.label == "Remove"]
    remove_buttons[0].click().run()
    assert "Itemized budget basket (2 scopes)" in _rendered_text(app_test)


def test_apptest_general_contractor_range_guidance_and_outcome_update(
    tmp_path, monkeypatch
) -> None:
    app_test = _drive_line_item_scenario(
        tmp_path,
        monkeypatch,
        sub_category_label="General Contractor",
        location="34293",
    )
    rendered = _rendered_text(app_test)
    assert "Validated predictive interval" in rendered
    assert "$154 – $9,098" in rendered
    assert "$527 – $3,360" in rendered
    assert "Support: 106" in rendered
    assert "PLANNING_ESTIMATE_AVAILABLE" in rendered
    assert "Interval severity: `VERY_BROAD`" in rendered
    assert "may not change the current estimate" in rendered
    assert "production weight: 0.0" in rendered
    assert "Get a written quote before budgeting" in rendered
    assert "Outcome recording" in rendered
    assert app_test.number_input(key="actual_amount").label == "Documented outcome amount"

    app_test.number_input(key="actual_amount").set_value(2000.0)
    app_test.selectbox(key="outcome_status").select("completed")
    app_test.selectbox(key="actual_source").select("receipt")
    app_test.button(key="save_outcome").click().run()
    assert [message.value for message in app_test.success] == [
        "Outcome saved to the original estimate request."
    ]
    store_path = Path(os.environ["REALBOOKS_ESTIMATE_REQUEST_STORE"])
    captured = pd.read_csv(store_path)
    assert len(captured) == 1
    assert captured.loc[0, "actual_invoice_amount"] == 2000.0
    assert captured.loc[0, "actual_source"] == "receipt"


def test_apptest_handyman_surfaces_review_fallback_and_quote_guidance(
    tmp_path, monkeypatch
) -> None:
    app_test = _drive_line_item_scenario(
        tmp_path,
        monkeypatch,
        sub_category_label="Handyman",
        location="34231",
    )
    rendered = _rendered_text(app_test)
    assert "$50 – $2,967" in rendered
    assert "$52 – $7,062" in rendered
    assert "LOW_CONFIDENCE_PLANNING_ESTIMATE" in rendered
    assert "recognized subcategory has limited direct evidence" in rendered
    assert "fewer than 25 positive billing events" in rendered
    assert "Interval severity: `VERY_BROAD`" in rendered
    assert "Partially Pooled Subcategory (handyman)" in rendered
    assert "Geography diagnostic — not a pricing input" in rendered
    assert "Get a written quote before budgeting" in rendered
    assert "Outcome recording" in rendered
    assert app_test.button(key="save_outcome").label == "Save outcome to this request"


class _RenderRecorder:
    def __init__(self) -> None:
        self.values: list[str] = []

    def markdown(self, value, **_kwargs) -> None:
        self.values.append(str(value))

    def error(self, value, **_kwargs) -> None:
        self.values.append(str(value))

    def warning(self, value, **_kwargs) -> None:
        self.values.append(str(value))

    def write(self, value, **_kwargs) -> None:
        self.values.append(str(value))

    def caption(self, value, **_kwargs) -> None:
        self.values.append(str(value))


def test_global_abstention_renderer_has_no_normal_estimate_card(tmp_path) -> None:
    from realbooks_cost_model.data.estimate_requests import EstimateRequestStore
    from realbooks_cost_model.pricing.positive_billing_estimator import load_estimator

    transactions, _ = _require_local_observed_demo_data()
    response = demo.run_estimate(
        transactions,
        estimate_grain="individual_expense",
        service_category="unseen_category",
        sub_category="unseen_subcategory",
        room_or_job_type=None,
        finish_tier=None,
        quantity=None,
        purchase_channel="unknown",
        location="34293",
        store=EstimateRequestStore(tmp_path / "abstained.csv"),
        positive_billing_estimator=load_estimator(
            "artifacts/positive_billing_estimator.json"
        ),
    )
    recorder = _RenderRecorder()
    demo._render_planning_range(recorder, response, "Unseen", "34293")
    demo._render_historical_range(recorder, response)
    rendered = "\n".join(recorder.values)
    assert "Estimate unavailable" in rendered
    assert "ABSTAIN_INSUFFICIENT_EVIDENCE" in rendered
    assert "No validated point estimate or predictive interval" in rendered
    assert "Requested scope information" in rendered
    assert "DESCRIPTIVE_REFERENCE_NOT_A_VALIDATED_ESTIMATE" in rendered
    assert "Global historical median" in rendered
    assert "rb-range-card" not in rendered
