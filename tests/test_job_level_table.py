"""Tests for the job/scope-level roll-up pipeline."""

from __future__ import annotations

import pandas as pd

from realbooks_cost_model.pipelines.build_job_level_table import (
    AUDIT_ONLY_COLUMNS,
    aggregate_jobs,
    assign_job_episodes,
)


def _fixture() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "property_id": ["P1"] * 4 + ["P1"] * 2 + ["P2"] * 2,
            "service_category": ["plumbing"] * 4 + ["hvac"] * 2 + ["plumbing"] * 2,
            "amount": [100.0, 50.0, 25.0, 200.0, 300.0, 400.0, 10.0, 20.0],
            "transaction_date": [
                # P1/plumbing: two episodes (3-day cluster, then 40-day gap)
                "2023-01-01",
                "2023-01-03",
                "2023-01-04",
                "2023-02-13",
                # P1/hvac: one episode
                "2023-06-01",
                "2023-06-10",
                # P2/plumbing: one episode
                "2023-03-01",
                "2023-03-02",
            ],
            "zip_code": ["34236"] * 4 + ["34237"] * 2 + ["34240"] * 2,
            "county": ["Sarasota"] * 8,
            "metro_area": ["North Port-Sarasota-Bradenton"] * 8,
            "state": ["FL"] * 8,
            "property_type": ["residential"] * 8,
            "sub_category": ["leak", None, "leak", "reroute", None, None, "leak", "leak"],
            "vendor_id": ["V1", "V1", "V2", "V3", "V4", "V4", "V5", "V5"],
        }
    )


def test_episode_split_on_gap() -> None:
    jobs = aggregate_jobs(assign_job_episodes(_fixture(), gap_days=14))
    assert len(jobs) == 4  # P1/plumbing x2, P1/hvac, P2/plumbing
    p1_plumbing = jobs[
        (jobs["property_id"] == "P1") & (jobs["service_category"] == "plumbing")
    ].sort_values("episode_start")
    assert len(p1_plumbing) == 2
    assert p1_plumbing["job_total_amount"].tolist() == [175.0, 200.0]
    assert p1_plumbing["n_line_items"].tolist() == [3, 1]


def test_larger_gap_merges_episodes() -> None:
    jobs = aggregate_jobs(assign_job_episodes(_fixture(), gap_days=60))
    p1_plumbing = jobs[
        (jobs["property_id"] == "P1") & (jobs["service_category"] == "plumbing")
    ]
    assert len(p1_plumbing) == 1
    assert p1_plumbing["job_total_amount"].iloc[0] == 375.0


def test_totals_conserved_and_no_cross_key_mixing() -> None:
    df = _fixture()
    jobs = aggregate_jobs(assign_job_episodes(df))
    assert jobs["job_total_amount"].sum() == df["amount"].sum()
    assert jobs["n_line_items"].sum() == len(df)
    # every job carries exactly one property and category by construction
    assert jobs.groupby(["property_id", "service_category"]).size().sum() == len(jobs)


def test_job_row_shape_and_audit_columns() -> None:
    jobs = aggregate_jobs(assign_job_episodes(_fixture()))
    for col in (
        "job_id",
        "job_total_amount",
        "episode_start",
        "episode_end",
        "duration_days",
        "zip_code",
        "primary_sub_category",
    ):
        assert col in jobs.columns
    for col in AUDIT_ONLY_COLUMNS:
        assert col in jobs.columns
    hvac = jobs[jobs["service_category"] == "hvac"].iloc[0]
    assert hvac["duration_days"] == 9
    assert hvac["n_distinct_vendors"] == 1
    assert set(jobs["job_type"]) == {"project_episode"}


def test_recurring_categories_flagged() -> None:
    df = _fixture()
    df.loc[df["service_category"] == "hvac", "service_category"] = "utilities"
    jobs = aggregate_jobs(assign_job_episodes(df))
    assert set(jobs.loc[jobs["service_category"] == "utilities", "job_type"]) == {
        "recurring_service_stream"
    }
    assert set(jobs.loc[jobs["service_category"] == "plumbing", "job_type"]) == {
        "project_episode"
    }


def test_input_order_does_not_matter() -> None:
    df = _fixture().sample(frac=1.0, random_state=0)
    jobs = aggregate_jobs(assign_job_episodes(df))
    assert len(jobs) == 4
    assert jobs["job_total_amount"].sum() == df["amount"].sum()
