from datetime import date
import math

import pytest
from pydantic import ValidationError

from realbooks_cost_model.data.schemas import (
    ExternalBenchmarkCostRecord,
    RehabCostObservation,
    ZipCodeRecord,
)


def test_external_benchmark_cost_record_accepts_valid_record():
    record = ExternalBenchmarkCostRecord(
        service_category="flooring",
        sub_category="vinyl plank",
        city="Sarasota",
        state="fl",
        zip_code="03301",
        reported_low_price=2500,
        reported_median_price=4000,
        reported_high_price=7000,
        source_name="manual seed",
        source_url=None,
        collection_date=date(2026, 5, 27),
        notes="Synthetic benchmark fixture.",
    )

    assert record.state == "FL"
    assert record.zip_code == "03301"
    assert isinstance(record.zip_code, str)


def test_external_benchmark_cost_record_rejects_inconsistent_ranges():
    base_record = {
        "service_category": "flooring",
        "sub_category": "vinyl plank",
        "city": "Sarasota",
        "state": "FL",
        "zip_code": "34232",
        "source_name": "manual seed",
        "source_url": None,
        "collection_date": date(2026, 5, 27),
        "notes": "Synthetic benchmark fixture.",
    }

    with pytest.raises(ValidationError, match="reported_low_price"):
        ExternalBenchmarkCostRecord(
            **base_record,
            reported_low_price=5000,
            reported_median_price=4000,
            reported_high_price=7000,
        )

    with pytest.raises(ValidationError, match="reported_median_price"):
        ExternalBenchmarkCostRecord(
            **base_record,
            reported_low_price=2500,
            reported_median_price=8000,
            reported_high_price=7000,
        )

    with pytest.raises(ValidationError, match="reported_low_price"):
        ExternalBenchmarkCostRecord(
            **base_record,
            reported_low_price=9000,
            reported_median_price=None,
            reported_high_price=7000,
        )


def test_external_benchmark_cost_record_rejects_missing_price_range():
    with pytest.raises(ValidationError, match="At least one"):
        ExternalBenchmarkCostRecord(
            service_category="flooring",
            sub_category=None,
            city="Sarasota",
            state="FL",
            zip_code="34232",
            reported_low_price=None,
            reported_median_price=None,
            reported_high_price=None,
            source_name="manual seed",
            source_url=None,
            collection_date=date(2026, 5, 27),
            notes=None,
        )


def test_external_benchmark_cost_record_allows_empty_optional_zip_code():
    record = ExternalBenchmarkCostRecord(
        service_category="roofing",
        sub_category=None,
        city="Sarasota",
        state="FL",
        zip_code=" ",
        reported_low_price=None,
        reported_median_price=5000,
        reported_high_price=None,
        source_name="manual seed",
        source_url=None,
        collection_date=date(2026, 5, 27),
        notes=None,
    )

    assert record.zip_code is None


def test_zip_code_record_preserves_leading_zero_zip_code():
    record = ZipCodeRecord(
        zip_code="03301",
        city="Concord",
        county="Merrimack",
        state="nh",
        latitude=43.2081,
        longitude=-71.5376,
        median_home_value=425000,
        population_density=700,
    )

    assert record.zip_code == "03301"
    assert isinstance(record.zip_code, str)
    assert record.state == "NH"


def test_zip_code_record_rejects_out_of_bounds_coordinates():
    with pytest.raises(ValidationError):
        ZipCodeRecord(
            zip_code="34232",
            city="Sarasota",
            county="Sarasota",
            state="FL",
            latitude=91,
            longitude=-82.47,
        )

    with pytest.raises(ValidationError):
        ZipCodeRecord(
            zip_code="34232",
            city="Sarasota",
            county="Sarasota",
            state="FL",
            latitude=27.31,
            longitude=-181,
        )


def test_zip_code_record_rejects_empty_required_zip_code():
    with pytest.raises(ValidationError):
        ZipCodeRecord(
            zip_code="",
            city="Sarasota",
            county="Sarasota",
            state="FL",
        )


def test_rehab_cost_observation_accepts_supported_source_types():
    for source_type in [
        "seed",
        "external_benchmark",
        "live_transaction",
        "receipt_ocr",
        "manual",
    ]:
        observation = RehabCostObservation(
            observation_id=f"obs_{source_type}",
            project_id=None,
            investor_id=None,
            service_category="paint",
            sub_category=None,
            zip_code="03301",
            cost_value=1200,
            cost_unit="total_project",
            transaction_date=None,
            source_type=source_type,
        )

        assert observation.source_type == source_type
        assert observation.cost_unit == "total_project"
        assert observation.zip_code == "03301"


def test_rehab_cost_observation_normalizes_zip_source_type_and_cost_unit():
    observation = RehabCostObservation(
        observation_id="obs_1",
        project_id=None,
        investor_id=None,
        service_category="paint",
        sub_category=None,
        zip_code="34232-1234",
        cost_value=1200,
        cost_unit=" Total_Project ",
        transaction_date=None,
        source_type=" Manual ",
    )

    assert observation.zip_code == "34232"
    assert observation.cost_unit == "total_project"
    assert observation.source_type == "manual"


def test_rehab_cost_observation_rejects_negative_cost():
    with pytest.raises(ValidationError):
        RehabCostObservation(
            observation_id="obs_1",
            project_id=None,
            investor_id=None,
            service_category="paint",
            sub_category=None,
            zip_code="34205",
            cost_value=-1,
            cost_unit="total_project",
            transaction_date=None,
            source_type="manual",
        )


def test_external_benchmark_cost_record_rejects_negative_reported_cost():
    with pytest.raises(ValidationError):
        ExternalBenchmarkCostRecord(
            service_category="flooring",
            sub_category=None,
            city="Sarasota",
            state="FL",
            zip_code=None,
            reported_low_price=-10,
            reported_median_price=None,
            reported_high_price=None,
            source_name="manual seed",
            source_url=None,
            collection_date=date(2026, 5, 27),
            notes=None,
        )


def test_rehab_cost_observation_rejects_invalid_state_independent_source_type():
    with pytest.raises(ValidationError):
        RehabCostObservation(
            observation_id="obs_1",
            project_id=None,
            investor_id=None,
            service_category="paint",
            sub_category=None,
            zip_code="34205",
            cost_value=1200,
            cost_unit="total_project",
            transaction_date=None,
            source_type="spreadsheet_import",
        )


def test_rehab_cost_observation_rejects_unsupported_cost_unit():
    with pytest.raises(ValidationError):
        RehabCostObservation(
            observation_id="obs_1",
            project_id=None,
            investor_id=None,
            service_category="paint",
            sub_category=None,
            zip_code="34205",
            cost_value=1200,
            cost_unit="job",
            transaction_date=None,
            source_type="manual",
        )


@pytest.mark.parametrize("cost_value", [math.nan, math.inf, -math.inf])
def test_rehab_cost_observation_rejects_nonfinite_cost_value(cost_value):
    with pytest.raises(ValidationError):
        RehabCostObservation(
            observation_id="obs_1",
            project_id=None,
            investor_id=None,
            service_category="paint",
            sub_category=None,
            zip_code="34205",
            cost_value=cost_value,
            cost_unit="total_project",
            transaction_date=None,
            source_type="manual",
        )


def test_records_reject_invalid_state_abbreviation():
    with pytest.raises(ValidationError):
        ExternalBenchmarkCostRecord(
            service_category="roofing",
            sub_category=None,
            city="Sarasota",
            state="Florida",
            zip_code="34205",
            reported_low_price=None,
            reported_median_price=5000,
            reported_high_price=None,
            source_name="manual seed",
            source_url=None,
            collection_date=date(2026, 5, 27),
            notes=None,
        )
