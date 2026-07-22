"""Phase-6 product output contract (promotion & provenance loop).

The product surface returns a **range with confidence, support, and
warnings** — never a point estimate presented as a regional AI price. This
module wraps the canonical resolver
(`resolve_price_for_location`) and adds:

- an empirical planning range (P10–P90 of the rows behind the baseline
  level actually used, mirroring the Phase-5 interval convention);
- a support block with `purchase_channel_source` counts (backfill is 0 by
  construction while the Phase-4 gate is closed) and geography status;
- a manual-review lane (`manual_review_recommended` + reasons);
- job-grain intervals (Expected / Planning range / Confidence) from the
  job-episode table, the grain rehab budgeting actually uses.

Public-language guardrail: product copy may describe "Sarasota-informed
rehab planning estimates with uncertainty ranges"; it may NOT make the
banned validated-pricing claims until the geography guardrail clears
(>=2 metros x >=100 real observed rows). The ban list and its scan live
in tests/test_product_contract.py.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from realbooks_cost_model.data.transaction_schema import (
    RECURRING_SERVICE_CATEGORIES,
    PurchaseChannelSource,
)
from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location
from realbooks_cost_model.pricing.geographic_support import exclude_non_observed_sources
from realbooks_cost_model.taxonomy.refined_categories import base_refined_label

# ---------------------------------------------------------------------------
# Public-language guardrail. The forbidden-claim list lives in
# tests/test_product_contract.py (the enforcement point) so product surfaces
# — including this module — never contain the banned phrasings at all.
# ---------------------------------------------------------------------------
ALLOWED_PUBLIC_DESCRIPTION = (
    "Sarasota-informed rehab planning estimates with uncertainty ranges."
)

STANDARD_WARNINGS = (
    "This is a planning estimate, not a contractor quote.",
    "Regional pricing is not validated with the current dataset.",
    "Large jobs may require manual review.",
)

# Manual-review thresholds (engineering constants, strengthen-only).
MIN_SUPPORT_FOR_AUTO = 25
MAX_INTERVAL_RATIO = 25.0       # high/low beyond this is "too wide"
LARGE_JOB_THRESHOLD_USD = 10_000.0


def _planning_range(rows: pd.Series) -> tuple[float, float] | None:
    costs = pd.to_numeric(rows, errors="coerce").dropna()
    costs = costs[costs >= 0]
    if len(costs) < 5:
        return None
    q10, q90 = (float(x) for x in np.quantile(costs, [0.10, 0.90]))
    return round(q10, 2), round(q90, 2)


def _support_rows(observed: pd.DataFrame, service: str, sub_category: str | None,
                  taxonomy: dict[str, Any]) -> pd.DataFrame:
    cat = observed["service_category"].astype(str).str.strip().str.lower()
    if taxonomy.get("level") == "refined_service_category":
        sub = observed["sub_category"] if "sub_category" in observed.columns else pd.Series(
            [None] * len(observed), index=observed.index)
        labels = pd.Series(
            [base_refined_label(c, s) for c, s in zip(cat, sub)], index=observed.index)
        return observed[labels == taxonomy["label"]]
    return observed[cat == service]


def _provenance_support(support_rows: pd.DataFrame, real_rows: int) -> dict[str, Any]:
    """Honest provenance counts for the support block.

    Counts come from the frame's ``purchase_channel_source`` column rather
    than being asserted "by construction": with ADR 0011 accepted, rows marked
    ``vendor_class_backfill`` can legitimately exist, and this block must
    report them the moment they appear. Rows without the column predate the
    provenance split and count as operator-entered (the forward-intake
    default in ``data/transaction_schema.py``).
    """
    backfilled = 0
    if not support_rows.empty and "purchase_channel_source" in support_rows.columns:
        source = support_rows["purchase_channel_source"].astype(str)
        backfilled = int(
            (source == PurchaseChannelSource.vendor_class_backfill.value).sum()
        )
    return {
        "real_rows": real_rows,
        "operator_entered": real_rows - backfilled,
        "vendor_class_backfill": backfilled,
        "synthetic_rows_used_for_training": 0,  # ADR 0010: never in training
        "geography_status": "not_promoted",
    }


def product_estimate(
    service_category: str,
    zip_code: str | int,
    transactions: pd.DataFrame,
    geo_reference: pd.DataFrame,
    *,
    sub_category: str | None = None,
    purchase_channel: str = "unknown",
    quantity: float | None = None,
    unit: str | None = None,
    finish_level: str | None = None,
    synthetic_scenario_priors: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Resolve one product-facing planning estimate under the output contract."""
    service = str(service_category).strip().lower()
    payload = resolve_price_for_location(
        service, zip_code, transactions, geo_reference,
        sub_category=sub_category,
        synthetic_scenario_priors=synthetic_scenario_priors,
    )
    taxonomy = (payload.get("metadata") or {}).get("baseline_taxonomy") or {
        "level": "service_category", "label": service, "reason": "n/a", "support_count": 0}

    observed = exclude_non_observed_sources(transactions) if not transactions.empty else transactions
    cost_col = (
        "observed_cost" if "observed_cost" in observed.columns
        else "amount" if "amount" in observed.columns
        else None
    )
    support_rows = _support_rows(observed, service, sub_category, taxonomy) if not observed.empty else observed
    real_rows = int(len(support_rows))
    # cost_col can be None on a frame with no cost column at all; the wrapped
    # resolver already degrades honestly, so the range does too (no KeyError).
    interval = _planning_range(support_rows[cost_col]) if (real_rows and cost_col) else None

    synthetic_used = payload.get("estimate_source") == "synthetic_scenario_prior"
    point = payload.get("final_estimate")

    # fallback level in product terms
    if synthetic_used:
        fallback_level = "synthetic_scenario_prior"
    elif taxonomy.get("level") == "refined_service_category":
        fallback_level = "refined_service_category"
    elif payload.get("selected_geo_level") == "unresolved":
        fallback_level = "manual_review_required"
    else:
        fallback_level = "service_category"

    # manual-review lane
    review_reasons: list[str] = []
    if real_rows < MIN_SUPPORT_FOR_AUTO:
        review_reasons.append(f"support below threshold (n={real_rows} < {MIN_SUPPORT_FOR_AUTO})")
    if interval and interval[0] > 0 and (interval[1] / interval[0]) > MAX_INTERVAL_RATIO:
        review_reasons.append("planning range too wide for automated use")
    if point is not None and point > LARGE_JOB_THRESHOLD_USD:
        review_reasons.append(f"estimate exceeds large-job threshold (${LARGE_JOB_THRESHOLD_USD:,.0f})")
    if service not in set(observed.get("service_category", pd.Series(dtype=str)).astype(str).str.strip().str.lower()):
        review_reasons.append("service category unseen in observed data")
    # Purchase channel is captured for future evaluation but the candidate was
    # rejected on the vendor holdout.  An unanswered, non-load-bearing field
    # must not force manual review or imply that it changes today's estimate.
    if synthetic_used or point is None:
        review_reasons.append("no real support; planning prior or unresolved")

    confidence_level = payload.get("confidence") or "none"
    warnings = list(STANDARD_WARNINGS) + list(payload.get("warnings") or [])

    return {
        "estimate": {
            "point_estimate": (round(float(point), 2) if point is not None else None),
            "low": (interval[0] if interval else None),
            "high": (interval[1] if interval else None),
            "currency": "USD",
        },
        "confidence": {
            "level": confidence_level,
            "reason": (
                f"Based on {real_rows} similar real observed rows "
                f"({taxonomy.get('level')}). Geography is not validated."
            ),
        },
        "support": _provenance_support(support_rows, real_rows),
        "fallback_level": fallback_level,
        # The taxonomy level is its own field: fallback_level carries product
        # states ("manual_review_required", "synthetic_scenario_prior") that
        # must never be logged as a baseline taxonomy level.
        "baseline_taxonomy_level": taxonomy.get("level", "service_category"),
        "baseline_reason": taxonomy.get("reason"),
        "manual_review_recommended": bool(review_reasons),
        "manual_review_reasons": review_reasons,
        "warnings": warnings,
        "fallback_trace": list(payload.get("fallback_trace") or []),
        "resolver_version": str(payload.get("resolver_version", "unknown")),
        "pricing_schema_version": str(
            payload.get("pricing_schema_version", "unknown")
        ),
        "resolver": {
            "selected_geo_level": payload.get("selected_geo_level"),
            "support_count": payload.get("support_count"),
            "credibility_weight": payload.get("credibility_weight"),
            "estimate_source": payload.get("estimate_source"),
        },
        "scope_echo": {
            "service_category": service, "sub_category": sub_category,
            "purchase_channel": purchase_channel, "quantity": quantity,
            "unit": unit, "finish_level": finish_level,
        },
    }


def recurring_cost_summary(job_table: pd.DataFrame, service_category: str,
                           min_n: int = 10) -> dict[str, Any]:
    """Typical billing-event cost for a recurring service category.

    Recurring categories (utilities, landscaping, pest control, pool service)
    bill in streams, not jobs: the honest product object is "typical billing
    event" with a range — never an expected per-job figure.
    """
    service = str(service_category).strip().lower()
    events = job_table[
        (job_table["service_category"].astype(str).str.strip().str.lower() == service)
        & (job_table.get("job_type", "") == "recurring_service_stream")
    ]
    totals = pd.to_numeric(events["job_total_amount"], errors="coerce").dropna()
    n = int(len(totals))
    base = {"service_category": service, "object": "recurring_billing_summary",
            "n_billing_events": n,
            "note": "Recurring service billing — typical billing-event cost, not a job estimate."}
    if n < min_n:
        return {**base, "status": "UNDERPOWERED", "needed": min_n - n,
                "typical_billing_event": None, "billing_range": None, "confidence": "none"}
    q10, q90 = (float(x) for x in np.quantile(totals, [0.10, 0.90]))
    return {**base, "status": "ok",
            "typical_billing_event": round(float(totals.median()), 2),
            "billing_range": [round(q10, 2), round(q90, 2)],
            "confidence": "medium" if n >= 30 else "low"}


def job_grain_interval(job_table: pd.DataFrame, service_category: str,
                       min_n: int = 10) -> dict[str, Any]:
    """Expected / Planning range / Confidence at job-episode grain.

    Consumes the job-level table (pipelines/build_job_level_table.py),
    project episodes only — recurring service billing is a different object.
    Recurring categories are refused outright and routed to
    ``recurring_cost_summary`` so no surface can show them a per-job figure.
    """
    service = str(service_category).strip().lower()
    if service in RECURRING_SERVICE_CATEGORIES:
        return {"service_category": service, "n_jobs": 0,
                "status": "RECURRING_BILLING_CATEGORY",
                "expected": None, "planning_range": None, "confidence": "none",
                "route_to": "recurring_cost_summary"}
    jobs = job_table[
        (job_table["service_category"].astype(str).str.strip().str.lower() == service)
        & (job_table.get("job_type", "project_episode") == "project_episode")
    ]
    # n counts jobs with a parseable total: unparseable rows must not inflate
    # n_jobs past the gate and then crash the quantile on an empty series.
    totals = pd.to_numeric(jobs["job_total_amount"], errors="coerce").dropna()
    n = int(len(totals))
    if n < min_n:
        return {"service_category": service, "n_jobs": n, "status": "UNDERPOWERED",
                "needed": min_n - n, "expected": None, "planning_range": None,
                "confidence": "none"}
    q10, q90 = (float(x) for x in np.quantile(totals, [0.10, 0.90]))
    confidence = "medium" if n >= 30 else "low"
    return {
        "service_category": service, "n_jobs": n, "status": "ok",
        "expected": round(float(totals.median()), 2),
        "planning_range": [round(q10, 2), round(q90, 2)],
        "confidence": confidence,
    }
