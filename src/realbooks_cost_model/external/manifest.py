"""External-data approval manifest: the authoritative provenance + approval record.

Every external dataset the model consumes must have an approved entry here. The
manifest pairs each dataset file with its source, license terms, collection
method, allowed usage, and truth/geo eligibility, so governance tests can assert
that nothing un-approved or un-provenanced enters the pipeline.
"""
from __future__ import annotations

import os

import pandas as pd

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
MANIFEST_PATH = os.path.join(_REPO_ROOT, "data", "reference", "external_data_manifest.csv")

REQUIRED_COLUMNS = (
    "source_name",
    "dataset_file",
    "approval_status",
    "allowed_usage",
    "eligible_for_training_truth",
    "eligible_for_geo_validation",
    "license_terms",
    "collection_method",
    "source_url",
)
VALID_STATUSES = {"approved", "pending", "denied"}


def load_manifest(path: str | os.PathLike[str] = MANIFEST_PATH) -> pd.DataFrame:
    df = pd.read_csv(path)
    missing = set(REQUIRED_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"manifest missing columns: {sorted(missing)}")
    return df


def approved_dataset_files(path: str | os.PathLike[str] = MANIFEST_PATH) -> set[str]:
    df = load_manifest(path)
    return set(df.loc[df["approval_status"] == "approved", "dataset_file"])


def is_source_approved(source_name: str, path: str | os.PathLike[str] = MANIFEST_PATH) -> bool:
    df = load_manifest(path)
    rows = df[df["source_name"] == source_name]
    return not rows.empty and (rows["approval_status"] == "approved").all()
