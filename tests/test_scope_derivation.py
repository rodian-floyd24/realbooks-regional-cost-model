import pandas as pd
import pytest

from realbooks_cost_model.data.scope_derivation import (
    DerivedScopeLabels,
    derive_scope_columns,
    derive_scope_labels,
    derive_scope_labels_from_vendor,
)
from realbooks_cost_model.data.transaction_schema import (
    VALID_REPAIR_OR_REPLACE,
    VALID_SCOPE_UNITS,
    VALID_URGENCY_LEVELS,
)


def test_physical_scope_derivation_from_description():
    labels = derive_scope_labels("Replace flooring, 1200 sq ft, emergency call out")
    assert labels.scope_unit == "sqft"
    assert labels.scope_quantity == 1200.0
    assert labels.urgency == "emergency"
    assert labels.repair_or_replace == "replace"
    assert labels.derivation_confidence == "low"
    assert set(labels.derived_fields) == {"scope_unit", "scope_quantity", "urgency", "repair_or_replace"}


def test_derived_values_stay_inside_controlled_vocabularies():
    samples = [
        "install new water heater x2 urgent",
        "repair drywall 8 hours",
        "fence work 150 linear feet",
    ]
    for text in samples:
        labels = derive_scope_labels(text)
        if labels.scope_unit is not None:
            assert labels.scope_unit in VALID_SCOPE_UNITS
        if labels.urgency is not None:
            assert labels.urgency in VALID_URGENCY_LEVELS
        if labels.repair_or_replace is not None:
            assert labels.repair_or_replace in VALID_REPAIR_OR_REPLACE


def test_raw_text_never_appears_in_output():
    text = "PRIVATE: tenant Jane Doe at 123 Main St, replace AC, 3 hours"
    labels = derive_scope_labels(text)
    for value in labels.as_dict().values():
        if isinstance(value, str):
            assert "Jane" not in value
            assert "Main St" not in value
            assert value != text


def test_missing_blank_and_redacted_text_is_safe_noop():
    for value in (None, "", "   ", float("nan"), "[REDACTED_FOR_PRIVACY]"):
        labels = derive_scope_labels(value)
        assert labels == DerivedScopeLabels()
        assert labels.derived_fields == ()


def test_dataframe_helper_respects_existing_operator_values():
    df = pd.DataFrame(
        {
            "notes": ["replace roof 2000 sqft", "repair sink 2 hours", None],
            "scope_unit": ["job", None, None],
            "scope_quantity": [1.0, None, None],
        }
    )
    out = derive_scope_columns(df, "notes")
    # Operator-entered value wins.
    assert out.loc[0, "scope_unit"] == "job"
    assert out.loc[0, "scope_quantity"] == 1.0
    # Derived fills the gap, marked low confidence.
    assert out.loc[1, "scope_unit"] == "hour"
    assert out.loc[1, "scope_quantity"] == 2.0
    assert out.loc[1, "scope_derivation_confidence"] == "low"
    # Nothing derivable stays missing.
    assert pd.isna(out.loc[2, "scope_unit"])
    assert pd.isna(out.loc[2, "scope_derivation_confidence"])
    # Raw text column is untouched (redaction remains the pipeline's job).
    assert out["notes"].equals(df["notes"])


def test_vendor_based_inference_is_gated_pending_sign_off():
    with pytest.raises(NotImplementedError, match="sign-off"):
        derive_scope_labels_from_vendor("ACME Plumbing LLC")
