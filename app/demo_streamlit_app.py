"""Aaron's RealBooks demo — runs on K5 2023 historical transactions only.

This Streamlit demo estimates regional rehab costs using **only** Aaron's cleaned
K5 / RealBooks transaction history (``data/processed/k5_2023_historical_transactions_cleaned.csv``).
There is no synthetic or seeded fallback data: every estimate is grounded in
observed K5 transactions.

Estimator: the transparent grouped-median MVP estimator (``modeling/``). It is a
supporting layer, not the canonical ``pricing.resolve_price_for_location`` path;
treat figures here as an auditable MVP illustration on real data, with
**provisional** Sarasota zones and credibility weights that are **engineering
priors**, not validated/production estimates.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import pandas as pd
from pandas.errors import EmptyDataError, ParserError
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"
REPORTS_TABLE_DIR = PROJECT_ROOT / "reports" / "tables"
DEFAULT_K5_PROCESSED_PATH = "data/processed/k5_2023_historical_transactions_cleaned.csv"
for path in (PROJECT_ROOT, SRC_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from realbooks_cost_model.geo.zones import assign_provisional_region_zone  # noqa: E402
from realbooks_cost_model.external.florida_multi_metro.source_registry import get_sources  # noqa: E402
from realbooks_cost_model.modeling.grouped_estimator import GroupedMedianEstimator  # noqa: E402
from realbooks_cost_model.reporting.demo_formatter import (  # noqa: E402
    format_currency,
    format_estimator_result,
)
from realbooks_cost_model.taxonomy.rehab_taxonomy import CATEGORY_TO_SYSTEM_GROUP  # noqa: E402

# K5/Florida MVP market configuration. Defined locally so this app does not
# depend on any synthetic-demo module.
MIN_OBSERVATIONS = 5
STATE = "FL"
COUNTY = "Sarasota"
DATA_SETUP_HINT = (
    "Expected Aaron's cleaned K5 transactions at `data/processed/"
    "k5_2023_historical_transactions_cleaned.csv`. Generate it with "
    "`python scripts/prepare_k5_historical_transactions.py` (only CSV files under "
    "`data/processed/` are accepted)."
)
CURRENT_BRANCH_FALLBACK = "feat/florida-multi-metro-support"
CURRENT_VALIDATION_RESULT = "1043 passed, 8 skipped, 68 warnings"
FLORIDA_SUPPORT_GATE = (
    "3 metros, 150 qualifying residential rehab-like permit benchmarks, "
    "30 per metro, 5 scopes, and 12 months coverage"
)
MODEL_STATUS_ROWS = (
    {
        "Area": "Primary conservative method",
        "Current state": "service_category_median remains strongest defensible baseline",
        "Evidence": "Grouped property MAE about $440.83",
    },
    {
        "Area": "Credibility-weighted geography",
        "Current state": "Useful diagnostic/fallback, not promoted as more accurate",
        "Evidence": "Grouped MAE about $452.03; repeated-split lift inconclusive",
    },
    {
        "Area": "LightGBM primary model",
        "Current state": "Not promoted",
        "Evidence": "Hard-split MASE improvement -2.67%; 0/4 hard splits improved",
    },
    {
        "Area": "Florida multi-metro support",
        "Current state": "Governed scaffold complete; data support not complete",
        "Evidence": "All six sources are non-training; committed fixtures do not meet support gate",
    },
    {
        "Area": "Taxonomy control",
        "Current state": "Controlled rollups required before new items become model targets",
        "Evidence": "Raw labels preserved for audit; model defaults to controlled_category",
    },
)


# ----------------------------------------------------------------------------
# Data loading (K5 transactions only — no synthetic fallback)
# ----------------------------------------------------------------------------
def load_k5_raw(processed_csv_path: str = DEFAULT_K5_PROCESSED_PATH) -> pd.DataFrame | None:
    """Load Aaron's cleaned K5 transactions from an allowed processed CSV path.

    Returns None when the file is missing or outside ``data/processed/`` so the
    UI can show a clear error instead of crashing or inventing data.
    """
    allowed_path = _resolve_processed_csv_path(processed_csv_path)
    if allowed_path is None or not allowed_path.exists():
        return None
    try:
        return pd.read_csv(allowed_path, dtype={"zip_code": "string"})
    except (EmptyDataError, ParserError, OSError):
        return None


def build_observations(df: pd.DataFrame) -> pd.DataFrame:
    """Map cleaned K5 columns onto the estimator's observation schema."""
    required_columns = {"amount", "service_category", "zip_code"}
    missing = required_columns.difference(df.columns)
    if missing:
        raise ValueError(f"Missing required cleaned K5 columns: {sorted(missing)}")

    return pd.DataFrame(
        {
            "observation_id": df.get("observation_id"),
            "item_category": df["service_category"],
            "observed_cost": df["amount"],
            "zip_code": df["zip_code"],
            "regional_cost_zone": df.get("region_zone_id"),
            "county": df.get("county", COUNTY),
            "state": df.get("state", STATE),
            "source_type": "internal_realbooks",
            "validation_status": "passed",
        }
    )


def load_k5_processed_observations(
    processed_csv_path: str = DEFAULT_K5_PROCESSED_PATH,
) -> pd.DataFrame | None:
    """Load Aaron's K5 observations in estimator schema, or None if unavailable."""
    df = load_k5_raw(processed_csv_path)
    if df is None:
        return None
    return build_observations(df)


def get_k5_service_categories(
    processed_csv_path: str = DEFAULT_K5_PROCESSED_PATH,
) -> list[str] | None:
    """Return service categories present in Aaron's K5 data, or None if missing."""
    observations = load_k5_processed_observations(processed_csv_path)
    if observations is None:
        return None
    return sorted(observations["item_category"].dropna().astype(str).unique())


def estimate_k5_query(
    zip_code: str,
    service_category: str,
    processed_csv_path: str = DEFAULT_K5_PROCESSED_PATH,
) -> dict[str, Any] | None:
    """Estimate a cost from Aaron's K5 transactions, or None if data is missing."""
    observations = load_k5_processed_observations(processed_csv_path)
    if observations is None:
        return None

    estimator = GroupedMedianEstimator(min_observations=MIN_OBSERVATIONS)
    estimator.fit(observations)
    assignment = assign_provisional_region_zone(zip_code, county=COUNTY, state=STATE)
    raw_result = estimator.predict(
        item_category=service_category,
        zip_code=zip_code,
        regional_cost_zone=assignment.region_zone_id,
        county=COUNTY,
        state=STATE,
    )
    return format_estimator_result(
        raw_result=raw_result,
        service_category=service_category,
        scenario_id="k5",
        title="K5 / RealBooks estimate",
        min_observations=MIN_OBSERVATIONS,
    )


def summarize_k5_data(df: pd.DataFrame) -> dict[str, Any]:
    """Build a headline summary of Aaron's transactions for the overview panel."""
    dates = pd.to_datetime(df.get("transaction_date"), errors="coerce") if "transaction_date" in df else None
    date_range = None
    if dates is not None and dates.notna().any():
        date_range = f"{dates.min().date().isoformat()} – {dates.max().date().isoformat()}"
    return {
        "transactions": int(len(df)),
        "service_categories": int(df["service_category"].nunique()) if "service_category" in df else 0,
        "zip_codes": int(df["zip_code"].nunique()) if "zip_code" in df else 0,
        "zones": int(df["region_zone_id"].nunique()) if "region_zone_id" in df else 0,
        "date_range": date_range,
    }


def build_data_scenarios(observations: pd.DataFrame, count: int = 3) -> list[tuple[str, str, str]]:
    """Pick the best-supported (ZIP, category) pairs from Aaron's data as quick demos.

    Returns ``(label, zip_code, service_category)`` tuples ordered by support,
    so the quick-select buttons always reflect Aaron's real transaction history.
    """
    working = observations.dropna(subset=["zip_code", "item_category"])
    if working.empty:
        return []
    grouped = (
        working.groupby(["zip_code", "item_category"]).size().reset_index(name="support")
    )
    grouped = grouped.sort_values("support", ascending=False).head(count)
    scenarios: list[tuple[str, str, str]] = []
    for _, row in grouped.iterrows():
        zip_code = str(row["zip_code"])
        category = str(row["item_category"])
        label = f"{category} · {zip_code} (n={int(row['support'])})"
        scenarios.append((label, zip_code, category))
    return scenarios


# ----------------------------------------------------------------------------
# UI
# ----------------------------------------------------------------------------
def main() -> None:
    """Render the Aaron-facing K5 demo UI."""
    st.set_page_config(page_title="RealBooks — Current Model State", layout="wide")
    st.title("RealBooks Regional Cost Model — Current State")
    st.write(
        "Explainable rehab-cost estimates built from Aaron's K5 2023 transaction "
        "history, with the current validation status, Florida multi-metro scaffold, "
        "and rehab taxonomy controls shown alongside the estimator."
    )
    st.warning(
        "Auditable MVP demo, not production forecasting software. The service-category "
        "baseline remains the strongest defensible method; geography and external public "
        "sources are provisional context/benchmark inputs until they clear validation gates."
    )

    _initialize_state()
    k5_path = _render_sidebar()

    df = load_k5_raw(k5_path)
    if df is None:
        st.error(
            "Aaron's cleaned K5 transaction file was not found (or is outside "
            "`data/processed/`). This demo runs only on real K5 data — no synthetic "
            "fallback is used."
        )
        st.info(DATA_SETUP_HINT)
        _render_explainers()
        return

    observations = build_observations(df)
    categories = sorted(observations["item_category"].dropna().astype(str).unique())

    _render_current_state_dashboard(df)
    _render_data_overview(df)
    _render_scenario_buttons(observations)

    if st.session_state["service_category"] not in categories:
        st.session_state["service_category"] = categories[0]

    selected_category = st.selectbox(
        "Service category",
        categories,
        index=categories.index(st.session_state["service_category"]),
    )
    zip_code = st.text_input("ZIP code", key="zip_code")

    if st.button("Run estimate", type="primary"):
        st.session_state["service_category"] = selected_category
        st.session_state["result"] = estimate_k5_query(
            zip_code=zip_code,
            service_category=selected_category,
            processed_csv_path=k5_path,
        )

    result = st.session_state.get("result")
    if result:
        _render_result(result)

    _render_explainers()


def _initialize_state() -> None:
    st.session_state.setdefault("zip_code", "34243")
    st.session_state.setdefault("service_category", "contractor_labor")
    st.session_state.setdefault("result", None)


def _render_sidebar() -> str:
    st.sidebar.header("Demo settings")
    git_state = _current_git_state()
    st.sidebar.caption(f"Branch: `{git_state['branch']}` · Commit: `{git_state['commit']}`")
    st.sidebar.caption(f"Validation: {CURRENT_VALIDATION_RESULT}")
    st.sidebar.caption("Source: Aaron's K5 2023 transactions. No synthetic data is used.")
    with st.sidebar.expander("Advanced data source"):
        return st.text_input(
            "K5 processed CSV path",
            value=DEFAULT_K5_PROCESSED_PATH,
            key="k5_processed_csv_path",
            help="Only CSV files under data/processed/ are allowed.",
        )


def _render_current_state_dashboard(df: pd.DataFrame) -> None:
    summary = summarize_k5_data(df)
    st.subheader("Current repo state")
    status_columns = st.columns(4)
    status_columns[0].metric("K5 rows", f"{summary['transactions']:,}")
    status_columns[1].metric("Full test suite", CURRENT_VALIDATION_RESULT.split(",")[0])
    status_columns[2].metric("Primary method", "Category baseline")
    status_columns[3].metric("FL source support", "Scaffolded")

    tabs = st.tabs(["Model status", "Florida sources", "Taxonomy controls"])
    with tabs[0]:
        st.table(pd.DataFrame(MODEL_STATUS_ROWS))
        st.caption(
            "No geographic zone, LightGBM model, or external benchmark source is currently "
            "promoted above the conservative service-category baseline."
        )

    with tabs[1]:
        sources = pd.DataFrame(
            [
                {
                    "Source": source.source_id,
                    "Role": source.cost_role.value,
                    "Fetch": source.fetch_status.value,
                    "Training label": "No",
                    "Support status": "not_started",
                }
                for source in get_sources()
            ]
        )
        st.table(sources)
        st.caption(f"Minimum support gate before promotion: {FLORIDA_SUPPORT_GATE}.")

    with tabs[2]:
        st.markdown(
            """
Raw permit scopes, receipt descriptions, vendor text, and cost-guide labels are preserved for audit, but they do **not** become unlimited model targets.

Required rollup: `system_group -> controlled_category -> controlled_subcategory -> item_label`
            """
        )
        st.table(_controlled_category_table())
        st.caption(
            "Default model target is controlled_category. Subcategories require support; "
            "raw item labels require explicit whitelist promotion and repeated support."
        )


def _render_data_overview(df: pd.DataFrame) -> None:
    summary = summarize_k5_data(df)
    st.subheader("Aaron's K5 dataset")
    columns = st.columns(4)
    columns[0].metric("Transactions", f"{summary['transactions']:,}")
    columns[1].metric("Service categories", summary["service_categories"])
    columns[2].metric("ZIP codes", summary["zip_codes"])
    columns[3].metric("Provisional zones", summary["zones"])
    if summary["date_range"]:
        st.caption(f"Transaction dates: {summary['date_range']} · Sarasota County, FL")


def _render_scenario_buttons(observations: pd.DataFrame) -> None:
    scenarios = build_data_scenarios(observations)
    if not scenarios:
        return
    st.subheader("Quick-select (best-supported in Aaron's data)")
    columns = st.columns(len(scenarios))
    for column, (label, zip_code, category) in zip(columns, scenarios):
        with column:
            if st.button(label, use_container_width=True):
                st.session_state["zip_code"] = zip_code
                st.session_state["service_category"] = category
                st.session_state["result"] = None
                st.rerun()


def _render_result(result: dict[str, Any]) -> None:
    estimate = result["estimate"]
    support = result["support"]
    warnings = result["warnings"]

    st.subheader("Estimate")
    if estimate["predicted_cost"] is None:
        st.metric("Predicted estimate", "Unavailable")
    else:
        st.metric("Predicted estimate", format_currency(estimate["predicted_cost"]))

    low_high = _format_range(estimate.get("low"), estimate.get("high"))
    if low_high is not None:
        st.write(f"Low/high estimate: {low_high}")

    st.subheader("Support")
    support_columns = st.columns(3)
    support_columns[0].metric("Support level", support["support_level"])
    support_columns[1].metric("Support count", support["support_count"])
    support_columns[2].metric("Credibility weight", f"{support['credibility_weight']:.2f}")
    st.write(f"Fallback path: {' -> '.join(support['fallback_path'])}")

    st.subheader("Warnings")
    if warnings:
        for warning in warnings:
            st.warning(warning)
    else:
        st.success("No warnings for this estimate.")

    with st.expander("Raw JSON output"):
        st.code(json.dumps(result, indent=2), language="json")


def _render_explainers() -> None:
    _render_three_tier_model()
    _render_geographic_validation()
    _render_execution_path()


def _render_three_tier_model() -> None:
    with st.expander("Three-Tier Model / Current Baseline"):
        st.markdown(
            """
**Level 1: Seed Data**

Initial calculator assumptions, engineering priors, or benchmark values used when transaction support is limited.

**Level 2: Live Transaction Data**

Validated RealBooks/K5 transaction observations — this demo runs entirely on Aaron's Level 2 data. As support count increases, the model places more credibility on observed transaction evidence.

**Level 3: Personalization (future work)**

Future investor-specific adjustment layer. Personalization should wait until the regional baseline is stable.

**Credibility Transition**

The credibility transition determines when live transaction evidence is strong enough to outweigh seed or fallback assumptions.

**Current decision**

The service-category median remains the conservative primary baseline. The credibility-weighted and geography-aware layers are useful because they expose support count, fallback path, and warnings, but they have not proven better out-of-sample accuracy yet.
            """
        )


def _render_geographic_validation() -> None:
    with st.expander("Geographic / Model Validation"):
        st.markdown(
            """
Current Sarasota zones are provisional. ZIP/county/CBSA relationships are being validated, and sparse ZIPs can inherit from broader or nearby credible geography.

Geography should only be promoted if it improves holdout validation over the Service-Category Baseline. Current validation indicates the service-category baseline remains the strongest primary method, with geography best treated as a support-aware fallback and diagnostic feature.

The Stage 4 LightGBM primary model did not promote: it was worse than the Stage 3 baseline across hard splits, with average hard-split MASE improvement of -2.67%.
            """
        )

        summary = _load_geographic_validation_summary()
        if summary is None:
            st.caption("Validation report tables were not found; showing qualitative guidance only.")
            return

        st.table(summary)


def _render_execution_path() -> None:
    with st.expander("Recommended Execution Path"):
        st.markdown(
            """
**Path A: Static ZIP Tables Only**

Pros: Simple, fast to implement, easy to explain.

Cons: Sparse ZIPs are unstable, missing local support is hard to handle, and static tables can overclaim precision.

**Path B: ZIP Inheritance + Provisional Zones + Credibility Weighting**

Pros: Best fit for current data volume, handles sparse ZIPs conservatively, preserves explainability, uses an open-source Python stack, and can be validated with holdout metrics.

Cons: Zones remain provisional until validated, continued transaction ingestion is required, and ongoing audit reporting is needed.

Recommendation: Recommended for current MVP.

**Path C: Dynamic Clustering / Advanced ML (future work)**

Pros: More flexible after sufficient data volume and could discover cost-similar regions.

Cons: Premature with sparse transaction support, harder to explain, risk of unstable clusters, and should wait until the baseline and validation framework are stronger.

**Immediate next branch**

`feat/florida-municipal-permit-fixtures`: add small permitted fixture samples and additional municipal permit adapters, then run the support gate. All source labels must map into the controlled rehab taxonomy instead of creating one-off model categories.
            """
        )


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
def _format_range(low: float | None, high: float | None) -> str | None:
    if low is None and high is None:
        return None
    return f"{format_currency(low)} to {format_currency(high)}"


def _resolve_processed_csv_path(path_value: str) -> Path | None:
    raw_path = Path(path_value)
    candidate = raw_path if raw_path.is_absolute() else PROJECT_ROOT / raw_path
    resolved = candidate.resolve()
    processed_dir = PROCESSED_DATA_DIR.resolve()

    if resolved.suffix.lower() != ".csv":
        return None

    try:
        resolved.relative_to(processed_dir)
    except ValueError:
        return None

    return resolved


def _load_geographic_validation_summary() -> pd.DataFrame | None:
    performance_path = REPORTS_TABLE_DIR / "k5_geographic_grouping_performance.csv"
    recommendations_path = REPORTS_TABLE_DIR / "k5_zone_recommendations.csv"

    if not performance_path.exists():
        return None

    performance = pd.read_csv(performance_path)
    if "model" not in performance.columns or "mae" not in performance.columns:
        return None

    grouped = performance.groupby("model", as_index=False)["mae"].mean().sort_values("mae")
    best_row = grouped.iloc[0]
    baseline = grouped[grouped["model"] == "service_category_median"]
    geographic = grouped[grouped["model"].isin(["service_zip_median", "service_region_zone_median"])]

    rows = [
        {
            "Metric": "Best-performing strategy",
            "Value": str(best_row["model"]),
        },
        {
            "Metric": "Baseline MAE",
            "Value": _format_metric_mae(baseline["mae"].iloc[0]) if not baseline.empty else "n/a",
        },
        {
            "Metric": "ZIP/geographic MAE",
            "Value": _format_geographic_mae(geographic),
        },
        {
            "Metric": "Recommendation",
            "Value": _load_geographic_recommendation(recommendations_path),
        },
    ]
    return pd.DataFrame(rows)


def _format_metric_mae(value: float) -> str:
    return f"{float(value):,.2f}"


def _format_geographic_mae(geographic: pd.DataFrame) -> str:
    if geographic.empty:
        return "n/a"

    parts = [
        f"{row['model']}: {_format_metric_mae(row['mae'])}"
        for _, row in geographic.iterrows()
    ]
    return "; ".join(parts)


def _load_geographic_recommendation(recommendations_path: Path) -> str:
    default = "Keep zones provisional; use geography as support-aware fallback until holdout validation improves."
    if not recommendations_path.exists():
        return default

    recommendations = pd.read_csv(recommendations_path)
    if "statistical_validation_status" not in recommendations.columns:
        return default

    status = recommendations["statistical_validation_status"].dropna().astype(str)
    if status.str.contains("does_not_improve_grouped_mae").any():
        return "Service-category baseline remains strongest; provisional zones need review before promotion."

    return default


def _current_git_state() -> dict[str, str]:
    """Return the local branch/commit for display, with safe fallbacks."""

    return {
        "branch": _run_git_value(["rev-parse", "--abbrev-ref", "HEAD"], CURRENT_BRANCH_FALLBACK),
        "commit": _run_git_value(["rev-parse", "--short", "HEAD"], "unknown"),
    }


def _run_git_value(args: list[str], fallback: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=PROJECT_ROOT,
            check=True,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return fallback
    return result.stdout.strip() or fallback


def _controlled_category_table() -> pd.DataFrame:
    rows = [
        {
            "System group": system_group,
            "Controlled categories": ", ".join(categories),
        }
        for system_group, categories in _categories_by_system_group().items()
    ]
    return pd.DataFrame(rows)


def _categories_by_system_group() -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for category, system_group in sorted(CATEGORY_TO_SYSTEM_GROUP.items()):
        grouped.setdefault(system_group, []).append(category)
    return dict(sorted(grouped.items()))


if __name__ == "__main__":
    main()
