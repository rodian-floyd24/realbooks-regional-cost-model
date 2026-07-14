"""Stage-3 exit criteria: demo convergence onto the canonical path.

The spec's exit is threefold: (1) zero live `models//modeling/` estimator
callers under app/; (2) the demo's numbers originate from the Stage-2
contract only; (3) the three Stage-2 cases render with honest surfacing.
Plus the design guard: scope leads, geography last.

(This file previously guarded the pre-convergence demo surface —
GroupedMedianEstimator entry points — which Stage 3 removed by mandate.)
"""

from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pandas as pd

# Load by file path: the repo root is not importable as a package on a CI
# checkout (pytest pythonpath is ["src"] only).
_APP_PATH = Path(__file__).resolve().parents[1] / "app" / "demo_streamlit_app.py"
_spec = spec_from_file_location("demo_streamlit_app_converged", _APP_PATH)
assert _spec is not None and _spec.loader is not None
demo = module_from_spec(_spec)
_spec.loader.exec_module(demo)

APP_DIR = Path("app")


def test_zero_bypass_estimator_callers_under_app() -> None:
    """Spec exit: grep for GroupedMedianEstimator (and any models//modeling/
    estimator import) under app/ returns zero live callers."""
    offenders = []
    for path in APP_DIR.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for needle in ("GroupedMedianEstimator",
                       "realbooks_cost_model.modeling",
                       "realbooks_cost_model.models"):
            if needle in text:
                offenders.append((str(path), needle))
    assert not offenders, f"demo bypass reappeared: {offenders}"


def test_docstring_declares_convergence_not_disclaimer() -> None:
    doc = demo.__doc__ or ""
    assert "resolve_price_for_location" in doc
    assert "supporting layer, not the canonical" not in doc


def test_scope_leads_geography_last_in_form() -> None:
    text = Path("app/demo_streamlit_app.py").read_text(encoding="utf-8")
    assert text.index("Choose the work") < text.index("Add the property ZIP")


def test_interface_is_range_first_and_keeps_dynamic_scope_controls() -> None:
    text = Path("app/demo_streamlit_app.py").read_text(encoding="utf-8")
    assert "Conservative working budget" in text
    assert "Planning range" in text
    assert "Likely cost" in text
    # Widgets stay outside a form so refining the category updates immediately.
    assert "with st.form" not in text
    assert 'st.button("Calculate planning range"' in text


def test_plain_labels_and_currency_are_deterministic() -> None:
    assert demo.humanize("contractor_labor") == "Contractor Labor"
    assert demo.humanize("") == "All work in this category"
    assert demo.currency(2485.5) == "$2,486"
    assert demo.currency(None) == "Unavailable"


def _tx(zip_code: str, n: int, sub: str | None = "general_materials") -> pd.DataFrame:
    return pd.DataFrame([
        {"service_category": "repairs_maintenance", "sub_category": sub,
         "amount": 90.0 + i, "zip_code": zip_code, "county": "Sarasota",
         "metro_area": "North Port-Sarasota-Bradenton", "state": "FL",
         "source_type": "live_transaction"} for i in range(n)
    ])


def _run(tx: pd.DataFrame, tmp_path, **overrides):
    from realbooks_cost_model.data.estimate_requests import EstimateRequestStore
    store = EstimateRequestStore(tmp_path / "capture.csv")
    kwargs = dict(service_category="repairs_maintenance", sub_category="general_materials",
                  room_or_job_type=None, finish_tier=None, quantity=None,
                  purchase_channel="retail_materials", location="34293", store=store)
    kwargs.update(overrides)
    return demo.run_estimate(tx, **kwargs), store


def test_case_a_well_supported_renders_range_and_no_banner(tmp_path) -> None:
    response, store = _run(_tx("34293", 40), tmp_path)
    assert response.fallback_level == "zip"
    assert response.range.low is not None and response.range.low < response.range.high
    assert not response.manual_review
    assert len(store.load()) == 1  # capture wired: exactly one record


def test_case_b_low_support_flags_review(tmp_path) -> None:
    response, _ = _run(_tx("34293", 6), tmp_path)
    assert response.manual_review
    assert response.support.real_rows == 6
    view = demo.result_view_model(response)
    assert view["manual_review"] is True
    assert "contractor quote" in str(view["action_body"])
    assert 3.0 <= float(view["marker_pct"]) <= 97.0


def test_case_c_geography_fallback_named_plainly(tmp_path) -> None:
    # repairs support lives at 34293; 34240 exists in the data (hence the
    # derived geo reference) only via another category -> county tier serves
    other = pd.DataFrame([{
        "service_category": "landscaping", "sub_category": None, "amount": 120.0,
        "zip_code": "34240", "county": "Sarasota",
        "metro_area": "North Port-Sarasota-Bradenton", "state": "FL",
        "source_type": "live_transaction"}] * 3)
    tx = pd.concat([_tx("34293", 25, sub=None), other], ignore_index=True)
    response, _ = _run(tx, tmp_path, sub_category=None, location="34240")
    assert response.fallback_level in {"nearest_zip", "zone", "county", "cbsa", "state"}
    plain = demo.FALLBACK_LEVEL_PLAIN[response.fallback_level].lower()
    assert "adjustment" in plain or "fallback" in plain


def test_geo_reference_derived_from_data_only() -> None:
    ref = demo.build_geo_reference(_tx("34293", 5))
    assert list(ref["zip_code"]) == ["34293"]  # no grid expansion (G2)
    assert set(ref.columns) == {"zip_code", "county_name", "cbsa_name", "state"}
