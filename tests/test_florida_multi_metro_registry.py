from realbooks_cost_model.external.florida_multi_metro.schemas import FloridaMultiMetroCostRole
from realbooks_cost_model.external.florida_multi_metro.source_registry import (
    FLORIDA_MULTI_METRO_SOURCES,
    get_source,
    training_eligible_source_ids,
    validate_source_registry,
)


def test_registry_contains_required_sources_and_roles() -> None:
    validate_source_registry()
    by_id = {source.source_id: source for source in FLORIDA_MULTI_METRO_SOURCES}

    assert set(by_id) == {
        "orlando_permits",
        # Miami + St. Petersburg permit adapters added 2026-07-11 (metro
        # support gate work); Tampa-city and Jacksonville resist automation
        # and are documented in st_petersburg_permits.known_limitations.
        "miami_permits",
        "st_petersburg_permits",
        "census_bps",
        "fdor_parcels",
        "bls_oews",
        "bls_ppi",
        "fhfa_hpi",
    }
    assert by_id["orlando_permits"].cost_role == FloridaMultiMetroCostRole.EXTERNAL_BENCHMARK_OBSERVATION
    assert by_id["miami_permits"].cost_role == FloridaMultiMetroCostRole.EXTERNAL_BENCHMARK_OBSERVATION
    assert by_id["st_petersburg_permits"].cost_role == FloridaMultiMetroCostRole.EXTERNAL_BENCHMARK_OBSERVATION
    assert by_id["census_bps"].cost_role == FloridaMultiMetroCostRole.AGGREGATE_MARKET_CONTEXT
    assert by_id["fdor_parcels"].cost_role == FloridaMultiMetroCostRole.PROPERTY_CONTEXT
    assert by_id["bls_oews"].cost_role == FloridaMultiMetroCostRole.LABOR_COST_INDEX
    assert by_id["bls_ppi"].cost_role == FloridaMultiMetroCostRole.MATERIAL_TIME_INDEX
    assert by_id["fhfa_hpi"].cost_role == FloridaMultiMetroCostRole.DEMAND_PRESSURE_INDEX


def test_registry_has_no_training_eligible_external_sources() -> None:
    assert training_eligible_source_ids() == set()
    assert all(not source.training_observation_eligible for source in FLORIDA_MULTI_METRO_SOURCES)


def test_registry_documents_limitations_and_credential_posture() -> None:
    # Verification passes are explicit dates, one per registry review:
    # 2026-07-01 (original six sources), 2026-07-11 (Miami + St. Petersburg).
    recorded_verification_passes = {"2026-07-01", "2026-07-11"}
    for source in FLORIDA_MULTI_METRO_SOURCES:
        assert source.known_limitations
        assert source.requires_credentials is False
        assert source.last_verified_date.isoformat() in recorded_verification_passes


def test_get_source_rejects_unknown_id() -> None:
    try:
        get_source("missing")
    except KeyError as exc:
        assert exc.args == ("missing",)
    else:
        raise AssertionError("Expected missing source ID to raise KeyError.")
