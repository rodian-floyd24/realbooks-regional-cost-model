"""Canonical registry for Florida multi-metro support sources."""

from __future__ import annotations

from datetime import date

from realbooks_cost_model.external.florida_multi_metro.schemas import (
    FetchStatus,
    FloridaMultiMetroCostRole,
    FloridaMultiMetroSourceRecord,
    FloridaMultiMetroSourceType,
    TermsStatus,
)

VERIFIED_DATE = date(2026, 7, 1)


FLORIDA_MULTI_METRO_SOURCES: tuple[FloridaMultiMetroSourceRecord, ...] = (
    FloridaMultiMetroSourceRecord(
        source_id="orlando_permits",
        source_name="City of Orlando Permit Applications Open Data",
        source_url="https://data.cityoforlando.net/Permitting/Permit-Applications/ryhf-m453",
        provider="City of Orlando",
        geographic_grain="permit/address/parcel",
        temporal_grain="permit event date",
        record_grain="permit application",
        cost_role=FloridaMultiMetroCostRole.EXTERNAL_BENCHMARK_OBSERVATION,
        source_type=FloridaMultiMetroSourceType.MUNICIPAL_PERMIT_OPEN_DATA,
        training_observation_eligible=False,
        requires_credentials=False,
        terms_status=TermsStatus.DOCUMENTED_PUBLIC,
        fetch_status=FetchStatus.LIVE_OPTIONAL,
        last_verified_date=VERIFIED_DATE,
        known_limitations=(
            "Declared permit valuation is applicant/self-reported and not invoice truth.",
            "Permit scope is one aggregate record, not RealBooks line-item cost.",
        ),
    ),
    FloridaMultiMetroSourceRecord(
        source_id="miami_permits",
        source_name="City of Miami Building Permits Since 2014 (Open Data GIS)",
        source_url="https://datahub-miamigis.opendata.arcgis.com/datasets/building-permits-since-2014",
        provider="City of Miami",
        geographic_grain="permit/address/folio",
        temporal_grain="permit event date",
        record_grain="permit application",
        cost_role=FloridaMultiMetroCostRole.EXTERNAL_BENCHMARK_OBSERVATION,
        source_type=FloridaMultiMetroSourceType.MUNICIPAL_PERMIT_OPEN_DATA,
        training_observation_eligible=False,
        requires_credentials=False,
        terms_status=TermsStatus.DOCUMENTED_PUBLIC,
        fetch_status=FetchStatus.LIVE_OPTIONAL,
        last_verified_date=date(2026, 7, 11),
        known_limitations=(
            "Declared permit valuation (TotalCost) is applicant/self-reported and not invoice truth.",
            "Permit scope is one aggregate record, not RealBooks line-item cost.",
        ),
    ),
    FloridaMultiMetroSourceRecord(
        source_id="st_petersburg_permits",
        source_name="City of St. Petersburg DSD PermitsExternal (Renovation layer)",
        source_url="https://egis.stpete.org/arcgis/rest/services/ServicesDSD/PermitsExternal/MapServer",
        provider="City of St. Petersburg",
        geographic_grain="permit/address/parcel",
        temporal_grain="permit issue date",
        record_grain="permit application",
        cost_role=FloridaMultiMetroCostRole.EXTERNAL_BENCHMARK_OBSERVATION,
        source_type=FloridaMultiMetroSourceType.MUNICIPAL_PERMIT_OPEN_DATA,
        training_observation_eligible=False,
        requires_credentials=False,
        terms_status=TermsStatus.DOCUMENTED_PUBLIC,
        fetch_status=FetchStatus.LIVE_OPTIONAL,
        last_verified_date=date(2026, 7, 11),
        known_limitations=(
            "Declared construction value is applicant/self-reported and not invoice truth.",
            "Published window is 2019-2021 renovations for one municipality in the Tampa CBSA.",
            "City of Tampa's own feed (CivicData CKAN) rejects automated API access "
            "(404/403 on documented endpoints, verified 2026-07-11) and Jacksonville "
            "publishes statistical PDFs only — both resist automation; manual-collection "
            "templates remain their path.",
        ),
    ),
    FloridaMultiMetroSourceRecord(
        source_id="census_bps",
        source_name="Census Building Permits Survey",
        source_url="https://www.census.gov/construction/bps/index.html",
        provider="U.S. Census Bureau",
        geographic_grain="state/county/cbsa/place",
        temporal_grain="month/year",
        record_grain="aggregate permit unit/valuation cell",
        cost_role=FloridaMultiMetroCostRole.AGGREGATE_MARKET_CONTEXT,
        source_type=FloridaMultiMetroSourceType.FEDERAL_STATISTICAL_SURVEY,
        training_observation_eligible=False,
        requires_credentials=False,
        terms_status=TermsStatus.DOCUMENTED_PUBLIC,
        fetch_status=FetchStatus.FIXTURE_ONLY,
        last_verified_date=VERIFIED_DATE,
        known_limitations=(
            "Aggregate new privately owned residential construction context.",
            "Not rehab invoice or line-item training truth.",
        ),
    ),
    FloridaMultiMetroSourceRecord(
        source_id="fdor_parcels",
        source_name="Florida DOR / Statewide Parcel Context",
        source_url="https://floridarevenue.com/property/Pages/DataPortal_RequestAssessmentRollGISData.aspx",
        provider="Florida Department of Revenue",
        geographic_grain="parcel",
        temporal_grain="assessment roll year",
        record_grain="parcel",
        cost_role=FloridaMultiMetroCostRole.PROPERTY_CONTEXT,
        source_type=FloridaMultiMetroSourceType.STATE_ADMINISTRATIVE_PARCEL,
        training_observation_eligible=False,
        requires_credentials=False,
        terms_status=TermsStatus.DOCUMENTED_PUBLIC,
        fetch_status=FetchStatus.FIXTURE_ONLY,
        last_verified_date=VERIFIED_DATE,
        known_limitations=(
            "Assessment values and parcel attributes are property context only.",
            "Parcel values are not rehab costs.",
            "Full statewide downloads must not be committed.",
        ),
    ),
    FloridaMultiMetroSourceRecord(
        source_id="bls_oews",
        source_name="BLS OEWS Construction Trade Wages",
        source_url="https://www.bls.gov/oes/",
        provider="U.S. Bureau of Labor Statistics",
        geographic_grain="metro x occupation",
        temporal_grain="annual",
        record_grain="occupation wage estimate",
        cost_role=FloridaMultiMetroCostRole.LABOR_COST_INDEX,
        source_type=FloridaMultiMetroSourceType.FEDERAL_STATISTICAL_INDEX,
        training_observation_eligible=False,
        requires_credentials=False,
        terms_status=TermsStatus.DOCUMENTED_PUBLIC,
        fetch_status=FetchStatus.FIXTURE_ONLY,
        last_verified_date=VERIFIED_DATE,
        known_limitations=(
            "OEWS excludes self-employed and 1099 contractors.",
            "Labor input price index, not contractor invoice truth.",
        ),
    ),
    FloridaMultiMetroSourceRecord(
        source_id="bls_ppi",
        source_name="BLS PPI Construction Materials",
        source_url="https://www.bls.gov/ppi/",
        provider="U.S. Bureau of Labor Statistics",
        geographic_grain="national series",
        temporal_grain="month/period",
        record_grain="price index period",
        cost_role=FloridaMultiMetroCostRole.MATERIAL_TIME_INDEX,
        source_type=FloridaMultiMetroSourceType.FEDERAL_STATISTICAL_INDEX,
        training_observation_eligible=False,
        requires_credentials=False,
        terms_status=TermsStatus.DOCUMENTED_PUBLIC,
        fetch_status=FetchStatus.FIXTURE_ONLY,
        last_verified_date=VERIFIED_DATE,
        known_limitations=(
            "National material/time inflation context only.",
            "Does not identify local geography effects by itself.",
        ),
    ),
    FloridaMultiMetroSourceRecord(
        source_id="fhfa_hpi",
        source_name="FHFA House Price Index",
        source_url="https://www.fhfa.gov/data/hpi",
        provider="Federal Housing Finance Agency",
        geographic_grain="metro/county/ZIP where available",
        temporal_grain="quarter/month depending on file",
        record_grain="housing price index cell",
        cost_role=FloridaMultiMetroCostRole.DEMAND_PRESSURE_INDEX,
        source_type=FloridaMultiMetroSourceType.FEDERAL_STATISTICAL_INDEX,
        training_observation_eligible=False,
        requires_credentials=False,
        terms_status=TermsStatus.DOCUMENTED_PUBLIC,
        fetch_status=FetchStatus.FIXTURE_ONLY,
        last_verified_date=VERIFIED_DATE,
        known_limitations=(
            "Housing demand pressure is not construction cost.",
            "Use only as market-pressure context after validation.",
        ),
    ),
)


def get_sources() -> tuple[FloridaMultiMetroSourceRecord, ...]:
    return FLORIDA_MULTI_METRO_SOURCES


def get_source(source_id: str) -> FloridaMultiMetroSourceRecord:
    for source in FLORIDA_MULTI_METRO_SOURCES:
        if source.source_id == source_id:
            return source
    raise KeyError(source_id)


def validate_source_registry(
    sources: tuple[FloridaMultiMetroSourceRecord, ...] = FLORIDA_MULTI_METRO_SOURCES,
) -> None:
    ids = [source.source_id for source in sources]
    if len(ids) != len(set(ids)):
        raise ValueError("Florida multi-metro source IDs must be unique.")
    expected = {"orlando_permits", "census_bps", "fdor_parcels", "bls_oews", "bls_ppi", "fhfa_hpi"}
    missing = expected - set(ids)
    if missing:
        raise ValueError(f"Missing required Florida multi-metro sources: {sorted(missing)}")
    for source in sources:
        if not source.known_limitations:
            raise ValueError(f"{source.source_id} must document limitations.")
        if source.training_observation_eligible:
            raise ValueError(f"{source.source_id} may not be direct training truth.")


def training_eligible_source_ids() -> set[str]:
    return {source.source_id for source in FLORIDA_MULTI_METRO_SOURCES if source.training_observation_eligible}

