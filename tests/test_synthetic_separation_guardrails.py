"""Real/synthetic separation guardrails (ADR 0010).

Synthetic scenario-prior rows may reduce blank outputs and serve
schema/pipeline/stress tests, but they must never increase real support
counts, credibility weight, geography validation, evaluation data, or the
default training path. These tests pin each of those walls.
"""
import pandas as pd
import pytest

from realbooks_cost_model.pipelines.build_training_dataset import build_training_dataframe
from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location
from realbooks_cost_model.pricing.geographic_support import (
    build_geographic_support_table,
    exclude_non_observed_sources,
)


def _geo_reference():
    return pd.DataFrame(
        [
            {"zip_code": "34232", "zone_id": "ZONE_A", "zone_name": "Central", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 27.30, "longitude": -82.47},
            {"zip_code": "30301", "zone_id": "ZONE_D", "zone_name": "Atlanta", "county_fips": "13121", "county_name": "Fulton County", "cbsa_code": "12060", "cbsa_name": "Atlanta", "state": "GA", "latitude": 33.75, "longitude": -84.39},
        ]
    )


def _real_rows(zip_code="34232", n=12, cost=120.0, service="painting"):
    return [
        {"service_category": service, "zip_code": zip_code, "observed_cost": cost + idx, "source_type": "live_transaction"}
        for idx in range(n)
    ]


def _synthetic_rows(zip_code="34232", n=40, cost=500.0, service="painting", state="FL"):
    return [
        {
            "service_category": service,
            "zip_code": zip_code,
            "state": state,
            "observed_cost": cost,
            "amount": cost,
            "source_type": "synthetic",
            "model_role": "synthetic_scenario_prior",
            "observed_transaction": False,
        }
        for _ in range(n)
    ]


def _synthetic_priors(service="painting", state="FL", amount=500.0, n=25):
    return pd.DataFrame(
        [
            {
                "service_category": service,
                "state": state,
                "amount": amount + idx,
                "source_type": "synthetic",
                "model_role": "synthetic_scenario_prior",
                "observed_transaction": False,
                "verification_status": "pending",
            }
            for idx in range(n)
        ]
    )


# ---------------------------------------------------------------------------
# Synthetic rows cannot count toward real support / credibility / geography
# ---------------------------------------------------------------------------
def test_synthetic_rows_do_not_count_toward_support():
    real = pd.DataFrame(_real_rows(n=12))
    mixed = pd.concat([real, pd.DataFrame(_synthetic_rows(n=40))], ignore_index=True)

    support = build_geographic_support_table(mixed, geo_reference=_geo_reference())
    zip_row = support[(support["geo_level"] == "zip") & (support["geo_id"] == "34232")]
    assert int(zip_row.iloc[0]["support_count"]) == 12


def test_synthetic_rows_alone_cannot_make_geography_credible():
    synthetic_only = pd.DataFrame(_synthetic_rows(n=100))

    result = resolve_price_for_location("painting", "34232", synthetic_only, _geo_reference())

    assert result["selected_geo_level"] == "unresolved"
    assert result["final_estimate"] is None
    assert result["credibility_weight"] == 0.0


def test_synthetic_rows_do_not_change_estimate_or_credibility():
    real = pd.DataFrame(_real_rows(n=12))
    mixed = pd.concat([real, pd.DataFrame(_synthetic_rows(n=40, cost=9999.0))], ignore_index=True)

    real_result = resolve_price_for_location("painting", "34232", real, _geo_reference())
    mixed_result = resolve_price_for_location("painting", "34232", mixed, _geo_reference())

    assert mixed_result["final_estimate"] == real_result["final_estimate"]
    assert mixed_result["credibility_weight"] == real_result["credibility_weight"]
    assert mixed_result["support_count"] == real_result["support_count"]


def test_exclude_non_observed_sources_drops_seed_and_synthetic():
    df = pd.DataFrame(
        [
            {"source_type": "live_transaction"},
            {"source_type": "seed"},
            {"source_type": "synthetic"},
            {"source_type": "SYNTHETIC "},
        ]
    )
    assert list(exclude_non_observed_sources(df)["source_type"]) == ["live_transaction"]


# ---------------------------------------------------------------------------
# Scenario-prior fallback: labeled, low-confidence, planning-only
# ---------------------------------------------------------------------------
def test_pending_synthetic_fallback_fires_only_with_zero_real_support():
    result = resolve_price_for_location(
        "painting", "34232", pd.DataFrame(columns=["service_category", "zip_code", "observed_cost"]),
        _geo_reference(), synthetic_scenario_priors=_synthetic_priors(),
    )

    assert result["selected_geo_level"] == "synthetic_scenario_prior"
    assert result["estimate_source"] == "synthetic_scenario_prior"
    assert result["confidence"] == "low"
    assert result["estimate_use_tier"] == "planning_only"
    assert result["support_count"] == 0
    assert result["credibility_weight"] == 0.0
    assert result["final_estimate"] is not None
    assert "SYNTHETIC_SCENARIO_PRIOR_USED" in result["warning_codes"]
    assert any("planning range only, not a quote" in w for w in result["warnings"])
    assert any(
        step["geo_level"] == "synthetic_scenario_prior" and step["decision"] == "accepted"
        for step in result["fallback_trace"]
    )
    prior_meta = result["metadata"]["synthetic_prior"]
    assert prior_meta["use"] == "planning_range_only_not_quote"
    assert prior_meta["prior_scope"] == "category_state"


def test_synthetic_fallback_never_preempts_real_support():
    result = resolve_price_for_location(
        "painting", "34232", pd.DataFrame(_real_rows(n=12)), _geo_reference(),
        synthetic_scenario_priors=_synthetic_priors(amount=99999.0),
    )

    assert result["selected_geo_level"] == "zip"
    assert result["estimate_source"] == "real_transaction_support"


def test_no_priors_still_yields_honest_unresolved():
    result = resolve_price_for_location(
        "painting", "34232", pd.DataFrame(columns=["service_category", "zip_code", "observed_cost"]),
        _geo_reference(),
    )

    assert result["selected_geo_level"] == "unresolved"
    assert result["estimate_source"] == "none"
    assert any(
        step["geo_level"] == "synthetic_scenario_prior" and step["decision"] == "skipped"
        for step in result["fallback_trace"]
    )


def test_unlabeled_priors_frame_is_rejected():
    unlabeled = _synthetic_priors().drop(columns=["model_role"])
    with pytest.raises(ValueError, match="model_role"):
        resolve_price_for_location(
            "painting", "34232", pd.DataFrame(columns=["service_category", "zip_code", "observed_cost"]),
            _geo_reference(), synthetic_scenario_priors=unlabeled,
        )


def test_real_data_cannot_be_smuggled_in_as_priors():
    disguised = _synthetic_priors().assign(source_type="live_transaction")
    with pytest.raises(ValueError, match="source_type"):
        resolve_price_for_location(
            "painting", "34232", pd.DataFrame(columns=["service_category", "zip_code", "observed_cost"]),
            _geo_reference(), synthetic_scenario_priors=disguised,
        )


def test_fallback_uses_national_prior_when_state_has_no_rows():
    result = resolve_price_for_location(
        "painting", "30301", pd.DataFrame(columns=["service_category", "zip_code", "observed_cost"]),
        _geo_reference(), synthetic_scenario_priors=_synthetic_priors(state="FL"),
    )

    assert result["selected_geo_level"] == "synthetic_scenario_prior"
    assert result["metadata"]["synthetic_prior"]["prior_scope"] == "category_national"


# ---------------------------------------------------------------------------
# Training path: default rejects synthetic; explicit experiment arm only
# ---------------------------------------------------------------------------
def _training_frame(source_type):
    return pd.DataFrame(
        [
            {
                "transaction_id": "txn_1",
                "amount": 1200,
                "category": "Paint",
                "state": "FL",
                "zip_code": "34205",
                "subcategory": "Interior",
                "source_type": source_type,
            }
        ]
    )


def test_default_training_path_rejects_synthetic_rows():
    with pytest.raises(ValueError, match="synthetic"):
        build_training_dataframe(_training_frame("synthetic"))


def test_explicit_experiment_arm_flag_admits_synthetic_rows():
    df = build_training_dataframe(
        _training_frame("synthetic"), allow_synthetic_experiment_arm=True
    )
    assert len(df) == 1


def test_real_rows_pass_default_training_path():
    df = build_training_dataframe(_training_frame("live_transaction"))
    assert len(df) == 1


# ---------------------------------------------------------------------------
# Schemas: fake receipt evidence cannot even be attached
# ---------------------------------------------------------------------------
def test_synthetic_record_rejects_receipt_evidence_labels():
    pytest.importorskip("pydantic")
    from realbooks_cost_model.synthetic.schemas import SyntheticTransactionRecord

    txn = dict(
        canonical_transaction_id="SYNTXN-000001",
        amount=100.00,
        service_category="hvac",
        state="FL",
        zip_code="34236",
        metro_area="North Port-Sarasota-Bradenton",
        transaction_date="2024-01-01",
        finish_tier="standard",
        property_complexity="typical",
        generation_tier="gap_fill_florida",
        basis_prior_cost=100.0,
        state_multiplier=1.0,
        synthetic_generator_version="v2",
        source_prior_ids="hvac-repair",
        synthetic_seed=1,
    )
    # Allowed role: schema/pipeline testing with fully labeled rows.
    SyntheticTransactionRecord(**txn)
    for evidence_field in ("receipt_evidence_status", "report_id", "source_file"):
        with pytest.raises(Exception):
            SyntheticTransactionRecord(**{**txn, evidence_field: "attached"})


# ---------------------------------------------------------------------------
# Evaluation frame: modeling contract rejects synthetic source types
# ---------------------------------------------------------------------------
def test_modeling_contract_source_vocabulary_excludes_synthetic():
    from realbooks_cost_model.data.modeling_contract import (
        REALBOOKS_INTERNAL_SOURCE_TYPES,
        modeling_frame_schema,
    )

    assert "synthetic" not in REALBOOKS_INTERNAL_SOURCE_TYPES
    schema = modeling_frame_schema()
    allowed = schema.columns["source_type"].checks[0].statistics["allowed_values"]
    assert "synthetic" not in allowed


def test_training_guard_catches_synthetic_rows_missing_source_type():
    """ADR 0010 defense in depth: dropping the source_type column must not
    launder synthetic rows into the default training path — the surviving
    model_role label still triggers the guard."""
    import pytest

    from realbooks_cost_model.pipelines.build_training_dataset import _guard_synthetic_rows

    frame = pd.DataFrame(_synthetic_rows(n=5)).drop(columns=["source_type"])
    with pytest.raises(ValueError, match="synthetic scenario-prior rows"):
        _guard_synthetic_rows(frame, allow_synthetic_experiment_arm=False)
    # The explicit experiment arm still opts in.
    _guard_synthetic_rows(frame, allow_synthetic_experiment_arm=True)
