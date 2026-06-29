"""Governance: prior-layer isolation, provenance, and the approval manifest."""
import os

import pandas as pd
import pytest

from realbooks_cost_model.external import manifest as mf

REPO_ROOT = os.path.dirname(os.path.dirname(__file__))
SRC_PKG = os.path.join(REPO_ROOT, "src", "realbooks_cost_model")

# Tokens that reference Cost To Renovate DATA directly (not the prior-layer module).
CTR_DATA_TOKENS = (
    "cost_to_renovate_national_priors",
    "cost_to_renovate_state_multipliers",
    "cost_to_renovate_by_zip",
    "costtorenovate",
)
PRIOR_LAYER_FILE = os.path.join("external", "cost_to_renovate.py")


def _iter_py_files(root: str):
    for dirpath, _, filenames in os.walk(root):
        for name in filenames:
            if name.endswith(".py"):
                yield os.path.join(dirpath, name)


# --------------------------------------------------------------------------- #
# Task: CtR priors are consumed only through the prior layer
# --------------------------------------------------------------------------- #
def test_ctr_data_is_only_touched_by_the_prior_layer():
    offenders = []
    for path in _iter_py_files(SRC_PKG):
        if path.endswith(PRIOR_LAYER_FILE):
            continue  # the prior layer itself is allowed to read CtR data
        text = open(path, encoding="utf-8").read().lower()
        if any(tok in text for tok in CTR_DATA_TOKENS):
            offenders.append(os.path.relpath(path, REPO_ROOT))
    assert offenders == [], f"CtR data referenced outside the prior layer: {offenders}"


def test_consumers_reach_ctr_only_via_module_import():
    # labor_index uses the crosswalk through the prior-layer API, not the file.
    labor = open(os.path.join(SRC_PKG, "external", "labor_index.py"), encoding="utf-8").read()
    assert "from realbooks_cost_model.external.cost_to_renovate import" in labor
    assert not any(tok in labor.lower() for tok in CTR_DATA_TOKENS)


# --------------------------------------------------------------------------- #
# Task: approval manifest + provenance
# --------------------------------------------------------------------------- #
def test_manifest_has_required_columns_and_valid_statuses():
    df = mf.load_manifest()
    assert set(mf.REQUIRED_COLUMNS) <= set(df.columns)
    assert set(df["approval_status"]) <= mf.VALID_STATUSES
    assert len(df) >= 1


def test_every_integrated_source_is_approved():
    for source in ["Cost To Renovate", "BLS OEWS", "Zillow Research"]:
        assert mf.is_source_approved(source), f"{source} is not approved in the manifest"


@pytest.mark.parametrize(
    "rel_path, source_name",
    [
        ("data/reference/cost_to_renovate_national_priors.csv", "Cost To Renovate"),
        ("data/reference/cost_to_renovate_state_multipliers.csv", "Cost To Renovate"),
        ("data/external/bls_oews_fl_construction_wages_by_metro.csv", "BLS OEWS"),
        ("data/external/zillow_zhvi_fl_by_zip.csv", "Zillow Research"),
        ("data/reference/price_index_monthly.csv", "BLS CPI-U"),
    ],
)
def test_published_dataset_carries_provenance_and_is_in_manifest(rel_path, source_name):
    full = os.path.join(REPO_ROOT, rel_path)
    if not os.path.exists(full):
        pytest.skip(f"{rel_path} not generated in this environment")

    df = pd.read_csv(full)
    # Provenance present on the file, and the file is an approved manifest dataset.
    assert "source_name" in df.columns, f"{rel_path} lacks a source_name provenance column"
    assert df["source_name"].notna().any(), f"{rel_path} has an empty source_name column"

    approved = mf.approved_dataset_files()
    assert rel_path in approved, f"{rel_path} is not an approved manifest dataset_file"


def test_benchmark_sources_are_not_truth_eligible_in_manifest():
    df = mf.load_manifest()
    ctr = df[df["source_name"] == "Cost To Renovate"]
    assert (ctr["eligible_for_training_truth"].astype(str).str.lower() == "false").all()
    assert (ctr["eligible_for_geo_validation"].astype(str).str.lower() == "false").all()
