"""Regression tests for external-seed source roles and geo-contamination guards.

Proves the boundaries the audit requires:
  * National PB rows never enter geographic-coefficient fitting.
  * State-flat CtR rows are never classified as ZIP observations.
  * A ZIP that is only a state-multiplier lookup input is caught as fake ZIP
    precision (validation failure), not silently accepted.
  * Neither source is eligible for transaction-truth training.
  * Derived ZIP expansion cannot inflate the effective geographic sample size.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from realbooks_cost_model.seed.external_ingestion import seed_roles as sr

BATCH = Path("data/processed/external_seed_costs.csv")


def _rows(**overrides):
    base = {
        "source_site": "Cost To Renovate",
        "evidence_role": "external_seed_prior",
        "geo_granularity": "state",
        "geo_key": "FL",
        "value": "3220.0",
        "source_context": "Live nationalAverage multiplied by source state factor 0.92 for FL.",
        "eligible_for_geo_support": "False",
        "eligible_for_training_truth": "False",
        "raw_scope_label": "Subfloor Repair",
    }
    base.update(overrides)
    return base


# -- classification -----------------------------------------------------------
def test_state_flat_ctr_row_is_state_adjusted_not_zip_observed():
    row = _rows(geo_granularity="state", geo_key="FL")
    assert sr.classify_geography_precision(row) == sr.PRECISION_STATE_ADJUSTED


def test_national_row_classifies_national():
    row = _rows(source_site="Property Blueprint", geo_granularity="national", geo_key="US",
                source_context="Live US calculator model.")
    assert sr.classify_geography_precision(row) == sr.PRECISION_NATIONAL


def test_zip_keyed_state_derived_value_is_state_adjusted_from_zip_input():
    """A ZIP used only to pick a state multiplier is NOT a ZIP observation."""
    row = _rows(geo_granularity="zip", geo_key="34275",
                source_context="nationalAverage multiplied by source state factor 0.92 for FL.")
    assert sr.classify_geography_precision(row) == sr.PRECISION_STATE_ADJUSTED_FROM_ZIP


# -- fake ZIP precision guardrail --------------------------------------------
def test_fake_zip_precision_is_detected_and_raises():
    fake = _rows(geo_granularity="zip", geo_key="34275",
                 source_context="multiplied by source state factor 0.92 for FL")
    assert sr.is_fake_zip_precision(fake)
    with pytest.raises(ValueError, match="Fake ZIP precision"):
        sr.assert_no_fake_zip_precision([fake])


def test_honest_state_row_is_not_flagged_fake_zip():
    honest = _rows(geo_granularity="state", geo_key="FL")
    assert not sr.is_fake_zip_precision(honest)
    sr.assert_no_fake_zip_precision([honest])  # no raise


# -- eligibility filters ------------------------------------------------------
def test_external_seed_priors_never_geo_coefficient_eligible():
    pb = _rows(source_site="Property Blueprint", geo_granularity="national", geo_key="US")
    ctr = _rows(geo_granularity="state", geo_key="FL")
    assert sr.geo_coefficient_eligible([pb, ctr]) == []


def test_a_genuine_zip_observation_would_be_eligible():
    """Sanity: a real observed ZIP row (not a seed prior) passes the gate."""
    observed = {
        "source_site": "",  # not an external-seed site
        "evidence_role": "observed_transaction",
        "geo_granularity": "zip",
        "geo_key": "34275",
        "eligible_for_geo_support": "True",
        "source_context": "observed receipt",
    }
    assert len(sr.geo_coefficient_eligible([observed])) == 1


def test_neither_source_is_transaction_truth_eligible():
    pb = _rows(source_site="Property Blueprint", eligible_for_training_truth="False")
    ctr = _rows(eligible_for_training_truth="False")
    assert sr.transaction_truth_eligible([pb, ctr]) == []


def test_derived_zip_expansion_does_not_inflate_geo_sample():
    """Many state_adjusted_from_zip_input rows = zero independent observations."""
    derived = [
        _rows(geo_granularity="zip", geo_key=str(34200 + i),
              source_context="multiplied by source state factor 0.92 for FL")
        for i in range(50)
    ]
    assert sr.independent_geo_observation_count(derived) == 0


# -- live batch audit (the emitted CSV is honestly tagged) -------------------
@pytest.mark.skipif(not BATCH.exists(), reason="emitted batch not present")
def test_emitted_batch_has_no_fake_zip_precision():
    rows = list(csv.DictReader(BATCH.open(encoding="utf-8")))
    sr.assert_no_fake_zip_precision(rows)  # must not raise
    precisions = sr.audit_geography_precision(rows)
    # CtR is state_adjusted, PB is national — never a ZIP observation.
    assert sr.PRECISION_ZIP_OBSERVED not in precisions
    assert sr.geo_coefficient_eligible(rows) == []
    assert sr.independent_geo_observation_count(rows) == 0
