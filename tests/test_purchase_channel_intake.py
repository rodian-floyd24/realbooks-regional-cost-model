"""Phase-3 guardrails: purchase_channel intake field (promotion & provenance loop).

Pins: unknown-safe defaults (never a guessed class), controlled vocabulary at
both the pydantic record boundary and the pandera frame level, enum/literal
vocabulary consistency, and operator_entered as the only live source.
"""

from __future__ import annotations

import pandas as pd
import pandera.pandas as pa
import pytest
from pydantic import ValidationError

from realbooks_cost_model.data import modeling_contract as mc
from realbooks_cost_model.data.transaction_schema import (
    PURCHASE_CHANNEL_INTAKE_QUESTION,
    CanonicalTransaction,
    PurchaseChannel,
    PurchaseChannelSource,
)


def _record(**overrides):
    base = dict(
        record_id="r1", item_name_raw="paint", item_category="repairs_maintenance",
        state="FL", observed_cost=25.0, source_type="live_transaction",
        source_name="k5", validation_status="passed",
    )
    base.update(overrides)
    return CanonicalTransaction(**base)


def test_defaults_are_unknown_and_operator_entered() -> None:
    row = _record()
    assert row.purchase_channel is PurchaseChannel.unknown
    assert row.purchase_channel_source is PurchaseChannelSource.operator_entered


def test_blank_or_none_normalizes_to_default_never_guessed() -> None:
    for blank in (None, "", "   "):
        row = _record(purchase_channel=blank, purchase_channel_source=blank)
        assert row.purchase_channel is PurchaseChannel.unknown
        assert row.purchase_channel_source is PurchaseChannelSource.operator_entered


def test_controlled_values_accepted_case_insensitively() -> None:
    row = _record(purchase_channel="Retail_Materials")
    assert row.purchase_channel is PurchaseChannel.retail_materials


def test_uncontrolled_value_raises_instead_of_forcing_a_class() -> None:
    with pytest.raises(ValidationError):
        _record(purchase_channel="probably_retail")
    with pytest.raises(ValidationError):
        _record(purchase_channel_source="inferred_by_model")


def test_enum_and_frame_vocabularies_stay_pinned_together() -> None:
    assert {c.value for c in PurchaseChannel} == set(mc.VALID_PURCHASE_CHANNELS)
    assert {s.value for s in PurchaseChannelSource} == set(mc.VALID_PURCHASE_CHANNEL_SOURCES)


def test_intake_question_is_product_terms() -> None:
    q = PURCHASE_CHANNEL_INTAKE_QUESTION.lower()
    assert "retail material" in q and "contracted service" in q and "unknown" in q


def _contract_frame(**channel_cols) -> pd.DataFrame:
    frame = pd.DataFrame(
        {
            mc.COST_COLUMN: [100.0, 200.0],
            mc.ASSET_COLUMN: ["p1", "p2"],
            mc.VENDOR_COLUMN: ["v1", "v2"],
            mc.DATE_COLUMN: pd.to_datetime(["2023-01-01", "2023-02-01"]),
            mc.SOURCE_TYPE_COLUMN: ["live_transaction", "live_transaction"],
            mc.SCOPE_TIER_COLUMN: ["category", "category"],
            mc.JOB_SIZE_COLUMN: ["small", "small"],
            mc.DATE_QUALITY_COLUMN: ["ok", "ok"],
            mc.UNRESOLVED_PROVENANCE_COLUMN: [False, False],
            mc.UNRESOLVED_GEOGRAPHY_COLUMN: [False, False],
            "zip_code": ["34293", "34293"],
            "county": ["Sarasota", "Sarasota"],
            "job_size_basis": ["line_count", "line_count"],
        }
    )
    for col, values in channel_cols.items():
        frame[col] = values
    return frame


def _validate(frame: pd.DataFrame):
    schema = mc.modeling_frame_schema()
    # exercise only the column contracts; wide cross-row checks need the
    # full add_contract_flags pipeline and are covered elsewhere.
    return pa.DataFrameSchema(schema.columns, strict=False, coerce=True).validate(frame)


def test_frame_without_channel_columns_still_validates() -> None:
    _validate(_contract_frame())


def test_frame_with_valid_channel_columns_validates() -> None:
    _validate(
        _contract_frame(
            purchase_channel=["retail_materials", "unknown"],
            purchase_channel_source=["operator_entered", "operator_entered"],
        )
    )


def test_frame_with_uncontrolled_channel_value_fails() -> None:
    with pytest.raises(pa.errors.SchemaError):
        _validate(
            _contract_frame(
                purchase_channel=["big_box", "unknown"],
                purchase_channel_source=["operator_entered", "operator_entered"],
            )
        )
