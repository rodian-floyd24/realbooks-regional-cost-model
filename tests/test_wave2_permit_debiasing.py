"""Wave 2 county-permit schema and debiasing-adapter tests."""

import pytest
from pydantic import ValidationError

from realbooks_cost_model.external.source_catalog import assert_records_respect_catalog
from realbooks_cost_model.external.source_provenance import (
    CostRole,
    assert_no_ineligible_training_targets,
)
from realbooks_cost_model.external.wave2 import (
    CountyPermitRecord,
    apply_permit_debiasing,
    debias_permit_records,
    fit_permit_debiasing,
)


def _pairs():
    # Declared consistently under-reports actual by ~2x for roofing, ~1.5x for general.
    pairs = []
    for i in range(6):
        pairs.append({"declared_valuation": 10000, "actual_cost": 20000, "work_class": "roofing"})
    for i in range(6):
        pairs.append({"declared_valuation": 10000, "actual_cost": 15000, "work_class": "general"})
    # A sparse stratum (below min_support) that should fall back to global.
    pairs.append({"declared_valuation": 10000, "actual_cost": 30000, "work_class": "rare"})
    return pairs


def test_permit_schema_validates_and_pins_declared_role():
    record = CountyPermitRecord(
        permit_id="P-1",
        declared_valuation=12000.0,
        work_class="roofing",
        county="Sarasota",
        issue_year=2022,
    )
    assert record.cost_role == CostRole.DECLARED_PROJECT_COST
    assert record.bias_adjusted is False


def test_permit_schema_rejects_bad_role_and_nonpositive_valuation():
    with pytest.raises(ValidationError):
        CountyPermitRecord(
            permit_id="P-1",
            declared_valuation=10000.0,
            cost_role=CostRole.OBSERVED_PROJECT_COST,
        )
    with pytest.raises(ValidationError):
        CountyPermitRecord(permit_id="P-1", declared_valuation=0.0)


def test_fit_computes_stratum_and_global_factors_with_fallback():
    model = fit_permit_debiasing(_pairs(), min_support=5)
    assert model.stratum_factors["roofing"] == pytest.approx(2.0)
    assert model.stratum_factors["general"] == pytest.approx(1.5)
    # "rare" has support 1 < 5, so it is NOT calibrated and falls back to global.
    assert "rare" not in model.stratum_factors


def test_fit_raises_without_pairs():
    with pytest.raises(ValueError):
        fit_permit_debiasing([])


def test_apply_debiasing_corrects_declared_and_flags_bias_adjusted():
    model = fit_permit_debiasing(_pairs(), min_support=5)
    obs = apply_permit_debiasing(
        {"permit_id": "P-9", "declared_valuation": 10000.0, "work_class": "roofing"},
        model,
    )
    assert obs.adjusted_cost == pytest.approx(20000.0)
    assert obs.adjustment_factor == pytest.approx(2.0)
    assert obs.used_global_fallback is False
    assert obs.cost_role == CostRole.WEAK_OBSERVED_PROJECT_COST
    assert obs.bias_adjusted is True


def test_apply_debiasing_uses_global_fallback_with_explicit_warning():
    model = fit_permit_debiasing(_pairs(), min_support=5)
    obs = apply_permit_debiasing(
        {"permit_id": "P-x", "declared_valuation": 10000.0, "work_class": "unseen"},
        model,
    )
    assert obs.used_global_fallback is True
    assert obs.adjustment_factor == pytest.approx(model.global_factor)
    assert any("global fallback" in w for w in obs.warnings)


def test_raw_permit_blocked_but_bias_adjusted_permit_admitted_as_target():
    model = fit_permit_debiasing(_pairs(), min_support=5)
    raw = CountyPermitRecord(permit_id="P-1", declared_valuation=10000.0, work_class="general")

    # Raw declared valuation cannot be a target.
    with pytest.raises(ValueError):
        assert_records_respect_catalog([raw.model_dump()])

    # After bias adjustment it is admitted (still subject to evidence gates).
    obs = apply_permit_debiasing(raw.model_dump(), model)
    assert_records_respect_catalog([obs.to_dict()])
    assert_no_ineligible_training_targets([obs.to_dict()])


def test_debias_permit_records_batch():
    model = fit_permit_debiasing(_pairs(), min_support=5)
    records = [
        {"permit_id": "a", "declared_valuation": 10000.0, "work_class": "roofing"},
        {"permit_id": "b", "declared_valuation": 20000.0, "work_class": "general"},
    ]
    out = debias_permit_records(records, model)
    assert [round(o.adjusted_cost) for o in out] == [20000, 30000]
