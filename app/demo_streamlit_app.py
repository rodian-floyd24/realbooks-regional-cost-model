"""RealBooks internal estimate demo — converged onto the canonical path.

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

# Only cleaned processed CSVs are accepted; the backfilled frame is preferred.
DATA_CANDIDATES = (
    Path("data/processed/k5_2023_with_purchase_channel.csv"),
    Path("data/processed/k5_2023_historical_transactions_cleaned.csv"),
)
DATA_SETUP_HINT = (
    "Expected Aaron's cleaned K5 transactions under `data/processed/`. Generate with "
    "`python scripts/prepare_k5_historical_transactions.py` (and optionally "
    "`python scripts/run_vendor_class_backfill.py`)."
)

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
        if path.exists() and path.parent == Path("data/processed"):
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


def main() -> None:  # pragma: no cover — streamlit shell over tested helpers
    import streamlit as st

    st.set_page_config(page_title="RealBooks rehab planning estimate", layout="centered")
    st.title("Rehab planning estimate (internal)")
    st.caption(
        "Sarasota-informed rehab planning estimates with uncertainty ranges. "
        "Directional planning figures — not contractor quotes; regional pricing "
        "is not validated with the current dataset."
    )

    transactions = load_transactions()
    if transactions is None:
        st.error(DATA_SETUP_HINT)
        return

    categories = sorted(transactions["service_category"].dropna().astype(str).unique())

    with st.form("estimate"):
        st.subheader("1 — What is the job?")
        service_category = st.selectbox("Service category", categories)
        subs = [""] + sub_categories_for(transactions, service_category)
        sub_category = st.selectbox("Item / refined category (optional)", subs) or None
        room_or_job_type = st.text_input("Room or job type (optional)") or None
        finish_tier = st.selectbox(
            "Finish tier (optional)", ["", "basic", "standard", "premium"]) or None
        quantity = st.number_input("Quantity (optional)", min_value=0.0, value=0.0) or None

        st.subheader("2 — How is it being purchased?")
        purchase_channel = st.selectbox(
            "Purchase channel",
            [c.value for c in PurchaseChannel],
            index=list(PurchaseChannel).index(PurchaseChannel.unknown),
        )

        st.subheader("3 — Where is the property? (adjustment, not the driver)")
        location = st.text_input("ZIP (or city)", value="")

        submitted = st.form_submit_button("Get planning range", type="primary")

    if not submitted:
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
        st.error(f"Invalid request: {exc.errors()[0].get('msg', exc)}")
        return

    if response.manual_review:
        st.error("MANUAL REVIEW RECOMMENDED — do not quote from this number.")

    low, high = response.range.low, response.range.high
    col_range, col_point = st.columns(2)
    with col_range:
        st.metric("Planning range (P10–P90)",
                  f"${low:,.0f} – ${high:,.0f}" if low is not None else "Unavailable")
    with col_point:
        st.metric("Expected (within that range)",
                  f"${response.predicted_cost:,.0f}"
                  if response.predicted_cost is not None else "Unavailable")

    st.write(
        f"**Confidence:** {response.confidence.level} — {response.confidence.reason}")
    st.write(
        f"**Support:** {response.support.real_rows} real observed rows "
        f"(operator-entered {response.support.operator_entered}, "
        f"backfilled {response.support.vendor_class_backfill}; "
        f"synthetic in training: {response.support.synthetic_rows_used_for_training})")
    st.write("**Basis:** " + FALLBACK_LEVEL_PLAIN.get(
        response.fallback_level, response.fallback_level))

    if response.warnings:
        with st.expander(f"Warnings ({len(response.warnings)})", expanded=True):
            for w in response.warnings:
                st.warning(w)


if __name__ == "__main__":  # pragma: no cover
    main()
