from datetime import date

import pytest
from pydantic import ValidationError

from realbooks_cost_model.external.florida_multi_metro.schemas import (
    FloridaMultiMetroCostRole,
    FloridaMultiMetroSourceRecord,
    FloridaMultiMetroSourceType,
    PermitBenchmarkObservation,
    TermsStatus,
    FetchStatus,
)


def test_permit_benchmark_observation_is_not_training_truth() -> None:
    observation = PermitBenchmarkObservation(
        source_id="orlando_permits",
        jurisdiction="City of Orlando",
        permit_number="P-1",
        declared_valuation=12500,
        normalized_scope_category="roofing",
        residential_flag=True,
        geographic_precision="address",
        limitations=("Applicant-declared valuation; not invoice truth.",),
    )

    assert observation.training_observation_eligible is False
    assert observation.cost_role == FloridaMultiMetroCostRole.EXTERNAL_BENCHMARK_OBSERVATION


def test_permit_requires_applicant_or_not_invoice_limitation() -> None:
    with pytest.raises(ValidationError):
        PermitBenchmarkObservation(
            source_id="orlando_permits",
            jurisdiction="City of Orlando",
            permit_number="P-1",
            declared_valuation=12500,
            normalized_scope_category="roofing",
            residential_flag=True,
            geographic_precision="address",
            limitations=("Useful benchmark.",),
        )


def test_context_source_cannot_be_marked_training_eligible() -> None:
    with pytest.raises(ValidationError):
        FloridaMultiMetroSourceRecord(
            source_id="bad",
            source_name="Bad source",
            source_url="https://example.test",
            provider="Example",
            geographic_grain="metro",
            temporal_grain="annual",
            record_grain="row",
            cost_role=FloridaMultiMetroCostRole.LABOR_COST_INDEX,
            source_type=FloridaMultiMetroSourceType.FEDERAL_STATISTICAL_INDEX,
            training_observation_eligible=True,
            requires_credentials=False,
            terms_status=TermsStatus.DOCUMENTED_PUBLIC,
            fetch_status=FetchStatus.FIXTURE_ONLY,
            last_verified_date=date(2026, 7, 1),
            known_limitations=("Not invoice truth.",),
        )


def test_permit_rejects_context_cost_role() -> None:
    with pytest.raises(ValidationError):
        PermitBenchmarkObservation(
            source_id="orlando_permits",
            jurisdiction="City of Orlando",
            permit_number="P-1",
            declared_valuation=12500,
            normalized_scope_category="roofing",
            residential_flag=True,
            geographic_precision="address",
            cost_role=FloridaMultiMetroCostRole.LABOR_COST_INDEX,
            limitations=("Applicant-declared valuation; not invoice truth.",),
        )
