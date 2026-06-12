import csv
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from realbooks_cost_model.external.angies_list_schema import (
    ANGIES_LIST_MANUAL_COLLECTION_COLUMNS,
    TEXT_PRESERVE_COLUMNS,
    AngiesListManualCollectionRecord,
)


def _valid_record_kwargs() -> dict:
    return {
        "service_category": "Roofing",
        "sub_category": "Repair",
        "city": "Sarasota",
        "state": "fl",
        "zip_code": "34232",
        "reported_low_price": 500,
        "reported_median_price": 1000,
        "reported_high_price": 1500,
        "source_name": "Manual public benchmark",
        "source_type": "external_benchmark",
        "source_url": "https://example.com/public-benchmark",
        "collection_date": date(2026, 5, 28),
        "notes": "Synthetic test row; not real pricing data.",
    }


def test_angies_manual_collection_record_accepts_valid_row():
    record = AngiesListManualCollectionRecord(**_valid_record_kwargs())

    assert record.state == "FL"
    assert record.zip_code == "34232"
    assert record.source_type == "external_benchmark"
    assert record.service_category == "Roofing"


@pytest.mark.parametrize("field_name", ["service_category", "source_name"])
def test_angies_manual_collection_record_rejects_blank_required_strings(field_name):
    kwargs = _valid_record_kwargs()
    kwargs[field_name] = "   "

    with pytest.raises(ValidationError):
        AngiesListManualCollectionRecord(**kwargs)


def test_angies_manual_collection_record_normalizes_blank_optional_strings_to_none():
    kwargs = _valid_record_kwargs()
    kwargs.update(
        {
            "sub_category": "   ",
            "city": "   ",
            "source_url": "   ",
            "notes": "   ",
        }
    )

    record = AngiesListManualCollectionRecord(**kwargs)

    assert record.sub_category is None
    assert record.city is None
    assert record.source_url is None
    assert record.notes is None
    assert record.state == "FL"


@pytest.mark.parametrize(
    "price_field",
    ["reported_low_price", "reported_median_price", "reported_high_price"],
)
def test_angies_manual_collection_record_rejects_negative_prices(price_field):
    kwargs = _valid_record_kwargs()
    kwargs[price_field] = -1

    with pytest.raises(ValidationError):
        AngiesListManualCollectionRecord(**kwargs)


def test_angies_manual_collection_record_rejects_missing_price_fields():
    kwargs = _valid_record_kwargs()
    kwargs.update(
        {
            "reported_low_price": None,
            "reported_median_price": None,
            "reported_high_price": None,
        }
    )

    with pytest.raises(ValidationError, match="At least one"):
        AngiesListManualCollectionRecord(**kwargs)


@pytest.mark.parametrize(
    ("updates", "message"),
    [
        (
            {"reported_low_price": 1100, "reported_median_price": 1000},
            "reported_low_price cannot exceed reported_median_price",
        ),
        (
            {"reported_median_price": 1600, "reported_high_price": 1500},
            "reported_median_price cannot exceed reported_high_price",
        ),
        (
            {
                "reported_low_price": 1600,
                "reported_median_price": None,
                "reported_high_price": 1500,
            },
            "reported_low_price cannot exceed reported_high_price",
        ),
    ],
)
def test_angies_manual_collection_record_rejects_inverted_price_ranges(updates, message):
    kwargs = _valid_record_kwargs()
    kwargs.update(updates)

    with pytest.raises(ValidationError, match=message):
        AngiesListManualCollectionRecord(**kwargs)


def test_angies_manual_collection_record_normalizes_blank_state_to_none():
    kwargs = _valid_record_kwargs()
    kwargs["state"] = "   "

    record = AngiesListManualCollectionRecord(**kwargs)

    assert record.state is None
    assert record.city == "Sarasota"
    assert record.zip_code == "34232"


def test_angies_manual_collection_record_rejects_invalid_state():
    kwargs = _valid_record_kwargs()
    kwargs["state"] = "ZZ"

    with pytest.raises(ValidationError):
        AngiesListManualCollectionRecord(**kwargs)


def test_angies_manual_collection_record_preserves_leading_zero_zip_and_allows_blank_zip():
    kwargs = _valid_record_kwargs()
    kwargs["zip_code"] = "03301"
    record = AngiesListManualCollectionRecord(**kwargs)
    assert record.zip_code == "03301"

    kwargs["zip_code"] = "   "
    record = AngiesListManualCollectionRecord(**kwargs)
    assert record.zip_code is None


def test_angies_manual_collection_record_rejects_invalid_zip():
    kwargs = _valid_record_kwargs()
    kwargs["zip_code"] = "34232.0"

    with pytest.raises(ValidationError):
        AngiesListManualCollectionRecord(**kwargs)


def test_angies_manual_collection_record_allows_source_attributed_national_benchmark():
    kwargs = _valid_record_kwargs()
    kwargs.update({"city": "   ", "state": "   ", "zip_code": "   "})
    kwargs["notes"] = "National public cost-guide range."

    record = AngiesListManualCollectionRecord(**kwargs)

    assert record.city is None
    assert record.state is None
    assert record.zip_code is None


def test_angies_manual_collection_record_rejects_unscoped_benchmark_without_geography():
    kwargs = _valid_record_kwargs()
    kwargs.update({"city": "   ", "state": "   ", "zip_code": "   ", "notes": "   "})

    with pytest.raises(ValidationError, match="source-attributed national benchmark"):
        AngiesListManualCollectionRecord(**kwargs)


def test_angies_list_manual_collection_columns_and_text_preserve_columns_are_explicit():
    assert ANGIES_LIST_MANUAL_COLLECTION_COLUMNS == [
        "service_category",
        "sub_category",
        "city",
        "state",
        "zip_code",
        "reported_low_price",
        "reported_median_price",
        "reported_high_price",
        "source_name",
        "source_url",
        "collection_date",
        "notes",
    ]
    assert "zip_code" in TEXT_PRESERVE_COLUMNS
    assert "source_url" in TEXT_PRESERVE_COLUMNS


def test_reference_angies_manual_benchmarks_parse_through_schema():
    path = Path("data/reference/angies_list_manual_benchmarks.csv")
    rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))

    assert len(rows) == 6

    records = []
    for row in rows:
        cleaned = {key: (value if value.strip() else None) for key, value in row.items()}
        cleaned["source_type"] = "external_benchmark"
        records.append(AngiesListManualCollectionRecord.model_validate(cleaned))

    drywall = next(record for record in records if record.service_category == "drywall")
    assert drywall.reported_median_price is None
    assert drywall.notes is not None
    assert "reported median not recorded" in drywall.notes


def test_external_package_exports_public_api():
    from realbooks_cost_model.external import (
        ANGIES_LIST_MANUAL_COLLECTION_COLUMNS as exported_columns,
    )
    from realbooks_cost_model.external import AngiesListManualCollectionRecord as exported_record
    from realbooks_cost_model.external import generate_angies_list_manual_template

    assert exported_columns
    assert exported_record is AngiesListManualCollectionRecord
    assert generate_angies_list_manual_template
