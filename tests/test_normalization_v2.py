"""Auditable normalization-v2 numerical, temporal, and source-policy tests."""

from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from realbooks_cost_model.external.bitemporal import (
    BitemporalExternalFeature,
    ExternalFeatureStore,
    Mechanism,
    RevisionStatus,
    SourceRole,
)
from realbooks_cost_model.external.normalization_v2 import (
    AmountBasis,
    ComponentKind,
    GeographyLineageV2,
    IndexObservationV2,
    MarketFactorAuthorizationStatus,
    MarketFactorEvidenceV2,
    MarketEvidenceStatus,
    MarketIdentityV2,
    NormalizationAnchorV2,
    NormalizationInputV2,
    NormalizationStatus,
    PriceEffectiveInterval,
    TemporalIndexEvidenceV2,
    TemporalEvidenceStatus,
    build_normalization_records_v2,
    display_currency,
    normalization_input_from_canonical_record,
    normalize_v2,
    resolve_temporal_evidence_as_of,
    validate_normalization_record_integrity,
)


UTC = timezone.utc
HASH_A = "a" * 64
HASH_B = "b" * 64


def _geography(
    *, available_at: datetime = datetime(2026, 1, 1, tzinfo=UTC)
) -> GeographyLineageV2:
    return GeographyLineageV2(
        publisher="U.S. Census Bureau public fixture",
        publication_vintage="2025-boundaries",
        publication_as_of=available_at,
        artifact_sha256=HASH_A,
    )


def _anchor() -> NormalizationAnchorV2:
    return NormalizationAnchorV2(
        market_id="anchor:us",
        period="2026-Q2",
        effective_from=date(2026, 4, 1),
        effective_to=date(2026, 6, 30),
        geography_lineage=_geography(),
    )


def _identity() -> MarketIdentityV2:
    return MarketIdentityV2(
        market_id="market:st-louis",
        market_level="cbsa",
        resolution_method="source_declared",
        confidence=Decimal("1"),
        geography_lineage=_geography(),
    )


def _observation(
    *,
    period: str,
    value: str,
    component: ComponentKind = ComponentKind.MATERIAL,
    available_at: datetime = datetime(2026, 7, 1, tzinfo=UTC),
) -> IndexObservationV2:
    start = date.fromisoformat(f"{period}-01")
    next_month = (
        date(start.year + 1, 1, 1)
        if start.month == 12
        else date(start.year, start.month + 1, 1)
    )
    return IndexObservationV2(
        series_id="WPU081",
        publisher="U.S. Bureau of Labor Statistics",
        publication_vintage=available_at.date().isoformat(),
        publication_as_of=available_at,
        period=period,
        period_effective_from=start,
        period_effective_to=next_month - timedelta(days=1),
        value=Decimal(value),
        component_kind=component,
        price_basis="construction_material_input",
        revision_policy="latest_revised_or_final_available_as_of",
        artifact_sha256=HASH_B,
    )


def _temporal(
    source: str = "100",
    target: str = "110",
    *,
    component: ComponentKind = ComponentKind.MATERIAL,
) -> TemporalIndexEvidenceV2:
    return TemporalIndexEvidenceV2(
        source=_observation(period="2025-06", value=source, component=component),
        target=_observation(period="2026-06", value=target, component=component),
    )


def _request(**updates: object) -> NormalizationInputV2:
    values: dict[str, object] = {
        "input_record_id": "evidence_public_1",
        "source_system": "public_fixture",
        "raw_nominal_value": Decimal("200"),
        "currency": "USD",
        "amount_basis": AmountBasis.UNIT_COST,
        "component_kind": ComponentKind.MATERIAL,
        "price_basis": "construction_material_input",
        "price_effective": PriceEffectiveInterval(
            effective_from=date(2025, 6, 1),
            effective_to=date(2025, 6, 30),
            resolution="source_documented_interval",
        ),
        "source_market": _identity(),
        "anchor": _anchor(),
        "temporal_evidence": _temporal(),
        "as_of": datetime(2026, 8, 1, tzinfo=UTC),
        "source_artifact_sha256": HASH_A,
    }
    values.update(updates)
    return NormalizationInputV2(**values)


def test_target_over_source_ratio_handles_inflation_and_deflation_exactly() -> None:
    inflation = normalize_v2(_request())
    deflation = normalize_v2(_request(temporal_evidence=_temporal("120", "60")))

    assert inflation.temporal_factor == Decimal("1.1")
    assert inflation.time_normalized_value == Decimal("220.0")
    assert deflation.temporal_factor == Decimal("0.5")
    assert deflation.time_normalized_value == Decimal("100.0")
    assert inflation.raw_nominal_value == Decimal("200")
    assert inflation.temporal_evidence_status == TemporalEvidenceStatus.APPLIED
    assert inflation.market_evidence_status == MarketEvidenceStatus.IDENTITY_ONLY


def test_same_period_is_auditable_factor_one_and_rounding_is_final_only() -> None:
    same = TemporalIndexEvidenceV2(
        source=_observation(period="2026-06", value="3"),
        target=_observation(period="2026-06", value="3"),
    )
    result = normalize_v2(
        _request(
            raw_nominal_value=Decimal("10.005"),
            price_effective=PriceEffectiveInterval(
                effective_from=date(2026, 6, 1),
                effective_to=date(2026, 6, 30),
                resolution="source_documented_interval",
            ),
            temporal_evidence=same,
        )
    )

    assert result.temporal_factor == Decimal("1")
    assert result.time_normalized_value == Decimal("10.005")
    assert "same_period_documented_factor_one" in result.reason_codes
    assert display_currency(result.time_normalized_value, currency="USD") == "10.01"
    assert result.calculation_precision == "decimal_unrounded"


def test_component_and_price_basis_mismatch_fail_closed() -> None:
    component = normalize_v2(
        _request(component_kind=ComponentKind.LABOR, temporal_evidence=_temporal())
    )
    basis = normalize_v2(_request(price_basis="installed_all_in"))

    assert component.status == NormalizationStatus.INELIGIBLE
    assert "temporal_component_mismatch" in component.reason_codes
    assert basis.status == NormalizationStatus.INELIGIBLE
    assert "temporal_price_basis_mismatch" in basis.reason_codes
    assert component.temporal_factor is None
    assert basis.time_normalized_value is None


def test_unknown_structure_and_unbound_index_periods_fail_closed() -> None:
    unknown = normalize_v2(
        _request(
            amount_basis=AmountBasis.UNKNOWN,
            component_kind=ComponentKind.UNKNOWN,
            price_basis="unknown",
        )
    )
    source_period = normalize_v2(
        _request(
            temporal_evidence=TemporalIndexEvidenceV2(
                source=_observation(period="1900-01", value="100"),
                target=_observation(period="2026-06", value="200"),
            )
        )
    )
    target_period = normalize_v2(
        _request(
            temporal_evidence=TemporalIndexEvidenceV2(
                source=_observation(period="2025-06", value="100"),
                target=_observation(period="2099-01", value="200"),
            )
        )
    )

    assert unknown.temporal_factor is None
    assert {"unknown_amount_basis", "unknown_component_kind", "unknown_price_basis"} <= set(
        unknown.reason_codes
    )
    assert source_period.temporal_factor is None
    assert "source_effective_time_index_period_mismatch" in source_period.reason_codes
    assert target_period.temporal_factor is None
    assert "target_index_anchor_period_mismatch" in target_period.reason_codes


def test_missing_effective_time_and_double_adjustment_do_not_become_factor_one() -> None:
    missing_time = normalize_v2(_request(price_effective=None))
    repeated = normalize_v2(
        _request(
            already_time_normalized=True,
            adjustment_dependencies=("legacy-adjustment:v1",),
        )
    )

    assert missing_time.temporal_factor is None
    assert "missing_price_effective_time" in missing_time.reason_codes
    assert repeated.temporal_factor is None
    assert "already_time_normalized_no_double_adjustment" in repeated.reason_codes


def test_missing_raw_value_emits_ineligible_record_while_invalid_numbers_fail() -> None:
    missing = normalize_v2(_request(raw_nominal_value=None))

    assert missing.raw_nominal_value is None
    assert missing.time_normalized_value is None
    assert missing.status == NormalizationStatus.INELIGIBLE
    assert "missing_raw_nominal_value" in missing.reason_codes
    with pytest.raises(ValidationError):
        _request(raw_nominal_value=Decimal("-0.01"))
    with pytest.raises(ValidationError):
        _temporal("0", "110")
    with pytest.raises(ValidationError):
        _request(currency="US dollars")


def test_market_identity_only_has_no_price_effect() -> None:
    result = normalize_v2(_request(temporal_evidence=None))

    assert result.market_factor == Decimal("1")
    assert result.time_normalized_value is None
    assert result.market_time_normalized_value is None
    assert "market_identity_only_no_price_effect" in result.reason_codes


def test_authorized_market_factor_is_separate_and_uses_target_over_source() -> None:
    evidence = MarketFactorEvidenceV2(
        series_id="candidate-market-series",
        series_version="candidate.v1",
        publisher="public-fixture-publisher",
        publication_vintage="2026-07-final",
        publication_as_of=datetime(2026, 7, 15, tzinfo=UTC),
        revision_policy="frozen_final_vintage",
        component_kind=ComponentKind.MATERIAL,
        price_basis="construction_material_input",
        source_market_id="market:st-louis",
        target_market_id="anchor:us",
        source_factor=Decimal("0.8"),
        target_factor=Decimal("1.0"),
        evidence_status=MarketFactorAuthorizationStatus.AUTHORIZED_CANDIDATE,
        artifact_sha256=HASH_B,
    )
    result = normalize_v2(_request(market_evidence=evidence))

    assert result.temporal_factor == Decimal("1.1")
    assert result.market_factor == Decimal("1.25")
    assert result.time_normalized_value == Decimal("220.0")
    assert result.market_time_normalized_value == Decimal("275.000")
    assert result.status == NormalizationStatus.CANDIDATE
    assert result.market_evidence_status == MarketEvidenceStatus.CANDIDATE_APPLIED


def test_market_factor_requires_governed_status_and_available_vintage() -> None:
    values = {
        "series_id": "candidate-market-series",
        "series_version": "candidate.v1",
        "publisher": "public-fixture-publisher",
        "publication_vintage": "2099-final",
        "publication_as_of": datetime(2099, 1, 1, tzinfo=UTC),
        "revision_policy": "frozen_final_vintage",
        "component_kind": ComponentKind.MATERIAL,
        "price_basis": "construction_material_input",
        "source_market_id": "market:st-louis",
        "target_market_id": "anchor:us",
        "source_factor": Decimal("0.8"),
        "target_factor": Decimal("1.0"),
        "evidence_status": MarketFactorAuthorizationStatus.AUTHORIZED_CANDIDATE,
        "artifact_sha256": HASH_B,
    }
    future = normalize_v2(_request(market_evidence=MarketFactorEvidenceV2(**values)))

    assert future.market_factor is None
    assert "market_evidence_future_vintage" in future.reason_codes
    with pytest.raises(ValidationError):
        MarketFactorEvidenceV2(**{**values, "evidence_status": "unreviewed"})


def test_future_geography_vintage_blocks_market_identity_and_factor() -> None:
    future_identity = _identity().model_copy(
        update={
            "geography_lineage": _geography(
                available_at=datetime(2099, 1, 1, tzinfo=UTC)
            )
        }
    )
    evidence = MarketFactorEvidenceV2(
        series_id="candidate-market-series",
        series_version="candidate.v1",
        publisher="public-fixture-publisher",
        publication_vintage="2026-final",
        publication_as_of=datetime(2026, 7, 1, tzinfo=UTC),
        revision_policy="frozen_final_vintage",
        component_kind=ComponentKind.MATERIAL,
        price_basis="construction_material_input",
        source_market_id="market:st-louis",
        target_market_id="anchor:us",
        source_factor=Decimal("1"),
        target_factor=Decimal("2"),
        evidence_status=MarketFactorAuthorizationStatus.AUTHORIZED_CANDIDATE,
        artifact_sha256=HASH_B,
    )
    result = normalize_v2(
        _request(source_market=future_identity, market_evidence=evidence)
    )

    assert result.status == NormalizationStatus.INELIGIBLE
    assert result.market_factor is None
    assert result.market_time_normalized_value is None
    assert "source_market_geography_future_vintage" in result.reason_codes


def test_market_double_adjustment_is_blocked_even_without_new_market_evidence() -> None:
    result = normalize_v2(
        _request(
            market_evidence=None,
            already_market_normalized=True,
            adjustment_dependencies=("market-adjustment:v1",),
        )
    )

    assert result.market_factor is None
    assert result.market_time_normalized_value is None
    assert result.market_evidence_status == MarketEvidenceStatus.BLOCKED
    assert "already_market_normalized_no_double_adjustment" in result.reason_codes
    with pytest.raises(ValidationError, match="dependency lineage"):
        _request(already_market_normalized=True)


@pytest.mark.parametrize(
    ("source_system", "effective_period", "expected_reason"),
    [
        ("k5", "2023-01-01", "k5_no_vintage_safe_compatible_index"),
        (
            "faster_freedom",
            "2026-06",
            "faster_freedom_source_price_effective_time_unverified",
        ),
        ("realbooks", "2026-08-18", "realbooks_allowance_effective_time_missing"),
    ],
)
def test_current_source_dispositions_are_reason_coded_and_nominal(
    source_system: str, effective_period: str, expected_reason: str
) -> None:
    row = {
        "evidence_record_id": f"{source_system}_1",
        "source_system": source_system,
        "raw_target_value": "100.00",
        "currency": "USD",
        "target_kind": "transaction_total" if source_system == "k5" else "unit_cost",
        "compatibility_partition": (
            "historical_transaction_total" if source_system == "k5" else "base_unit_cost"
        ),
        "cost_inclusion": "all_inclusive",
        "pricing_basis": "historical_billing_event",
        "effective_period": effective_period,
        "price_adjustment_status": "approved" if source_system == "faster_freedom" else "not_applied",
        "source_artifact_sha256": HASH_A,
        "quantity": None,
        "normalized_unit": None,
    }
    request = normalization_input_from_canonical_record(
        row,
        anchor=_anchor(),
        as_of=datetime(2026, 8, 24, tzinfo=UTC),
        source_market=_identity(),
        snapshot_as_of=(
            datetime(2026, 8, 18, tzinfo=UTC)
            if source_system == "realbooks"
            else None
        ),
    )
    result = normalize_v2(request)

    assert result.raw_nominal_value == Decimal("100.00")
    assert result.time_normalized_value is None
    assert expected_reason in result.reason_codes
    if source_system == "k5":
        assert result.amount_basis == AmountBasis.TRANSACTION_TOTAL
        assert "unit_cost_not_derived_without_quantity_and_unit" in result.reason_codes
    if source_system == "realbooks":
        assert "snapshot_time_rejected_as_price_effective_time" in result.reason_codes
        assert result.price_effective is None


@pytest.mark.parametrize(
    ("effective_period", "eligible"),
    [("2026-04-01/2026-06-30", True), ("2026-06-30", True), ("2026-07-01", False)],
)
def test_insurance_q2_reference_window_has_exact_boundaries(
    effective_period: str, eligible: bool
) -> None:
    row = {
        "evidence_record_id": "insurance_1",
        "source_system": "insurance_2026_q2",
        "raw_target_value": "42.125",
        "currency": "USD",
        "target_kind": "material_unit_cost",
        "compatibility_partition": "material_unit_cost",
        "cost_inclusion": "componentized_or_lump_sum_costbook",
        "pricing_basis": "authoritative_source_unit",
        "effective_period": effective_period,
        "source_artifact_sha256": HASH_A,
    }
    result = normalize_v2(
        normalization_input_from_canonical_record(
            row,
            anchor=_anchor(),
            as_of=datetime(2026, 8, 24, tzinfo=UTC),
        )
    )

    assert (result.status == NormalizationStatus.NO_ADJUSTMENT) is eligible
    if eligible:
        assert result.temporal_factor == Decimal("1")
        assert result.time_normalized_value == Decimal("42.125")
        assert "insurance_q2_2026_documented_reference_factor_one" in result.reason_codes
    else:
        assert result.temporal_factor is None
        assert "insurance_outside_documented_effective_interval" in result.reason_codes


def _external_observation(
    *,
    reference: date,
    value: float,
    available_at: datetime,
    vintage: str,
    revision: RevisionStatus,
    source_id: str = "bls_ppi",
    series_id: str = "WPU081",
    mechanism: Mechanism = Mechanism.MATERIAL_PRICE,
) -> BitemporalExternalFeature:
    return BitemporalExternalFeature(
        source_id=source_id,
        series_id=series_id,
        mechanism=mechanism,
        geo_type="national",
        geo_id="US",
        scope_or_trade_id="lumber_and_wood_products",
        reference_start=reference,
        reference_end=reference,
        release_date=available_at.date(),
        available_at=available_at,
        ingested_at=max(available_at, datetime(2026, 8, 1, tzinfo=UTC)),
        vintage=vintage,
        revision_status=revision,
        value=value,
        unit="index_1982_100",
        base_period="1982=100",
        source_role=SourceRole.TEMPORAL_INDEX,
        training_eligible=True,
        source_url="https://data.bls.gov/timeseries/WPU081",
        raw_snapshot_checksum=HASH_B,
        license_or_terms_note="Public official fixture.",
    )


def test_bitemporal_resolution_blocks_future_vintage_and_selects_revision() -> None:
    source = _external_observation(
        reference=date(2025, 6, 1),
        value=100,
        available_at=datetime(2025, 7, 1, tzinfo=UTC),
        vintage="2025-07-preliminary",
        revision=RevisionStatus.PRELIMINARY,
    )
    source_final = _external_observation(
        reference=date(2025, 6, 1),
        value=101,
        available_at=datetime(2025, 8, 1, tzinfo=UTC),
        vintage="2025-08-final",
        revision=RevisionStatus.FINAL,
    )
    target = _external_observation(
        reference=date(2026, 6, 1),
        value=110,
        available_at=datetime(2026, 7, 15, tzinfo=UTC),
        vintage="2026-07-final",
        revision=RevisionStatus.FINAL,
    )
    store = ExternalFeatureStore(observations=(source, source_final, target))

    too_early = resolve_temporal_evidence_as_of(
        store,
        source.query_key,
        source_date=date(2025, 6, 1),
        target_date=date(2026, 6, 1),
        as_of=datetime(2026, 7, 14, tzinfo=UTC),
        component_kind=ComponentKind.MATERIAL,
        price_basis="construction_material_input",
        publisher="U.S. Bureau of Labor Statistics",
    )
    available = resolve_temporal_evidence_as_of(
        store,
        source.query_key,
        source_date=date(2025, 6, 1),
        target_date=date(2026, 6, 1),
        as_of=datetime(2026, 7, 16, tzinfo=UTC),
        component_kind=ComponentKind.MATERIAL,
        price_basis="construction_material_input",
        publisher="U.S. Bureau of Labor Statistics",
    )

    assert too_early.evidence is None
    assert too_early.reason_code == "target_index_unavailable_as_of"
    assert available.evidence is not None
    assert available.evidence.source.value == Decimal("101.0")
    assert available.evidence.target.value == Decimal("110.0")


def test_bitemporal_resolution_reason_codes_stale_and_unavailable_source() -> None:
    source = _external_observation(
        reference=date(2025, 6, 1),
        value=100,
        available_at=datetime(2025, 7, 1, tzinfo=UTC),
        vintage="2025-07-final",
        revision=RevisionStatus.FINAL,
    )
    target = _external_observation(
        reference=date(2025, 7, 1),
        value=101,
        available_at=datetime(2025, 8, 1, tzinfo=UTC),
        vintage="2025-08-final",
        revision=RevisionStatus.FINAL,
    )
    store = ExternalFeatureStore(observations=(source, target))
    missing = resolve_temporal_evidence_as_of(
        store,
        source.query_key,
        source_date=date(2024, 6, 1),
        target_date=date(2025, 7, 1),
        as_of=datetime(2026, 8, 1, tzinfo=UTC),
        component_kind=ComponentKind.MATERIAL,
        price_basis="construction_material_input",
        publisher="U.S. Bureau of Labor Statistics",
    )
    stale = resolve_temporal_evidence_as_of(
        store,
        source.query_key,
        source_date=date(2025, 6, 1),
        target_date=date(2025, 7, 1),
        as_of=datetime(2026, 8, 1, tzinfo=UTC),
        component_kind=ComponentKind.MATERIAL,
        price_basis="construction_material_input",
        publisher="U.S. Bureau of Labor Statistics",
        maximum_target_age_days=90,
    )

    assert missing.reason_code == "source_index_unavailable_as_of"
    assert stale.reason_code == "target_index_stale_as_of"


@pytest.mark.parametrize(
    ("source_id", "series_id", "mechanism", "price_basis", "expected_reason"),
    [
        (
            "bls_oews",
            "OEWS-47-0000",
            Mechanism.LABOR_PRICE,
            "clean_year_over_year_labor_escalation",
            "oews_pooled_estimate_not_temporal_escalation",
        ),
        (
            "bls_cpi",
            "CUUR0000SA0",
            Mechanism.BROAD_PRICE_LEVEL,
            "construction_material_input",
            "cpi_u_all_items_not_construction_compatible",
        ),
    ],
)
def test_temporal_resolver_rejects_oews_and_cpi_relabeling(
    source_id: str,
    series_id: str,
    mechanism: Mechanism,
    price_basis: str,
    expected_reason: str,
) -> None:
    source = _external_observation(
        reference=date(2025, 6, 1),
        value=100,
        available_at=datetime(2025, 7, 1, tzinfo=UTC),
        vintage="2025-final",
        revision=RevisionStatus.FINAL,
        source_id=source_id,
        series_id=series_id,
        mechanism=mechanism,
    )
    target = _external_observation(
        reference=date(2026, 6, 1),
        value=110,
        available_at=datetime(2026, 7, 1, tzinfo=UTC),
        vintage="2026-final",
        revision=RevisionStatus.FINAL,
        source_id=source_id,
        series_id=series_id,
        mechanism=mechanism,
    )
    result = resolve_temporal_evidence_as_of(
        ExternalFeatureStore(observations=(source, target)),
        source.query_key,
        source_date=date(2025, 6, 1),
        target_date=date(2026, 6, 1),
        as_of=datetime(2026, 8, 1, tzinfo=UTC),
        component_kind=(
            ComponentKind.LABOR
            if mechanism is Mechanism.LABOR_PRICE
            else ComponentKind.MATERIAL
        ),
        price_basis=price_basis,
        publisher="U.S. Bureau of Labor Statistics",
    )

    assert result.evidence is None
    assert result.reason_code == expected_reason


def test_temporal_resolver_rejects_caller_metadata_spoofing() -> None:
    source = _external_observation(
        reference=date(2025, 6, 1),
        value=100,
        available_at=datetime(2025, 7, 1, tzinfo=UTC),
        vintage="2025-final",
        revision=RevisionStatus.FINAL,
    )
    target = _external_observation(
        reference=date(2026, 6, 1),
        value=110,
        available_at=datetime(2026, 7, 1, tzinfo=UTC),
        vintage="2026-final",
        revision=RevisionStatus.FINAL,
    )
    store = ExternalFeatureStore(observations=(source, target))

    result = resolve_temporal_evidence_as_of(
        store,
        source.query_key,
        source_date=date(2025, 6, 1),
        target_date=date(2026, 6, 1),
        as_of=datetime(2026, 8, 1, tzinfo=UTC),
        component_kind=ComponentKind.MATERIAL,
        price_basis="clean_year_over_year_labor_escalation",
        publisher="Spoofed Publisher",
    )

    assert result.evidence is None
    assert result.reason_code == "temporal_series_publisher_mismatch"


def test_record_hash_is_deterministic_and_privacy_safe() -> None:
    first = normalize_v2(_request())
    second = normalize_v2(_request())

    assert first.record_sha256 == second.record_sha256
    assert len(first.record_sha256) == 64
    assert "/Users/" not in first.model_dump_json()
    assert validate_normalization_record_integrity(first) == first
    with pytest.raises(ValueError, match="SHA-256"):
        validate_normalization_record_integrity(
            first.model_copy(update={"reason_codes": ("tampered",)})
        )


def test_batch_builder_is_deterministic_additive_and_rejects_orphan_lineage() -> None:
    rows = [
        {
            "evidence_record_id": "z_k5",
            "source_system": "k5",
            "raw_target_value": "120.25",
            "currency": "USD",
            "target_kind": "transaction_total",
            "compatibility_partition": "historical_transaction_total",
            "cost_inclusion": "source_event_inclusion_unknown",
            "pricing_basis": "historical_billing_event",
            "effective_period": "2023-01-01",
            "source_artifact_sha256": HASH_A,
            "upstream_source_artifact_sha256": float("nan"),
            "quantity": float("nan"),
            "normalized_unit": float("nan"),
        },
        {
            "evidence_record_id": "a_insurance",
            "source_system": "insurance_2026_q2",
            "raw_target_value": "40.125",
            "currency": "USD",
            "target_kind": "material_unit_cost",
            "compatibility_partition": "material_unit_cost",
            "cost_inclusion": "componentized_or_lump_sum_costbook",
            "pricing_basis": "authoritative_source_unit",
            "effective_period": "2026-Q2",
            "source_artifact_sha256": HASH_A,
        },
    ]
    original = deepcopy(rows)
    first = build_normalization_records_v2(
        rows, anchor=_anchor(), as_of=datetime(2026, 8, 24, tzinfo=UTC)
    )
    second = build_normalization_records_v2(
        reversed(rows), anchor=_anchor(), as_of=datetime(2026, 8, 24, tzinfo=UTC)
    )

    assert rows == original
    assert [record.input_record_id for record in first] == [
        "a_insurance",
        "z_k5",
    ]
    assert [record.record_sha256 for record in first] == [
        record.record_sha256 for record in second
    ]
    k5 = next(record for record in first if record.source_system == "k5")
    assert k5.upstream_artifact_sha256 is None
    assert "unit_cost_not_derived_without_quantity_and_unit" in k5.reason_codes
    with pytest.raises(ValueError, match="unknown record identifiers"):
        build_normalization_records_v2(
            rows,
            anchor=_anchor(),
            as_of=datetime(2026, 8, 24, tzinfo=UTC),
            source_market_by_record={"orphan": _identity()},
        )
