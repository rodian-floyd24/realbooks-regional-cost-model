"""Governed identity and zero-weight market-challenger regressions."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest

from realbooks_cost_model.evaluation.geography_market_challenger import (
    DEFAULT_MARKET_POLICY,
    MarketCompatibilityContext,
    assign_market_challenger_splits,
    evaluate_market_challenger,
    fit_market_challenger,
    qualify_market_outcomes,
)
from realbooks_cost_model.geo.identity import resolve_zip_identity


CONTEXT = MarketCompatibilityContext(
    mapping_version="mapping.v1",
    mapping_sha256="1" * 64,
    normalization_version="normalization.v2",
    normalization_sha256="2" * 64,
    geography_identity_version="identity.v1",
    geography_identity_sha256="3" * 64,
    geography_snapshot_vintage="2026Q1",
    geography_snapshot_effective_date=date(2026, 4, 1),
    baseline_version="baseline.v1",
    baseline_sha256="4" * 64,
    evaluation_as_of=date(2026, 8, 24),
    currency="USD",
)


def _crosswalk() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "zip_code": "03101",
                "county": "Hillsborough",
                "county_fips": "33011",
                "cbsa_code": "31700",
                "cbsa_name": "Manchester-Nashua, NH",
                "allocation_ratio": 1.0,
                "source_name": "governed snapshot",
                "source_vintage": "2026Q1",
                "valid_from": "2026-04-01",
                "valid_to": "2026-06-30",
            },
            {
                "zip_code": "39999",
                "county": "Florida member",
                "county_fips": "12015",
                "cbsa_code": "39460",
                "cbsa_name": "Punta Gorda, FL",
                "allocation_ratio": 0.55,
                "source_name": "governed snapshot",
                "source_vintage": "2026Q1",
                "valid_from": "2026-04-01",
                "valid_to": "2026-06-30",
            },
            {
                "zip_code": "39999",
                "county": "Georgia member",
                "county_fips": "13051",
                "cbsa_code": "42340",
                "cbsa_name": "Savannah, GA",
                "allocation_ratio": 0.45,
                "source_name": "governed snapshot",
                "source_vintage": "2026Q1",
                "valid_from": "2026-04-01",
                "valid_to": "2026-06-30",
            },
        ]
    )


def _outcome(index: int, **updates: object) -> dict[str, object]:
    effective = date(2025, 1, 1) + timedelta(days=index * 7)
    component = "labor" if index % 2 == 0 else "nonlabor"
    row: dict[str, object] = {
        "record_id": f"record-{index}",
        "tenant_id": f"tenant-{index % 2}",
        "property_id": f"property-{index}",
        "project_id": f"project-{index}",
        "document_id": f"document-{index}",
        "family_id": f"family-{index}",
        "vendor_id": f"vendor-{index % 10}",
        "market_id": f"market-{index % 3}",
        "zip_code": f"{33000 + index:05d}",
        "scope_id": f"scope-{index % 3}",
        "variant": "standard",
        "action": "install",
        "unit": "each",
        "grain": "scope_line",
        "component": component,
        "currency": "USD",
        "amount_basis": "original_scope_line",
        "outcome_amount": 110.0 if component == "labor" else 90.0,
        "baseline_amount": 100.0,
        "time_index_factor": 1.0,
        "normalization_already_applied": False,
        "effective_date": effective.isoformat(),
        "truth_stage": "final_paid",
        "outcome_status": "completed",
        "review_disposition": "verified",
        "anomaly_decision": "verify",
        "is_synthetic": False,
        "is_censored": False,
        "scope_growth_amount": 0.0,
        "quantity_growth_amount": 0.0,
        "source_role": "reviewed_operational_outcome",
        "mapping_version": CONTEXT.mapping_version,
        "mapping_sha256": CONTEXT.mapping_sha256,
        "normalization_version": CONTEXT.normalization_version,
        "normalization_sha256": CONTEXT.normalization_sha256,
        "geography_identity_version": CONTEXT.geography_identity_version,
        "geography_identity_sha256": CONTEXT.geography_identity_sha256,
        "geography_snapshot_vintage": CONTEXT.geography_snapshot_vintage,
        "geography_snapshot_effective_date": (
            CONTEXT.geography_snapshot_effective_date.isoformat()
        ),
        "baseline_version": CONTEXT.baseline_version,
        "baseline_sha256": CONTEXT.baseline_sha256,
    }
    row.update(updates)
    return row


def test_identity_requires_zip_text_and_preserves_leading_zero_and_allocations() -> None:
    with pytest.raises(ValueError, match="five-digit string"):
        resolve_zip_identity(
            3101,
            _crosswalk(),
            cbsa_delineation_vintage="OMB-23-01",
            as_of=date(2026, 5, 1),
        )

    leading_zero = resolve_zip_identity(
        "03101",
        _crosswalk(),
        cbsa_delineation_vintage="OMB-23-01",
        as_of=date(2026, 5, 1),
        selected_state_fips="33",
    )
    ambiguous = resolve_zip_identity(
        "39999",
        _crosswalk(),
        cbsa_delineation_vintage="OMB-23-01",
        as_of=date(2026, 5, 1),
        selected_state_fips="12",
    )

    assert leading_zero.normalized_zip == "03101"
    assert leading_zero.as_of == date(2026, 5, 1)
    assert ambiguous.eligible_state_fips == ("12", "13")
    assert ambiguous.state_allocations == {"12": 0.55, "13": 0.45}
    assert [item.weight for item in ambiguous.memberships] == [0.55, 0.45]
    assert ambiguous.identity_price_factor == 1.0
    assert "multiple states" in " ".join(ambiguous.warnings)

    with pytest.raises(ValueError, match="state_conflict"):
        resolve_zip_identity(
            "39999",
            _crosswalk(),
            cbsa_delineation_vintage="OMB-23-01",
            as_of=date(2026, 5, 1),
            selected_state_fips="06",
        )


def test_identity_as_of_selects_one_vintage_before_resolution() -> None:
    current = _crosswalk().iloc[[0]].copy()
    old = current.copy()
    old["source_vintage"] = "2025Q4"
    old["valid_from"] = "2026-01-01"
    old["valid_to"] = "2026-03-31"
    combined = pd.concat([old, current], ignore_index=True)

    identity = resolve_zip_identity(
        "03101",
        combined,
        cbsa_delineation_vintage="OMB-23-01",
        as_of=date(2026, 2, 15),
        expected_crosswalk_vintage="2025Q4",
    )

    assert identity.crosswalk_vintage == "2025Q4"


def test_identity_as_of_fails_closed_on_partial_or_expired_validity() -> None:
    partial = _crosswalk().iloc[[0]].drop(columns=["valid_to"])
    with pytest.raises(ValueError, match="complete valid_from and valid_to"):
        resolve_zip_identity(
            "03101",
            partial,
            cbsa_delineation_vintage="OMB-23-01",
            as_of=date(2026, 5, 1),
        )

    expired = resolve_zip_identity(
        "03101",
        _crosswalk(),
        cbsa_delineation_vintage="OMB-23-01",
        as_of=date(2030, 1, 1),
    )
    assert expired.resolution_method.value == "unresolved"
    assert expired.crosswalk_vintage is None


def test_state_validation_uses_threshold_without_losing_memberships() -> None:
    crosswalk = _crosswalk()
    crosswalk.loc[crosswalk["county_fips"].eq("13051"), "allocation_ratio"] = 0.005
    crosswalk.loc[crosswalk["county_fips"].eq("12015"), "allocation_ratio"] = 0.995

    identity = resolve_zip_identity(
        "39999",
        crosswalk,
        cbsa_delineation_vintage="OMB-23-01",
        as_of=date(2026, 5, 1),
        selected_state_fips="12",
        minimum_state_allocation=0.01,
    )

    assert identity.membership_state_fips == ("12", "13")
    assert identity.eligible_state_fips == ("12",)
    assert len(identity.memberships) == 2
    assert identity.state_allocations == {"12": 0.995, "13": 0.005}
    with pytest.raises(ValueError, match="state_conflict"):
        resolve_zip_identity(
            "39999",
            crosswalk,
            cbsa_delineation_vintage="OMB-23-01",
            as_of=date(2026, 5, 1),
            selected_state_fips="13",
            minimum_state_allocation=0.01,
        )


def test_market_eligibility_normalizes_time_first_and_excludes_false_truth() -> None:
    rows = [
        _outcome(0, outcome_amount=220.0, time_index_factor=2.0),
        _outcome(1, is_synthetic=True),
        _outcome(2, source_role="permit_administrative"),
        _outcome(3, source_role="provider_address"),
        _outcome(4, source_role="crosswalk_allocation"),
        _outcome(5, source_role="benchmark_prior"),
        _outcome(6, scope_growth_amount=25.0),
        _outcome(7, normalization_already_applied=True),
        _outcome(8, truth_stage="contractor_quote"),
    ]

    qualified = qualify_market_outcomes(pd.DataFrame(rows), CONTEXT)

    assert qualified["eligible"].tolist() == [True] + [False] * 8
    first = qualified.iloc[0]
    assert first["time_normalized_outcome_amount"] == pytest.approx(110.0)
    assert first["residual_ratio"] == pytest.approx(1.1)
    assert first["normalization_order"] == "time_then_scope_baseline_then_market"
    reasons = set().union(*qualified.loc[~qualified["eligible"], "reason_codes"])
    assert {
        "synthetic_outcome",
        "ineligible_source_role",
        "scope_or_quantity_growth",
        "double_time_normalization",
        "not_final_paid",
    }.issubset(reasons)


def test_market_safety_flags_are_strict_and_fail_closed() -> None:
    qualified = qualify_market_outcomes(
        pd.DataFrame(
            [
                _outcome(
                    0,
                    is_synthetic="",
                    is_censored=None,
                    normalization_already_applied="unknown",
                ),
                _outcome(
                    1,
                    is_synthetic="false",
                    is_censored="0",
                    normalization_already_applied="no",
                ),
            ]
        ),
        CONTEXT,
    )

    assert qualified["eligible"].tolist() == [False, True]
    assert set(qualified.iloc[0]["reason_codes"]) >= {
        "synthetic_outcome",
        "censored_outcome",
        "double_time_normalization",
    }
    invalid_eligibility = qualified.copy()
    invalid_eligibility["eligible"] = ["false", "true"]
    with pytest.raises(ValueError, match="actual boolean"):
        fit_market_challenger(invalid_eligibility)


def test_duplicate_documents_do_not_increase_market_support() -> None:
    frame = pd.DataFrame(
        [
            _outcome(0),
            _outcome(1, document_id="document-0"),
        ]
    )

    qualified = qualify_market_outcomes(frame, CONTEXT)

    assert qualified["eligible"].sum() == 1
    assert "duplicate_document" in qualified.iloc[1]["reason_codes"]


def test_insufficient_market_history_is_null_and_component_specific() -> None:
    qualified = qualify_market_outcomes(
        pd.DataFrame([_outcome(index) for index in range(8)]), CONTEXT
    )
    result = fit_market_challenger(qualified, policy=DEFAULT_MARKET_POLICY)

    assert result.status == "NOT_READY"
    assert result.learned_weight == 0.0
    assert result.applied_factor_by_component == {"labor": 1.0, "nonlabor": 1.0}
    assert "insufficient_independent_projects" in result.reason_codes
    assert result.provisional_benchmark_can_promote is False


def test_missing_vintage_and_stale_geography_source_are_not_ready() -> None:
    missing_vintage = qualify_market_outcomes(
        pd.DataFrame([_outcome(0, geography_snapshot_vintage="")]), CONTEXT
    )
    stale_context = CONTEXT.model_copy(
        update={
            "geography_snapshot_effective_date": date(2020, 1, 1),
            "evaluation_as_of": date(2026, 8, 24),
        }
    )
    stale = qualify_market_outcomes(pd.DataFrame([_outcome(0)]), stale_context)

    assert missing_vintage["eligible"].sum() == 0
    assert "incompatible_geography_snapshot_vintage" in (
        missing_vintage.iloc[0]["reason_codes"]
    )
    assert stale["eligible"].sum() == 0
    assert "stale_geography_source" in stale.iloc[0]["reason_codes"]
    assert fit_market_challenger(stale).status == "NOT_READY"


def test_synthetic_fixture_can_form_review_packet_without_applying_factor() -> None:
    qualified = qualify_market_outcomes(
        pd.DataFrame([_outcome(index) for index in range(64)]), CONTEXT
    )
    result = fit_market_challenger(qualified, policy=DEFAULT_MARKET_POLICY)

    assert result.status == "REVIEW_REQUIRED"
    assert result.candidate_factor_by_component["labor"] > 1.0
    assert result.candidate_factor_by_component["nonlabor"] < 1.0
    assert result.applied_factor_by_component == {"labor": 1.0, "nonlabor": 1.0}
    assert result.learned_weight == 0.0
    assert result.production_promoted is False
    assert set(result.support_by_component) == {"labor", "nonlabor"}
    assert set(result.date_coverage_by_component) == {"labor", "nonlabor"}
    assert result.direction_stability_by_component == {
        "labor": 1.0,
        "nonlabor": 1.0,
    }


def test_repeated_lines_from_one_project_cannot_move_market_factor() -> None:
    rows = [_outcome(index, outcome_amount=100.0) for index in range(64)]
    project = rows[0]
    for offset in range(60):
        rows.append(
            {
                **project,
                "record_id": f"repeated-record-{offset}",
                "document_id": f"repeated-document-{offset}",
                "scope_id": f"repeated-scope-{offset}",
                "outcome_amount": 200.0,
            }
        )
    qualified = qualify_market_outcomes(pd.DataFrame(rows), CONTEXT)

    result = fit_market_challenger(qualified, policy=DEFAULT_MARKET_POLICY)

    assert result.raw_factor_by_component == {"labor": 1.0, "nonlabor": 1.0}
    assert result.candidate_factor_by_component == {"labor": 1.0, "nonlabor": 1.0}
    assert result.support["independent_outcome_units"] == 64
    assert result.uncertainty_mad_by_component["labor"] == 0.0


def test_future_and_connected_identity_splits_exclude_leakage() -> None:
    rows = [_outcome(index) for index in range(12)]
    for index, row in enumerate(rows):
        row["tenant_id"] = f"split-tenant-{index}"
        row["vendor_id"] = f"split-vendor-{index}"
        row["market_id"] = f"split-market-{index}"
    rows[10]["vendor_id"] = rows[0]["vendor_id"]
    qualified = qualify_market_outcomes(pd.DataFrame(rows), CONTEXT)
    split = assign_market_challenger_splits(
        qualified.loc[qualified["eligible"]], future_cutoff=date(2025, 3, 1)
    )

    repeated_vendor = rows[0]["vendor_id"]
    repeated = split.loc[split["vendor_id"].eq(repeated_vendor)]
    assert set(repeated["future_role"]) == {"excluded_connected_identity_leakage"}
    active = split.loc[split["future_role"].isin({"train", "test"})]
    assert not active.empty
    for field in (
        "property_id",
        "tenant_id",
        "project_id",
        "document_id",
        "family_id",
        "vendor_id",
        "market_id",
        "zip_code",
    ):
        assert active.groupby(field)["future_role"].nunique().max() <= 1


def test_market_evaluation_uses_identical_rows_and_reports_tail_metrics() -> None:
    train = qualify_market_outcomes(
        pd.DataFrame([_outcome(index) for index in range(64)]), CONTEXT
    )
    candidate = fit_market_challenger(train, policy=DEFAULT_MARKET_POLICY)
    future_rows = []
    for index in range(20):
        future_rows.append(
            _outcome(
                100 + index,
                tenant_id=f"future-tenant-{index}",
                vendor_id=f"future-vendor-{index}",
                market_id=f"future-market-{index % 3}",
                zip_code=f"{60000 + index:05d}",
                effective_date=(date(2027, 1, 1) + timedelta(days=index)).isoformat(),
            )
        )
    future = qualify_market_outcomes(pd.DataFrame(future_rows), CONTEXT)

    evaluation = evaluate_market_challenger(
        future.loc[future["eligible"]],
        candidate,
        training_rows=train.loc[train["eligible"]],
    )

    assert evaluation["identical_eligible_rows"] == 20
    assert evaluation["row_membership_equal"] is True
    assert evaluation["split_proof"]["strict_future_holdout"] is True
    assert set(evaluation["grouped_metrics"]) == {"scope_id", "market_id"}
    for arm in ("baseline", "challenger"):
        assert {
            "mae",
            "weighted_mae",
            "signed_error",
            "underestimation_rate",
            "p90_absolute_error",
            "p95_absolute_error",
            "missingness_rate",
        }.issubset(evaluation["metrics"][arm])
    assert evaluation["reviewer_ready"] is True


def test_market_evaluation_rejects_identity_and_future_leakage() -> None:
    train = qualify_market_outcomes(
        pd.DataFrame([_outcome(index) for index in range(64)]), CONTEXT
    )
    candidate = fit_market_challenger(train, policy=DEFAULT_MARKET_POLICY)
    leaked = qualify_market_outcomes(
        pd.DataFrame(
            [
                _outcome(
                    100,
                    tenant_id="new-tenant",
                    property_id="property-0",
                    effective_date="2027-01-01",
                )
            ]
        ),
        CONTEXT,
    )

    with pytest.raises(ValueError, match="identity leakage"):
        evaluate_market_challenger(
            leaked.loc[leaked["eligible"]],
            candidate,
            training_rows=train.loc[train["eligible"]],
        )

    not_future = qualify_market_outcomes(
        pd.DataFrame(
            [
                _outcome(
                    100,
                    tenant_id="new-tenant",
                    vendor_id="new-vendor",
                    market_id="new-market",
                    zip_code="60000",
                    effective_date="2024-01-01",
                )
            ]
        ),
        CONTEXT,
    )
    with pytest.raises(ValueError, match="strict future"):
        evaluate_market_challenger(
            not_future.loc[not_future["eligible"]],
            candidate,
            training_rows=train.loc[train["eligible"]],
        )


def test_market_evaluation_digest_binds_all_fit_and_split_inputs() -> None:
    train = qualify_market_outcomes(
        pd.DataFrame([_outcome(index) for index in range(64)]), CONTEXT
    )
    candidate = fit_market_challenger(train, policy=DEFAULT_MARKET_POLICY)
    future = qualify_market_outcomes(
        pd.DataFrame(
            [
                _outcome(
                    100,
                    tenant_id="future-tenant",
                    vendor_id="future-vendor",
                    market_id="future-market",
                    zip_code="60000",
                    effective_date="2027-01-01",
                )
            ]
        ),
        CONTEXT,
    )
    mutated_training = train.loc[train["eligible"]].copy()
    for column in (
        "tenant_id",
        "property_id",
        "project_id",
        "document_id",
        "family_id",
        "vendor_id",
        "market_id",
        "zip_code",
    ):
        mutated_training[column] = [
            f"mutated-{column}-{index}"
            for index in range(len(mutated_training))
        ]
    mutated_training["effective_date"] = date(2024, 1, 1)

    with pytest.raises(ValueError, match="membership does not match fit"):
        evaluate_market_challenger(
            future.loc[future["eligible"]],
            candidate,
            training_rows=mutated_training,
        )
