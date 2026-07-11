"""Refined service-category vocabulary — promoted to the canonical lane.

Promotion record (Phase 2, promotion & provenance loop, 2026-07-08): this
vocabulary is the first candidate to clear the docs/EVALUATION_PROTOCOL.md
promotion bar on a fresh protocol run (7.13% MAE improvement, 95% of
splits, bootstrap 95% CI [28.11, 34.73] > 0; see
``outputs/loop_status/refined_category_protocol.json``) and it survives
grouped validation in every held-out mode. The derivation logic moved here
verbatim from ``analysis/category_refinement.py`` (which now imports it
back) so the canonical pricing lane never depends on the analysis lane.

Labels are built ONLY from prediction-time-safe fields
(``service_category`` x ``sub_category``); sparse labels collapse back to
the broad category so the taxonomy never introduces under-supported
levels. ``sourced-and-wired != informative``: the resolver's use of this
vocabulary is gated on the committed protocol JSON, test-enforced in
``tests/test_refined_category_promotion.py``.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

REFINED_LABEL_MIN_SUPPORT = 30  # the evaluated attach_refined_category configuration

# Controlled refined-label vocabulary (service_category x sub_category).
_REPAIRS_SUB = {
    "general_materials": "repairs_general_materials",
    "flooring_materials": "repairs_flooring_materials",
    "kitchen_bath_materials": "repairs_kitchen_bath_materials",
}
_CONTRACTOR_SUB = {
    "general_contractor": "labor_general_contractor",
    "handyman": "labor_handyman",
}
_UTILITIES_SUB = {
    "electric": "utilities_electric",
    "water": "utilities_water",
    "municipal": "utilities_municipal",
}


def base_refined_label(category: str, sub: str | float | None) -> str:
    """Deterministic refined label for one (category, sub_category) pair."""
    s = sub.lower() if isinstance(sub, str) else ""
    if category == "repairs_maintenance":
        return _REPAIRS_SUB.get(s, "repairs_other")
    if category == "contractor_labor":
        return _CONTRACTOR_SUB.get(s, "labor_specialty_trade")
    if category == "utilities":
        return _UTILITIES_SUB.get(s, "utilities_other")
    return category


def propose_refined_category_labels(df: pd.DataFrame, category_col: str = "service_category",
                                    sub_col: str = "sub_category",
                                    min_support: int = REFINED_LABEL_MIN_SUPPORT) -> pd.Series:
    """Deterministic refined labels from category x sub_category, support-aware.

    Refined labels with fewer than ``min_support`` rows collapse back to the broad
    ``service_category`` so the taxonomy never introduces sparse labels. Uses only
    pre-observation fields (no amount), so it is safe for out-of-sample baselines.
    """
    cat = df[category_col].astype("string").str.strip().str.lower()
    sub = df[sub_col] if sub_col in df.columns else pd.Series([pd.NA] * len(df), index=df.index)
    base = pd.Series([base_refined_label(c, s) for c, s in zip(cat, sub)], index=df.index)
    counts = base.value_counts()
    sparse = {label for label, n in counts.items() if n < min_support}
    return pd.Series([cat.iloc[i] if base.iloc[i] in sparse else base.iloc[i] for i in range(len(base))],
                     index=df.index, name="refined_service_category")


def attach_refined_category(df: pd.DataFrame, min_support: int = REFINED_LABEL_MIN_SUPPORT) -> pd.DataFrame:
    out = df.copy()
    out["refined_service_category"] = propose_refined_category_labels(out, min_support=min_support)
    return out


def refined_baseline_for_request(
    service_category: str,
    sub_category: str | None,
    observed_transactions: pd.DataFrame,
    cost_col: str = "amount",
    min_support: int = REFINED_LABEL_MIN_SUPPORT,
) -> dict[str, Any]:
    """Resolve the refined-category baseline for one estimate request.

    ``observed_transactions`` must already exclude seed/synthetic rows (the
    caller applies ``exclude_non_observed_sources``); refined support counts
    only real observed rows, mirroring the evaluated configuration.

    Returns a dict with ``level`` ("refined_service_category" |
    "service_category"), ``label``, ``median`` (None when unsupported),
    ``support_count``, and a human-readable ``reason``.
    """
    service = str(service_category).strip().lower()
    if sub_category is None or str(sub_category).strip() == "":
        return {
            "level": "service_category", "label": service, "median": None,
            "support_count": 0,
            "reason": "sub_category not provided; broad service_category baseline used.",
        }
    if observed_transactions.empty or "service_category" not in observed_transactions.columns:
        return {
            "level": "service_category", "label": service, "median": None,
            "support_count": 0,
            "reason": "no observed transactions available for refined baseline.",
        }
    request_label = base_refined_label(service, str(sub_category).strip().lower())
    if request_label == service:
        return {
            "level": "service_category", "label": service, "median": None,
            "support_count": 0,
            "reason": (f"sub_category maps to no refined label for '{service}'; "
                       "broad service_category baseline used."),
        }
    work = observed_transactions.copy()
    if cost_col not in work.columns:
        return {
            "level": "service_category", "label": service, "median": None,
            "support_count": 0,
            "reason": (f"cost column '{cost_col}' not present in observed "
                       "transactions; broad service_category baseline used."),
        }
    # Count raw base labels (uncollapsed), restricted to cost-valid rows.
    # This is slightly stricter than the support-aware collapsing in
    # propose_refined_category_labels (which counts all rows regardless of
    # cost validity): a label right at the threshold with unparseable costs
    # falls back here where the vocabulary would keep it. Strengthen-only,
    # and the reported n is the honest cost-valid support.
    cat = work["service_category"].astype("string").str.strip().str.lower()
    sub = work["sub_category"] if "sub_category" in work.columns else pd.Series([pd.NA] * len(work), index=work.index)
    base = pd.Series([base_refined_label(c, s) for c, s in zip(cat, sub)], index=work.index)
    costs = pd.to_numeric(work[cost_col], errors="coerce")
    mask = (base == request_label) & costs.notna() & (costs >= 0)
    support = int(mask.sum())
    if support < min_support:
        return {
            "level": "service_category", "label": service, "median": None,
            "support_count": support,
            "reason": (f"Fell back to broad service_category because refined label "
                       f"'{request_label}' had insufficient support "
                       f"(n={support} < {min_support})."),
        }
    median = float(costs[mask].median())
    return {
        "level": "refined_service_category", "label": request_label, "median": median,
        "support_count": support,
        "reason": (f"Used refined_service_category median '{request_label}' because "
                   f"n={support} real observed rows met the support threshold "
                   f"({min_support})."),
    }
