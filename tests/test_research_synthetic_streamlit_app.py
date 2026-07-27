"""Smoke the separate synthetic research lab against trained local artifacts."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

REPO = Path(__file__).resolve().parents[1]
REGISTRY = (
    REPO
    / "outputs/synthetic/research_estimator_suite_v1/research_model_registry.json"
)


@pytest.mark.skipif(
    not REGISTRY.exists(),
    reason="ignored local research artifacts have not been trained",
)
def test_research_lab_loads_all_models_and_serves_default_scenario():
    app = AppTest.from_file(
        str(REPO / "app/research_synthetic_streamlit_app.py")
    ).run(timeout=30)
    assert not app.exception
    assert len(app.selectbox[0].options) == 8
    app.button[0].click().run(timeout=30)
    assert not app.exception
    assert app.metric
    assert len(app.warning) >= 2
