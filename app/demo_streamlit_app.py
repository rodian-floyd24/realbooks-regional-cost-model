"""RealBooks rehab planning interface — converged onto the canonical path.

Stage 3 of the estimate-workflow shipping loop. Every number on this page
originates from the Stage-2 service contract
(``serving.serve_and_capture`` → ``pricing.resolve_price_for_location``);
there is no second estimation path and no ``modeling``/``models`` estimator
import anywhere under ``app/``. Each submitted request is captured as
exactly one validated log record (Stage 4).

Design guard (scope → property context → geography): the form leads with
the job's scope; location comes last and the result panel names geography
as an adjustment/fallback, never the primary driver. The interval is the
product — the point estimate never renders without its range.

Run:  streamlit run app/demo_streamlit_app.py
"""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from pathlib import Path
import sys

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
for p in (str(PROJECT_ROOT), str(SRC_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from pydantic import ValidationError  # noqa: E402

from realbooks_cost_model.data.estimate_requests import EstimateRequestStore  # noqa: E402
from realbooks_cost_model.data.transaction_schema import PurchaseChannel  # noqa: E402
from realbooks_cost_model.serving.estimate_service import (  # noqa: E402
    EstimateRequest,
    EstimateResponse,
    JobContext,
    serve_and_capture,
)

# The reconciled canonical store is preferred; cleaned K5 frames remain safe
# local fallbacks for a checkout that has not run receipt promotion yet.
DATA_CANDIDATES = (
    PROJECT_ROOT / "outputs/canonical_expenses/transactions.csv",
    PROJECT_ROOT / "data/processed/k5_2023_with_purchase_channel.csv",
    PROJECT_ROOT / "data/processed/k5_2023_historical_transactions_cleaned.csv",
)
DATA_SETUP_HINT = (
    "No reconciled transaction data was found. Run the repository's canonical "
    "expense or K5 preparation workflow, then refresh this page."
)

PURCHASE_CHANNEL_OPTIONS = {
    "Contractor or service provider": PurchaseChannel.contracted_service.value,
    "Materials purchased directly": PurchaseChannel.retail_materials.value,
    "Not sure": PurchaseChannel.unknown.value,
}

CONFIDENCE_PLAIN = {
    "high": ("Stronger evidence", "The estimate is backed by a well-supported comparison set."),
    "medium": ("Useful for planning", "Use the range for budgeting and confirm it with bids."),
    "low": ("Early planning only", "The evidence is limited or broad, so get a quote before deciding."),
    "none": ("Insufficient evidence", "There is not enough comparable data to rely on this estimate."),
}

APP_CSS = """
<style>
    :root {
        --rb-ink: #17332d;
        --rb-muted: #61716c;
        --rb-line: #dce5e1;
        --rb-paper: #ffffff;
        --rb-soft: #f3f7f5;
        --rb-mint: #d9f0e4;
        --rb-green: #1f6b52;
        --rb-coral: #d96b4b;
        --rb-gold: #b7791f;
    }
    .stApp { background: #f7faf8; color: var(--rb-ink); }
    .block-container { max-width: 1040px; padding-top: 2.25rem; padding-bottom: 4rem; }
    header[data-testid="stHeader"] { background: transparent; }
    [data-testid="stToolbar"], #MainMenu, footer { visibility: hidden; }
    h1, h2, h3, p, label, [data-testid="stMarkdownContainer"] { color: var(--rb-ink); }
    .rb-hero { padding: 1.2rem 0 1.5rem; }
    .rb-eyebrow {
        color: var(--rb-green); font-size: .78rem; font-weight: 750;
        letter-spacing: .12em; text-transform: uppercase; margin-bottom: .65rem;
    }
    .rb-hero h1 {
        font-size: clamp(2.25rem, 5vw, 4rem); line-height: 1.01;
        letter-spacing: -.055em; margin: 0; max-width: 760px;
    }
    .rb-hero p {
        color: var(--rb-muted); font-size: 1.08rem; line-height: 1.65;
        max-width: 680px; margin: 1rem 0 0;
    }
    [data-testid="stVerticalBlockBorderWrapper"] {
        background: var(--rb-paper); border-color: var(--rb-line) !important;
        border-radius: 20px; box-shadow: 0 10px 35px rgba(23, 51, 45, .05);
    }
    .rb-step {
        display: flex; gap: .75rem; align-items: flex-start;
        padding: .15rem 0 .5rem;
    }
    .rb-step-number {
        width: 1.75rem; height: 1.75rem; border-radius: 999px;
        display: grid; place-items: center; flex: 0 0 auto;
        color: var(--rb-green); background: var(--rb-mint); font-weight: 800;
        font-size: .82rem;
    }
    .rb-step-copy strong { display: block; font-size: 1rem; }
    .rb-step-copy span { color: var(--rb-muted); font-size: .88rem; }
    div[data-testid="stButton"] button[kind="primary"] {
        min-height: 3.15rem; border-radius: 12px; border: 0;
        background: var(--rb-green); font-weight: 750; letter-spacing: .01em;
    }
    div[data-testid="stButton"] button[kind="primary"]:hover { background: #18533f; }
    .rb-result {
        background: var(--rb-ink); color: #fff; border-radius: 22px;
        padding: clamp(1.4rem, 4vw, 2.25rem); margin-top: .25rem;
        box-shadow: 0 18px 50px rgba(23, 51, 45, .16);
    }
    .rb-result * { color: #fff; }
    .rb-result-kicker {
        color: #b8d2c8; font-size: .76rem; font-weight: 800;
        letter-spacing: .12em; text-transform: uppercase;
    }
    .rb-budget {
        font-size: clamp(2.6rem, 8vw, 4.7rem); line-height: 1;
        letter-spacing: -.055em; font-weight: 780; margin: .6rem 0 .2rem;
    }
    .rb-budget-label { color: #d7e6e0; font-size: 1rem; }
    .rb-result-grid {
        display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 1rem; margin-top: 1.8rem;
    }
    .rb-result-stat {
        border-top: 1px solid rgba(255,255,255,.18); padding-top: .9rem;
    }
    .rb-result-stat span { display: block; color: #b8d2c8; font-size: .78rem; }
    .rb-result-stat strong { display: block; font-size: 1.22rem; margin-top: .2rem; }
    .rb-range { margin-top: 1.6rem; }
    .rb-range-track {
        height: .55rem; background: rgba(255,255,255,.15); border-radius: 999px;
        position: relative; margin: .65rem .2rem .45rem;
    }
    .rb-range-track::before {
        content: ""; position: absolute; inset: 0; border-radius: inherit;
        background: linear-gradient(90deg, #8bd3b0, #f0c96e);
    }
    .rb-range-marker {
        position: absolute; top: 50%; width: 1rem; height: 1rem;
        transform: translate(-50%, -50%); border: 3px solid #fff;
        border-radius: 999px; background: var(--rb-coral); box-shadow: 0 2px 8px rgba(0,0,0,.25);
    }
    .rb-range-labels { display: flex; justify-content: space-between; color: #d7e6e0; font-size: .8rem; }
    .rb-callout {
        border-radius: 15px; padding: 1rem 1.1rem; margin: 1rem 0;
        border: 1px solid var(--rb-line); background: var(--rb-paper);
    }
    .rb-callout strong { display: block; margin-bottom: .2rem; }
    .rb-callout p { color: var(--rb-muted); margin: 0; line-height: 1.5; }
    .rb-review { border-left: 5px solid var(--rb-coral); }
    .rb-ready { border-left: 5px solid var(--rb-green); }
    .rb-caption { color: var(--rb-muted); font-size: .82rem; line-height: 1.55; }
    @media (max-width: 700px) {
        .block-container { padding-top: 1rem; }
        .rb-result-grid { grid-template-columns: 1fr; }
        .rb-hero h1 { font-size: 2.45rem; }
    }
</style>
"""

FALLBACK_LEVEL_PLAIN = {
    "zip": "Estimate is grounded in transactions from this exact ZIP.",
    "nearest_zip": "Geography adjustment: no support at this ZIP; a nearby credible ZIP was used.",
    "zone": "Geography adjustment: served from a provisional zone (experimental, not validated).",
    "county": "Geography adjustment: served from county-level support (regional fallback).",
    "cbsa": "Geography adjustment: served from metro-level support (regional fallback).",
    "state": "Geography adjustment: served from state-level support (broad fallback).",
    "refined_service_category": "Served from the refined job-category baseline (no geographic differentiation).",
    "service_category": "Served from the broad category baseline (no geographic differentiation).",
    "service_category_baseline": "Served from the broad category baseline (no geographic differentiation).",
    "synthetic_scenario_prior": "Planning prior only — no real observations back this number.",
    "manual_review_required": "No defensible estimate — manual review required.",
}


def load_transactions() -> pd.DataFrame | None:
    for path in DATA_CANDIDATES:
        if path.exists():
            try:
                return pd.read_csv(path, dtype={"zip_code": "string"})
            except (OSError, ValueError):
                continue
    return None


def build_geo_reference(transactions: pd.DataFrame) -> pd.DataFrame:
    """Reference derived from the observed data itself — no invented
    geography, no ZIP-grid expansion (G2).

    Column names follow the resolver's support keys (``county_name``,
    ``state``). No CBSA *code* exists in the cleaned data, so the cbsa tier
    is honestly skipped rather than fed a name in a code field; the metro
    name rides along as context only.
    """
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


def sub_categories_for(transactions: pd.DataFrame, category: str) -> list[str]:
    rows = transactions[transactions["service_category"].astype(str) == category]
    subs = rows.get("sub_category")
    if subs is None:
        return []
    return sorted(subs.dropna().astype(str).unique())


def humanize(value: str | None) -> str:
    """Turn controlled snake-case values into concise interface labels."""
    if value is None or not str(value).strip():
        return "All work in this category"
    return str(value).strip().replace("_", " ").title()


def result_view_model(response: EstimateResponse) -> dict[str, object]:
    """Convert the serving contract into simple, deterministic display copy."""
    low = response.range.low
    high = response.range.high
    point = response.predicted_cost
    if low is not None and high is not None and point is not None and high > low:
        marker = max(3.0, min(97.0, 100.0 * (point - low) / (high - low)))
    else:
        marker = 50.0
    confidence_title, confidence_body = CONFIDENCE_PLAIN.get(
        response.confidence.level,
        (humanize(response.confidence.level), response.confidence.reason),
    )
    if response.manual_review:
        action_title = "Confirm this scope before committing funds"
        action_body = (
            "Comparable evidence is limited or the range needs human review. "
            "Use this only as an early allowance and get a contractor quote."
        )
    else:
        action_title = "Use the upper end as the working allowance"
        action_body = (
            "Carry the top of the range in the rehab budget, then replace it "
            "with a written quote when the scope is finalized."
        )
    return {
        "low": low,
        "high": high,
        "point": point,
        "marker_pct": marker,
        "confidence_title": confidence_title,
        "confidence_body": confidence_body,
        "action_title": action_title,
        "action_body": action_body,
        "manual_review": response.manual_review,
    }


def currency(value: float | None) -> str:
    """Format an estimate for people, without displaying false cents."""
    return "Unavailable" if value is None else f"${value:,.0f}"


def _step(number: int, title: str, helper: str) -> str:
    return (
        '<div class="rb-step">'
        f'<div class="rb-step-number">{number}</div>'
        '<div class="rb-step-copy">'
        f'<strong>{escape(title)}</strong><span>{escape(helper)}</span>'
        "</div></div>"
    )


def _render_result(st: object, response: EstimateResponse, scope_label: str, location: str) -> None:
    """Render a result with range-first hierarchy and decision guidance."""
    view = result_view_model(response)
    st.markdown("## Your planning range")
    st.caption(f"{scope_label} · property ZIP {location}")
    st.markdown(
        f"""
        <section class="rb-result" aria-label="Rehab estimate result">
            <div class="rb-result-kicker">Conservative working budget</div>
            <div class="rb-budget">{currency(view['high'])}</div>
            <div class="rb-budget-label">Plan up to this amount until you have a written quote.</div>
            <div class="rb-result-grid">
                <div class="rb-result-stat">
                    <span>Likely cost</span><strong>{currency(view['point'])}</strong>
                </div>
                <div class="rb-result-stat">
                    <span>Planning range</span>
                    <strong>{currency(view['low'])} – {currency(view['high'])}</strong>
                </div>
            </div>
            <div class="rb-range">
                <div class="rb-range-track">
                    <div class="rb-range-marker" style="left:{float(view['marker_pct']):.1f}%"></div>
                </div>
                <div class="rb-range-labels">
                    <span>{currency(view['low'])}</span><span>{currency(view['high'])}</span>
                </div>
            </div>
        </section>
        """,
        unsafe_allow_html=True,
    )

    callout_class = "rb-review" if view["manual_review"] else "rb-ready"
    st.markdown(
        f"""
        <div class="rb-callout {callout_class}">
            <strong>{escape(str(view['action_title']))}</strong>
            <p>{escape(str(view['action_body']))}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    evidence, method = st.columns(2)
    with evidence:
        st.markdown("#### Evidence quality")
        st.markdown(f"**{view['confidence_title']}**")
        st.caption(str(view["confidence_body"]))
        st.caption(f"Based on {response.support.real_rows:,} comparable observed cost rows.")
    with method:
        st.markdown("#### Estimate basis")
        st.markdown(FALLBACK_LEVEL_PLAIN.get(response.fallback_level, humanize(response.fallback_level)))
        st.caption("Scope is the primary signal. Location is used only through the governed fallback path.")

    with st.expander("Important limits and calculation details"):
        st.markdown(
            "This is a planning estimate, not a contractor quote. The range is the "
            "decision aid; the likely-cost figure should not be used by itself."
        )
        st.markdown(f"**Model confidence:** {humanize(response.confidence.level)}")
        st.markdown(f"**Why:** {response.confidence.reason}")
        for warning in response.warnings:
            st.markdown(f"- {warning}")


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
    store: EstimateRequestStore | None = None,
) -> EstimateResponse:
    """The demo's single estimation entry point: Stage-2 contract only."""
    request = EstimateRequest(
        location=location,
        service_category=service_category,
        sub_category=sub_category,
        job_context=JobContext(
            room_or_job_type=room_or_job_type,
            finish_tier=finish_tier,
            quantity=quantity,
        ),
        purchase_channel=PurchaseChannel(purchase_channel),
    )
    return serve_and_capture(
        request,
        transactions,
        build_geo_reference(transactions),
        store=store or EstimateRequestStore(),
        ts_request=datetime.now(timezone.utc),
    )


def main() -> None:  # pragma: no cover — Streamlit shell over tested helpers
    import streamlit as st

    st.set_page_config(
        page_title="RealBooks Rehab Estimator",
        page_icon="🏠",
        layout="centered",
        initial_sidebar_state="collapsed",
    )
    st.markdown(APP_CSS, unsafe_allow_html=True)
    st.markdown(
        """
        <div class="rb-hero">
            <div class="rb-eyebrow">RealBooks Rehab Estimator</div>
            <h1>Plan the work with a range, not a guess.</h1>
            <p>Choose one rehab scope and get a Sarasota-informed working budget, an honest uncertainty range, and a clear next step.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    transactions = load_transactions()
    if transactions is None:
        st.error(DATA_SETUP_HINT)
        return

    categories = sorted(transactions["service_category"].dropna().astype(str).unique())

    with st.container(border=True):
        st.markdown(_step(1, "Choose the work", "Start with the scope — it drives the estimate."), unsafe_allow_html=True)
        service_category = st.selectbox(
            "Rehab category",
            categories,
            format_func=humanize,
            label_visibility="collapsed",
        )
        subs = [""] + sub_categories_for(transactions, service_category)
        sub_category = st.selectbox(
            "Refine the work",
            subs,
            format_func=humanize,
            help="A more specific choice is used only when the data supports it.",
        ) or None

        st.markdown(_step(2, "Tell us how it will be purchased", "This records useful context without asking for vendor details."), unsafe_allow_html=True)
        purchase_label = st.radio(
            "Purchase method",
            list(PURCHASE_CHANNEL_OPTIONS),
            horizontal=True,
            label_visibility="collapsed",
        )
        purchase_channel = PURCHASE_CHANNEL_OPTIONS[purchase_label]

        with st.expander("Add optional job context"):
            st.caption("These details are captured for review and future model improvement; they do not create false precision today.")
            room_or_job_type = st.text_input(
                "Room or job type",
                placeholder="e.g., Primary bathroom",
            ) or None
            finish_label = st.selectbox(
                "Finish level",
                ["Not specified", "Basic", "Standard", "Premium"],
            )
            finish_tier = None if finish_label == "Not specified" else finish_label.lower()
            quantity = st.number_input(
                "Quantity (optional)",
                min_value=0.0,
                value=0.0,
                step=1.0,
                help="Leave at zero when a comparable quantity is not known.",
            ) or None

        st.markdown(_step(3, "Add the property ZIP", "Location is a fallback adjustment, not the main driver."), unsafe_allow_html=True)
        location = st.text_input(
            "Property ZIP code",
            value="",
            max_chars=5,
            placeholder="e.g., 34293",
            help="Use a five-digit ZIP for the clearest support and fallback explanation.",
            label_visibility="collapsed",
        )
        submitted = st.button("Calculate planning range", type="primary", use_container_width=True)

    if not submitted:
        st.markdown(
            '<p class="rb-caption">Built from reconciled RealBooks cost history. External cost guides and synthetic examples do not count as observed transaction evidence.</p>',
            unsafe_allow_html=True,
        )
        return
    try:
        response = run_estimate(
            transactions,
            service_category=service_category,
            sub_category=sub_category,
            room_or_job_type=room_or_job_type,
            finish_tier=finish_tier,
            quantity=quantity,
            purchase_channel=purchase_channel,
            location=location,
        )
    except ValidationError as exc:
        message = exc.errors()[0].get("msg", str(exc))
        st.error(f"Check the property ZIP and try again. {message}")
        return

    scope_label = humanize(sub_category or service_category)
    _render_result(st, response, scope_label, location)
    st.markdown(
        '<p class="rb-caption">What this shows: an auditable planning range from observed cost history. What remains deferred: precise regional adjustments and quote-level scope pricing until broader evidence supports them.</p>',
        unsafe_allow_html=True,
    )


if __name__ == "__main__":  # pragma: no cover
    main()
