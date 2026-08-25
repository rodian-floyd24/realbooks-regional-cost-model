"""Guardrail tests for the Florida synthetic rehab dataset (v3, ADR 0010)."""

import pandas as pd
import pytest

from realbooks_cost_model.synthetic.florida_generator import (
    CATEGORY_LABOR_SHARE,
    DEFAULT_SEED,
    ID_BLOCK_START,
    generate_florida,
    load_wage_factors,
)


@pytest.fixture(scope="module")
def generated():
    txns, lines, manifest = generate_florida(DEFAULT_SEED)
    frame = pd.DataFrame([t.model_dump() for t in txns])
    return txns, lines, manifest, frame


def test_deterministic_same_seed_identical(generated):
    _, _, manifest, frame = generated
    txns2, _, manifest2 = generate_florida(DEFAULT_SEED)
    frame2 = pd.DataFrame([t.model_dump() for t in txns2])
    pd.testing.assert_frame_equal(frame, frame2)
    assert manifest["n_transactions"] == manifest2["n_transactions"]


def test_adr_0010_labels_and_resolver_acceptance(generated):
    """Every row carries the full label set and the canonical resolver's
    synthetic-prior validator accepts the frame as a labeled prior lane."""
    from realbooks_cost_model.pricing.geographic_pricing_resolution import (
        _validate_synthetic_priors,
    )

    _, _, _, frame = generated
    assert (frame["synthetic"] == True).all()  # noqa: E712
    assert (frame["model_role"] == "synthetic_scenario_prior").all()
    assert (frame["observed_transaction"] == False).all()  # noqa: E712
    assert (frame["eligible_as_training_observation"] == False).all()  # noqa: E712
    assert (frame["source_type"] == "synthetic").all()
    _validate_synthetic_priors(frame)  # raises on any labeling hole


def test_training_guard_rejects_the_frame(generated):
    """The default training path must reject the v3 frame outright."""
    from realbooks_cost_model.pipelines.build_training_dataset import (
        _guard_synthetic_rows,
    )

    _, _, _, frame = generated
    with pytest.raises(ValueError, match="synthetic scenario-prior rows"):
        _guard_synthetic_rows(frame, allow_synthetic_experiment_arm=False)


def test_support_exclusion_drops_every_row(generated):
    from realbooks_cost_model.pricing.geographic_support import (
        exclude_non_observed_sources,
    )

    _, _, _, frame = generated
    assert len(exclude_non_observed_sources(frame)) == 0


def test_id_block_disjoint_from_v2(generated):
    _, _, manifest, frame = generated
    numbers = frame["canonical_transaction_id"].str.slice(7).astype(int)
    assert int(numbers.min()) >= ID_BLOCK_START  # v2 occupies 1..1648
    assert manifest["id_block"][0] == ID_BLOCK_START


def test_k5_free_and_external_provenance(generated):
    """The generator must document itself as K5-free and stamp the external
    factor sources on every row."""
    _, _, manifest, frame = generated
    assert manifest["k5_free"] is True
    assert frame["source_prior_ids"].str.contains("oews_fl_metro_wage_index").all()
    assert frame["source_prior_ids"].str.contains("fl_metro_permit_scope_mix").all()


def test_wage_factor_is_labor_share_damped():
    """metro_wage_factor moves less than the raw wage index (materials do not
    vary with metro wages) and Sarasota is the 1.0 reference."""
    factors = load_wage_factors()
    sarasota = "North Port-Sarasota-Bradenton, FL"
    for (metro, cat), factor in factors.items():
        if metro == sarasota:
            assert factor == pytest.approx(1.0, abs=1e-9)
        share = CATEGORY_LABOR_SHARE.get(cat, 0.5)
        # damped: |factor - 1| <= share * max plausible index deviation (0.2)
        assert abs(factor - 1.0) <= share * 0.20 + 1e-9


def test_amounts_are_whole_dollars_and_positive(generated):
    _, _, _, frame = generated
    assert (frame["amount"] > 0).all()
    assert (frame["amount"] == frame["amount"].round(0)).all()


def test_covers_five_metros_and_reconciles(generated):
    txns, lines, _, frame = generated
    assert frame["metro_area"].nunique() == 5
    assert (frame["state"] == "FL").all()
    # Lines reconcile to the cent per transaction (validated at generation;
    # re-checked here so the property is pinned by a test, not only a call).
    line_frame = pd.DataFrame([line.model_dump() for line in lines])
    sums = line_frame.groupby("canonical_transaction_id")["amount"].sum().round(2)
    amounts = frame.set_index("canonical_transaction_id")["amount"]
    assert (sums == amounts.loc[sums.index]).all()
