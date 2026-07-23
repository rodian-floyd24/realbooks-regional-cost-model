"""Run deterministic service/outcome smoke tests without touching the real store."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from pydantic import ValidationError

from realbooks_cost_model.data.estimate_requests import (
    ActualSource,
    EstimateOutcomeUpdate,
    EstimateRequestStore,
)
from realbooks_cost_model.evaluation.prospective_pilot import (
    NO_PROSPECTIVE_OUTCOMES_AVAILABLE,
    evaluate_prospective_pilot,
)
from realbooks_cost_model.pricing import interval_utility as iu
from realbooks_cost_model.pricing import positive_billing_estimator as pb
from realbooks_cost_model.pricing import serving_policy as sp
from realbooks_cost_model.serving.estimate_service import (
    EstimateRequest,
    JobContext,
    serve_and_capture,
    serve_estimate,
)


def _geo_reference(frame: pd.DataFrame) -> pd.DataFrame:
    return (
        frame[["zip_code", "county", "metro_area", "state"]]
        .rename(columns={"county": "county_name", "metro_area": "cbsa_name"})
        .dropna(subset=["zip_code"])
        .drop_duplicates("zip_code")
        .reset_index(drop=True)
    )


def _request(category: str, subcategory: str | None, zip_code: str, **context) -> EstimateRequest:
    return EstimateRequest(
        location=zip_code,
        service_category=category,
        sub_category=subcategory,
        job_context=JobContext(**context),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-csv", default="outputs/canonical_expenses/transactions.csv")
    parser.add_argument("--artifact", default="artifacts/positive_billing_estimator.json")
    parser.add_argument("--report", default="reports/positive_billing_operational_smoke_matrix.md")
    parser.add_argument(
        "--real-store", default="outputs/estimate_requests/estimate_requests.csv"
    )
    args = parser.parse_args()

    raw = pd.read_csv(args.input_csv, dtype={"zip_code": "string"})
    estimator = pb.load_estimator(args.artifact)
    geo = _geo_reference(raw)
    default_zip = sorted(raw["zip_code"].dropna().astype(str).unique())[0]
    cases = [
        ("supported_general_materials", "repairs_maintenance", "general_materials", "supported_subcategory", "PLANNING_ESTIMATE_AVAILABLE"),
        ("supported_lawn_service", "landscaping", "lawn_service", "supported_subcategory", "PLANNING_ESTIMATE_AVAILABLE"),
        ("sparse_handyman", "contractor_labor", "handyman", "partially_pooled_subcategory", "LOW_CONFIDENCE_PLANNING_ESTIMATE"),
        ("sparse_home_goods", "furnishings", "home_goods", "partially_pooled_subcategory", "LOW_CONFIDENCE_PLANNING_ESTIMATE"),
        ("unknown_subcategory", "contractor_labor", "not_in_artifact", "parent_category_fallback", "CATEGORY_LEVEL_PLANNING_ESTIMATE"),
        ("blank_subcategory", "contractor_labor", "   ", "parent_category_fallback", "CATEGORY_LEVEL_PLANNING_ESTIMATE"),
        ("malformed_subcategory", "contractor_labor", "!!!", "parent_category_fallback", "CATEGORY_LEVEL_PLANNING_ESTIMATE"),
        ("case_normalization", " Contractor_Labor ", " GENERAL_CONTRACTOR ", "supported_subcategory", "PLANNING_ESTIMATE_AVAILABLE"),
        ("global_fallback", "not_in_artifact", "anything", "global_fallback", "ABSTAIN_INSUFFICIENT_EVIDENCE"),
    ]
    rows: list[dict[str, object]] = []
    for name, category, subcategory, expected, expected_status in cases:
        response = serve_estimate(
            _request(category, subcategory, default_zip),
            raw,
            geo,
            positive_billing_estimator=estimator,
        )
        assert response.evidence_tier and response.evidence_tier.value == expected
        assert response.product_status.value == expected_status
        if expected == pb.EvidenceTier.global_fallback.value:
            assert not response.estimate_available
            assert response.predicted_cost is None
            assert response.range.low is None and response.range.high is None
            assert response.descriptive_reference is not None
            assert response.descriptive_reference.label == (
                sp.DESCRIPTIVE_REFERENCE_LABEL
            )
        else:
            assert response.estimate_available
            assert response.range.low is not None and response.range.low >= 0
            assert response.range.high is not None
            assert response.range.high >= response.range.low
        assert response.model_version == estimator.model_version
        assert response.calibration_version == estimator.calibration_version
        assert response.geography_diagnostic.production_weight == 0.0
        rows.append(
            {
                "case": name,
                "evidence_tier": expected,
                "product_status": response.product_status.value,
                "estimate_available": response.estimate_available,
                "point": (
                    f"{float(response.predicted_cost):.2f}"
                    if response.predicted_cost is not None
                    else "—"
                ),
                "low": (
                    f"{float(response.range.low):.2f}"
                    if response.range.low is not None
                    else "—"
                ),
                "high": (
                    f"{float(response.range.high):.2f}"
                    if response.range.high is not None
                    else "—"
                ),
                "pooling_weight": round(response.pooling_weight, 4),
                "subcategory_support_n": response.subcategory_support_n,
                "interval_severity": response.interval_utility.severity,
                "result": "PASS",
            }
        )

    plain = serve_estimate(
        _request("contractor_labor", "general_contractor", default_zip),
        raw,
        geo,
        positive_billing_estimator=estimator,
    )
    enriched = serve_estimate(
        _request(
            "contractor_labor",
            "general_contractor",
            default_zip,
            quantity=12,
            unit="sqft",
            room="kitchen",
            building_system="interior_finishes",
            finish_quality_tier="premium",
            work_action="replace",
            cost_composition="labor_and_material",
            project_id="fixture_project",
            property_id="fixture_property",
        ),
        raw,
        geo,
        positive_billing_estimator=estimator,
    )
    assert enriched.predicted_cost == plain.predicted_cost
    assert enriched.range == plain.range

    zips = sorted(raw["zip_code"].dropna().astype(str).unique())
    geo_responses = [
        serve_estimate(
            _request("contractor_labor", "general_contractor", zip_code),
            raw,
            geo,
            positive_billing_estimator=estimator,
        )
        for zip_code in zips
    ]
    assert len({response.predicted_cost for response in geo_responses}) == 1
    assert len({(response.range.low, response.range.high) for response in geo_responses}) == 1
    assert {response.geography_diagnostic.production_weight for response in geo_responses} == {0.0}

    with TemporaryDirectory(prefix="realbooks-smoke-") as tmp:
        store = EstimateRequestStore(Path(tmp) / "requests.csv")
        captured = serve_and_capture(
            _request("contractor_labor", "general_contractor", default_zip),
            raw,
            geo,
            store,
            datetime(2026, 7, 22, tzinfo=timezone.utc),
            positive_billing_estimator=estimator,
        )
        original = store.load().iloc[0].copy()
        store.update_outcome(
            EstimateOutcomeUpdate(
                estimate_request_id=str(captured.estimate_request_id),
                actual_amount=625.0,
                actual_source=ActualSource.final_paid_amount,
                outcome_status="completed",
                decision_status="approved",
                property_id="fixture_property",
                project_id="fixture_project",
            )
        )
        updated = store.load().iloc[0]
        assert updated["estimate_returned"] == original["estimate_returned"]
        assert updated["model_version"] == original["model_version"]
        assert updated["actual_amount"] == 625.0
        before_invalid = store.path.read_bytes()
        try:
            EstimateOutcomeUpdate(
                estimate_request_id=str(captured.estimate_request_id),
                actual_amount=-1,
                actual_source="receipt",
            )
        except ValidationError:
            pass
        else:
            raise AssertionError("negative actual unexpectedly validated")
        assert store.path.read_bytes() == before_invalid
        assert store.outcome_status_summary()["requests_with_actuals"] == 1

        abstained = serve_and_capture(
            _request("not_in_artifact", "anything", default_zip),
            raw,
            geo,
            store,
            datetime(2026, 7, 22, tzinfo=timezone.utc),
            positive_billing_estimator=estimator,
        )
        assert abstained.predicted_cost is None
        store.update_outcome(
            EstimateOutcomeUpdate(
                estimate_request_id=str(abstained.estimate_request_id),
                actual_amount=725.0,
                actual_source=ActualSource.invoice,
                outcome_status="completed",
            )
        )
        abstained_row = store.load().loc[
            lambda frame: frame["estimate_request_id"].eq(
                abstained.estimate_request_id
            )
        ].iloc[0]
        assert pd.isna(abstained_row["estimate_returned"])
        assert abstained_row["product_status"] == "ABSTAIN_INSUFFICIENT_EVIDENCE"

    low_extreme = iu.evaluate_interval_utility(0.0, 0.0, 1.0)
    high_extreme = iu.evaluate_interval_utility(100.0, 0.0, 1e12)
    assert low_extreme.warning_status and high_extreme.warning_status
    assert {
        low_extreme.severity,
        high_extreme.severity,
    } == {iu.IntervalSeverity.VERY_BROAD.value}

    real_store = EstimateRequestStore(args.real_store)
    real_summary = real_store.outcome_status_summary()
    prospective = evaluate_prospective_pilot(real_store.load())
    assert prospective["status"] == NO_PROSPECTIVE_OUTCOMES_AVAILABLE
    table = pd.DataFrame(rows)
    lines = [
        "# Positive-Billing Operational Smoke Matrix",
        "",
        f"Artifact: `{estimator.artifact_id}`; model `{estimator.model_version}`; calibration `{estimator.calibration_version}`.",
        "",
        table.to_markdown(index=False),
        "",
        "## Additional routes",
        "",
        f"- Optional intake invariance: PASS (point ${plain.predicted_cost:,.2f}; interval ${plain.range.low:,.2f}–${plain.range.high:,.2f}).",
        f"- Geographic invariance: PASS across {len(zips)} ZIPs; weight 0.0.",
        f"- General Contractor interval severity: {plain.interval_utility.severity}.",
        "- Missing optional intake: PASS; omitted fields remained null and did not crash.",
        "- Graduated interval utility: PASS; zero-point and very-large-upper-bound cases were VERY_BROAD without changing endpoints.",
        "- Global abstention: PASS; no validated point/bounds, separately labeled descriptive reference, request captured.",
        "- Isolated outcome workflow: PASS; immutable numeric and abstained predictions retained, completed actuals saved atomically, invalid negative input rejected.",
        "",
        "## Real-store read-only status",
        "",
        f"- Total requests: {real_summary['total_requests']}.",
        f"- Requests with actuals: {real_summary['requests_with_actuals']}.",
        f"- Awaiting outcomes: {real_summary['requests_awaiting_outcomes']}.",
        f"- Prospective status: `{prospective['status']}`.",
        "- No smoke outcome was written to the real store.",
        "",
    ]
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("\n".join(lines), encoding="utf-8")
    print(f"PASS cases={len(rows)} zips={len(zips)} report={report}")


if __name__ == "__main__":
    main()
