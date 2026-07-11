"""Fixture tests for the Miami and St. Petersburg permit normalizers.

Fixtures mirror the live schemas verified 2026-07-11 (Miami: ArcGIS
FeatureServer epoch-millis dates, string costs, explicit PropertyType;
St. Pete: MapServer YYMMDD dates, CONSTRUCTIONVALUE, NONRESID descriptors).
The default suite stays offline: no network calls here.
"""

from datetime import date

from realbooks_cost_model.external.florida_multi_metro.miami_permits import (
    is_residential_miami,
    normalize_miami_permit_row,
    parse_esri_date,
)
from realbooks_cost_model.external.florida_multi_metro.st_petersburg_permits import (
    is_residential_st_petersburg,
    normalize_st_petersburg_permit_row,
    parse_yymmdd,
)


def test_parse_esri_date_handles_epoch_millis_and_iso() -> None:
    assert parse_esri_date(1783718040000) == date(2026, 7, 10)
    assert parse_esri_date("2026-01-15T00:00:00") == date(2026, 1, 15)
    assert parse_esri_date(None) is None
    assert parse_esri_date("") is None


def test_normalize_miami_permit_row_preserves_benchmark_guardrails() -> None:
    record = normalize_miami_permit_row(
        {
            "PermitNumber": "BD26016396001MA001",
            "IssuedDate": 1783718040000,
            "FirstSubmissionDate": 1780000000000,
            "ScopeofWork": "MECHANICAL",
            "WorkItems": "AC CHANGEOUT",
            "PropertyType": "Residential",
            "TotalCost": "5232.4",
            "RemodelingCost": None,
            "DeliveryAddress": "2001 BISCAYNE BLVD # 3608",
            "FolioNumber": 132300724110,
            "BuildingPermitStatusDescription": "Active",
        }
    )

    assert record.source_id == "miami_permits"
    assert record.metro == "Miami-Fort Lauderdale-West Palm Beach, FL"
    assert record.issued_date == date(2026, 7, 10)
    assert record.declared_valuation == 5232.4
    assert record.normalized_scope_category == "hvac"  # mechanical keyword
    assert record.residential_flag is True
    assert record.parcel_id == "132300724110"
    assert record.training_observation_eligible is False
    assert any("applicant" in note.lower() or "not invoice" in note.lower()
               for note in record.limitations)


def test_miami_residential_classification_is_explicit_not_keyword() -> None:
    assert is_residential_miami({"PropertyType": "Residential"}) is True
    assert is_residential_miami({"PropertyType": "Commercial"}) is False
    assert is_residential_miami({}) is False  # unknown never defaults to residential


def test_parse_yymmdd_handles_st_pete_dates() -> None:
    assert parse_yymmdd("190104") == date(2019, 1, 4)
    assert parse_yymmdd("211231") == date(2021, 12, 31)
    assert parse_yymmdd("") is None
    assert parse_yymmdd("bogus") is None


def test_normalize_st_petersburg_row_preserves_benchmark_guardrails() -> None:
    record = normalize_st_petersburg_permit_row(
        {
            "APPLICATIONYEAR": "19",
            "APPLICATIONNUMBER": "1000123",
            "APPLICATIONPARAM": "19-1000123",
            "PERMITTYPE": "BRES",
            "PERMITDESCRIPTION": "BUILDING/RESIDENTIAL",
            "PERMITISSUEDATE": "190215",
            "APPLICATIONTYPE": "ARES",
            "APPLICATIONDESC": "RESIDENTIAL RENOV/ALTERATIONS",
            "APPLICATIONSTATUS": "AP",
            "CONTRACTOR": "EXAMPLE BUILDERS LLC",
            "ADDRESS": "100 EXAMPLE ST N",
            "PIN": "123456789",
            "CONSTRUCTIONVALUE": "42,000",
        }
    )

    assert record.source_id == "st_petersburg_permits"
    assert record.metro == "Tampa-St. Petersburg-Clearwater, FL"
    assert record.issued_date == date(2019, 2, 15)
    assert record.declared_valuation == 42000.0
    assert record.normalized_scope_category == "renovation"
    assert record.residential_flag is True
    assert record.training_observation_eligible is False
    # The stale-window limitation must ride on every row.
    assert any("2019-2021" in note for note in record.limitations)


def test_st_pete_nonresid_descriptor_is_not_misread_as_residential() -> None:
    """'NONRESID...' contains the substring 'resid' — the classifier must not
    be fooled by it."""
    assert is_residential_st_petersburg(
        {"APPLICATIONDESC": "NONRESID/NONHOUSEKEEPING RENOV/ALTERATIONS"}
    ) is False
    assert is_residential_st_petersburg(
        {"APPLICATIONDESC": "RESIDENTIAL RENOV/ALTERATIONS"}
    ) is True
    assert is_residential_st_petersburg({}) is False
