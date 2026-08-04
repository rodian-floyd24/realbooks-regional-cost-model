from __future__ import annotations

from datetime import datetime, timezone

import pytest

from realbooks_cost_model.pricing.property_estimator import (
    CATALOG_FALLBACK_MEDIAN_VERSION,
    EstimateMode,
    InspectionCompleteness,
    PropertyEstimateInput,
    ScopeLineInput,
    StaleEstimateError,
    estimate_input_fingerprint,
    require_fresh_estimate,
)


def request(**updates: object) -> PropertyEstimateInput:
    values = dict(
        property_id="property-1",
        project_id="project-1",
        property_zip="01234",
        state="FL",
        property_square_feet=1200.0,
        property_year_built=1980,
        finish_level="standard",
        estimate_mode=EstimateMode.detailed,
        inspection_completeness=InspectionCompleteness.partial,
        structural_work=False,
        selected_contingency_rate=0.15,
        scope_lines=[ScopeLineInput(line_id="line-1", scope_id="paint__interior", quantity=1.0, unit="job", job_type=None)],
    )
    values.update(updates)
    return PropertyEstimateInput.model_validate(values)


def fingerprint(value: PropertyEstimateInput):
    return estimate_input_fingerprint(value, catalog_version="catalog.v1", median_artifact_version=CATALOG_FALLBACK_MEDIAN_VERSION, as_of_year=2026)


def test_fingerprint_is_deterministic_preserves_null_zip_and_order() -> None:
    first = fingerprint(request())
    second = fingerprint(request())
    assert first.canonical_input_sha256 == second.canonical_input_sha256
    assert first.canonical_payload["property"]["property_zip"] == "01234"
    assert first.canonical_payload["ordered_basket"][0]["job_type"] is None
    reversed_request = request(scope_lines=[
        ScopeLineInput(line_id="a", scope_id="paint__interior", quantity=1, unit="job"),
        ScopeLineInput(line_id="b", scope_id="paint__interior", quantity=1, unit="job"),
    ])
    reversed_hash = fingerprint(reversed_request).canonical_input_sha256
    reversed_request.scope_lines.reverse()
    assert fingerprint(reversed_request).canonical_input_sha256 != reversed_hash


@pytest.mark.parametrize("field,value", [
    ("property_id", "property-2"), ("project_id", "project-2"),
    ("property_zip", "01235"), ("state", "OH"),
    ("selected_contingency_rate", 0.2),
])
def test_each_property_governed_input_changes_hash(field: str, value: object) -> None:
    assert fingerprint(request()).canonical_input_sha256 != fingerprint(request(**{field: value})).canonical_input_sha256


def test_stale_error_reports_changed_field() -> None:
    from realbooks_cost_model.pricing.property_estimator import calculate_property_estimate
    from realbooks_cost_model.pricing.scope_catalog import load_scope_catalog

    example_catalog = load_scope_catalog()
    original = request()
    # Use a real controlled scope supplied by the fixture catalog.
    entry = next(iter(example_catalog.entries.values()))
    original.scope_lines = [ScopeLineInput(line_id="line-1", scope_id=entry.scope_id, quantity=entry.basis_quantity, unit=entry.unit)]
    estimate = calculate_property_estimate(original, catalog=example_catalog, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    changed = original.model_copy(update={"property_zip": "01235"}, deep=True)
    current = estimate_input_fingerprint(changed, catalog_version=example_catalog.version, as_of_year=2026)
    with pytest.raises(StaleEstimateError) as raised:
        require_fresh_estimate(estimate, current)
    assert "property.property_zip" in raised.value.changed_fields
