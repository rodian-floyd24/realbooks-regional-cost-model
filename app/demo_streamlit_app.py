"""RealBooks internal planning demo with two explicitly separated lanes.

The default lane uses the predefined Faster Freedom scope catalog and a
transparent credibility-weighted outcome loop. The comparison lane retains
the serialized positive-billing estimator and frozen pilot through
``serving.serve_and_capture``. This is an internal decision-support prototype,
not a customer-facing quote engine.

Run: ``streamlit run app/demo_streamlit_app.py``
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime, timezone
from html import escape
from pathlib import Path

import pandas as pd

# pandas 3 defaults inferred text columns to pyarrow strings. Re-reading the
# demo CSV on Streamlit's AppTest worker thread can crash inside pyarrow, so
# this process deliberately uses Python object strings for the local CSV demo.
pd.options.future.infer_string = False
pd.options.mode.string_storage = "python"

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
for path_entry in (str(PROJECT_ROOT), str(SRC_ROOT)):
    if path_entry not in sys.path:
        sys.path.insert(0, path_entry)

from pydantic import ValidationError  # noqa: E402

from realbooks_cost_model.data.estimate_requests import (  # noqa: E402
    ActualSource,
    CensoringReason,
    DecisionStatus,
    EstimateOutcomeUpdate,
    EstimateRequestStore,
    OutcomeAmountType,
    OutcomeStatus,
    ReviewStatus,
)
from realbooks_cost_model.data.transaction_schema import (  # noqa: E402
    PurchaseChannel,
    VALID_FINISH_LEVELS,
    VALID_REPAIR_OR_REPLACE,
    VALID_SCOPE_UNITS,
)
from realbooks_cost_model.pricing.product_contract import (  # noqa: E402
    RECURRING_SERVICE_CATEGORIES,
)
from realbooks_cost_model.pricing import positive_billing_estimator as pb  # noqa: E402
from realbooks_cost_model.pricing.geographic_support import (  # noqa: E402
    exclude_non_observed_sources,
)
from realbooks_cost_model.pricing.scope_catalog import (  # noqa: E402
    GeographyAdjustment,
    ScopeCatalogEstimate,
    ScopeEstimateRequest,
    build_scope_catalog_request_record,
    build_scope_review_queue,
    estimate_scope_cost,
    load_scope_catalog,
)
from realbooks_cost_model.pricing.scope_evidence import (  # noqa: E402
    DEFAULT_REALBOOKS_AGGREGATES_PATH,
    DEFAULT_SYNTHETIC_AGGREGATES_PATH,
    GeographyPriorProfile,
    load_geography_profiles,
    load_scope_aggregate_frame,
    resolve_scope_geography,
)
from realbooks_cost_model.serving.estimate_service import (  # noqa: E402
    EstimateGrain,
    EstimateRequest,
    EstimateResponse,
    CostComposition,
    JobContext,
    serve_and_capture,
)

DATA_CANDIDATES = (
    PROJECT_ROOT / "outputs/canonical_expenses/transactions.csv",
    PROJECT_ROOT / "data/processed/k5_2023_with_purchase_channel.csv",
    PROJECT_ROOT / "data/processed/k5_2023_historical_transactions_cleaned.csv",
)
JOB_TABLE_PATH = PROJECT_ROOT / "data/processed/job_level_modeling_table.csv"
DATA_SNAPSHOT_PATH = PROJECT_ROOT / "data/data_snapshot.json"
MODEL_METRICS_PATH = PROJECT_ROOT / "outputs/reports/positive_billing_model_metrics.csv"
INTERVAL_BACKTEST_PATH = PROJECT_ROOT / "outputs/reports/positive_billing_interval_metrics.csv"
ESTIMATOR_ARTIFACT_PATH = PROJECT_ROOT / "artifacts/positive_billing_estimator.json"
DEFAULT_CAPTURE_PATH = PROJECT_ROOT / "outputs/estimate_requests/estimate_requests.csv"
PLANNING_MODES = (
    "Predefined scope catalog",
    "Observed billing pilot",
)

DATA_SETUP_HINT = (
    "Required reconciled transaction and job-level data were not found. Run "
    "the repository preparation workflows, then refresh this page."
)

GRAIN_LABELS = {
    EstimateGrain.individual_expense.value: "Individual expense",
    EstimateGrain.project_task.value: "Project or task",
    EstimateGrain.recurring_service.value: "Recurring service",
}
PURCHASE_CHANNEL_OPTIONS = {
    "Not sure": PurchaseChannel.unknown.value,
    "Contractor or service provider": PurchaseChannel.contracted_service.value,
    "Materials purchased directly": PurchaseChannel.retail_materials.value,
}
CONFIDENCE_PLAIN = {
    "high": ("Stronger evidence", "The comparison set is well supported."),
    "medium": ("Useful for planning", "Use the range as an allowance, then confirm it."),
    "low": ("Early planning only", "The evidence is limited or broad; get a written quote."),
    "none": ("Insufficient evidence", "There is not enough comparable data for an estimate."),
}
FALLBACK_LEVEL_PLAIN = {
    "zip": "ZIP-level evidence was accepted.",
    "nearest_zip": "A nearby ZIP fallback supplied the evidence.",
    "zone": "A provisional zone fallback supplied the evidence.",
    "county": "County-level fallback evidence was used.",
    "cbsa": "Metro-level fallback evidence was used.",
    "state": "State-level fallback evidence was used.",
    "refined_service_category": "The refined service-category baseline was used.",
    "service_category": "The broad service-category baseline was used.",
    "supported_subcategory": "A governed supported subcategory supplied the planning estimate.",
    "partially_pooled_subcategory": "Subcategory evidence was shrunk toward its service-category parent.",
    "parent_category_fallback": "A broader parent-category planning estimate was used.",
    "global_fallback": "The system abstained because category-level evidence was unavailable.",
    "service_category_baseline": "The broad service-category baseline was used.",
    "job_episode": "Derived project episodes supplied the evidence.",
    "recurring_billing_event": "Recurring billing events supplied the evidence.",
    "synthetic_scenario_prior": "A planning prior was used; it is not observed transaction evidence.",
    "manual_review_required": "No defensible automated estimate was available.",
}

APP_CSS = """
<style>
    :root { --ink:#17332d; --muted:#61716c; --line:#dce5e1; --green:#1f6b52; }
    .stApp { background:#f7faf8; color:var(--ink); }
    .block-container { max-width:980px; padding-top:2rem; padding-bottom:4rem; }
    header[data-testid="stHeader"] { background:transparent; }
    #MainMenu, footer { visibility:hidden; }
    .rb-hero { padding:.5rem 0 1.3rem; }
    .rb-hero small { color:var(--green); font-weight:800; letter-spacing:.1em; text-transform:uppercase; }
    .rb-hero h1 { font-size:clamp(2.2rem,6vw,3.8rem); line-height:1.02; letter-spacing:-.05em; margin:.55rem 0; }
    .rb-hero p, .rb-muted { color:var(--muted); line-height:1.55; }
    [data-testid="stVerticalBlockBorderWrapper"] { background:white; border-color:var(--line)!important; border-radius:18px; }
    .rb-range-card { background:var(--ink); color:white; border-radius:20px; padding:1.6rem 1.8rem; }
    .rb-range-card * { color:white; }
    .rb-range-card small { color:#b8d2c8; font-weight:750; text-transform:uppercase; letter-spacing:.08em; }
    .rb-range-card h2 { font-size:clamp(2.3rem,7vw,4rem); margin:.5rem 0 .2rem; }
    .rb-range-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:1rem; margin-top:1.2rem; }
    .rb-range-grid div { border-top:1px solid rgba(255,255,255,.2); padding-top:.7rem; }
    .rb-callout { padding:1rem 1.1rem; border-left:5px solid var(--green); background:#eef7f2; border-radius:10px; }
    .rb-callout h4, .rb-callout p { margin:.1rem 0; }
    @media (max-width:600px) { .rb-range-grid { grid-template-columns:1fr; } }
</style>
"""


def load_transactions() -> pd.DataFrame | None:
    for path in DATA_CANDIDATES:
        if path.exists():
            try:
                # Object strings avoid a pyarrow string-allocation crash seen
                # when Streamlit AppTest reloads CSVs on a worker thread.
                return pd.read_csv(path, dtype={"zip_code": "object"})
            except (OSError, ValueError):
                continue
    return None


def load_job_table() -> pd.DataFrame | None:
    if not JOB_TABLE_PATH.exists():
        return None
    try:
        return pd.read_csv(JOB_TABLE_PATH, dtype={"zip_code": "object"})
    except (OSError, ValueError):
        return None


def load_data_snapshot_date() -> str:
    try:
        payload = json.loads(DATA_SNAPSHOT_PATH.read_text(encoding="utf-8"))
        return str(payload["generated"])
    except (OSError, ValueError, KeyError, TypeError):
        return "unknown"


def load_positive_billing_estimator(
    transactions: pd.DataFrame,
    *,
    data_snapshot_date: str,
) -> pb.PositiveBillingEstimator:
    """Load the reproducible offline artifact, fitting only as a safe fallback."""

    if ESTIMATOR_ARTIFACT_PATH.exists():
        return pb.load_estimator(ESTIMATOR_ARTIFACT_PATH)
    return pb.fit_positive_billing_estimator(
        exclude_non_observed_sources(transactions),
        data_snapshot_date=data_snapshot_date,
    )


def capture_store_path() -> Path:
    """Allow isolated test/demo stores without changing application code."""

    configured = os.environ.get("REALBOOKS_ESTIMATE_REQUEST_STORE")
    return Path(configured) if configured else DEFAULT_CAPTURE_PATH


def build_geo_reference(transactions: pd.DataFrame) -> pd.DataFrame:
    """Build support geography only from observed rows; never invent ZIPs."""

    cols = {
        "zip_code": transactions["zip_code"].astype(str),
        "county_name": transactions.get("county"),
        "cbsa_name": transactions.get("metro_area"),
        "state": transactions.get("state"),
    }
    return (
        pd.DataFrame(cols)
        .dropna(subset=["zip_code"])
        .drop_duplicates(subset=["zip_code"])
        .reset_index(drop=True)
    )


def humanize(value: str | None) -> str:
    if value is None or not str(value).strip():
        return "All work in this category"
    return str(value).strip().replace("_", " ").title()


def outcome_source_label(value: str) -> str:
    """Render a provenance prompt without reusing the blank-scope label."""

    return "Select evidence type" if not value else humanize(value)


def currency(value: float | None) -> str:
    return "Unavailable" if value is None else f"${value:,.0f}"


def sub_categories_for(transactions: pd.DataFrame, category: str) -> list[str]:
    rows = transactions[transactions["service_category"].astype(str) == category]
    subs = rows.get("sub_category")
    if subs is None:
        return []
    return sorted(subs.dropna().astype(str).unique())


def categories_for_grain(
    transactions: pd.DataFrame,
    job_table: pd.DataFrame,
    grain: EstimateGrain,
) -> list[str]:
    """Return only categories that the selected estimator can consume."""

    if grain == EstimateGrain.individual_expense:
        categories = set(transactions["service_category"].dropna().astype(str))
        return sorted(categories - set(RECURRING_SERVICE_CATEGORIES))
    job_type = (
        "project_episode"
        if grain == EstimateGrain.project_task
        else "recurring_service_stream"
    )
    rows = job_table[job_table["job_type"].astype(str) == job_type]
    return sorted(rows["service_category"].dropna().astype(str).unique())


def result_view_model(response: EstimateResponse) -> dict[str, object]:
    """Deterministic display projection with no duplicated decision policy."""

    confidence_title, confidence_body = CONFIDENCE_PLAIN.get(
        response.confidence.level,
        (humanize(response.confidence.level), response.confidence.reason),
    )
    return {
        "low": response.range.low,
        "high": response.range.high,
        "point": response.predicted_cost,
        "confidence_title": confidence_title,
        "confidence_body": confidence_body,
        "action_title": response.decision_guidance.title,
        "action_body": response.decision_guidance.body,
        "manual_review": response.manual_review,
    }


def validation_findings() -> dict[str, str]:
    """Read held-out evidence instead of hard-coding product claims."""

    improvement = "unavailable"
    coverage = "unavailable"
    try:
        metrics = pd.read_csv(MODEL_METRICS_PATH)
        selected = metrics[metrics["model_name"].isin(
            ["service_category_median", "partial_pool_subcategory"]
        )]
        pivot = selected.pivot(
            index="split", columns="model_name", values="mae"
        ).dropna()
        gains = 100.0 * (
            pivot["service_category_median"] - pivot["partial_pool_subcategory"]
        ) / pivot["service_category_median"]
        improvement = f"{gains.mean():.2f}%"
    except (OSError, ValueError, KeyError, ZeroDivisionError):
        pass
    try:
        intervals = pd.read_csv(INTERVAL_BACKTEST_PATH)
        overall = intervals[intervals["segment"] == "__overall__"]["coverage"]
        coverage = f"{100 * overall.min():.1f}%–{100 * overall.max():.1f}%"
    except (OSError, ValueError, KeyError):
        pass
    return {"subcategory_mae_improvement": improvement, "overall_coverage": coverage}


def run_estimate(
    transactions: pd.DataFrame,
    *,
    service_category: str,
    sub_category: str | None,
    room_or_job_type: str | None,
    finish_tier: str | None,
    quantity: float | None,
    purchase_channel: str,
    location: str,
    estimate_grain: EstimateGrain | str = EstimateGrain.individual_expense,
    unit: str | None = None,
    property_type: str | None = None,
    job_table: pd.DataFrame | None = None,
    data_snapshot_date: str = "unknown",
    store: EstimateRequestStore | None = None,
    positive_billing_estimator: pb.PositiveBillingEstimator | None = None,
    room: str | None = None,
    building_system: str | None = None,
    finish_quality_tier: str | None = None,
    work_action: str | None = None,
    cost_composition: str | None = None,
    project_id: str | None = None,
    property_id: str | None = None,
) -> EstimateResponse:
    """The interface's single estimation entry point."""

    request = EstimateRequest(
        location=location,
        estimate_grain=EstimateGrain(estimate_grain),
        service_category=service_category,
        sub_category=sub_category,
        job_context=JobContext(
            room_or_job_type=room_or_job_type,
            finish_tier=finish_tier,
            quantity=quantity,
            unit=unit,
            property_type=property_type,
            room=room or room_or_job_type,
            building_system=building_system,
            finish_quality_tier=finish_quality_tier or finish_tier,
            work_action=work_action,
            cost_composition=cost_composition,
            project_id=project_id,
            property_id=property_id,
        ),
        purchase_channel=PurchaseChannel(purchase_channel),
    )
    return serve_and_capture(
        request,
        transactions,
        build_geo_reference(transactions),
        store=store or EstimateRequestStore(capture_store_path()),
        ts_request=datetime.now(timezone.utc),
        job_table=job_table,
        positive_billing_estimator=positive_billing_estimator,
        data_snapshot_date=data_snapshot_date,
    )


def record_outcome(
    response: EstimateResponse,
    *,
    actual_invoice_amount: float | None = None,
    actual_source: ActualSource | str | None = None,
    estimate_request_id: str | None = None,
    actual_amount_type: OutcomeAmountType | str | None = None,
    outcome_status: OutcomeStatus | str = OutcomeStatus.completed,
    decision_status: DecisionStatus | str = DecisionStatus.unknown,
    receipt_link: str | None = None,
    project_id: str | None = None,
    property_id: str | None = None,
    final_outcome_date: date | None = None,
    linked_transaction_id: str | None = None,
    linked_job_id: str | None = None,
    quantity: float | None = None,
    unit: str | None = None,
    room: str | None = None,
    building_system: str | None = None,
    finish_quality_tier: str | None = None,
    work_action: str | None = None,
    cost_composition: str | None = None,
    correction_reason: str | None = None,
    outcome_source_reference: str | None = None,
    censoring_reason: CensoringReason | str | None = None,
    recorded_by: str | None = None,
    review_status: ReviewStatus | str | None = None,
    reviewed_at: datetime | None = None,
    work_started_at: datetime | None = None,
    work_completed_at: datetime | None = None,
    expected_completion_at: datetime | None = None,
    finalized_at: datetime | None = None,
    notes: str | None = None,
    outcome_update_id: str | None = None,
    store: EstimateRequestStore | None = None,
) -> dict[str, object]:
    """Enrich the exact request that produced ``response``."""

    request_id = estimate_request_id or response.estimate_request_id
    if request_id is None:
        raise ValueError("response has no estimate_request_id")
    update = EstimateOutcomeUpdate(
        estimate_request_id=request_id,
        actual_invoice_amount=actual_invoice_amount,
        actual_source=ActualSource(actual_source) if actual_source else None,
        actual_amount_type=(
            OutcomeAmountType(actual_amount_type) if actual_amount_type else None
        ),
        receipt_link=receipt_link or None,
        project_id=project_id or None,
        property_id=property_id or None,
        final_outcome_date=final_outcome_date,
        outcome_status=OutcomeStatus(outcome_status),
        censoring_status=OutcomeStatus(outcome_status),
        decision_status=DecisionStatus(decision_status),
        linked_transaction_id=linked_transaction_id or None,
        linked_job_id=linked_job_id or None,
        quantity=quantity,
        unit=unit,
        room=room or None,
        building_system=building_system or None,
        finish_quality_tier=finish_quality_tier,
        work_action=work_action,
        cost_composition=cost_composition,
        correction_reason=correction_reason or None,
        outcome_source_reference=outcome_source_reference or None,
        censoring_reason=(
            CensoringReason(censoring_reason) if censoring_reason else None
        ),
        recorded_by=recorded_by or None,
        review_status=ReviewStatus(review_status) if review_status else None,
        reviewed_at=reviewed_at,
        work_started_at=work_started_at,
        work_completed_at=work_completed_at,
        expected_completion_at=expected_completion_at,
        finalized_at=finalized_at,
        notes=notes or None,
        outcome_update_id=outcome_update_id,
    )
    return (store or EstimateRequestStore(capture_store_path())).update_outcome(update)


def _render_planning_range(
    st: object,
    response: EstimateResponse,
    scope_label: str,
    location: str,
) -> None:
    if not response.estimate_available:
        st.markdown("## Estimate unavailable")
        st.error(response.product_status.value)
        st.write(response.status_explanation)
        st.caption(
            "No validated point estimate or predictive interval is returned for "
            "this request."
        )
        st.caption(
            "Requested scope information: "
            + ", ".join(response.interval_utility.requested_next_information)
        )
        return
    range_title = "Validated predictive interval"
    st.markdown(f"## {range_title}")
    st.caption(f"{scope_label} · request location {location}")
    st.markdown(f"**{response.product_status.value}**")
    st.caption(response.status_explanation)
    st.markdown(
        f"""
        <section class="rb-range-card" aria-label="Planning range result">
          <small>{escape(range_title)}</small>
          <h2>{currency(response.range.low)} – {currency(response.range.high)}</h2>
          <p>90% log split-conformal interval; point estimate {currency(response.predicted_cost)}.</p>
          <div class="rb-range-grid">
            <div><small>Confidence</small><br><strong>{escape(humanize(response.confidence.level))}</strong></div>
            <div><small>Comparable evidence</small><br><strong>{response.support.real_rows:,} rows or events</strong></div>
          </div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_scope(st: object, response: EstimateResponse) -> None:
    scope = response.scope_interpretation
    st.markdown("## Scope interpreted by the model")
    st.write(
        f"{humanize(scope.service_category)} → {humanize(scope.sub_category)}"
    )
    st.caption(
        "Target: positive billing-event cost conditional on a recorded event and "
        "the controlled scope. This does not predict event occurrence or a full project total."
    )
    if scope.unused_declared_fields:
        st.caption(
            "Captured but not learned by this model: "
            + ", ".join(scope.unused_declared_fields)
        )
    st.caption(
        "These fields are being collected for scope interpretation and future "
        "model improvement. They may not change the current estimate because "
        "the present estimator uses only category and subcategory."
    )


def _render_evidence(st: object, response: EstimateResponse) -> None:
    st.markdown("## Evidence")
    confidence_title, confidence_body = CONFIDENCE_PLAIN.get(
        response.confidence.level,
        (humanize(response.confidence.level), response.confidence.reason),
    )
    left, right = st.columns(2)
    with left:
        st.markdown(f"**{confidence_title}**")
        st.caption(confidence_body)
        st.write(f"Support: {response.support.real_rows:,}")
        st.write(f"Evidence tier: `{response.evidence_tier or 'not_applicable'}`")
        st.write(f"Pooling weight: {response.pooling_weight:.3f}")
        st.write(f"Interval method: `{response.interval_method}`")
        st.write(f"Interval severity: `{response.interval_utility.severity}`")
    with right:
        st.markdown("**Estimate basis**")
        st.write(
            FALLBACK_LEVEL_PLAIN.get(
                response.fallback_level, humanize(response.fallback_level)
            )
        )
        st.caption(response.provenance.baseline_reason)
        st.caption(response.fallback_reason)

    utility = response.interval_utility
    if utility.warning_status:
        st.warning(
            f"{utility.warning_code}: {utility.explanation} {utility.next_action}"
        )
        st.caption(
            "Requested next information: "
            + ", ".join(utility.requested_next_information)
        )
    elif utility.relative_interval_width is not None:
        st.caption(
            f"Relative interval width {utility.relative_interval_width:.2f} "
            f"(threshold {utility.threshold:.1f}, `{utility.threshold_version}`)."
        )

    if response.manual_review_reasons:
        st.warning("Manual-review reasons: " + "; ".join(response.manual_review_reasons))

    with st.expander("Fallback evidence and version details"):
        if response.fallback_trace:
            for step in response.fallback_trace:
                identifier = f" ({step.identifier})" if step.identifier else ""
                st.markdown(
                    f"- **{humanize(step.level)}{identifier}:** "
                    f"{humanize(step.decision)} — {humanize(step.reason)} "
                    f"(support {step.support_count})"
                )
        else:
            st.write("No fallback steps were recorded.")
        st.write(f"Resolver version: `{response.resolver_version}`")
        st.write(f"Response schema: `{response.schema_version}`")
        st.write(f"Serving policy: `{response.serving_policy_version}`")
        st.write(f"Evidence policy: `{response.evidence_policy_version}`")
        st.write(f"Interval policy: `{response.interval_policy_version}`")
        st.write(f"Pilot baseline: `{response.pilot_baseline_id}`")
        st.write(f"Model version: `{response.model_version}`")
        st.write(f"Calibration version: `{response.calibration_version}`")
        st.write(f"Validation version: `{response.validation_version}`")
        st.write(f"Artifact ID: `{response.artifact_id}`")
        st.write(f"Data snapshot: `{response.data_snapshot_date}`")


def _render_validation(st: object) -> None:
    findings = validation_findings()
    st.markdown("## Validation findings")
    st.info(
        "The main RealBooks validation result is negative evidence: geography "
        "and ML were not promoted because they failed to improve held-out validation."
    )
    first, second = st.columns(2)
    first.metric(
        "Mean MAE improvement from subcategory",
        findings["subcategory_mae_improvement"],
        help="Mean relative gain over the category median across property, vendor, and time holdouts.",
    )
    second.metric(
        "Overall conformal coverage",
        findings["overall_coverage"],
        help="Coverage measured for the same versioned estimator and interval displayed above.",
    )


def _render_geography(st: object, response: EstimateResponse) -> None:
    geo = response.geography_diagnostic
    st.markdown("## Geography diagnostic — not a pricing input")
    st.info(geo.statement)
    st.write(
        f"Precision: {humanize(geo.geographic_precision)} · ZIP support: "
        f"{geo.category_zip_support:,} · production weight: {geo.production_weight:.1f}"
    )
    st.caption(
        " · ".join(
            value for value in (geo.normalized_zip, geo.county, geo.metro, geo.state) if value
        ) or "Location did not resolve to the current reference."
    )


def _render_historical_range(st: object, response: EstimateResponse) -> None:
    reference = response.descriptive_reference
    if reference is not None:
        st.markdown("## Descriptive reference — not a validated estimate")
        st.warning(reference.label)
        st.write(f"Global historical median: {currency(reference.value)}")
        if reference.low is not None and reference.high is not None:
            st.write(f"Historical P10–P90: {currency(reference.low)} – {currency(reference.high)}")
        st.caption(
            f"{reference.basis}. This reference is diagnostic only and does not "
            "populate the production point estimate or predictive interval."
        )
        return
    st.markdown("## Historical descriptive range")
    historical = response.historical_range
    if historical is None:
        st.caption("No descriptive P10–P90 range is available for this scope.")
        return
    st.write(f"{currency(historical.low)} – {currency(historical.high)}")
    st.caption(
        f"Historical P10–P90 across {historical.n:,} observed records at the "
        f"{humanize(historical.level)} level. This is not the predictive interval."
    )


def _render_next_action(st: object, response: EstimateResponse) -> None:
    st.markdown("## Next action")
    guidance = response.decision_guidance
    st.markdown(
        f"""
        <div class="rb-callout">
          <h4>{escape(guidance.title)}</h4>
          <p>{escape(guidance.body)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption(f"Governed use tier: {humanize(response.estimate_use_tier.value)}")


def _render_outcome_recording(st: object, response: EstimateResponse) -> None:
    st.markdown("## Outcome recording")
    st.caption(
        "Attach the later invoice or receipt to this request; saving updates "
        "the original row rather than creating a duplicate."
    )
    store = EstimateRequestStore(capture_store_path())
    frame = store.load()
    summary = store.outcome_status_summary()
    cols = st.columns(4)
    cols[0].metric("Requests", summary["total_requests"])
    cols[1].metric("With actuals", summary["requests_with_actuals"])
    cols[2].metric("Awaiting", summary["requests_awaiting_outcomes"])
    cols[3].metric("Completion", f"{100 * float(summary['outcome_completion_rate']):.1f}%")
    with st.expander("Outcome follow-up backlog"):
        backlog = store.outcome_backlog()
        priorities = ["all"] + sorted(
            backlog.get("priority", pd.Series(dtype=str)).dropna().unique().tolist()
        )
        priority_filter = st.selectbox(
            "Queue priority", priorities, key="outcome_queue_priority"
        )
        visible = (
            backlog
            if priority_filter == "all"
            else backlog[backlog["priority"].eq(priority_filter)]
        )
        st.caption(
            "Priority is a transparent rule based on completion gaps, provenance, "
            "interval warning, evidence fallback, linkage, value, and age."
        )
        st.dataframe(visible, width="stretch", hide_index=True)
    request_ids = frame.get("estimate_request_id", pd.Series(dtype=str)).astype(str).tolist()
    default_id = response.estimate_request_id or "request ID unavailable"
    if default_id not in request_ids:
        request_ids.append(default_id)
    selected_id = st.selectbox(
        "Estimate request",
        request_ids,
        index=request_ids.index(default_id),
        key="outcome_request_id",
    )
    st.code(selected_id)
    selected = frame[frame.get("estimate_request_id", pd.Series(dtype=str)).astype(str) == selected_id]
    if not selected.empty:
        row = selected.iloc[0]
        st.caption(
            f"Original immutable prediction: {currency(row.get('estimate_returned'))}; "
            f"model `{row.get('model_version') or 'legacy/unknown'}`."
        )
    decision_status = st.selectbox(
        "Decision status",
        [status.value for status in DecisionStatus],
        format_func=humanize,
        key="decision_status",
    )
    outcome_status = st.selectbox(
        "Outcome status",
        [status.value for status in OutcomeStatus],
        format_func=humanize,
        key="outcome_status",
    )
    actual_amount = st.number_input(
        "Documented outcome amount",
        min_value=0.0,
        value=0.0,
        step=25.0,
        key="actual_amount",
    )
    st.caption(
        "Choose the exact evidence type below. Quotes and approved estimates "
        "remain pre-completion amounts; invoices, receipts, and paid amounts "
        "are treated as final actuals."
    )
    source = st.selectbox(
        "Outcome evidence type",
        [""] + [source.value for source in ActualSource],
        format_func=outcome_source_label,
        key="actual_source",
    )
    receipt_link = st.text_input(
        "Receipt or invoice link (optional)", key="receipt_link"
    )
    source_reference = st.text_input(
        "Outcome source reference (optional)", key="outcome_source_reference"
    )
    project_id = st.text_input("Project ID (optional)", key="outcome_project_id")
    property_id = st.text_input("Property ID (optional)", key="outcome_property_id")
    linked_job_id = st.text_input("Linked job ID (optional)", key="linked_job_id")
    linked_transaction_id = st.text_input(
        "Linked transaction ID (optional)", key="linked_transaction_id"
    )
    correction_reason = st.text_area(
        "Outcome notes or correction reason (optional)", key="correction_reason"
    )
    recorded_by = st.text_input(
        "Recorded by (operator ID, optional)", key="outcome_recorded_by"
    )
    review_status = st.selectbox(
        "Review status",
        [status.value for status in ReviewStatus],
        format_func=humanize,
        key="outcome_review_status",
    )
    with st.expander("Outcome scope details, if confirmed"):
        outcome_quantity = st.number_input(
            "Confirmed quantity", min_value=0.0, value=0.0, key="outcome_quantity"
        ) or None
        outcome_unit = st.selectbox(
            "Confirmed unit",
            [""] + sorted(VALID_SCOPE_UNITS),
            key="outcome_unit",
        ) or None
        outcome_room = st.text_input("Confirmed room", key="outcome_room") or None
        outcome_system = st.text_input(
            "Confirmed building system", key="outcome_building_system"
        ) or None
        outcome_finish = st.selectbox(
            "Confirmed finish tier",
            [""] + sorted(VALID_FINISH_LEVELS),
            key="outcome_finish_quality_tier",
        ) or None
        outcome_action = st.selectbox(
            "Confirmed work action",
            [""] + sorted(VALID_REPAIR_OR_REPLACE),
            key="outcome_work_action",
        ) or None
        outcome_composition = st.selectbox(
            "Confirmed cost composition",
            [""] + [value.value for value in CostComposition],
            key="outcome_cost_composition",
        ) or None
    with st.expander("Work timing, if known"):
        started_known = st.checkbox(
            "Work start date is known", key="outcome_started_known"
        )
        started_date = st.date_input(
            "Work started", value=date.today(), key="outcome_started_date"
        )
        completed_known = st.checkbox(
            "Work completion date is known", key="outcome_completed_known"
        )
        completed_date = st.date_input(
            "Work completed", value=date.today(), key="outcome_completed_date"
        )
        expected_known = st.checkbox(
            "Expected completion date is known", key="outcome_expected_known"
        )
        expected_date = st.date_input(
            "Expected completion",
            value=date.today(),
            key="outcome_expected_date",
        )
    outcome_date = st.date_input(
        "Outcome or evidence date", value=date.today(), key="outcome_date"
    )
    if st.button("Save outcome to this request", key="save_outcome"):
        if outcome_status == OutcomeStatus.completed.value and actual_amount <= 0:
            st.error("A completed outcome needs an actual amount greater than zero.")
            return
        if actual_amount > 0 and not source:
            st.error("Choose explicit provenance for the actual amount.")
            return
        try:
            record_outcome(
                response,
                estimate_request_id=selected_id,
                actual_invoice_amount=actual_amount if actual_amount > 0 else None,
                actual_source=source or None,
                outcome_status=outcome_status,
                decision_status=decision_status,
                receipt_link=receipt_link,
                project_id=project_id,
                property_id=property_id,
                final_outcome_date=outcome_date,
                linked_job_id=linked_job_id,
                linked_transaction_id=linked_transaction_id,
                correction_reason=correction_reason,
                notes=correction_reason,
                outcome_source_reference=source_reference,
                recorded_by=recorded_by,
                review_status=review_status,
                reviewed_at=(
                    datetime.now(timezone.utc)
                    if review_status == ReviewStatus.verified.value
                    else None
                ),
                work_started_at=(
                    datetime.combine(
                        started_date, datetime.min.time(), tzinfo=timezone.utc
                    )
                    if started_known
                    else None
                ),
                work_completed_at=(
                    datetime.combine(
                        completed_date, datetime.min.time(), tzinfo=timezone.utc
                    )
                    if completed_known
                    else None
                ),
                expected_completion_at=(
                    datetime.combine(
                        expected_date, datetime.min.time(), tzinfo=timezone.utc
                    )
                    if expected_known
                    else None
                ),
                quantity=outcome_quantity,
                unit=outcome_unit,
                room=outcome_room,
                building_system=outcome_system,
                finish_quality_tier=outcome_finish,
                work_action=outcome_action,
                cost_composition=outcome_composition,
            )
        except (ValidationError, ValueError, KeyError, FileNotFoundError) as exc:
            st.error(f"Outcome could not be saved: {exc}")
        else:
            st.success("Outcome saved to the original estimate request.")


def load_scope_feedback_frame() -> pd.DataFrame:
    """Read the private request/outcome store without requiring it to exist."""

    return EstimateRequestStore(capture_store_path()).load()


def _scope_geography_adjustment(
    entry: object,
    profile: GeographyPriorProfile,
) -> GeographyAdjustment:
    """Resolve a governed static broad-market prior for one scope."""

    resolution = resolve_scope_geography(entry, profile)
    return GeographyAdjustment(
        multiplier=resolution.multiplier,
        status="static_benchmark_prior",
        profile_id=profile.profile_id,
        profile_name=profile.profile_name,
        geography_level=profile.geography_level,
        state=profile.state,
        metro_area=profile.metro_area,
        source_role=profile.source_role,
        source_reference=f"{profile.source_name} | {profile.source_url}",
        state_multiplier=profile.rebased_state_multiplier,
        metro_labor_index=profile.metro_labor_index,
        labor_share_prior=resolution.labor_share_prior,
    )


def _render_scope_catalog_result(
    st: object,
    estimate: ScopeCatalogEstimate,
    location: str | None,
) -> None:
    st.markdown("## Planning allowance")
    low_high = ""
    if estimate.planning_low is not None and estimate.planning_high is not None:
        low_high = (
            "<div class='rb-range-grid'>"
            f"<div><small>Planning low</small><strong>{currency(estimate.planning_low)}</strong></div>"
            f"<div><small>Planning high</small><strong>{currency(estimate.planning_high)}</strong></div>"
            "</div>"
        )
    st.markdown(
        f"""
        <div class="rb-range-card">
          <small>Scope-catalog estimate</small>
          <h2>{currency(estimate.estimated_total)}</h2>
          <p>{escape(estimate.scope_name)} · {estimate.quantity:g} {escape(estimate.unit)}</p>
          {low_high}
        </div>
        """,
        unsafe_allow_html=True,
    )
    if estimate.planning_low is None:
        st.caption(
            "The source provides a static point for this scope. No validated "
            "predictive interval is available."
        )
    else:
        st.caption(
            f"Range method: {humanize(estimate.interval_method)}. This is a "
            "descriptive planning range, not a calibrated customer quote."
        )

    st.markdown("## Scope definition")
    cols = st.columns(4)
    cols[0].metric("Component", estimate.component)
    cols[1].metric("Work action", humanize(estimate.work_action))
    cols[2].metric("Labor trade", humanize(estimate.labor_trade))
    cols[3].metric("Material", humanize(estimate.material_class))
    st.caption(
        f"Physical scope: {humanize(estimate.physical_scope)} · "
        f"finish tier: {humanize(estimate.finish_tier)} · "
        f"labor/material composition: {humanize(estimate.cost_composition)}."
    )
    if estimate.square_footage_role == "direct_scope_quantity":
        st.info(
            "Square footage is used because this exact scope is priced per "
            "square foot in the source catalog."
        )
    else:
        st.caption(
            "Square footage does not affect this scope. The component and work "
            "action define the estimate."
        )

    st.markdown("## Transparent feedback weight")
    feedback_cols = st.columns(4)
    feedback_cols[0].metric("Static weight", f"{100 * estimate.static_weight:.1f}%")
    feedback_cols[1].metric(
        "Observed weight", f"{100 * estimate.credibility_weight:.1f}%"
    )
    feedback_cols[2].metric(
        "Finalized outcomes", estimate.feedback.finalized_outcomes
    )
    feedback_cols[3].metric("Effective n", f"{estimate.feedback.effective_n:.2f}")
    st.code(
        "observed_weight = n_eff / (n_eff + 25)\n"
        f"observed_weight = {estimate.feedback.effective_n:.3f} / "
        f"({estimate.feedback.effective_n:.3f} + 25) = "
        f"{estimate.credibility_weight:.4f}"
    )
    st.caption(
        "Paid and invoice outcomes receive the strongest evidence weight. "
        "Quotes are supplementary. Manual adjustments receive weight 0.10 "
        "and are capped relative to documented evidence. Only direct outcomes "
        "from this exact scope and broad market can replace static weight."
    )
    if estimate.feedback.pending_anomalies:
        st.warning(
            f"{estimate.feedback.pending_anomalies} unusual feedback record(s) "
            "are excluded until a person verifies or rejects them."
        )

    st.markdown("## Geography")
    st.write(
        f"Broad market: {estimate.geography_profile_name} · ZIP: "
        f"{location or 'not supplied'} · static factor: "
        f"{estimate.geography_multiplier:.3f} · "
        f"status: {humanize(estimate.geography_status)}"
    )
    st.caption(
        "State benchmark costs and, in tracked Florida metros, a damped labor "
        "index set the initial static price. ZIPs inside the same broad market "
        "receive no separate price adjustment. This is a benchmark prior, not "
        "observed RealBooks accuracy."
    )
    geography_cols = st.columns(3)
    geography_cols[0].metric(
        "Base catalog total",
        currency(estimate.base_static_total),
    )
    geography_cols[1].metric(
        "Geographic static total",
        currency(estimate.static_total),
    )
    geography_cols[2].metric(
        "Static geography factor",
        f"{estimate.geography_multiplier:.3f}",
    )

    st.markdown("## Historical RealBooks aggregate")
    if estimate.realbooks_proxy is None:
        st.caption(
            "The local RealBooks aggregate product is unavailable in this "
            "checkout. It can be regenerated from the governed canonical table."
        )
    else:
        proxy = estimate.realbooks_proxy
        proxy_cols = st.columns(4)
        proxy_cols[0].metric("Historical rows", proxy.row_count)
        proxy_cols[1].metric("Historical total", currency(proxy.total_amount))
        proxy_cols[2].metric("Historical median", currency(proxy.median_amount))
        proxy_cols[3].metric("Properties", proxy.property_count)
        st.caption(
            f"Mapped through {humanize(proxy.source_service_category or '')} / "
            f"{humanize(proxy.source_sub_category or '')} at "
            f"{humanize(proxy.match_level)} level. One historical proxy is "
            f"shared by {proxy.shared_scope_count} catalog scope(s). These older "
            "rows predate scope_id, so their dynamic weight is fixed at 0%."
        )

    st.markdown("## Synthetic scope scenarios")
    if estimate.synthetic_scenario is None:
        st.caption(
            "No matching scope-and-market synthetic scenario aggregate is available."
        )
    else:
        synthetic = estimate.synthetic_scenario
        synthetic_cols = st.columns(4)
        synthetic_cols[0].metric("Scenario rows", synthetic.row_count)
        synthetic_cols[1].metric("Scenario total", currency(synthetic.total_amount))
        synthetic_cols[2].metric(
            "Scenario unit median",
            currency(synthetic.median_amount),
        )
        synthetic_cols[3].metric(
            "Scenario P10–P90",
            f"{currency(synthetic.p10_amount)} – {currency(synthetic.p90_amount)}",
        )
        st.caption(
            "These rows use the exact new scope, quantity, unit, work-action, "
            "component, material, labor, and broad-geography contract. They are "
            "research scenarios—not RealBooks outcomes—and their dynamic weight "
            "is fixed at 0%. Unit summaries are normalized to each scope's "
            "catalog pricing basis."
        )

    st.markdown("## Next action")
    st.markdown(
        """
        <div class="rb-callout">
          <h4>Use this as an internal planning allowance</h4>
          <p>Confirm the scope and obtain a written quote before committing funds. Record the finalized invoice or paid amount against this request so observed evidence can gradually earn weight.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    for reason in estimate.manual_review_reasons:
        st.caption(f"• {reason}")
    with st.expander("Versions and source lineage"):
        st.json(
            {
                "catalog_version": estimate.catalog_version,
                "estimator_version": estimate.estimator_version,
                "feedback_policy_version": estimate.feedback_policy_version,
                "anomaly_policy_version": estimate.anomaly_policy_version,
                "geography_policy_version": estimate.geography_policy_version,
                "geography_profile_id": estimate.geography_profile_id,
                "geography_source_role": estimate.geography_source_role,
                "geography_source_reference": estimate.geography_source_reference,
                "source_role": estimate.source_role,
                "source_name": estimate.source_name,
                "source_sheet": estimate.source_sheet,
                "source_cell": estimate.source_cell,
                "source_snapshot_sha256": estimate.source_snapshot_sha256,
            }
        )


def _render_scope_catalog_outcome_recording(
    st: object,
    estimate: ScopeCatalogEstimate,
    *,
    default_project_id: str | None,
    default_property_id: str | None,
) -> None:
    st.markdown("## Record feedback")
    st.caption(
        "Save later evidence to this exact request. Finalized costs, quotes, "
        "and manual adjustments retain different weights."
    )
    if not estimate.estimate_request_id:
        st.warning("This result has no captured request ID.")
        return
    st.code(estimate.estimate_request_id)
    evidence_options = {
        "Final paid amount": ActualSource.final_paid_amount.value,
        "Invoice": ActualSource.invoice.value,
        "Receipt": ActualSource.receipt.value,
        "Contractor quote": ActualSource.contractor_quote.value,
        "Approved estimate": ActualSource.approved_estimate.value,
        "User-entered actual": ActualSource.user_entered_actual.value,
        "Manual adjustment (low weight)": "manual_adjustment",
    }
    evidence_label = st.selectbox(
        "Evidence type",
        list(evidence_options),
        key="catalog_outcome_evidence_type",
    )
    amount = st.number_input(
        "Amount",
        min_value=0.0,
        value=0.0,
        step=25.0,
        key="catalog_outcome_amount",
    )
    project_id = st.text_input(
        "Stable project ID",
        value=default_project_id or "",
        key="catalog_outcome_project_id",
    )
    property_id = st.text_input(
        "Stable property ID",
        value=default_property_id or "",
        key="catalog_outcome_property_id",
    )
    review_status = st.selectbox(
        "Review status",
        [status.value for status in ReviewStatus],
        format_func=humanize,
        key="catalog_outcome_review_status",
    )
    notes = st.text_area(
        "Evidence notes or source reference",
        key="catalog_outcome_notes",
    )
    if st.button(
        "Save feedback to this request",
        type="primary",
        key="catalog_save_outcome",
    ):
        if amount <= 0:
            st.error("Enter an amount greater than zero.")
            return
        evidence = evidence_options[evidence_label]
        reviewed_at = (
            datetime.now(timezone.utc)
            if review_status == ReviewStatus.verified.value
            else None
        )
        common = {
            "estimate_request_id": estimate.estimate_request_id,
            "project_id": project_id or None,
            "property_id": property_id or None,
            "review_status": review_status,
            "reviewed_at": reviewed_at,
            "correction_reason": notes or None,
            "outcome_source_reference": notes or None,
            "quantity": estimate.quantity,
            "unit": estimate.unit,
            "work_action": estimate.work_action,
            "cost_composition": estimate.cost_composition,
        }
        try:
            if evidence == "manual_adjustment":
                update = EstimateOutcomeUpdate(
                    human_override=amount,
                    **common,
                )
            else:
                update = EstimateOutcomeUpdate(
                    actual_amount=amount,
                    actual_source=evidence,
                    final_outcome_date=date.today(),
                    **common,
                )
            EstimateRequestStore(capture_store_path()).update_outcome(update)
        except (ValidationError, ValueError, KeyError, FileNotFoundError) as exc:
            st.error(f"Feedback could not be saved: {exc}")
        else:
            st.success(
                "Feedback saved. Any unusual value remains excluded until verified."
            )


def _render_scope_catalog_review_queue(st: object, catalog: object) -> None:
    frame = load_scope_feedback_frame()
    queue = build_scope_review_queue(frame, catalog)
    with st.expander(
        f"Anomaly review queue ({len(queue)})",
        expanded=not queue.empty,
    ):
        st.caption(
            "Flags use a transparent static-price ratio and robust within-scope "
            "peer check. Flagged values have zero influence until reviewed."
        )
        if queue.empty:
            st.success("No pending unusual feedback records.")
            return
        st.dataframe(queue, width="stretch", hide_index=True)
        selected_id = st.selectbox(
            "Request to review",
            queue["estimate_request_id"].astype(str).tolist(),
            key="catalog_review_request_id",
        )
        decision = st.selectbox(
            "Review decision",
            [ReviewStatus.verified.value, ReviewStatus.rejected.value],
            format_func=humanize,
            key="catalog_review_decision",
        )
        project_id = st.text_input(
            "Confirmed project ID (optional)",
            key="catalog_review_project_id",
        )
        property_id = st.text_input(
            "Confirmed property ID (optional)",
            key="catalog_review_property_id",
        )
        reason = st.text_area(
            "Review rationale",
            key="catalog_review_reason",
        )
        if st.button("Apply human review", key="catalog_apply_review"):
            if not reason.strip():
                st.error("Document the review rationale.")
                return
            selected_reasons = queue.loc[
                queue["estimate_request_id"].astype(str).eq(selected_id),
                "review_reasons",
            ].astype(str)
            linkage_required = selected_reasons.str.contains(
                "missing_stable_property_or_project_linkage", regex=False
            ).any()
            if linkage_required and not (project_id or property_id):
                st.error(
                    "Add a confirmed project or property ID before verifying "
                    "this record."
                )
                return
            try:
                EstimateRequestStore(capture_store_path()).update_outcome(
                    EstimateOutcomeUpdate(
                        estimate_request_id=selected_id,
                        review_status=decision,
                        reviewed_at=datetime.now(timezone.utc),
                        project_id=project_id or None,
                        property_id=property_id or None,
                        correction_reason=reason,
                    )
                )
            except (ValidationError, ValueError, KeyError, FileNotFoundError) as exc:
                st.error(f"Review could not be saved: {exc}")
            else:
                st.success("Human review recorded in the outcome-update ledger.")


def _render_scope_catalog_planner(st: object) -> None:
    catalog = load_scope_catalog()
    geography_profiles = load_geography_profiles()
    st.caption(
        "Predefined scopes lead. A broad-market benchmark sets the initial "
        "static price; direct finalized outcomes can gradually replace that "
        "static weight. Synthetic and historical proxy rows remain display-only."
    )
    with st.container(border=True):
        st.markdown("### 1. Choose the predefined scope")
        category = st.selectbox(
            "Scope category",
            catalog.categories(),
            key="catalog_category",
        )
        scopes = catalog.scopes_for_category(category)
        scope_by_label = {
            f"{entry.scope_name} · {currency(entry.static_unit_cost)}"
            + (
                f" per {entry.basis_quantity:g} {entry.unit}"
                if entry.basis_quantity != 1 or entry.unit != "job"
                else ""
            ): entry
            for entry in scopes
        }
        scope_label = st.selectbox(
            "Component and action",
            list(scope_by_label),
            key="catalog_scope",
        )
        entry = scope_by_label[scope_label]
        st.caption(
            f"{humanize(entry.work_action)} · {humanize(entry.labor_trade)} · "
            f"{humanize(entry.material_class)} · {humanize(entry.physical_scope)}"
        )

        st.markdown("### 2. Enter the scope quantity")
        quantity = st.number_input(
            f"Quantity ({entry.unit})",
            min_value=0.01,
            value=1.0,
            step=100.0 if entry.unit == "sqft" else 1.0,
            key="catalog_quantity",
        )
        if entry.unit != "sqft":
            st.caption(
                "Whole-property square footage is intentionally not used for this scope."
            )

        st.markdown("### 3. Choose the initial broad market")
        state_profiles = sorted(
            (
                profile
                for profile in geography_profiles.values()
                if profile.geography_level == "state"
            ),
            key=lambda profile: profile.state,
        )
        state_codes = [profile.state for profile in state_profiles]
        selected_state = st.selectbox(
            "State benchmark",
            state_codes,
            index=state_codes.index("FL"),
            key="catalog_state",
        )
        market_profiles = [
            geography_profiles[f"state:{selected_state}"]
        ] + sorted(
            (
                profile
                for profile in geography_profiles.values()
                if profile.geography_level == "metro"
                and profile.state == selected_state
            ),
            key=lambda profile: profile.profile_name,
        )
        default_profile_id = (
            "metro:FL:north-port-sarasota-bradenton"
            if selected_state == "FL"
            else f"state:{selected_state}"
        )
        profile_ids = [profile.profile_id for profile in market_profiles]
        selected_profile_id = st.selectbox(
            "Broad market",
            profile_ids,
            index=(
                profile_ids.index(default_profile_id)
                if default_profile_id in profile_ids
                else 0
            ),
            format_func=lambda profile_id: geography_profiles[
                profile_id
            ].profile_name,
            key="catalog_market",
        )
        profile = geography_profiles[selected_profile_id]
        geography = _scope_geography_adjustment(entry, profile)
        st.caption(
            f"Initial factor for this scope: {geography.multiplier:.3f}. "
            "This uses a static public benchmark; it is not a ZIP-level model."
        )

        st.markdown("### 4. Add linkage and diagnostic ZIP")
        location = st.text_input(
            "Property ZIP (diagnostic only)",
            max_chars=5,
            placeholder="e.g., 34293",
            key="catalog_location",
        )
        with st.expander("Stable identifiers for the feedback loop"):
            project_id = st.text_input(
                "Project ID",
                key="catalog_project_id",
            ) or None
            property_id = st.text_input(
                "Property ID",
                key="catalog_property_id",
            ) or None
            st.caption(
                "At least one stable project or property ID is required before "
                "a finalized outcome can influence estimates."
            )
        submitted = st.button(
            "Calculate scope allowance",
            type="primary",
            width="stretch",
            key="catalog_calculate",
        )

    input_signature = {
        "scope_id": entry.scope_id,
        "quantity": quantity,
        "unit": entry.unit,
        "location": location,
        "project_id": project_id,
        "property_id": property_id,
        "geography_profile_id": profile.profile_id,
    }
    if submitted:
        try:
            request = ScopeEstimateRequest(
                scope_id=entry.scope_id,
                quantity=quantity,
                unit=entry.unit,
                location=location or None,
                project_id=project_id,
                property_id=property_id,
                geography=geography,
            )
            estimate = estimate_scope_cost(
                request,
                catalog,
                load_scope_feedback_frame(),
                realbooks_aggregates=load_scope_aggregate_frame(
                    DEFAULT_REALBOOKS_AGGREGATES_PATH
                ),
                synthetic_aggregates=load_scope_aggregate_frame(
                    DEFAULT_SYNTHETIC_AGGREGATES_PATH
                ),
            )
            record = build_scope_catalog_request_record(request, estimate)
            EstimateRequestStore(capture_store_path()).append(record)
            estimate = estimate.model_copy(
                update={"estimate_request_id": record.estimate_request_id}
            )
        except (ValidationError, ValueError, KeyError, FileNotFoundError) as exc:
            st.error(f"Check the scope and try again. {exc}")
        else:
            st.session_state["catalog_last_result"] = estimate.model_dump(mode="json")
            st.session_state["catalog_last_input_signature"] = input_signature
            st.session_state["catalog_last_project_id"] = project_id
            st.session_state["catalog_last_property_id"] = property_id

    saved = st.session_state.get("catalog_last_result")
    if not saved:
        st.caption(
            "The workbook price is a static prior. It does not become observed "
            "truth until finalized operational outcomes are linked and reviewed."
        )
        _render_scope_catalog_review_queue(st, catalog)
        return
    if st.session_state.get("catalog_last_input_signature") != input_signature:
        st.info("Inputs changed. Calculate again before using this result.")
        return

    estimate = ScopeCatalogEstimate.model_validate(saved)
    _render_scope_catalog_result(st, estimate, location)
    st.divider()
    _render_scope_catalog_outcome_recording(
        st,
        estimate,
        default_project_id=st.session_state.get("catalog_last_project_id"),
        default_property_id=st.session_state.get("catalog_last_property_id"),
    )
    st.divider()
    _render_scope_catalog_review_queue(st, catalog)


def main() -> None:  # pragma: no cover - Streamlit shell over tested helpers
    import streamlit as st

    st.set_page_config(
        page_title="RealBooks Planning Estimator",
        page_icon="🏠",
        layout="centered",
        initial_sidebar_state="collapsed",
    )
    st.markdown(APP_CSS, unsafe_allow_html=True)
    st.markdown(
        """
        <div class="rb-hero">
          <small>RealBooks internal planning prototype</small>
          <h1>Plan with evidence, not false precision.</h1>
          <p>This is not a customer-facing quote engine. It routes each request to the correct economic grain and explains when a written quote or manual review is required.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    planning_mode = st.radio(
        "Planning mode",
        PLANNING_MODES,
        horizontal=True,
        key="planning_mode",
        help=(
            "The predefined scope catalog implements the current meeting "
            "direction. The observed billing pilot remains frozen for comparison."
        ),
    )
    if planning_mode == PLANNING_MODES[0]:
        _render_scope_catalog_planner(st)
        return

    transactions = load_transactions()
    job_table = load_job_table()
    if transactions is None or job_table is None:
        st.error(DATA_SETUP_HINT)
        return

    with st.container(border=True):
        st.markdown("### 1. Choose what one number should represent")
        grain_label = st.selectbox(
            "Estimate grain",
            list(GRAIN_LABELS.values()),
            key="estimate_grain",
        )
        grain = EstimateGrain(
            next(value for value, label in GRAIN_LABELS.items() if label == grain_label)
        )

        st.markdown("### 2. Choose the work")
        categories = categories_for_grain(transactions, job_table, grain)
        category_by_label = {humanize(value): value for value in categories}
        category_label = st.selectbox(
            "Work category",
            list(category_by_label),
            key=f"service_category_{grain.value}",
        )
        service_category = category_by_label[category_label]
        sub_category: str | None = None
        if grain == EstimateGrain.individual_expense:
            sub_values = [""] + sub_categories_for(transactions, service_category)
            sub_by_label = {humanize(value): value for value in sub_values}
            sub_label = st.selectbox(
                "Specific line item",
                list(sub_by_label),
                key="sub_category",
            )
            sub_category = sub_by_label[sub_label] or None

        with st.expander("Optional job context"):
            st.caption(
                "These fields are being collected for scope interpretation and future "
                "model improvement. They may not change the current estimate because "
                "the present estimator uses only category and subcategory."
            )
            room_or_job_type = st.text_input("Room", key="room") or None
            building_system = st.text_input(
                "Building system", key="building_system"
            ) or None
            finish_label = st.selectbox(
                "Finish level", ["Not specified", "Basic", "Standard", "Premium"]
            )
            finish_tier = None if finish_label == "Not specified" else finish_label.lower()
            quantity = st.number_input(
                "Quantity", min_value=0.0, value=0.0, step=1.0
            ) or None
            unit_label = st.selectbox(
                "Unit",
                [
                    "Not specified",
                    "each",
                    "sqft",
                    "linear_ft",
                    "cubic_yard",
                    "room",
                    "fixture",
                    "opening",
                    "appliance",
                    "hour",
                    "day",
                    "job",
                    "not_applicable",
                ],
            )
            unit = None if unit_label == "Not specified" else unit_label
            property_label = st.selectbox(
                "Property type", ["Not specified", "Single family", "Condo", "Multifamily"]
            )
            property_type = None if property_label == "Not specified" else property_label.lower().replace(" ", "_")
            purchase_label = st.selectbox(
                "Purchase channel (capture only)",
                list(PURCHASE_CHANNEL_OPTIONS),
                help="This field did not improve the vendor holdout and does not change today's estimate.",
            )
            work_action_label = st.selectbox(
                "Repair or replacement",
                [
                    "Not specified",
                    "repair",
                    "partial_replacement",
                    "full_replacement",
                    "new_installation",
                    "inspection_or_diagnostic",
                    "maintenance",
                    "unknown",
                    "not_applicable",
                ],
                key="work_action",
            )
            work_action = (
                None if work_action_label == "Not specified" else work_action_label
            )
            composition_label = st.selectbox(
                "Cost composition",
                [
                    "Not specified",
                    "material_only",
                    "labor_only",
                    "labor_and_material",
                    "subcontracted_full_scope",
                    "other",
                    "unknown",
                    "not_applicable",
                ],
                format_func=humanize,
                key="cost_composition",
            )
            cost_composition = (
                None if composition_label == "Not specified" else composition_label
            )
            project_id = st.text_input(
                "Stable project ID (optional)", key="request_project_id"
            ) or None
            property_id = st.text_input(
                "Stable property ID (optional)", key="request_property_id"
            ) or None
        purchase_channel = PURCHASE_CHANNEL_OPTIONS[purchase_label]

        st.markdown("### 3. Add the property ZIP")
        st.caption("Geography is tested as fallback evidence, not assumed to add value.")
        location = st.text_input(
            "Property ZIP code",
            max_chars=5,
            placeholder="e.g., 34293",
            key="location",
        )
        submitted = st.button(
            "Calculate planning range",
            type="primary",
            width="stretch",
            key="calculate_estimate",
        )

    current_input_signature = {
        "estimate_grain": grain.value,
        "service_category": service_category,
        "sub_category": sub_category,
        "room_or_job_type": room_or_job_type,
        "building_system": building_system,
        "finish_tier": finish_tier,
        "quantity": quantity,
        "unit": unit,
        "property_type": property_type,
        "work_action": work_action,
        "cost_composition": cost_composition,
        "project_id": project_id,
        "property_id": property_id,
        "purchase_channel": purchase_channel,
        "location": location,
    }

    if submitted:
        try:
            response = run_estimate(
                transactions,
                service_category=service_category,
                sub_category=sub_category,
                room_or_job_type=room_or_job_type,
                room=room_or_job_type,
                building_system=building_system,
                finish_tier=finish_tier,
                quantity=quantity,
                unit=unit,
                property_type=property_type,
                finish_quality_tier=finish_tier,
                work_action=work_action,
                cost_composition=cost_composition,
                project_id=project_id,
                property_id=property_id,
                purchase_channel=purchase_channel,
                location=location,
                estimate_grain=grain,
                job_table=job_table,
                data_snapshot_date=load_data_snapshot_date(),
                positive_billing_estimator=load_positive_billing_estimator(
                    transactions,
                    data_snapshot_date=load_data_snapshot_date(),
                ),
            )
        except (ValidationError, ValueError) as exc:
            st.error(f"Check the request and try again. {exc}")
        else:
            st.session_state["last_result"] = response.model_dump(mode="json")
            st.session_state["last_scope_label"] = humanize(
                sub_category or service_category
            )
            st.session_state["last_location"] = location
            st.session_state["last_input_signature"] = current_input_signature

    saved_result = st.session_state.get("last_result")
    if not saved_result:
        st.caption(
            "Observed RealBooks history drives estimates. External and synthetic "
            "data remain benchmark priors unless validation promotes them."
        )
        return
    if st.session_state.get("last_input_signature") != current_input_signature:
        st.info("Inputs changed. Calculate again before using or recording this result.")
        return

    response = EstimateResponse.model_validate(saved_result)
    scope_label = str(st.session_state.get("last_scope_label", "Selected work"))
    result_location = str(st.session_state.get("last_location", location))
    _render_scope(st, response)
    st.divider()
    _render_planning_range(st, response, scope_label, result_location)
    st.divider()
    _render_evidence(st, response)
    st.divider()
    _render_validation(st)
    st.divider()
    _render_geography(st, response)
    st.divider()
    _render_historical_range(st, response)
    st.divider()
    _render_next_action(st, response)
    st.divider()
    _render_outcome_recording(st, response)


if __name__ == "__main__":  # pragma: no cover
    main()
