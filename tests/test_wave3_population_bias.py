"""Wave 3 HUD CDBG schema and population-bias-control tests."""

import pytest
from pydantic import ValidationError

from realbooks_cost_model.external.source_catalog import assert_records_respect_catalog
from realbooks_cost_model.external.source_provenance import (
    CostRole,
    may_enter_training_targets,
)
from realbooks_cost_model.external.wave3 import (
    HudCdbgRehabRecord,
    apply_population_bias_control,
    bias_control_hud_records,
    compute_population_weights,
)


def test_hud_schema_validates_and_pins_observed_role():
    record = HudCdbgRehabRecord(
        project_id="H-1",
        project_cost=42000.0,
        population_stratum="owner_occupied",
        completion_year=2021,
    )
    assert record.cost_role == CostRole.OBSERVED_PROJECT_COST
    assert record.bias_adjusted is False


def test_hud_schema_rejects_bad_role_and_nonpositive_cost():
    with pytest.raises(ValidationError):
        HudCdbgRehabRecord(
            project_id="H-1",
            project_cost=1000.0,
            cost_role=CostRole.DECLARED_PROJECT_COST,
        )
    with pytest.raises(ValidationError):
        HudCdbgRehabRecord(project_id="H-1", project_cost=0.0)


def test_compute_population_weights_reweights_toward_target():
    control = compute_population_weights(
        sample_strata_counts={"owner_occupied": 80, "multifamily": 20},
        target_strata_shares={"owner_occupied": 0.5, "multifamily": 0.5},
    )
    # sample shares 0.8 / 0.2; weights = target/sample = 0.625 / 2.5.
    assert control.weight_for("owner_occupied") == pytest.approx(0.625)
    assert control.weight_for("multifamily") == pytest.approx(2.5)


def test_compute_population_weights_excludes_unrepresented_strata():
    control = compute_population_weights(
        sample_strata_counts={"owner_occupied": 50, "institutional": 50},
        target_strata_shares={"owner_occupied": 1.0},
    )
    assert control.weight_for("owner_occupied") == pytest.approx(2.0)
    assert control.weight_for("institutional") == 0.0
    assert "institutional" in control.excluded_strata


def test_compute_population_weights_rejects_bad_target_shares():
    with pytest.raises(ValueError):
        compute_population_weights(
            sample_strata_counts={"a": 10},
            target_strata_shares={"a": 0.7},  # does not sum to 1
        )


def test_apply_bias_control_flags_bias_adjusted_and_carries_weight():
    control = compute_population_weights(
        sample_strata_counts={"owner_occupied": 80, "multifamily": 20},
        target_strata_shares={"owner_occupied": 0.5, "multifamily": 0.5},
    )
    obs = apply_population_bias_control(
        {"project_id": "H-9", "project_cost": 40000.0, "population_stratum": "multifamily"},
        control,
    )
    assert obs.bias_adjusted is True
    assert obs.population_weight == pytest.approx(2.5)


def test_apply_bias_control_zero_weights_unrepresented_with_warning():
    control = compute_population_weights(
        sample_strata_counts={"owner_occupied": 100},
        target_strata_shares={"owner_occupied": 1.0},
    )
    obs = apply_population_bias_control(
        {"project_id": "H-x", "project_cost": 50000.0, "population_stratum": "shelter"},
        control,
    )
    assert obs.population_weight == 0.0
    assert any("unrepresented" in w for w in obs.warnings)


def test_catalog_blocks_raw_hud_even_though_role_alone_would_allow_it():
    raw = HudCdbgRehabRecord(
        project_id="H-1", project_cost=40000.0, population_stratum="owner_occupied"
    )
    # The role rule alone would admit an observed project cost...
    assert may_enter_training_targets(CostRole.OBSERVED_PROJECT_COST)
    # ...but the catalog-aware guard blocks the population-biased HUD source
    # until it is bias-controlled.
    with pytest.raises(ValueError):
        assert_records_respect_catalog([raw.model_dump()])


def test_bias_controlled_hud_is_admitted_as_target():
    control = compute_population_weights(
        sample_strata_counts={"owner_occupied": 80, "multifamily": 20},
        target_strata_shares={"owner_occupied": 0.5, "multifamily": 0.5},
    )
    raw = HudCdbgRehabRecord(
        project_id="H-1", project_cost=40000.0, population_stratum="owner_occupied"
    )
    obs = apply_population_bias_control(raw.model_dump(), control)
    assert_records_respect_catalog([obs.to_dict()])


def test_bias_control_batch():
    control = compute_population_weights(
        sample_strata_counts={"owner_occupied": 80, "multifamily": 20},
        target_strata_shares={"owner_occupied": 0.5, "multifamily": 0.5},
    )
    records = [
        {"project_id": "a", "project_cost": 10000.0, "population_stratum": "owner_occupied"},
        {"project_id": "b", "project_cost": 20000.0, "population_stratum": "multifamily"},
    ]
    out = bias_control_hud_records(records, control)
    assert [o.project_id for o in out] == ["a", "b"]
    assert out[1].population_weight == pytest.approx(2.5)
