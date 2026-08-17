"""RealBooks scope-based rehab calculator with a separated legacy pilot.

The default view builds one property allowance from controlled scopes,
quantities, units, and the governed nationwide geography resolver. The legacy
comparison view retains the serialized positive-billing estimator and frozen
pilot through ``serving.serve_and_capture``. This is an internal planning tool,
not a contractor quote or deployment-approved production calculator.

Run: ``streamlit run app/demo_streamlit_app.py``
"""

from __future__ import annotations

import hashlib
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
from realbooks_cost_model.pricing.construction_taxonomy import (  # noqa: E402
    construction_family_for,
    construction_subcategory_for,
    geography_construction_rule,
    job_type_for,
)
from realbooks_cost_model.pricing.property_estimator import (  # noqa: E402
    EstimateMode,
    InspectionCompleteness,
    PhotoReference,
    PropertyComparison,
    PropertyEstimate,
    PropertyEstimateInput,
    PropertyEstimateStore,
    QuickEstimateAnswers,
    ScopeLineInput,
    ScopeAmountComparison,
    UnderwritingInput,
    build_quick_scope_basket,
    calculate_property_estimate,
    calculate_underwriting,
    duplicate_scope,
    property_estimate_csv,
    property_version_contract,
    remove_scope,
    suggest_contingency,
)
from realbooks_cost_model.pricing.market_benchmarks import (  # noqa: E402
    load_national_relative_state_indices,
)
from realbooks_cost_model.pricing.regional_adjustment import (  # noqa: E402
    resolve_geographic_adjustment,
)
from realbooks_cost_model.pricing.kitchen_scope_review import (  # noqa: E402
    build_kitchen_scope_discrepancy_report,
)
from realbooks_cost_model.pricing.property_exports import (  # noqa: E402
    write_property_estimate_pdf,
)
from realbooks_cost_model.governance.median_artifact import (  # noqa: E402
    load_verified_median_artifact,
)
from realbooks_cost_model.evaluation.property_operations import (  # noqa: E402
    DEFAULT_OPERATIONAL_STORE,
    ApprovedContractRecord,
    BidAmountBasis,
    BidCostCoverage,
    BidMappingStatus,
    ChangeOrderRecord,
    CompletionStatus,
    ContractorBidRecord,
    FinalPaidEvidenceSource,
    FinalOutcomeRecord,
    FinalScopeOutcome,
    NormalizedBidLine,
    OperationalLearningStore,
    ProspectiveEstimateRecord,
    ScopeAlignmentStatus,
    ScopeReconciliation,
    UserAdjustedBudgetRecord,
    VarianceCause,
    eligible_gate_counts,
    estimate_maturity,
    operational_gates,
    prospective_property_scorecard,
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
CONSTRUCTION_MEDIANS_PATH = (
    PROJECT_ROOT / "outputs/scope_pricing/construction_price_medians.csv"
)
CONSTRUCTION_MEDIANS_MANIFEST_PATH = (
    PROJECT_ROOT / "outputs/scope_pricing/construction_price_medians.manifest.json"
)
DEFAULT_PROPERTY_STORE_PATH = (
    PROJECT_ROOT / "outputs/property_estimates/property_estimates.sqlite"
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
PLANNING_MODE_LABELS = {
    PLANNING_MODES[0]: "Rehab calculator",
    PLANNING_MODES[1]: "Legacy observed-data comparison",
}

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
    :root { --ink:#182622; --muted:#63716c; --line:#dce5e1; --green:#167454; --soft:#eef7f2; }
    .stApp { background:#fbfcfb; color:var(--ink); }
    .block-container { max-width:1040px; padding-top:1.7rem; padding-bottom:4rem; }
    header[data-testid="stHeader"] { background:transparent; }
    #MainMenu, footer { visibility:hidden; }
    .rb-hero { padding:.3rem 0 1.1rem; }
    .rb-hero small { color:var(--green); font-weight:800; letter-spacing:.1em; text-transform:uppercase; }
    .rb-hero h1 { font-size:clamp(2.2rem,6vw,3.6rem); line-height:1.04; letter-spacing:-.045em; margin:.5rem 0; }
    .rb-hero p, .rb-muted { color:var(--muted); line-height:1.55; max-width:760px; }
    .rb-step { color:var(--green); font-size:.82rem; font-weight:800; letter-spacing:.09em; text-transform:uppercase; margin-top:.35rem; }
    [data-testid="stWidgetLabel"], [data-testid="stWidgetLabel"] p,
    [data-testid="stRadio"] label p { color:var(--ink)!important; }
    [data-testid="stVerticalBlockBorderWrapper"] { background:white; border-color:var(--line)!important; border-radius:14px; }
    .rb-range-card { background:var(--ink); color:white; border-radius:20px; padding:1.6rem 1.8rem; }
    .rb-range-card * { color:white; }
    .rb-range-card small { color:#b8d2c8; font-weight:750; text-transform:uppercase; letter-spacing:.08em; }
    .rb-range-card h2 { font-size:clamp(2.3rem,7vw,4rem); margin:.5rem 0 .2rem; }
    .rb-range-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:1rem; margin-top:1.2rem; }
    .rb-range-grid div { border-top:1px solid rgba(255,255,255,.2); padding-top:.7rem; }
    .rb-callout { padding:1rem 1.1rem; border-left:5px solid var(--green); background:var(--soft); border-radius:10px; }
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


def load_construction_medians() -> pd.DataFrame | None:
    """Load only a content-verified artifact; otherwise use explicit fallback."""

    try:
        return load_verified_median_artifact(
            CONSTRUCTION_MEDIANS_PATH, CONSTRUCTION_MEDIANS_MANIFEST_PATH
        )
    except (OSError, ValueError):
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


def markdown_currency(value: float | None) -> str:
    """Escape the dollar sign so Streamlit does not parse currency as math."""

    return currency(value).replace("$", r"\$")


def _parse_operational_event_time(raw_value: str, *, field_name: str) -> datetime:
    """Parse an auditable event time and reject timestamps without an offset."""

    value = raw_value.strip()
    if not value:
        raise ValueError(
            f"{field_name} is required; enter ISO 8601 with a UTC offset"
        )
    if value.endswith(("Z", "z")):
        value = f"{value[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            f"{field_name} must be ISO 8601, for example "
            "2026-08-13T14:30:00-04:00"
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field_name} must include a UTC offset")
    return parsed


def _scope_formula_caption(line: object) -> str:
    """Render a pricing formula without inventing missing legacy basis data."""

    basis_quantity = getattr(line, "basis_quantity", None)
    basis = (
        f"basis {float(basis_quantity):g}"
        if basis_quantity is not None
        else "basis unavailable (legacy snapshot)"
    )
    return (
        f"median {currency(float(getattr(line, 'normalized_median_unit_cost')))} x "
        f"quantity {float(getattr(line, 'quantity')):g} / {basis} "
        f"x construction {float(getattr(line, 'construction_factor')):g} x "
        f"finish {float(getattr(line, 'finish_factor')):g} x geography "
        f"{float(getattr(line, 'applicable_region_factor')):g} = "
        f"{currency(float(getattr(line, 'resolved_median_allowance')))}"
    )


def _normalized_bid_line_from_explicit_input(
    *,
    included: bool,
    original_description: str,
    amount: float,
    amount_basis: str,
    candidate_scope_id: str,
    quantity: float,
    unit: str,
    cost_coverage: str,
    inclusions_text: str,
    exclusions_text: str,
    tax_amount: float,
    markup_amount: float,
    permit_amount: float,
    mapping_confidence: float,
    mapping_status: str,
    mapping_reviewed: bool,
) -> NormalizedBidLine | None:
    """Build one bid line only from user-entered facts and an explicit mapping review."""

    if not included:
        return None
    description = original_description.strip()
    if not description:
        raise ValueError("each included bid line requires its original description")
    status = BidMappingStatus(mapping_status)
    quantity_value = float(quantity) if float(quantity) > 0 else None
    unit_value = unit.strip() or None
    if (quantity_value is None) != (unit_value is None):
        raise ValueError(
            f"bid line {description!r} requires quantity and unit together"
        )
    if status == BidMappingStatus.mapped and not mapping_reviewed:
        raise ValueError(
            f"mapped bid line {description!r} requires explicit mapping review"
        )
    if status == BidMappingStatus.mapped and mapping_confidence <= 0:
        raise ValueError(
            f"mapped bid line {description!r} requires an entered confidence"
        )
    if not amount_basis:
        raise ValueError(f"bid line {description!r} requires an amount basis")
    return NormalizedBidLine(
        original_description=description,
        amount=amount,
        amount_basis=BidAmountBasis(amount_basis),
        normalized_scope_id=(
            candidate_scope_id if status == BidMappingStatus.mapped else None
        ),
        quantity=quantity_value,
        unit=unit_value,
        labor_material_inclusion=BidCostCoverage(cost_coverage),
        inclusions=[
            item.strip() for item in inclusions_text.split(";") if item.strip()
        ],
        exclusions=[
            item.strip() for item in exclusions_text.split(";") if item.strip()
        ],
        tax_amount=tax_amount or None,
        markup_amount=markup_amount or None,
        permit_amount=permit_amount or None,
        mapping_confidence=mapping_confidence,
        mapping_status=status,
    )


def _approved_nonpricing_change_order_ids(
    changes: list[ChangeOrderRecord],
) -> list[str]:
    """Conservatively exclude all approved changes not proven pricing-only."""

    return [
        item.change_order_id
        for item in changes
        if item.approved and item.cause != VarianceCause.pricing_error
    ]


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
    st.write(
        f"Construction: **{humanize(estimate.construction_subcategory)}** · "
        f"job type: **{humanize(estimate.job_type)}** · "
        f"family: **{humanize(estimate.construction_family)}**"
    )
    if estimate.starting_price_summary is not None:
        summary = estimate.starting_price_summary
        median_cols = st.columns(4)
        median_cols[0].metric("Starting median", currency(summary.median_unit_cost))
        median_cols[1].metric("Usable rows", summary.observation_count)
        median_cols[2].metric("P10-P90", f"{currency(summary.p10_unit_cost)}–{currency(summary.p90_unit_cost)}")
        median_cols[3].metric(
            "Mapping confidence", f"{100 * summary.mapping_confidence_mean:.0f}%"
        )
        st.caption(
            f"Fallback: {humanize(summary.fallback_level)} · source composition: "
            + ", ".join(
                f"{humanize(role)}={count}"
                for role, count in sorted(summary.source_composition.items())
            )
        )
    else:
        st.caption("No usable aggregate median was available; catalog price fallback used.")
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


def property_store_path() -> Path:
    """Return the private local property-estimate database path."""

    configured = os.getenv("REALBOOKS_PROPERTY_ESTIMATE_STORE")
    return Path(configured) if configured else DEFAULT_PROPERTY_STORE_PATH


def operational_store_path() -> Path:
    """Keep demos and live operational evidence in explicitly separate stores."""

    configured = os.getenv("REALBOOKS_OPERATIONAL_LEARNING_STORE")
    return Path(configured) if configured else DEFAULT_OPERATIONAL_STORE


def _basket_from_state(st: object) -> list[ScopeLineInput]:
    raw = st.session_state.setdefault("property_scope_basket", [])
    return [ScopeLineInput.model_validate(item) for item in raw]


def _save_basket_state(st: object, lines: list[ScopeLineInput]) -> None:
    st.session_state["property_scope_basket"] = [
        line.model_dump(mode="json") for line in lines
    ]


def _render_quick_basket_builder(st: object) -> None:
    st.markdown('<div class="rb-step">Step 2</div>', unsafe_allow_html=True)
    st.markdown("## Choose the work")
    st.caption(
        "Select only the work this property needs. Approximate quantities are "
        "fine for a first pass; every scope stays visible and editable."
    )
    cols = st.columns(2)
    kitchen = cols[0].selectbox(
        "Kitchen", ["none", "full_replacement"],
        format_func=lambda value: (
            "No kitchen work" if value == "none" else "Full kitchen replacement"
        ),
        key="quick_kitchen",
    )
    bathrooms = cols[1].number_input(
        "Bathrooms to remodel", min_value=0, max_value=20, value=0,
        step=1, key="quick_bathrooms",
    )
    bathroom_action = cols[1].selectbox(
        "Bathroom scope",
        ["fixtures_only", "full_replacement"],
        format_func=lambda value: (
            "Vanity, toilet, mirror & light only"
            if value == "fixtures_only"
            else "Full bathroom replacement"
        ),
        key="quick_bathroom_action",
    )
    flooring_type = cols[0].selectbox(
        "Flooring type", [None, "lvp", "laminate", "carpet", "sheet_vinyl", "hardwood_refinish"],
        format_func=lambda value: (
            "No flooring work" if value is None else humanize(value)
        ),
        key="quick_flooring_type",
    )
    flooring_quantity = cols[1].number_input(
        "Flooring area (sq ft)", min_value=0.0, value=0.0,
        step=100.0, key="quick_flooring_quantity",
    )
    paint_quantity = cols[0].number_input(
        "Interior paint area (sq ft)", min_value=0.0, value=0.0,
        step=100.0, key="quick_paint_quantity",
    )
    roof = cols[1].selectbox(
        "Roof", ["none", "replace"],
        format_func=lambda value: "No roof work" if value == "none" else "Replace roof",
        key="quick_roof",
    )
    roof_quantity = cols[1].number_input(
        "Roof area (sq ft)", min_value=0.0, value=0.0, step=100.0,
        key="quick_roof_quantity", disabled=roof != "replace",
    )
    hvac = cols[0].selectbox(
        "HVAC", ["none", "replace"],
        format_func=lambda value: "No HVAC work" if value == "none" else "Replace HVAC",
        key="quick_hvac",
    )
    plumbing = cols[1].selectbox(
        "Plumbing", ["none", "stack_replacement"],
        format_func=lambda value: (
            "No plumbing work" if value == "none" else "Replace plumbing stack"
        ),
        key="quick_plumbing",
    )
    electrical = cols[0].selectbox(
        "Electrical", ["none", "panel"],
        format_func=lambda value: (
            "No electrical work" if value == "none" else "Replace electrical panel"
        ),
        key="quick_electrical",
    )
    if st.button(
        "Build scope list", type="primary", width="stretch",
        key="quick_generate_basket",
    ):
        _save_basket_state(
            st,
            build_quick_scope_basket(
                QuickEstimateAnswers(
                    kitchen_action=kitchen,
                    bathrooms_to_remodel=int(bathrooms),
                    bathroom_action=bathroom_action,
                    flooring_type=flooring_type,
                    flooring_quantity=float(flooring_quantity),
                    paint_quantity=float(paint_quantity),
                    roof_action=roof,
                    roof_quantity=float(roof_quantity),
                    hvac_action=hvac,
                    plumbing_action=plumbing,
                    electrical_action=electrical,
                )
            ),
        )
        st.success("Scope list created. Review quantities before calculating.")


def _render_add_detailed_scope(st: object, catalog: object, state: str) -> None:
    with st.expander(
        "Add a specific controlled scope",
        expanded=not _basket_from_state(st),
    ):
        st.caption(
            "Use this when the quick choices do not cover the work. Each approved "
            "scope has one controlled unit and stable scope ID."
        )
        category = st.selectbox("Category", catalog.categories(), key="property_add_category")
        entries = catalog.scopes_for_category(category)
        scope_ids = [entry.scope_id for entry in entries]
        scope_id = st.selectbox(
            "Scope", scope_ids,
            format_func=lambda value: catalog.get(value).scope_name,
            key="property_add_scope",
        )
        entry = catalog.get(scope_id)
        family = construction_family_for(entry.category, entry.scope_name)
        catalog_subcategory = construction_subcategory_for(entry.material_class, entry.scope_id)
        rule = geography_construction_rule(
            state=state, construction_family=family,
            catalog_subcategory=catalog_subcategory,
        )
        asks_construction = family != "scope_material_system"
        if asks_construction:
            construction = st.selectbox(
                "Construction type (geographic suggestion; confirm below)",
                rule.applicable_subcategories,
                index=rule.applicable_subcategories.index(rule.default_subcategory),
                format_func=humanize,
                key="property_add_construction",
            )
            confirmed = st.checkbox(
                "I confirmed this construction type for the property",
                value=False, key="property_add_construction_confirmed",
            )
        else:
            construction = catalog_subcategory
            confirmed = catalog_subcategory != f"{entry.scope_id}__unspecified"
            st.caption("No additional construction question affects this controlled scope.")
        job = st.selectbox(
            "Job type", [job_type_for(entry.operation, entry.work_action).value],
            format_func=humanize, key="property_add_job_type",
        )
        quantity = st.number_input(
            f"Quantity ({entry.unit})", min_value=0.01, value=1.0,
            step=100.0 if entry.unit == "sqft" else 1.0,
            key="property_add_quantity",
        )
        if st.button("Add scope to property", key="property_add_scope_button"):
            lines = _basket_from_state(st)
            lines.append(
                ScopeLineInput(
                    scope_id=entry.scope_id,
                    construction_subcategory=construction,
                    construction_confirmed=confirmed,
                    job_type=job,
                    quantity=float(quantity),
                    unit=entry.unit,
                )
            )
            _save_basket_state(st, lines)
            st.success(f"Added {entry.scope_name}.")


def _render_editable_basket(st: object, catalog: object, state: str) -> list[ScopeLineInput]:
    lines = _basket_from_state(st)
    st.markdown('<div class="rb-step">Step 3</div>', unsafe_allow_html=True)
    st.markdown("## Review the scope list")
    st.caption(f"Itemized budget basket ({len(lines)} scopes)")
    if not lines:
        st.info("Choose work above, then build the scope list.")
        return []
    edited: list[ScopeLineInput] = []
    action: tuple[str, str] | None = None
    for index, line in enumerate(lines):
        entry = catalog.get(line.scope_id)
        with st.expander(
            f"{index + 1}. {entry.category} - {entry.scope_name} "
            f"({line.quantity:g} {line.unit})",
            expanded=False,
        ):
            st.caption(f"Scope ID: {entry.scope_id} · Controlled unit: {entry.unit}")
            family = construction_family_for(entry.category, entry.scope_name)
            catalog_subcategory = construction_subcategory_for(entry.material_class, entry.scope_id)
            rule = geography_construction_rule(
                state=state, construction_family=family,
                catalog_subcategory=catalog_subcategory,
            )
            asks_construction = family != "scope_material_system"
            options = list(rule.applicable_subcategories)
            current_construction = line.construction_subcategory or rule.default_subcategory
            if current_construction not in options:
                options.append(current_construction)
            row_cols = st.columns(3)
            if asks_construction:
                construction = row_cols[0].selectbox(
                    "Construction type", options,
                    index=options.index(current_construction), format_func=humanize,
                    key=f"basket_construction_{line.line_id}",
                )
                confirmed = row_cols[1].checkbox(
                    "Confirmed", value=line.construction_confirmed,
                    key=f"basket_confirmed_{line.line_id}",
                )
            else:
                construction = current_construction
                confirmed = line.construction_confirmed
                row_cols[0].caption(f"Construction: {humanize(current_construction)}")
                row_cols[1].caption("No conditional construction question")
            job = row_cols[2].text_input(
                "Job type", value=line.job_type or "",
                key=f"basket_job_{line.line_id}",
            ) or None
            quantity = row_cols[0].number_input(
                f"Quantity ({line.unit})", min_value=0.01, value=float(line.quantity),
                step=100.0 if line.unit == "sqft" else 1.0,
                key=f"basket_quantity_{line.line_id}",
            )
            contingency_override_percent = row_cols[1].number_input(
                "Scope contingency % (-1 = use project setting)", min_value=-1.0, max_value=100.0,
                value=(
                    -1.0 if line.contingency_rate_override is None
                    else 100 * line.contingency_rate_override
                ), step=1.0, key=f"basket_contingency_{line.line_id}",
            )
            override = row_cols[2].number_input(
                "User override ($; 0 = none)", min_value=0.0,
                value=float(line.manual_override_amount or 0), step=100.0,
                key=f"basket_override_{line.line_id}",
            )
            override_reason = st.text_input(
                "Override reason", value=line.manual_override_reason or "",
                key=f"basket_override_reason_{line.line_id}",
            )
            notes = st.text_area(
                "Walkthrough notes", value=line.notes or "",
                key=f"basket_notes_{line.line_id}",
            )
            buttons = st.columns(4)
            if buttons[0].button("Duplicate", key=f"basket_duplicate_{line.line_id}"):
                action = ("duplicate", line.line_id)
            if buttons[1].button("Remove", key=f"basket_remove_{line.line_id}"):
                action = ("remove", line.line_id)
            if index > 0 and buttons[2].button("Move up", key=f"basket_up_{line.line_id}"):
                action = ("up", line.line_id)
            if index < len(lines) - 1 and buttons[3].button("Move down", key=f"basket_down_{line.line_id}"):
                action = ("down", line.line_id)
            edited.append(
                ScopeLineInput(
                    **{
                        **line.model_dump(),
                        "construction_subcategory": construction,
                        "construction_confirmed": confirmed,
                        "job_type": job,
                        "quantity": float(quantity),
                        "contingency_rate_override": (
                            None if contingency_override_percent < 0
                            else contingency_override_percent / 100
                        ),
                        "manual_override_amount": override or None,
                        "manual_override_reason": override_reason or None,
                        "notes": notes or None,
                    }
                )
            )
    if action:
        kind, line_id = action
        if kind == "duplicate":
            edited = duplicate_scope(edited, line_id)
        elif kind == "remove":
            edited = remove_scope(edited, line_id)
        else:
            current = next(i for i, item in enumerate(edited) if item.line_id == line_id)
            target = current - 1 if kind == "up" else current + 1
            moved = edited.pop(current)
            edited.insert(target, moved)
    _save_basket_state(st, edited)
    if action:
        st.rerun()
    return edited


def property_geography_summary(estimate: PropertyEstimate) -> tuple[str, str]:
    """Return a plain-language location summary plus an auditable detail line."""

    geography = estimate.geographic_adjustment
    county = geography.zip_county
    scope_factors = sorted(
        {round(line.applicable_region_factor, 6) for line in estimate.scope_lines}
    )
    if not scope_factors:
        applied = f"reference factor {geography.multiplier:.3f}"
    elif len(scope_factors) == 1:
        applied = f"applied scope factor {scope_factors[0]:.3f}"
    else:
        applied = (
            f"applied scope factors {scope_factors[0]:.3f}–{scope_factors[-1]:.3f}"
        )
    if county is not None:
        destination = (
            geography.selected_geography
            if geography.geography_level == "florida_county_zone"
            else geography.selected_geography
        )
        if geography.geography_level == "florida_county_zone":
            summary = (
                f"ZIP {county.zip_code} resolved to {county.county_name} County, "
                f"FL → approved zone {destination}. Florida state factor "
                f"1.000; local zone factor {geography.local_multiplier:.3f}; "
                f"{applied}."
            )
        else:
            summary = (
                f"ZIP {county.zip_code} resolved to {county.county_name} County, "
                f"{county.state_code} → {destination}. State reference factor "
                f"{geography.multiplier:.3f}; {applied}."
            )
        ambiguity = (
            " Multi-county ZIP: the governed operational default was used."
            if county.ambiguity_flag
            else ""
        )
        detail = (
            f"Crosswalk {county.crosswalk_version}; county FIPS "
            f"{county.county_fips}; allocation {county.allocation_ratio:.4f}; "
            f"method {humanize(county.resolution_method)}.{ambiguity}"
        )
        return summary, detail
    return (
        f"No county was resolved from the ZIP. The {estimate.state} state "
        f"benchmark was used at reference factor {geography.multiplier:.3f}; "
        f"{applied}.",
        geography.fallback_reason or "No ZIP-to-county match was available.",
    )


def property_location_preview(state: str, property_zip: str) -> str | None:
    """Resolve a complete ZIP into a concise pre-calculation pricing preview."""

    normalized_zip = property_zip.strip()
    if len(normalized_zip) != 5 or not normalized_zip.isdigit():
        return None
    geography = resolve_geographic_adjustment(
        zip_code=normalized_zip,
        state=state,
    )
    county = geography.zip_county
    if geography.geography_level == "florida_county_zone" and county is not None:
        return (
            f"Approved Florida zone: {geography.selected_geography} · "
            f"{county.county_name} County ({county.county_fips}). State pricing is "
            f"active; the local zone factor is {geography.local_multiplier:.3f} "
            "until scope-aligned local outcomes support a governed change."
        )
    if county is not None:
        return (
            f"Resolved to {county.county_name} County, {county.state_code}. "
            f"Official state reference factor: {geography.multiplier:.3f}."
        )
    return (
        geography.fallback_reason
        or "The ZIP did not resolve; the governed state/default pricing rule applies."
    )


def _render_property_results(st: object, estimate: PropertyEstimate) -> None:
    st.markdown("## Property planning allowance")
    st.caption(
        "This is the calculator-generated system allowance. User overrides, "
        "contractor bids, approved contracts, and final-paid amounts remain "
        "separate financial stages."
    )
    primary = st.columns(4)
    primary[0].metric("Total allowance", currency(estimate.final_planning_allowance))
    primary[1].metric("Before contingency", currency(estimate.total_before_contingency))
    primary[2].metric(
        f"Contingency ({100 * estimate.contingency_policy.selected_rate:.0f}%)",
        currency(estimate.contingency_dollars),
    )
    primary[3].metric("Scopes", estimate.scope_count)
    if estimate.range_complete:
        st.markdown(
            '<div class="rb-callout"><h4>Planning range</h4>'
            f'<p>{currency(estimate.planning_low or 0)} - '
            f'{currency(estimate.planning_high or 0)}</p></div>',
            unsafe_allow_html=True,
        )
    geography = estimate.geographic_adjustment
    geography_summary, geography_detail = property_geography_summary(estimate)
    st.markdown("### Location applied")
    st.info(geography_summary)
    with st.expander("Location source and policy details"):
        st.caption(geography_detail)
        st.caption(
            f"Geography level: {humanize(geography.geography_level)}; source: "
            f"{geography.source} ({geography.source_year}); effective "
            f"{geography.effective_date}; validation: "
            f"{humanize(geography.validation_status)}; policy version: "
            f"{geography.version}."
        )
        st.caption(
            f"Pricing anchor: {geography.baseline_geography}. Underlying source: "
            f"{geography.baseline_price_source_geography}. Anchor status: "
            f"{humanize(geography.baseline_validation_status)}. Pricing-zone ID: "
            f"{geography.pricing_zone_id or 'not applicable'}."
        )
        st.caption(
            "State components rebased to Florida: labor "
            f"{geography.state_labor_index:.3f}; materials "
            f"{geography.state_material_index:.3f}; local zone factor "
            f"{geography.local_multiplier:.3f}. Each scope uses its catalog "
            "labor/material shares."
        )
        if geography.zone_assignment_status is not None:
            st.caption(
                f"Florida zone assignment: "
                f"{humanize(geography.zone_assignment_status)}; local pricing "
                f"evidence: {humanize(geography.zone_pricing_evidence_status or '')}; "
                f"zone policy: {geography.zone_policy_version}. Approval governs "
                "the county grouping, not a local premium or discount."
            )
    market = estimate.market_reference_summary
    if market and market.covered_line_count:
        st.info(
            f"Comparable public-market guardrail for {market.covered_line_count}/"
            f"{market.total_line_count} rows only: "
            f"{markdown_currency(market.market_low or 0)} - "
            f"{markdown_currency(market.market_high or 0)} (central "
            f"{markdown_currency(market.market_central or 0)}). {market.disclaimer}"
        )
    if any(
        line.scope_id == "kitchen__full_replacement" for line in estimate.scope_lines
    ):
        try:
            kitchen_review = build_kitchen_scope_discrepancy_report()
        except (ValidationError, ValueError, KeyError, FileNotFoundError) as exc:
            st.caption(f"Kitchen scope-matching diagnostic unavailable: {exc}")
        else:
            points = {point.point: point for point in kitchen_review.market_points}
            st.warning(
                "Kitchen scope review required: the frozen "
                f"{markdown_currency(kitchen_review.catalog_amount)} investor allowance is "
                "below the Florida-adjusted public homeowner guardrail of "
                f"{markdown_currency(points['low'].benchmark_amount)}–"
                f"{markdown_currency(points['high'].benchmark_amount)}, but all "
                f"{kitchen_review.unresolved_component_count} inclusion questions "
                "remain unresolved. This is not an automatic repricing signal."
            )
            with st.expander("Kitchen scope-matching checklist"):
                st.caption(
                    "Confirm these inclusions, quantities, finish choices, and the "
                    "contractor delivery model before comparing the allowance with a bid."
                )
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "component": item.component_name,
                                "catalog_inclusion": item.catalog_inclusion_status.value,
                                "public_benchmark": item.benchmark_expectation.value,
                                "quantity_driver": item.quantity_driver,
                                "review_question": item.review_question,
                            }
                            for item in kitchen_review.components
                        ]
                    ),
                    hide_index=True,
                    width="stretch",
                )
                st.caption(kitchen_review.disclaimer)
    for warning in estimate.important_warnings:
        st.warning(warning)
    if estimate.largest_three_categories:
        st.caption(
            "Largest categories: "
            + " | ".join(
                f"{item.category}: {markdown_currency(item.final)}"
                for item in estimate.largest_three_categories
            )
        )
    st.markdown("### Where the allowance goes")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Category": item.category,
                    "Before contingency": currency(item.before_contingency),
                    "Contingency": currency(item.contingency),
                    "Total": currency(item.final),
                }
                for item in estimate.category_subtotals
            ]
        ),
        hide_index=True, width="stretch",
    )
    if estimate.cost_per_property_square_foot is not None:
        st.metric(
            "Diagnostic cost per property sqft",
            currency(estimate.cost_per_property_square_foot),
            help="This diagnostic does not influence any scope price.",
        )
    with st.expander("Evidence, formulas, and versions"):
        for line in estimate.scope_lines:
            st.write(
                f"**{line.scope_name}** - {humanize(line.selected_hierarchy_level)}; "
                f"n={line.evidence.observation_count}; role={humanize(line.evidence.evidence_role.value)}; "
                f"mapping confidence={100 * line.evidence.mapping_confidence:.0f}%"
            )
            st.caption(_scope_formula_caption(line))
            if line.market_benchmark:
                reference = line.market_benchmark
                st.caption(
                    f"Public market reference: {currency(reference.market_low)} - "
                    f"{currency(reference.market_high)}; {humanize(reference.position)}; "
                    f"{reference.source_name} ({reference.source_year})."
                )
        st.code(
            f"schema={estimate.schema_version}\ncalculation={estimate.calculation_version}\n"
            f"pricing={estimate.pricing_policy_version}\nfinish={estimate.finish_adjustment_policy_version}\n"
            f"geography={estimate.geographic_policy_version}\nmarket={estimate.market_benchmark_version}\n"
            f"taxonomy={estimate.taxonomy_version}\ncatalog={estimate.catalog_version}\n"
            f"median={estimate.median_artifact_version}\ncontingency={estimate.contingency_policy.policy_version}\n"
            f"application={estimate.application_version}\ncontract={estimate.product_contract_version}"
        )


def _render_operational_learning(st: object, estimate: PropertyEstimate) -> None:
    """Capture prospective records without changing the estimate snapshot."""

    try:
        store = OperationalLearningStore(operational_store_path())
    except ValueError as exc:
        st.warning(f"Operational pilot store requires review: {exc}")
        return
    estimates = store.list("estimate")
    budgets = store.list("budget")
    bids = store.list("bid")
    contracts = store.list("contract")
    outcomes = store.list("outcome")
    current = [item for item in estimates if item["property_estimate_id"] == estimate.property_estimate_id]
    operational_id = str(current[-1]["operational_estimate_id"]) if current else None
    with st.expander("Operational estimate → budget → bid → contract → final"):
        st.caption(
            "Records are append-only and time ordered. Only complete, scope- and "
            "quantity-aligned evidence enters the prospective scorecard."
        )
        if not estimate.property_id or not estimate.project_id:
            st.warning("Add stable property and project identifiers, recalculate, then capture this prospective estimate.")
        elif operational_id:
            st.success("The immutable prospective estimate is already captured.")
        elif st.button("Capture prospective estimate", key="capture_operational_estimate"):
            try:
                record = ProspectiveEstimateRecord.from_estimate(estimate)
                store.append_estimate(record)
            except (ValidationError, ValueError) as exc:
                st.error(f"Estimate was not captured: {exc}")
            else:
                st.success(f"Captured {record.operational_estimate_id} with its complete version contract.")
                st.rerun()
        if operational_id:
            st.write(f"Operational estimate: `{operational_id}`")
            linked_budgets = [item for item in budgets if item["operational_estimate_id"] == operational_id]
            if linked_budgets:
                st.caption(
                    "User-adjusted budget captured separately: "
                    f"{currency(float(linked_budgets[0]['user_adjusted_budget_amount']))}."
                )
            else:
                budget_cols = st.columns(3)
                budget_amount = budget_cols[0].number_input(
                    "User-adjusted budget", min_value=0.0, key="ops_budget_amount"
                )
                budget_reason = budget_cols[1].text_input(
                    "Budget adjustment reason", key="ops_budget_reason"
                )
                budget_adjusted_at = budget_cols[2].text_input(
                    "Actual budget-adjustment time",
                    placeholder="2026-08-13T14:30:00-04:00",
                    help="Required ISO 8601 timestamp with the UTC offset in effect.",
                    key="ops_budget_adjusted_at",
                )
                if st.button("Append user-adjusted budget", key="ops_save_budget"):
                    try:
                        recorded_at = datetime.now(timezone.utc)
                        budget_record = UserAdjustedBudgetRecord(
                            operational_estimate_id=operational_id,
                            user_adjusted_budget_amount=budget_amount,
                            adjusted_at=_parse_operational_event_time(
                                budget_adjusted_at,
                                field_name="actual budget-adjustment time",
                            ),
                            reason=budget_reason or None,
                            recorded_at=recorded_at,
                        )
                        store.append_budget(budget_record)
                    except (ValidationError, ValueError) as exc:
                        st.error(f"Budget was not captured: {exc}")
                    else:
                        st.success("Captured the budget without replacing the estimate.")
                        st.rerun()

            st.markdown("#### Contractor bid")
            st.caption(
                "Preserve each original bid line, then explicitly review any mapping "
                "to a frozen scope. Description, quantity, unit, cost coverage, and "
                "confidence are never copied from the estimate."
            )
            ambiguous_bid = st.checkbox(
                "Bid is an ambiguous lump sum (preserve it, but exclude from comparison)",
                value=False,
                key="ops_bid_ambiguous",
            )
            ambiguous_cols = st.columns(3)
            ambiguous_description = ambiguous_cols[0].text_input(
                "Ambiguous original description",
                disabled=not ambiguous_bid,
                key="ops_bid_ambiguous_description",
            )
            ambiguous_amount = ambiguous_cols[1].number_input(
                "Ambiguous lump-sum amount",
                min_value=0.0,
                disabled=not ambiguous_bid,
                key="ops_bid_ambiguous_amount",
            )
            ambiguous_basis = ambiguous_cols[2].selectbox(
                "Ambiguous amount basis",
                [""] + [item.value for item in BidAmountBasis],
                format_func=lambda value: (
                    "Select amount basis" if not value else humanize(value)
                ),
                disabled=not ambiguous_bid,
                key="ops_bid_ambiguous_basis",
            )
            bid_line_payloads: list[dict[str, object]] = []
            for index, scope_line in enumerate(estimate.scope_lines):
                st.write(
                    f"Candidate frozen scope: **{scope_line.scope_name}**"
                )
                include_line = st.checkbox(
                    "Include an original bid line for this candidate",
                    value=False,
                    disabled=ambiguous_bid,
                    key=f"ops_bid_include_{index}",
                )
                line_cols = st.columns(4)
                description = line_cols[0].text_input(
                    "Original description",
                    disabled=ambiguous_bid or not include_line,
                    key=f"ops_bid_description_{index}",
                )
                bid_amount = line_cols[1].number_input(
                    "Line amount",
                    min_value=0.0,
                    disabled=ambiguous_bid or not include_line,
                    key=f"ops_bid_amount_{index}",
                )
                mapping_status = line_cols[2].selectbox(
                    "Mapping status",
                    [
                        BidMappingStatus.unmapped.value,
                        BidMappingStatus.ambiguous_lump_sum.value,
                        BidMappingStatus.mapped.value,
                    ],
                    format_func=humanize,
                    disabled=ambiguous_bid or not include_line,
                    key=f"ops_bid_mapping_status_{index}",
                )
                mapping_reviewed = line_cols[3].checkbox(
                    "Reviewer confirms candidate mapping",
                    value=False,
                    disabled=(
                        ambiguous_bid
                        or not include_line
                        or mapping_status != BidMappingStatus.mapped.value
                    ),
                    key=f"ops_bid_mapping_reviewed_{index}",
                )
                fact_cols = st.columns(4)
                bid_quantity = fact_cols[0].number_input(
                    "Bid quantity (if documented)",
                    min_value=0.0,
                    value=0.0,
                    disabled=ambiguous_bid or not include_line,
                    key=f"ops_bid_quantity_{index}",
                )
                bid_unit = fact_cols[1].text_input(
                    "Bid unit (if documented)",
                    value="",
                    disabled=ambiguous_bid or not include_line,
                    key=f"ops_bid_unit_{index}",
                )
                confidence = fact_cols[2].number_input(
                    "Entered mapping confidence",
                    min_value=0.0,
                    max_value=1.0,
                    value=0.0,
                    step=0.05,
                    disabled=ambiguous_bid or not include_line,
                    key=f"ops_bid_confidence_{index}",
                )
                cost_coverage = fact_cols[3].selectbox(
                    "Documented cost coverage",
                    [
                        BidCostCoverage.unknown.value,
                        BidCostCoverage.labor_and_material.value,
                        BidCostCoverage.labor_only.value,
                        BidCostCoverage.material_only.value,
                    ],
                    format_func=humanize,
                    disabled=ambiguous_bid or not include_line,
                    key=f"ops_bid_coverage_{index}",
                )
                detail_cols = st.columns(3)
                amount_basis = detail_cols[0].selectbox(
                    "Amount basis",
                    [""] + [item.value for item in BidAmountBasis],
                    format_func=lambda value: (
                        "Select amount basis" if not value else humanize(value)
                    ),
                    disabled=ambiguous_bid or not include_line,
                    key=f"ops_bid_basis_{index}",
                )
                inclusions = detail_cols[1].text_input(
                    "Inclusions (semicolon separated)",
                    disabled=ambiguous_bid or not include_line,
                    key=f"ops_bid_inclusions_{index}",
                )
                exclusions = detail_cols[2].text_input(
                    "Exclusions (semicolon separated)",
                    disabled=ambiguous_bid or not include_line,
                    key=f"ops_bid_exclusions_{index}",
                )
                addon_cols = st.columns(3)
                tax_amount = addon_cols[0].number_input(
                    "Tax add-on",
                    min_value=0.0,
                    disabled=ambiguous_bid or not include_line,
                    key=f"ops_bid_tax_{index}",
                )
                markup_amount = addon_cols[1].number_input(
                    "Markup add-on",
                    min_value=0.0,
                    disabled=ambiguous_bid or not include_line,
                    key=f"ops_bid_markup_{index}",
                )
                permit_amount = addon_cols[2].number_input(
                    "Permit add-on",
                    min_value=0.0,
                    disabled=ambiguous_bid or not include_line,
                    key=f"ops_bid_permit_{index}",
                )
                bid_line_payloads.append(
                    {
                        "included": include_line and not ambiguous_bid,
                        "original_description": description,
                        "amount": bid_amount,
                        "amount_basis": amount_basis,
                        "candidate_scope_id": scope_line.scope_id,
                        "quantity": bid_quantity,
                        "unit": bid_unit,
                        "cost_coverage": cost_coverage,
                        "inclusions_text": inclusions,
                        "exclusions_text": exclusions,
                        "tax_amount": tax_amount,
                        "markup_amount": markup_amount,
                        "permit_amount": permit_amount,
                        "mapping_confidence": confidence,
                        "mapping_status": mapping_status,
                        "mapping_reviewed": mapping_reviewed,
                    }
                )
            bid_cols = st.columns(3)
            contractor = bid_cols[0].text_input("Contractor identity token", key="ops_contractor")
            document = bid_cols[1].text_input("Original bid document reference", key="ops_document")
            bid_received_at = bid_cols[2].text_input(
                "Actual bid-received time",
                placeholder="2026-08-13T14:30:00-04:00",
                help="Required ISO 8601 timestamp with the UTC offset in effect.",
                key="ops_bid_received_at",
            )
            document_text = st.text_area("Original bid document text", key="ops_bid_document_text")
            if st.button("Append contractor bid", key="ops_save_bid"):
                try:
                    bid_lines = (
                        [
                            _normalized_bid_line_from_explicit_input(
                                included=True,
                                original_description=ambiguous_description,
                                amount=ambiguous_amount,
                                amount_basis=ambiguous_basis,
                                candidate_scope_id="",
                                quantity=0,
                                unit="",
                                cost_coverage=BidCostCoverage.unknown.value,
                                inclusions_text="",
                                exclusions_text="",
                                tax_amount=0,
                                markup_amount=0,
                                permit_amount=0,
                                mapping_confidence=0,
                                mapping_status=BidMappingStatus.ambiguous_lump_sum.value,
                                mapping_reviewed=False,
                            )
                        ]
                        if ambiguous_bid
                        else [
                            line
                            for item in bid_line_payloads
                            if (
                                line := _normalized_bid_line_from_explicit_input(
                                    **item
                                )
                            )
                        ]
                    )
                    if not bid_lines:
                        raise ValueError(
                            "select and complete at least one original bid line"
                        )
                    recorded_at = datetime.now(timezone.utc)
                    record = ContractorBidRecord(
                        operational_estimate_id=operational_id,
                        contractor_identity_token=contractor,
                        original_document_reference=document,
                        original_document_text=document_text or None,
                        original_document_sha256=(
                            hashlib.sha256(document_text.encode("utf-8")).hexdigest()
                            if document_text else None
                        ),
                        received_at=_parse_operational_event_time(
                            bid_received_at,
                            field_name="actual bid-received time",
                        ),
                        lines=bid_lines,
                        recorded_at=recorded_at,
                    )
                    store.append_bid(record)
                except (ValidationError, ValueError) as exc:
                    st.error(f"Bid was not captured: {exc}")
                else:
                    st.success(f"Captured bid {record.bid_id}; the original estimate is unchanged.")
                    st.rerun()
            linked_bids = [item for item in bids if item["operational_estimate_id"] == operational_id]
            linked_contracts = [item for item in contracts if item["operational_estimate_id"] == operational_id]
            st.markdown("#### Approved contract")
            if linked_contracts:
                st.caption(
                    "Approved contract captured: "
                    f"{currency(float(linked_contracts[0]['approved_contract_amount']))}."
                )
            else:
                contract_cols = st.columns(4)
                contract_bid = contract_cols[0].selectbox(
                    "Contract accepted bid",
                    [""] + [str(item["bid_id"]) for item in linked_bids],
                    key="ops_contract_bid",
                )
                contract_amount = contract_cols[1].number_input(
                    "Approved contract amount", min_value=0.0, key="ops_contract_amount"
                )
                contract_reference = contract_cols[2].text_input(
                    "Contract document reference", key="ops_contract_reference"
                )
                contract_approved_at = contract_cols[3].text_input(
                    "Actual contract-approval time",
                    placeholder="2026-08-13T14:30:00-04:00",
                    help="Required ISO 8601 timestamp with the UTC offset in effect.",
                    key="ops_contract_approved_at",
                )
                contract_alignment = st.selectbox(
                    "Contract scope alignment",
                    [
                        ScopeAlignmentStatus.unreviewed.value,
                        ScopeAlignmentStatus.not_comparable.value,
                        ScopeAlignmentStatus.reviewed_reconciled.value,
                        ScopeAlignmentStatus.exact_original_scope.value,
                    ],
                    format_func=humanize,
                    key="ops_contract_alignment",
                )
                contract_is_reconciled = (
                    contract_alignment
                    == ScopeAlignmentStatus.reviewed_reconciled.value
                )
                contract_review_cols = st.columns(4)
                reconciled_contract_amount = contract_review_cols[0].number_input(
                    "Reconciled original-scope contract amount",
                    min_value=0.0,
                    disabled=not contract_is_reconciled,
                    key="ops_reconciled_contract_amount",
                )
                contract_note = contract_review_cols[1].text_input(
                    "Contract reconciliation note",
                    disabled=not contract_is_reconciled,
                    key="ops_contract_note",
                )
                contract_reviewer = contract_review_cols[2].text_input(
                    "Contract reviewer token",
                    disabled=not contract_is_reconciled,
                    key="ops_contract_reviewer",
                )
                contract_reviewed_at = contract_review_cols[3].text_input(
                    "Actual contract-review time",
                    placeholder="2026-08-13T15:00:00-04:00",
                    help="Must be on or after approval and include a UTC offset.",
                    disabled=not contract_is_reconciled,
                    key="ops_contract_reviewed_at",
                )
                if st.button("Append approved contract", key="ops_save_contract"):
                    try:
                        recorded_at = datetime.now(timezone.utc)
                        contract_record = ApprovedContractRecord(
                            operational_estimate_id=operational_id,
                            accepted_bid_id=contract_bid or None,
                            approved_contract_amount=contract_amount,
                            approved_at=_parse_operational_event_time(
                                contract_approved_at,
                                field_name="actual contract-approval time",
                            ),
                            original_document_reference=contract_reference,
                            scope_alignment_status=ScopeAlignmentStatus(contract_alignment),
                            reconciled_original_scope_contract_amount=(
                                reconciled_contract_amount
                                if contract_is_reconciled else None
                            ),
                            reconciliation_note=contract_note or None,
                            reviewed_by_token=contract_reviewer or None,
                            reviewed_at=(
                                _parse_operational_event_time(
                                    contract_reviewed_at,
                                    field_name="actual contract-review time",
                                )
                                if contract_is_reconciled else None
                            ),
                            recorded_at=recorded_at,
                        )
                        store.append_contract(contract_record)
                    except (ValidationError, ValueError) as exc:
                        st.error(f"Contract was not captured: {exc}")
                    else:
                        st.success(f"Captured approved contract {contract_record.contract_id}.")
                        st.rerun()

            st.markdown("#### Final paid outcome")
            accepted = st.selectbox("Accepted bid", [""] + [str(item["bid_id"]) for item in linked_bids], key="ops_accepted_bid")
            final_paid = st.number_input("Final paid amount", min_value=0.0, key="ops_final_paid")
            final_invoice = st.number_input("Final invoice amount", min_value=0.0, key="ops_final_invoice")
            evidence_cols = st.columns(4)
            final_paid_source = evidence_cols[0].selectbox(
                "Final-paid evidence source",
                [""] + [item.value for item in FinalPaidEvidenceSource],
                format_func=lambda value: (
                    "Select evidence source" if not value else humanize(value)
                ),
                key="ops_final_paid_source",
            )
            final_paid_reference = evidence_cols[1].text_input(
                "Final-paid document reference", key="ops_final_paid_reference"
            )
            final_paid_sha256 = evidence_cols[2].text_input(
                "Final-paid document SHA-256", key="ops_final_paid_sha256"
            )
            final_completed_at = evidence_cols[3].text_input(
                "Actual completion time",
                placeholder="2026-08-13T14:30:00-04:00",
                help=(
                    "Required for completed work; enter ISO 8601 with the UTC "
                    "offset in effect."
                ),
                key="ops_final_completed_at",
            )
            completion = st.selectbox(
                "Completion status",
                [""] + [item.value for item in CompletionStatus],
                format_func=lambda value: (
                    "Select completion status" if not value else humanize(value)
                ),
                key="ops_completion",
            )
            cause = st.selectbox(
                "Primary variance cause",
                [""] + [item.value for item in VarianceCause],
                format_func=lambda value: (
                    "Select variance cause" if not value else humanize(value)
                ),
                key="ops_variance_cause",
            )
            reason = st.text_input("Cancellation, partial completion, or variance note", key="ops_outcome_reason")
            change_orders_json = st.text_area(
                "Approved change orders (JSON array)",
                value="[]",
                help=(
                    'Example: [{"amount": 500, "cause": "scope_growth", '
                    '"description": "Added damaged decking"}]'
                ),
                key="ops_change_orders_json",
            )
            alignment = st.selectbox(
                "Final scope alignment",
                [
                    ScopeAlignmentStatus.unreviewed.value,
                    ScopeAlignmentStatus.not_comparable.value,
                    ScopeAlignmentStatus.reviewed_reconciled.value,
                    ScopeAlignmentStatus.exact_original_scope.value,
                ],
                format_func=humanize,
                key="ops_final_alignment",
            )
            is_reconciled = alignment == ScopeAlignmentStatus.reviewed_reconciled.value
            is_scope_aligned = alignment in {
                ScopeAlignmentStatus.exact_original_scope.value,
                ScopeAlignmentStatus.reviewed_reconciled.value,
            }
            review_cols = st.columns(4)
            comparable_paid = review_cols[0].number_input(
                "Reconciled original-scope paid amount",
                min_value=0.0,
                disabled=not is_reconciled,
                key="ops_comparable_paid",
            )
            reconciliation_method = review_cols[1].text_input(
                "Reconciliation method",
                disabled=not is_reconciled,
                key="ops_reconciliation_method",
            )
            reviewer = review_cols[2].text_input(
                "Reviewer token", disabled=not is_reconciled, key="ops_reviewer"
            )
            final_reviewed_at = review_cols[3].text_input(
                "Actual final-scope review time",
                placeholder="2026-08-13T15:00:00-04:00",
                help="Must be on or after completion and include a UTC offset.",
                disabled=not is_reconciled,
                key="ops_final_reviewed_at",
            )
            st.caption(
                "Exact and reviewed-reconciled outcomes require explicit paid "
                "allocation, quantity, unit, accounting review, and mapping confidence "
                "for every frozen line; values are not inferred."
            )
            st.caption(
                "Reviewed reconciliation conservatively excludes every approved "
                "non-pricing change order, including mixed and unresolved changes."
            )
            final_scope_inputs: list[dict[str, object]] = []
            for index, line in enumerate(estimate.scope_lines):
                st.write(f"Frozen line: **{line.scope_name}**")
                include_final_line = st.checkbox(
                    "Include reviewed final-line mapping",
                    value=False,
                    disabled=not is_scope_aligned,
                    key=f"ops_final_line_include_{index}",
                )
                final_cols = st.columns(3)
                final_line_amount = final_cols[0].number_input(
                    f"{line.scope_name} final paid",
                    min_value=0.0,
                    disabled=not is_scope_aligned or not include_final_line,
                    key=f"ops_final_line_amount_{index}",
                )
                final_line_quantity = final_cols[1].number_input(
                    f"{line.scope_name} final quantity",
                    min_value=0.0,
                    value=0.0,
                    disabled=not is_scope_aligned or not include_final_line,
                    key=f"ops_final_line_quantity_{index}",
                )
                final_line_unit = final_cols[2].text_input(
                    f"{line.scope_name} final unit",
                    value="",
                    disabled=not is_scope_aligned or not include_final_line,
                    key=f"ops_final_line_unit_{index}",
                )
                final_review_cols = st.columns(3)
                ambiguity_resolved = final_review_cols[0].checkbox(
                    "Accounting resolved",
                    value=False,
                    disabled=not is_scope_aligned or not include_final_line,
                    key=f"ops_final_line_resolved_{index}",
                )
                final_mapping_confidence = final_review_cols[1].number_input(
                    "Reviewed mapping confidence",
                    min_value=0.0,
                    max_value=1.0,
                    value=0.0,
                    step=0.05,
                    disabled=not is_scope_aligned or not include_final_line,
                    key=f"ops_final_line_confidence_{index}",
                )
                reviewed_for_median = final_review_cols[2].checkbox(
                    "Reviewer approves for median learning",
                    value=False,
                    disabled=not is_scope_aligned or not include_final_line,
                    key=f"ops_final_line_median_reviewed_{index}",
                )
                final_scope_inputs.append(
                    {
                        "included": include_final_line and is_scope_aligned,
                        "scope_line_id": line.line_id,
                        "final_amount": final_line_amount,
                        "final_quantity": final_line_quantity,
                        "unit": final_line_unit,
                        "accounting_ambiguity_resolved": ambiguity_resolved,
                        "mapping_confidence": final_mapping_confidence,
                        "reviewed_for_median": reviewed_for_median,
                    }
                )
            if st.button("Append final outcome", key="ops_save_outcome"):
                try:
                    change_payload = json.loads(change_orders_json)
                    if not isinstance(change_payload, list):
                        raise ValueError("change orders must be a JSON array")
                    changes = [
                        ChangeOrderRecord.model_validate(item)
                        for item in change_payload
                    ]
                    alignment_status = ScopeAlignmentStatus(alignment)
                    aligned_scope = alignment_status in {
                        ScopeAlignmentStatus.exact_original_scope,
                        ScopeAlignmentStatus.reviewed_reconciled,
                    }
                    scope_outcomes = (
                        [
                            FinalScopeOutcome.model_validate(
                                {
                                    key: value
                                    for key, value in item.items()
                                    if key != "included"
                                }
                            )
                            for item in final_scope_inputs
                            if bool(item["included"])
                        ]
                        if aligned_scope else []
                    )
                    if aligned_scope and {
                        item.scope_line_id for item in scope_outcomes
                    } != {line.line_id for line in estimate.scope_lines}:
                        raise ValueError(
                            "scope-aligned final requires a reviewed mapping for "
                            "every frozen line"
                        )
                    final_quantities = {
                        item.scope_line_id: item.final_quantity
                        for item in scope_outcomes
                    }
                    completion_status = CompletionStatus(completion)
                    completed_at = (
                        _parse_operational_event_time(
                            final_completed_at,
                            field_name="actual completion time",
                        )
                        if completion_status == CompletionStatus.completed
                        else None
                    )
                    reviewed_at = (
                        _parse_operational_event_time(
                            final_reviewed_at,
                            field_name="actual final-scope review time",
                        )
                        if is_reconciled
                        else None
                    )
                    reconciliation = ScopeReconciliation(
                        status=alignment_status,
                        comparable_final_paid_amount=comparable_paid if is_reconciled else None,
                        excluded_change_order_ids=(
                            _approved_nonpricing_change_order_ids(changes)
                            if is_reconciled else []
                        ),
                        reconciliation_method=reconciliation_method or None,
                        reviewed_by_token=reviewer or None,
                        reviewed_at=reviewed_at,
                    )
                    recorded_at = datetime.now(timezone.utc)
                    record = FinalOutcomeRecord(
                        operational_estimate_id=operational_id, accepted_bid_id=accepted or None,
                        final_invoice_amount=final_invoice or None, final_paid_amount=final_paid or None,
                        final_paid_evidence_source=(
                            FinalPaidEvidenceSource(final_paid_source)
                            if final_paid_source else None
                        ),
                        final_paid_document_reference=final_paid_reference or None,
                        final_paid_document_sha256=final_paid_sha256 or None,
                        completion_status=completion_status, cancellation_or_partial_reason=reason or None,
                        final_quantities=final_quantities, approved_change_orders=changes,
                        scope_outcomes=scope_outcomes,
                        variance_cause=VarianceCause(cause),
                        scope_reconciliation=reconciliation,
                        completed_at=completed_at,
                        recorded_at=recorded_at,
                    )
                    store.append_outcome(record)
                except (ValidationError, ValueError) as exc:
                    st.error(f"Outcome was not captured: {exc}")
                else:
                    st.success(f"Captured final outcome {record.outcome_id}.")
                    st.rerun()
        try:
            parsed_estimates = [
                ProspectiveEstimateRecord.model_validate(item) for item in estimates
            ]
            parsed_budgets = [
                UserAdjustedBudgetRecord.model_validate(item) for item in budgets
            ]
            parsed_bids = [ContractorBidRecord.model_validate(item) for item in bids]
            parsed_contracts = [
                ApprovedContractRecord.model_validate(item) for item in contracts
            ]
            parsed_outcomes = [
                FinalOutcomeRecord.model_validate(item) for item in outcomes
            ]
        except (ValidationError, ValueError) as exc:
            st.warning(f"Legacy or invalid pilot evidence was excluded: {exc}")
            parsed_estimates = []
            parsed_budgets = []
            parsed_bids = []
            parsed_contracts = []
            parsed_outcomes = []
        counts = eligible_gate_counts(
            parsed_estimates,
            parsed_bids,
            parsed_outcomes,
            budgets=parsed_budgets,
            contracts=parsed_contracts,
        )
        st.dataframe(pd.DataFrame([item.model_dump() for item in operational_gates(**counts.model_dump())]), hide_index=True, width="stretch")
        scorecard = prospective_property_scorecard(
            parsed_estimates,
            parsed_outcomes,
            budgets=parsed_budgets,
            bids=parsed_bids,
            contracts=parsed_contracts,
        )
        st.caption(f"Prospective scorecard status: `{scorecard['status']}`")
        for index, version_card in enumerate(scorecard["version_scorecards"], start=1):
            st.write(f"**Frozen version cohort {index}**")
            st.json(version_card["versions"])
            metrics = version_card["overall_metrics"]
            st.dataframe(pd.DataFrame([metrics]), hide_index=True, width="stretch")
            st.json(
                {
                    "stage_comparisons": version_card["stage_comparisons"],
                    "transition_metrics": version_card.get(
                        "transition_metrics", {}
                    ),
                    "by_scope": version_card["by_scope"],
                    "by_category": version_card["by_category"],
                    "by_finish_level": version_card["by_finish_level"],
                    "by_evidence_level": version_card["by_evidence_level"],
                    "by_geography": version_card["by_geography"],
                }
            )
        if scorecard["exclusions"]:
            st.json(scorecard["exclusions"])
    current_estimates = [
        item
        for item in parsed_estimates
        if item.operational_estimate_id == operational_id
    ]
    current_bids = [
        item for item in parsed_bids if item.operational_estimate_id == operational_id
    ]
    current_budgets = [
        item
        for item in parsed_budgets
        if item.operational_estimate_id == operational_id
    ]
    current_contracts = [
        item
        for item in parsed_contracts
        if item.operational_estimate_id == operational_id
    ]
    current_outcomes = [
        item
        for item in parsed_outcomes
        if item.operational_estimate_id == operational_id
    ]
    current_counts = eligible_gate_counts(
        current_estimates,
        current_bids,
        current_outcomes,
        budgets=current_budgets,
        contracts=current_contracts,
    )
    comparable_current_bids = current_counts.comparable_bid_projects
    completed_current = current_counts.completed_properties
    with st.expander("Estimate maturity and accuracy feedback"):
        st.caption("Planning dispersion is not calibrated predictive uncertainty. Coverage is shown only after completed prospective outcomes exist.")
        for line in estimate.scope_lines:
            maturity = estimate_maturity(line.evidence.evidence_role.value, comparable_bid_count=comparable_current_bids, completed_outcome_count=completed_current)
            st.write(f"**{line.scope_name}:** {maturity}; fallback `{line.selected_hierarchy_level}`")
        if not completed_current:
            st.info("No comparable final outcome yet; historical estimate-to-final error and demonstrated range coverage are unavailable.")
        if estimate.contingency_policy.inspection_completeness.value != "complete":
            st.warning("Inspection is incomplete; major systems and unresolved high-cost risks may require specialist inspection or bids.")


def _render_property_persistence_exports(st: object, estimate: PropertyEstimate) -> None:
    st.markdown("### Save and export")
    store = PropertyEstimateStore(property_store_path())
    cols = st.columns(3)
    if cols[0].button("Save property estimate", key="property_save"):
        snapshot_id = store.save(estimate)
        st.success(f"Saved immutable snapshot {snapshot_id}.")
    if cols[1].button("Duplicate saved estimate", key="property_duplicate_saved"):
        try:
            duplicate = store.duplicate(estimate.property_estimate_id)
        except KeyError:
            store.save(estimate)
            duplicate = store.duplicate(estimate.property_estimate_id)
        st.success(f"Created {duplicate.name} ({duplicate.property_estimate_id}).")
    rename = cols[2].text_input("Rename", value=estimate.name, key="property_rename")
    if st.button("Save new name", key="property_rename_save"):
        try:
            store.rename(estimate.property_estimate_id, rename)
        except KeyError:
            store.save(estimate)
            store.rename(estimate.property_estimate_id, rename)
        st.success("Saved the new name as another immutable snapshot.")
    st.download_button(
        "Download itemized CSV", property_estimate_csv(estimate),
        file_name=f"{estimate.property_estimate_id}.csv", mime="text/csv",
        key="property_csv_export",
    )
    pdf_path = PROJECT_ROOT / "output/pdf" / f"{estimate.property_estimate_id}.pdf"
    try:
        write_property_estimate_pdf(estimate, pdf_path)
    except RuntimeError as exc:
        st.caption(str(exc))
    else:
        st.download_button(
            "Download underwriting PDF", pdf_path.read_bytes(),
            file_name=pdf_path.name, mime="application/pdf",
            key="property_pdf_export",
        )


def _render_saved_property_estimates(st: object) -> None:
    """Open immutable snapshots without silently recalculating them."""

    store = PropertyEstimateStore(property_store_path())
    saved = store.list_estimates()
    if not saved:
        return
    with st.expander("Open a saved property estimate"):
        by_id = {item["property_estimate_id"]: item for item in saved}
        selected_id = st.selectbox(
            "Saved estimate", list(by_id),
            format_func=lambda value: f"{by_id[value]['name']} ({value})",
            key="property_open_saved_id",
        )
        if st.button("Open original snapshot", key="property_open_saved"):
            estimate = store.load(selected_id)
            st.session_state["property_last_result"] = estimate.model_dump(mode="json")
            st.session_state["property_current_id"] = estimate.property_estimate_id
            _save_basket_state(
                st,
                [
                    ScopeLineInput(
                        line_id=line.line_id,
                        scope_id=line.scope_id,
                        construction_subcategory=line.construction_subcategory,
                        construction_confirmed=line.construction_confirmed,
                        job_type=line.job_type,
                        quantity=line.quantity,
                        unit=line.unit,
                        labor_material_composition=line.labor_material_composition,
                        construction_factor=line.construction_factor,
                        applicable_region_factor=(
                            line.legacy_line_region_factor_ignored or 1.0
                        ),
                        region_factor_provenance=(
                            "approved_broad_region:legacy_snapshot_reconstruction"
                            if line.legacy_line_region_factor_ignored is not None
                            else "no_approved_region_adjustment"
                        ),
                        contingency_rate_override=line.contingency_rate,
                        manual_override_amount=line.manual_override_amount,
                        manual_override_reason=(
                            line.manual_override.reason if line.manual_override else None
                        ),
                        notes=line.notes,
                    )
                    for line in estimate.scope_lines
                ],
            )
            st.info(
                "Opened the immutable original calculation. Use Calculate property "
                "allowance explicitly to recalculate under current artifacts."
            )
            st.rerun()


def _render_underwriting(st: object, estimate: PropertyEstimate) -> None:
    with st.expander("Downstream fix-and-flip / BRRRR underwriting"):
        cols = st.columns(3)
        purchase = cols[0].number_input("Purchase price", min_value=0.0, value=0.0, key="uw_purchase")
        arv = cols[1].number_input("ARV", min_value=1.0, value=1.0, key="uw_arv")
        holding = cols[2].number_input("Holding costs", min_value=0.0, value=0.0, key="uw_holding")
        financing = cols[0].number_input("Financing costs", min_value=0.0, value=0.0, key="uw_financing")
        selling = cols[1].number_input("Selling costs", min_value=0.0, value=0.0, key="uw_selling")
        target = cols[2].number_input("Target profit %", min_value=0.0, max_value=100.0, value=30.0, key="uw_target")
        summary = calculate_underwriting(
            estimate,
            UnderwritingInput(
                purchase_price=purchase, arv=arv, holding_costs=holding,
                financing_costs=financing, selling_costs=selling,
                target_profit_rate=target / 100,
            ),
        )
        st.write(
            f"Rehab allowance **{currency(summary.rehab_allowance)}** | "
            f"Projected profit **{currency(summary.projected_profit)}** | "
            f"Maximum allowable offer **{currency(summary.maximum_allowable_offer)}**"
        )


def _render_bid_outcome_comparison(st: object, estimate: PropertyEstimate) -> None:
    with st.expander("Compare bids, estimates, and final outcomes"):
        st.caption(
            "These amounts remain provenance-separated and do not mutate the original estimate."
        )
        comparisons: list[ScopeAmountComparison] = []
        for line in estimate.scope_lines:
            st.write(f"**{line.category} - {line.scope_name}**")
            cols = st.columns(5)
            bid = cols[0].number_input("Contractor bid", min_value=0.0, value=0.0, key=f"compare_bid_{line.line_id}")
            approved = cols[1].number_input("Approved estimate", min_value=0.0, value=0.0, key=f"compare_approved_{line.line_id}")
            invoice = cols[2].number_input("Invoice", min_value=0.0, value=0.0, key=f"compare_invoice_{line.line_id}")
            receipt = cols[3].number_input("Receipt actual", min_value=0.0, value=0.0, key=f"compare_receipt_{line.line_id}")
            final_paid = cols[4].number_input("Final paid", min_value=0.0, value=0.0, key=f"compare_final_{line.line_id}")
            comparisons.append(
                ScopeAmountComparison(
                    line_id=line.line_id, scope_id=line.scope_id,
                    category=line.category,
                    catalog_or_median_allowance=line.resolved_median_allowance,
                    manual_underwriting_override=line.manual_override_amount,
                    contractor_bid=bid or None, approved_estimate=approved or None,
                    invoice=invoice or None, receipt_supported_actual=receipt or None,
                    final_paid_amount=final_paid or None,
                )
            )
        comparison = PropertyComparison(
            property_estimate_id=estimate.property_estimate_id,
            version_contract=property_version_contract(estimate),
            scope_amounts=comparisons,
        )
        totals = comparison.totals()
        st.dataframe(
            pd.DataFrame(
                [{"amount_type": key, "property_total": value,
                  "variance_from_original": value - totals["catalog_or_median_allowance"]}
                 for key, value in totals.items()]
            ), hide_index=True, width="stretch",
        )
        with st.expander("Category comparison totals"):
            st.json(comparison.category_totals())


def _render_property_estimator(st: object) -> None:
    catalog = load_scope_catalog()
    _render_saved_property_estimates(st)

    st.markdown('<div class="rb-step">Step 1</div>', unsafe_allow_html=True)
    st.markdown("## Add the property")
    st.caption(
        "State and ZIP resolve the current governed geography. ZIPs stay as "
        "five-character strings, including leading zeros."
    )
    with st.container(border=True):
        supported_states = ["FL"] + sorted(
            code for code in load_national_relative_state_indices() if code != "FL"
        )
        basics = st.columns([1, 1, 2])
        state = basics[0].selectbox("State", supported_states, key="property_state")
        property_zip = basics[1].text_input(
            "Property ZIP", max_chars=5, placeholder="34293", key="property_zip"
        )
        name = basics[2].text_input(
            "Estimate name", value="Untitled property estimate", key="property_name"
        )

        location_preview = property_location_preview(state, property_zip)
        if location_preview:
            st.success(location_preview)

        with st.expander("Optional property and calculation settings"):
            cols = st.columns(3)
            square_feet = cols[0].number_input(
                "Property sq ft (diagnostic only)", min_value=0.0, value=0.0,
                key="property_sqft",
            )
            year_built = cols[1].number_input(
                "Year built (0 = unknown)", min_value=0, max_value=2200,
                value=0, key="property_year",
            )
            finish = cols[2].selectbox(
                "Finish level", ["economy", "standard", "premium"], index=1,
                format_func=humanize, key="property_finish",
            )
            inspection = cols[0].selectbox(
                "Inspection completeness",
                [item.value for item in InspectionCompleteness],
                format_func=humanize, key="property_inspection",
            )
            structural = cols[1].checkbox(
                "Known structural work", value=False, key="property_structural"
            )
            contingency_percent = cols[2].number_input(
                "Project contingency %", min_value=0.0, max_value=100.0,
                value=15.0, key="property_contingency",
            )
            property_id = cols[0].text_input(
                "Property ID (for pilot tracking)", key="property_id"
            )
            project_id = cols[1].text_input(
                "Project ID (for pilot tracking)", key="project_id"
            )

    mode = st.radio(
        "How do you want to add work?",
        [EstimateMode.quick.value, EstimateMode.detailed.value],
        horizontal=True,
        format_func=lambda value: (
            "Quick choices" if value == EstimateMode.quick.value else "Full scope catalog"
        ),
        key="property_estimate_mode",
    )
    if mode == EstimateMode.quick.value:
        _render_quick_basket_builder(st)
    else:
        st.markdown('<div class="rb-step">Step 2</div>', unsafe_allow_html=True)
        st.markdown("## Choose the work")
        st.caption("Add approved scopes one at a time from the full catalog.")
        _render_add_detailed_scope(st, catalog, state)
    lines = _render_editable_basket(st, catalog, state)
    suggested_rate, suggested_reason = suggest_contingency(
        year_built=int(year_built) or None,
        scope_inputs=lines,
        inspection_completeness=InspectionCompleteness(inspection),
        structural_work=structural,
    )
    st.caption(
        f"Contingency check: {100 * suggested_rate:.0f}% suggested because "
        f"{suggested_reason.lower().rstrip('.')}. Selected: "
        f"{contingency_percent:.0f}%."
    )
    with st.expander("Optional photo documentation metadata"):
        photo_id = st.text_input("Photo identifier", key="property_photo_id")
        photo_caption = st.text_input("Photo caption", key="property_photo_caption")
        if st.button("Attach photo metadata", key="property_photo_add") and photo_id:
            photos = st.session_state.setdefault("property_photos", [])
            photos.append(PhotoReference(photo_id=photo_id, caption=photo_caption or None).model_dump(mode="json"))
    if not lines:
        return
    if st.button(
        "Calculate planning allowance", type="primary", width="stretch",
        key="property_calculate",
    ):
        try:
            estimate = calculate_property_estimate(
                PropertyEstimateInput(
                    property_estimate_id=st.session_state.get("property_current_id"),
                    name=name, property_id=property_id or None, project_id=project_id or None,
                    property_zip=property_zip, state=state,
                    property_square_feet=square_feet or None,
                    property_year_built=int(year_built) or None,
                    finish_level=finish, estimate_mode=mode,
                    inspection_completeness=inspection,
                    structural_work=structural,
                    selected_contingency_rate=contingency_percent / 100,
                    scope_lines=lines,
                    photos=[PhotoReference.model_validate(item) for item in st.session_state.get("property_photos", [])],
                ),
                catalog=catalog,
                median_price_table=load_construction_medians(),
            )
        except (ValidationError, ValueError, KeyError) as exc:
            st.error(f"Property estimate could not be calculated: {exc}")
        else:
            st.session_state["property_last_result"] = estimate.model_dump(mode="json")
    saved = st.session_state.get("property_last_result")
    if saved:
        estimate = PropertyEstimate.model_validate(saved)
        _render_property_results(st, estimate)
        _render_property_persistence_exports(st, estimate)
        _render_bid_outcome_comparison(st, estimate)
        _render_operational_learning(st, estimate)
        _render_underwriting(st, estimate)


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

        st.markdown("### 4. Confirm construction and job type")
        construction_family = construction_family_for(
            entry.category, entry.scope_name
        )
        catalog_subcategory = construction_subcategory_for(
            entry.material_class, entry.scope_id
        )
        construction_rule = geography_construction_rule(
            state=selected_state,
            construction_family=construction_family,
            catalog_subcategory=catalog_subcategory,
        )
        construction_subcategory = st.selectbox(
            "Construction subcategory",
            construction_rule.applicable_subcategories,
            index=construction_rule.applicable_subcategories.index(
                construction_rule.default_subcategory
            ),
            format_func=humanize,
            key="catalog_construction_subcategory",
            help=(
                "The state supplies an editable construction default. The selected "
                "construction system, rather than geography alone, determines the "
                "pricing hierarchy."
            ),
        )
        default_job_type = job_type_for(entry.operation, entry.work_action).value
        job_type = st.selectbox(
            "Job type",
            [default_job_type],
            format_func=humanize,
            key="catalog_job_type",
        )

        st.markdown("### 5. Add linkage and diagnostic ZIP")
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
        "construction_subcategory": construction_subcategory,
        "job_type": job_type,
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
                construction_subcategory=construction_subcategory,
                job_type=job_type,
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
                median_price_table=load_construction_medians(),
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
        page_title="RealBooks Rehab Calculator",
        page_icon="🏠",
        layout="centered",
        initial_sidebar_state="collapsed",
    )
    st.markdown(APP_CSS, unsafe_allow_html=True)
    st.markdown(
        """
        <div class="rb-hero">
          <small>Internal planning prototype</small>
          <h1>RealBooks Rehab Calculator</h1>
          <p>Build a scope-based planning allowance in three steps: add the property, choose the work, and review the controlled quantities.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption(
        "Planning allowance only — not a contractor quote or a deployment-approved "
        "production calculator."
    )

    planning_mode = st.radio(
        "Calculator view",
        PLANNING_MODES,
        horizontal=True,
        format_func=lambda value: PLANNING_MODE_LABELS[value],
        key="planning_mode",
        help=(
            "The rehab calculator is current. The observed-data comparison is a "
            "frozen legacy view retained for internal validation only."
        ),
    )
    if planning_mode == PLANNING_MODES[0]:
        _render_property_estimator(st)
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
