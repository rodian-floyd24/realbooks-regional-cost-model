from __future__ import annotations

from datetime import date, datetime, timezone
from math import nan

import pytest
from pydantic import ValidationError

from realbooks_cost_model.external.bitemporal import (
    BitemporalExternalFeature,
    ExternalFeatureStore,
    HistoricalAsOfArtifact,
    Mechanism,
    MissingReason,
    RevisionStatus,
    SourceRole,
    build_current_dollar_restatement_artifact,
    build_historical_as_of_artifact,
    historical_as_of_selection,
    restate_amount,
    write_join_artifact,
)
from realbooks_cost_model.external.official_adapter import (
    load_official_feature_fixture,
)


UTC = timezone.utc


def _observation(
    *,
    reference_start: date = date(2023, 1, 1),
    reference_end: date = date(2023, 12, 31),
    release_date: date = date(2024, 4, 1),
    ingested_at: datetime = datetime(2024, 4, 2, tzinfo=UTC),
    vintage: str = "2024-04",
    revision_status: RevisionStatus = RevisionStatus.PRELIMINARY,
    value: float | None = 1.0,
    missing_reason: MissingReason | None = None,
    source_role: SourceRole = SourceRole.OBSERVED_MECHANISM,
    training_eligible: bool = True,
    mechanism: Mechanism = Mechanism.LABOR_PRICE,
) -> BitemporalExternalFeature:
    return BitemporalExternalFeature(
        source_id="bls_oews",
        series_id="oes_472000_35840",
        mechanism=mechanism,
        geo_type="cbsa",
        geo_id="35840",
        scope_or_trade_id="47-2000",
        reference_start=reference_start,
        reference_end=reference_end,
        release_date=release_date,
        ingested_at=ingested_at,
        vintage=vintage,
        revision_status=revision_status,
        value=value,
        unit="index_1_is_reference" if value is not None else None,
        base_period="2023" if value is not None else None,
        source_role=source_role,
        training_eligible=training_eligible,
        missing_reason=missing_reason,
        source_url="https://www.bls.gov/oes/",
    )


def test_present_neutral_value_is_distinct_from_missing():
    present = _observation(value=1.0)
    missing = _observation(
        value=None,
        missing_reason=MissingReason.DISCLOSURE_SUPPRESSED,
        training_eligible=False,
    )

    assert present.value == 1.0
    assert present.missing_reason is None
    assert missing.value is None
    assert missing.missing_reason == MissingReason.DISCLOSURE_SUPPRESSED


def test_schema_enforces_time_missingness_and_training_roles():
    with pytest.raises(ValidationError, match="missing_reason"):
        _observation(value=None, training_eligible=False)
    with pytest.raises(ValidationError, match="cannot precede"):
        _observation(
            release_date=date(2024, 4, 3),
            ingested_at=datetime(2024, 4, 2, tzinfo=UTC),
        )
    with pytest.raises(ValidationError, match="never training eligible"):
        _observation(
            source_role=SourceRole.BENCHMARK_PRIOR,
            training_eligible=True,
        )
    with pytest.raises(ValidationError, match="finite"):
        _observation(value=nan)


def test_historical_as_of_blocks_future_release_and_selects_deterministically():
    preliminary = _observation()
    revised = _observation(
        release_date=date(2024, 6, 1),
        ingested_at=datetime(2024, 6, 2, tzinfo=UTC),
        vintage="2024-06",
        revision_status=RevisionStatus.FINAL,
        value=1.1,
    )
    store = ExternalFeatureStore(observations=(revised, preliminary))

    before_revision = historical_as_of_selection(
        store,
        preliminary.query_key,
        prediction_timestamp=datetime(2024, 5, 1, tzinfo=UTC),
    )
    after_revision = historical_as_of_selection(
        store,
        preliminary.query_key,
        prediction_timestamp=datetime(2024, 6, 1, tzinfo=UTC),
    )

    assert before_revision.observation == preliminary
    assert after_revision.observation == revised
    assert store.snapshot_id == ExternalFeatureStore(
        observations=(preliminary, revised)
    ).snapshot_id


def test_historical_as_of_uses_available_at_not_release_date():
    observation = _observation().model_copy(
        update={
            "available_at": datetime(2024, 4, 1, 14, 30, tzinfo=UTC),
            "ingested_at": datetime(2024, 4, 2, tzinfo=UTC),
        }
    )
    store = ExternalFeatureStore(observations=(observation,))
    before_publication_time = historical_as_of_selection(
        store,
        observation.query_key,
        prediction_timestamp=datetime(2024, 4, 1, 12, 0, tzinfo=UTC),
    )
    after_publication_time = historical_as_of_selection(
        store,
        observation.query_key,
        prediction_timestamp=datetime(2024, 4, 1, 15, 0, tzinfo=UTC),
    )
    assert before_publication_time.missing_reason == MissingReason.UNAVAILABLE_AS_OF
    assert after_publication_time.observation == observation


def test_unavailable_as_of_and_source_missingness_remain_missing():
    suppressed = _observation(
        release_date=date(2024, 4, 1),
        value=None,
        missing_reason=MissingReason.DISCLOSURE_SUPPRESSED,
        training_eligible=False,
    )
    store = ExternalFeatureStore(observations=(suppressed,))

    too_early = historical_as_of_selection(
        store,
        suppressed.query_key,
        prediction_timestamp=datetime(2024, 3, 31, 23, 59, tzinfo=UTC),
    )
    released = historical_as_of_selection(
        store,
        suppressed.query_key,
        prediction_timestamp=datetime(2024, 4, 1, 0, 0, tzinfo=UTC),
    )

    assert too_early.missing_reason == MissingReason.UNAVAILABLE_AS_OF
    assert released.missing_reason == MissingReason.DISCLOSURE_SUPPRESSED
    assert released.observation == suppressed


def test_conflicting_natural_key_is_rejected():
    first = _observation(value=1.0)
    conflicting = first.model_copy(update={"value": 1.2})
    with pytest.raises(ValidationError, match="conflicting observations"):
        ExternalFeatureStore(observations=(first, conflicting))


def test_duplicate_natural_key_is_rejected():
    observation = _observation()
    with pytest.raises(ValidationError, match="duplicate observations"):
        ExternalFeatureStore(observations=(observation, observation))


def test_join_modes_have_incompatible_schemas_and_filenames(tmp_path):
    source = _observation(
        revision_status=RevisionStatus.FINAL,
        value=100.0,
        mechanism=Mechanism.LABOR_PRICE,
    )
    target = _observation(
        reference_start=date(2024, 1, 1),
        reference_end=date(2024, 12, 31),
        release_date=date(2025, 4, 1),
        ingested_at=datetime(2025, 4, 2, tzinfo=UTC),
        vintage="2025-04",
        revision_status=RevisionStatus.FINAL,
        value=110.0,
        mechanism=Mechanism.LABOR_PRICE,
    )
    store = ExternalFeatureStore(observations=(source, target))
    as_of = build_historical_as_of_artifact(
        store,
        [source.query_key],
        prediction_timestamp=datetime(2024, 5, 1, tzinfo=UTC),
        generated_at=datetime(2026, 7, 23, tzinfo=UTC),
    )
    restatement = build_current_dollar_restatement_artifact(
        store,
        [(source.query_key, date(2023, 6, 1), date(2024, 6, 1))],
        restatement_base_period="2024",
        restatement_generated_at=datetime(2026, 7, 23, tzinfo=UTC),
        labor_share_assumption=0.5,
        material_share_assumption=0.0,
    )

    assert isinstance(as_of, HistoricalAsOfArtifact)
    assert as_of.schema_version != restatement.schema_version
    assert restate_amount(100.0, restatement) == pytest.approx(105.0)
    write_join_artifact(as_of, tmp_path / "run_historical_as_of.json")
    write_join_artifact(
        restatement, tmp_path / "run_current_dollar_restatement.json"
    )
    with pytest.raises(ValueError, match="filename"):
        write_join_artifact(as_of, tmp_path / "misleading_restatement.json")


def test_official_bls_fixture_has_complete_snapshot_metadata():
    store = load_official_feature_fixture(
        "data/reference/external_features/bls_ppi_bitemporal_fixture.json"
    )
    observation = store.observations[0]
    assert observation.source_id == "bls_ppi"
    assert observation.available_at is not None
    assert len(observation.raw_snapshot_checksum) == 64
    assert observation.license_or_terms_note != "not_recorded_legacy"
    assert observation.source_role == SourceRole.TEMPORAL_INDEX
