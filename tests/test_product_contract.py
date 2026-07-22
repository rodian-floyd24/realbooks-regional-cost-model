"""Phase-6 guardrails: product output contract, manual-review lane,
job-grain intervals, and the public-language rule."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from realbooks_cost_model.pricing import product_contract as pc


def _transactions(n: int = 40) -> pd.DataFrame:
    return pd.DataFrame([
        {"service_category": "repairs_maintenance", "sub_category": "general_materials",
         "amount": 80.0 + i * 5, "zip_code": "34293", "source_type": "live_transaction"}
        for i in range(n)
    ])


def _geo_reference() -> pd.DataFrame:
    return pd.DataFrame([
        {"zip_code": "34293", "county": "Sarasota", "cbsa": "North Port-Sarasota-Bradenton",
         "state": "FL", "latitude": 27.0, "longitude": -82.2},
    ])


def test_contract_shape_and_range_not_point() -> None:
    out = pc.product_estimate(
        "repairs_maintenance", "34293", _transactions(), _geo_reference(),
        sub_category="general_materials", purchase_channel="retail_materials",
    )
    assert set(out) >= {"estimate", "confidence", "support", "fallback_level",
                        "manual_review_recommended", "warnings"}
    est = out["estimate"]
    assert est["low"] is not None and est["high"] is not None and est["low"] < est["high"]
    assert out["fallback_level"] == "refined_service_category"
    assert out["support"]["real_rows"] == 40
    assert out["support"]["vendor_class_backfill"] == 0
    assert out["support"]["synthetic_rows_used_for_training"] == 0
    assert out["support"]["geography_status"] == "not_promoted"
    assert "planning estimate, not a contractor quote" in " ".join(out["warnings"])
    assert not out["manual_review_recommended"]


def test_support_block_counts_backfilled_provenance_from_frame() -> None:
    """Provenance counts are computed from purchase_channel_source, not
    asserted 'by construction': backfilled rows must be reported the moment
    the ADR 0011 lane produces them."""
    frame = _transactions(40)
    frame["purchase_channel_source"] = ["operator_entered"] * 34 + ["vendor_class_backfill"] * 6
    out = pc.product_estimate(
        "repairs_maintenance", "34293", frame, _geo_reference(),
        sub_category="general_materials", purchase_channel="retail_materials",
    )
    assert out["support"]["real_rows"] == 40
    assert out["support"]["operator_entered"] == 34
    assert out["support"]["vendor_class_backfill"] == 6


def test_no_cost_column_degrades_honestly_instead_of_crashing() -> None:
    """A frame with neither observed_cost nor amount must produce an honest
    no-range payload (the wrapped resolver already degrades), not a KeyError."""
    frame = pd.DataFrame([
        {"service_category": "repairs_maintenance", "zip_code": "34293",
         "source_type": "live_transaction"}
        for _ in range(10)
    ])
    out = pc.product_estimate("repairs_maintenance", "34293", frame, _geo_reference())
    assert out["estimate"]["low"] is None and out["estimate"]["high"] is None
    assert out["manual_review_recommended"]


def test_baseline_taxonomy_level_is_not_the_product_fallback_state() -> None:
    """Provenance logging needs the taxonomy level (service_category /
    refined_service_category), never product states like
    manual_review_required."""
    out = pc.product_estimate(
        "repairs_maintenance", "34293", _transactions(), _geo_reference(),
        sub_category="general_materials", purchase_channel="retail_materials",
    )
    assert out["baseline_taxonomy_level"] == "refined_service_category"

    unresolved = pc.product_estimate("septic", "34293", _transactions(0), _geo_reference())
    assert unresolved["fallback_level"] == "manual_review_required"
    assert unresolved["baseline_taxonomy_level"] == "service_category"


def test_recurring_categories_never_get_a_per_job_figure() -> None:
    """Recurring-billing categories are refused by job_grain_interval and
    routed to recurring_cost_summary — no surface can show them a job number."""
    table = pd.DataFrame(
        [{"service_category": "utilities", "job_type": "recurring_service_stream",
          "job_total_amount": 100.0 + i} for i in range(40)]
        + [{"service_category": "repairs_maintenance", "job_type": "project_episode",
            "job_total_amount": 500.0 + i} for i in range(15)]
    )

    for recurring in ("utilities", "landscaping", "pest_control", "pool_service"):
        refused = pc.job_grain_interval(table, recurring)
        assert refused["status"] == "RECURRING_BILLING_CATEGORY"
        assert refused["expected"] is None and refused["planning_range"] is None
        assert refused["route_to"] == "recurring_cost_summary"

    summary = pc.recurring_cost_summary(table, "utilities")
    assert summary["status"] == "ok"
    assert summary["object"] == "recurring_billing_summary"
    assert summary["typical_billing_event"] is not None
    assert "not a job estimate" in summary["note"]
    # Project categories still get the job-grain object.
    project = pc.job_grain_interval(table, "repairs_maintenance")
    assert project["status"] == "ok" and project["expected"] is not None


def test_job_grain_interval_counts_only_parseable_totals() -> None:
    """Unparseable job totals must not inflate n_jobs past the gate and then
    crash the quantile computation."""
    table = pd.DataFrame([
        {"service_category": "repairs_maintenance", "job_type": "project_episode",
         "job_total_amount": "not-a-number"}
        for _ in range(12)
    ])
    out = pc.job_grain_interval(table, "repairs_maintenance", min_n=10)
    assert out["status"] == "UNDERPOWERED"
    assert out["n_jobs"] == 0


def test_manual_review_flags_low_support_but_unknown_channel_is_capture_only() -> None:
    out = pc.product_estimate(
        "repairs_maintenance", "34293", _transactions(8), _geo_reference(),
        sub_category="general_materials", purchase_channel="unknown",
    )
    assert out["manual_review_recommended"]
    reasons = " ".join(out["manual_review_reasons"])
    assert "support below threshold" in reasons
    assert "purchase_channel unknown" not in reasons


def test_manual_review_flags_unseen_category() -> None:
    out = pc.product_estimate("septic", "34293", _transactions(), _geo_reference())
    assert out["manual_review_recommended"]
    assert any("unseen" in r or "no real support" in r for r in out["manual_review_reasons"])


def test_confidence_reason_quotes_support_not_authority() -> None:
    out = pc.product_estimate(
        "repairs_maintenance", "34293", _transactions(), _geo_reference(),
        sub_category="general_materials",
    )
    assert "40 similar real observed rows" in out["confidence"]["reason"]
    assert "not validated" in out["confidence"]["reason"].lower()


def _job_table() -> pd.DataFrame:
    rows = [{"service_category": "plumbing", "job_total_amount": 500.0 + 40 * i,
             "job_type": "project_episode"} for i in range(35)]
    rows += [{"service_category": "plumbing", "job_total_amount": 90.0,
              "job_type": "recurring_service_stream"}] * 20
    return pd.DataFrame(rows)


def test_job_grain_interval_uses_project_episodes_only() -> None:
    out = pc.job_grain_interval(_job_table(), "plumbing")
    assert out["status"] == "ok" and out["n_jobs"] == 35
    assert out["planning_range"][0] < out["expected"] < out["planning_range"][1]
    assert out["confidence"] == "medium"


def test_job_grain_interval_underpowered_is_honest() -> None:
    out = pc.job_grain_interval(_job_table().head(4), "plumbing")
    assert out["status"] == "UNDERPOWERED" and out["expected"] is None


# The banned public claims live HERE (the enforcement point) so product
# surfaces never contain the phrasings at all — no exemption logic needed.
FORBIDDEN_PUBLIC_PHRASES = (
    "validated regional ai pricing",
    "validated regional pricing",
    "ai regional rehab estimate",
    "validated pricing zone",
)


def test_public_language_guardrail_module_strings() -> None:
    allowed = pc.ALLOWED_PUBLIC_DESCRIPTION.lower()
    assert "planning estimates" in allowed and "uncertainty ranges" in allowed
    for phrase in FORBIDDEN_PUBLIC_PHRASES:
        assert phrase not in allowed


def test_public_language_guardrail_product_surfaces() -> None:
    """No product-facing surface (contract module, demo app, README) may
    make a banned validated-pricing claim until the geography guardrail
    clears. Do not add exemptions here — fix the copy instead."""
    surfaces = [Path("src/realbooks_cost_model/pricing/product_contract.py"),
                Path("app/demo_streamlit_app.py"), Path("README.md")]
    for path in surfaces:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8").lower()
        for phrase in FORBIDDEN_PUBLIC_PHRASES:
            assert phrase not in text, f"{path}: banned public phrase {phrase!r}"
