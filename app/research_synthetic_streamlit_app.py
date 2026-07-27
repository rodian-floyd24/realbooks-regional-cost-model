"""Separate Streamlit lab for RESEARCH_SYNTHETIC_ONLY estimator artifacts.

Run:
    streamlit run app/research_synthetic_streamlit_app.py
"""

from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd
import streamlit as st

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from realbooks_cost_model.research.service import (  # noqa: E402
    ResearchEstimateRequest,
    record_research_prediction,
    serve_research_estimate,
)
from realbooks_cost_model.research.synthetic_estimator_suite import (  # noqa: E402
    load_research_suite,
)
from realbooks_cost_model.synthetic.operational_generator import (  # noqa: E402
    SCOPE_PROFILES,
)

ARTIFACT_DIR = REPO / "outputs/synthetic/research_estimator_suite_v1"
MONITOR_PATH = ARTIFACT_DIR / "research_prediction_log.jsonl"


@st.cache_resource
def _load_suite():
    return load_research_suite(ARTIFACT_DIR)


def main() -> None:
    st.set_page_config(
        page_title="RealBooks Synthetic Research Lab",
        layout="wide",
    )
    st.title("RealBooks Synthetic Research Estimator Lab")
    st.error(
        "RESEARCH_SYNTHETIC_ONLY — simulation-based engineering output. "
        "This is separate from and does not modify the governed positive-billing pilot."
    )
    if not (ARTIFACT_DIR / "research_model_registry.json").exists():
        st.warning(
            "Research artifacts are not trained. Run "
            "`python scripts/train_synthetic_research_estimators.py`."
        )
        st.stop()
    suite = _load_suite()
    model_name = st.selectbox("Research model", sorted(suite.models))
    artifact = suite.models[model_name]
    st.caption(
        f"Grain: {artifact.grain} · Target: {artifact.target_name} · "
        f"Version: {artifact.model_version}"
    )

    left, center, right = st.columns(3)
    with left:
        service_category = st.selectbox(
            "Service category",
            sorted(SCOPE_PROFILES),
        )
        work_action = st.selectbox(
            "Work action",
            ["repair", "replacement", "installation", "maintenance"],
        )
        finish = st.selectbox(
            "Finish tier",
            ["budget", "standard", "premium"],
            index=1,
        )
        quantity = st.number_input(
            "Scope quantity",
            min_value=0.01,
            value=10.0,
        )
        initial_quote = st.number_input(
            "Initial quote total",
            min_value=1.0,
            value=25000.0,
            step=500.0,
        )
    with center:
        profile = SCOPE_PROFILES[service_category]
        room = st.text_input("Room", profile.room)
        building_system = st.text_input(
            "Building system",
            profile.building_system,
        )
        physical_scope = st.text_input(
            "Physical scope",
            profile.physical_scope,
        )
        quantity_unit = st.selectbox(
            "Quantity unit",
            ["each", "hour", "day", "job", "linear_ft", "sq_ft", "square", "ton"],
            index=0,
        )
        cost_component = st.selectbox(
            "Line component",
            ["labor", "material", "equipment", "permit"],
        )
    with right:
        scope_tier = st.selectbox(
            "Project scope tier",
            ["single_trade", "multi_trade", "major_rehab"],
            index=1,
        )
        complexity = st.selectbox(
            "Property complexity",
            ["simple", "typical", "complex"],
            index=1,
        )
        job_count = st.number_input("Job count", min_value=1, value=4)
        labor_lines = st.number_input("Labor lines", min_value=1, value=4)
        material_lines = st.number_input("Material lines", min_value=1, value=4)
        equipment_lines = st.number_input("Equipment lines", min_value=0, value=1)
        permit_lines = st.number_input("Permit lines", min_value=0, value=1)

    features = {
        "service_category": service_category,
        "work_action": work_action,
        "room": room,
        "building_system": building_system,
        "physical_scope": physical_scope,
        "finish_quality_tier": finish,
        "scope_unit": quantity_unit,
        "quantity_unit": quantity_unit,
        "cost_component": cost_component,
        "scope_quantity": quantity,
        "quoted_quantity": quantity,
        "initial_quote_total": initial_quote,
        "property_complexity": complexity,
        "project_scope_tier": scope_tier,
        "job_count": job_count,
        "category_count": max(1, min(int(job_count), 6)),
        "room_count": max(1, min(int(job_count), 5)),
        "building_system_count": max(1, min(int(job_count), 6)),
        "repair_job_count": int(job_count) if work_action == "repair" else 0,
        "replacement_job_count": (
            int(job_count) if work_action == "replacement" else 0
        ),
        "installation_job_count": (
            int(job_count) if work_action == "installation" else 0
        ),
        "maintenance_job_count": (
            int(job_count) if work_action == "maintenance" else 0
        ),
        "labor_line_count": labor_lines,
        "material_line_count": material_lines,
        "equipment_line_count": equipment_lines,
        "permit_line_count": permit_lines,
        "labor_material_line_ratio": labor_lines / max(material_lines, 1),
    }
    if st.button("Run synthetic research estimate", type="primary"):
        request = ResearchEstimateRequest(
            model_name=model_name,
            features={
                feature: features.get(feature)
                for feature in artifact.feature_columns
            },
            synthetic_context=True,
        )
        response = serve_research_estimate(request, suite=suite)
        record_research_prediction(
            MONITOR_PATH,
            request=request,
            response=response,
        )
        if response.point_estimate is not None:
            st.metric("Research point estimate", f"${response.point_estimate:,.2f}")
            if response.interval_low is not None:
                st.write(
                    "Research interval: "
                    f"${response.interval_low:,.2f}–${response.interval_high:,.2f}"
                )
            if response.adjustment_factor is not None:
                st.write(f"Quote adjustment factor: {response.adjustment_factor:.3f}×")
        if response.predicted_class is not None:
            st.metric("Predicted research class", response.predicted_class)
            st.dataframe(
                pd.DataFrame(
                    response.class_probabilities.items(),
                    columns=["Class", "Probability"],
                ),
                hide_index=True,
            )
        if response.high_cost_threshold is not None:
            st.write(
                f"Training-weighted high-cost threshold: "
                f"${response.high_cost_threshold:,.2f}"
            )
        for warning in response.warnings:
            st.warning(warning)
        with st.expander("Research response contract"):
            st.json(response.model_dump(mode="json"))


if __name__ == "__main__":
    main()
