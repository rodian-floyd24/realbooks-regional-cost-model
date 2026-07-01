from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP_PATH = PROJECT_ROOT / "app" / "demo_streamlit_app.py"

spec = spec_from_file_location("demo_streamlit_app", APP_PATH)
assert spec is not None
assert spec.loader is not None
demo_streamlit_app = module_from_spec(spec)
spec.loader.exec_module(demo_streamlit_app)

estimate_k5_query = demo_streamlit_app.estimate_k5_query
get_k5_service_categories = demo_streamlit_app.get_k5_service_categories
load_k5_raw = demo_streamlit_app.load_k5_raw
build_observations = demo_streamlit_app.build_observations
build_data_scenarios = demo_streamlit_app.build_data_scenarios
controlled_category_table = demo_streamlit_app._controlled_category_table
current_git_state = demo_streamlit_app._current_git_state


def _k5_data_available() -> bool:
    return get_k5_service_categories() is not None


def test_app_exposes_k5_entry_points():
    assert callable(estimate_k5_query)
    assert callable(get_k5_service_categories)
    assert callable(load_k5_raw)


def test_synthetic_data_path_is_removed():
    # The demo runs only on Aaron's K5 transactions; no synthetic helpers remain.
    assert not hasattr(demo_streamlit_app, "estimate_demo_query")
    assert not hasattr(demo_streamlit_app, "SYNTHETIC_MODE")
    assert not hasattr(demo_streamlit_app, "DATA_SOURCE_OPTIONS")


def test_current_state_helpers_expose_taxonomy_and_git_state():
    category_table = controlled_category_table()
    assert {"System group", "Controlled categories"} <= set(category_table.columns)
    assert category_table["Controlled categories"].str.contains("roofing").any()
    assert category_table["Controlled categories"].str.contains("other_review").any()

    git_state = current_git_state()
    assert git_state["branch"]
    assert git_state["commit"]


def test_missing_k5_processed_file_returns_none_without_fallback():
    missing_path = "data/processed/definitely_missing_k5_file.csv"

    assert load_k5_raw(missing_path) is None
    assert get_k5_service_categories(missing_path) is None
    assert estimate_k5_query("34232", "painting", missing_path) is None


def test_processed_path_outside_processed_dir_is_rejected():
    # Path traversal / non-processed locations must not load.
    assert load_k5_raw("README.md") is None
    assert load_k5_raw("../secrets.csv") is None


@pytest.mark.skipif(not _k5_data_available(), reason="K5 cleaned data not present in this environment")
def test_k5_estimate_contract_on_best_supported_scenario():
    observations = build_observations(load_k5_raw())
    scenarios = build_data_scenarios(observations, count=1)
    assert scenarios, "expected at least one supported (ZIP, category) scenario in K5 data"

    _, zip_code, service_category = scenarios[0]
    result = estimate_k5_query(zip_code, service_category)

    assert result is not None
    assert {"estimate", "support", "warnings"} <= set(result)
    assert result["estimate"]["predicted_cost"] is not None
    assert result["support"]["support_count"] > 0
    assert isinstance(result["support"]["fallback_path"], list)
