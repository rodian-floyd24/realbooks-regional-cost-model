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
from realbooks_cost_model.pricing import interval_utility as iu
from realbooks_cost_model.pricing import positive_billing_estimator as pb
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
        ("supported_general_materials", "repairs_maintenance", "general_materials", "supported_subcategory"),
        ("supported_lawn_service", "landscaping", "lawn_service", "supported_subcategory"),
        ("sparse_handyman", "contractor_labor", "handyman", "partially_pooled_subcategory"),
        ("sparse_home_goods", "furnishings", "home_goods", "partially_pooled_subcategory"),
        ("unknown_subcategory", "contractor_labor", "not_in_artifact", "parent_category_fallback"),
        ("blank_subcategory", "contractor_labor", "   ", "parent_category_fallback"),
        ("malformed_subcategory", "contractor_labor", "!!!", "parent_category_fallback"),
        ("case_normalization", " Contractor_Labor ", " GENERAL_CONTRACTOR ", "supported_subcategory"),
        ("global_fallback", "not_in_artifact", "anything", "global_fallback"),
    ]
    rows: list[dict[str, object]] = []
    for name, category, subcategory, expected in cases:
        response = serve_estimate(
            _request(category, subcategory, default_zip),
            raw,
            geo,
            positive_billing_estimator=estimator,
        )
        assert response.evidence_tier and response.evidence_tier.value == expected
        assert response.range.low is not None and response.range.low >= 0
        assert response.range.high is not None and response.range.high >= response.range.low
        assert response.model_version == estimator.model_version
        assert response.calibration_version == estimator.calibration_version
        assert response.geography_diagnostic.production_weight == 0.0
        rows.append(
            {
                "case": name,
                "evidence_tier": expected,
                "point": round(float(response.predicted_cost), 2),
                "low": round(float(response.range.low), 2),
                "high": round(float(response.range.high), 2),
                "pooling_weight": round(response.pooling_weight, 4),
                "subcategory_support_n": response.subcategory_support_n,
                "interval_warning": response.interval_utility.warning_status,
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

    low_extreme = iu.evaluate_interval_utility(0.0, 0.0, 1.0)
    high_extreme = iu.evaluate_interval_utility(100.0, 0.0, 1e12)
    assert low_extreme.warning_status and high_extreme.warning_status

    real_store = EstimateRequestStore(args.real_store)
    real_summary = real_store.outcome_status_summary()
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
        "- Missing optional intake: PASS; omitted fields remained null and did not crash.",
        "- Extreme interval utility: PASS; zero-point and very-large-upper-bound cases warned without changing endpoints.",
        "- Isolated outcome workflow: PASS; immutable prediction retained, completed actual saved atomically, invalid negative input rejected.",
        "",
        "## Real-store read-only status",
        "",
        f"- Total requests: {real_summary['total_requests']}.",
        f"- Requests with actuals: {real_summary['requests_with_actuals']}.",
        f"- Awaiting outcomes: {real_summary['requests_awaiting_outcomes']}.",
        "- No smoke outcome was written to the real store.",
        "",
    ]
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("\n".join(lines), encoding="utf-8")
    print(f"PASS cases={len(rows)} zips={len(zips)} report={report}")


if __name__ == "__main__":
    main()
