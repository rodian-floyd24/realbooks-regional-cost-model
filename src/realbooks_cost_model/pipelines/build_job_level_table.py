"""Roll cleaned K5 line items up to a job/scope-level modeling table.

Why this exists (docs/methodology/ml_readiness_real_modeling_table.md, model
card): the product question — "what will this job cost?" — lives at job
grain, but K5 rows are accounting line items (median ~$138). This pipeline
defines a *job episode* as consecutive line items for the same
(property_id, service_category) with no gap larger than
``EPISODE_GAP_DAYS`` days, and emits one row per episode.

Grain and label rules:

- ``project_id`` is empty in K5, so ``property_id`` is the asset key (same
  decision as the reliability loop, Stage 0).
- ``EPISODE_GAP_DAYS`` is a provisional engineering constant, not a learned
  parameter. Sensitivity to it must be reported before any modeling claim
  built on this table (the summary report emits episode counts for the
  neighboring gap choices).
- Leakage discipline follows ``reports/k5_feature_leakage_review.md``. Every
  statistic that requires the completed episode is explicitly listed in
  ``POST_OUTCOME_DESCRIPTOR_COLUMNS`` and cannot enter a production predictor.
- Output is derived from private processed data and therefore stays in the
  gitignored ``data/processed/`` lane.

Run:  PYTHONPATH=src python -m realbooks_cost_model.pipelines.build_job_level_table
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

INPUT_CSV = Path("data/processed/k5_2023_historical_transactions_cleaned.csv")
OUTPUT_CSV = Path("data/processed/job_level_modeling_table.csv")
REPORT_MD = Path("reports/job_level_table_summary.md")

EPISODE_GAP_DAYS = 14
NEIGHBOR_GAPS = (7, 14, 30)

JOB_KEY_COLUMNS = ["property_id", "service_category"]
POST_OUTCOME_DESCRIPTOR_COLUMNS = (
    "job_total_amount",
    "n_line_items",
    "n_distinct_vendors",
    "duration_days",
    "median_line_amount",
    "max_line_amount",
    "episode_start",
    "episode_end",
)
AUDIT_ONLY_COLUMNS = POST_OUTCOME_DESCRIPTOR_COLUMNS

# Shared with the product contract via the data-contract module so the two
# lanes cannot drift apart (re-exported here for backward compatibility).
from realbooks_cost_model.data.transaction_schema import (  # noqa: E402
    RECURRING_SERVICE_CATEGORIES,
)


def assign_job_episodes(df: pd.DataFrame, gap_days: int = EPISODE_GAP_DAYS) -> pd.DataFrame:
    """Return a copy with ``job_id``: consecutive line items per
    (property_id, service_category) split whenever the date gap exceeds
    ``gap_days``."""
    out = df.copy()
    out["transaction_date"] = pd.to_datetime(out["transaction_date"])
    out = out.sort_values([*JOB_KEY_COLUMNS, "transaction_date"], kind="stable")
    grouped = out.groupby(JOB_KEY_COLUMNS, sort=False)["transaction_date"]
    gap = grouped.diff().dt.days.fillna(0)
    new_episode = (gap > gap_days).astype(int)
    episode_index = new_episode.groupby(
        [out[c] for c in JOB_KEY_COLUMNS], sort=False
    ).cumsum()
    out["job_id"] = (
        out["property_id"].astype(str)
        + "|"
        + out["service_category"].astype(str)
        + "|e"
        + episode_index.astype(int).astype(str)
    )
    return out


def _modal(series: pd.Series) -> object:
    non_null = series.dropna()
    if non_null.empty:
        return None
    return non_null.mode(dropna=True).iloc[0]


def aggregate_jobs(df_with_jobs: pd.DataFrame) -> pd.DataFrame:
    """One row per job episode. ``job_total_amount`` is the modeling target
    at this grain."""
    g = df_with_jobs.groupby("job_id", sort=False)
    jobs = pd.DataFrame(
        {
            "property_id": g["property_id"].first(),
            "service_category": g["service_category"].first(),
            "job_total_amount": g["amount"].sum(),
            "n_line_items": g.size(),
            "median_line_amount": g["amount"].median(),
            "max_line_amount": g["amount"].max(),
            "episode_start": g["transaction_date"].min(),
            "episode_end": g["transaction_date"].max(),
            "zip_code": g["zip_code"].agg(_modal),
            "county": g["county"].agg(_modal),
            "metro_area": g["metro_area"].agg(_modal),
            "state": g["state"].agg(_modal),
            "property_type": g["property_type"].agg(_modal),
            "n_subcategories": g["sub_category"].nunique(),
            "primary_sub_category": g["sub_category"].agg(_modal),
            "n_distinct_vendors": g["vendor_id"].nunique(),
        }
    ).reset_index()
    jobs["duration_days"] = (jobs["episode_end"] - jobs["episode_start"]).dt.days
    jobs["job_type"] = jobs["service_category"].map(
        lambda c: "recurring_service_stream"
        if c in RECURRING_SERVICE_CATEGORIES
        else "project_episode"
    )
    return jobs


def write_summary_report(df: pd.DataFrame, jobs: pd.DataFrame, path: Path = REPORT_MD) -> None:
    line_amt = df["amount"]
    job_amt = jobs["job_total_amount"]
    gap_rows = []
    for gap in NEIGHBOR_GAPS:
        n = assign_job_episodes(df, gap)["job_id"].nunique()
        gap_rows.append(f"| {gap} | {n} |")
    lines = [
        "# Job-Level Modeling Table Summary",
        "",
        f"Generated by `pipelines/build_job_level_table.py` (gap = {EPISODE_GAP_DAYS} days).",
        "The table itself lives in the private lane"
        f" (`{OUTPUT_CSV}`); this report carries only aggregates.",
        "",
        f"- Line items in: **{len(df)}**",
        f"- Job episodes out: **{len(jobs)}** across {jobs['property_id'].nunique()} properties"
        f" and {jobs['service_category'].nunique()} categories",
        f"- Line items per job: median {jobs['n_line_items'].median():.0f},"
        f" p90 {jobs['n_line_items'].quantile(0.9):.0f}, max {jobs['n_line_items'].max()}",
        f"- Job types: {int((jobs['job_type'] == 'project_episode').sum())} project episodes,"
        f" {int((jobs['job_type'] == 'recurring_service_stream').sum())} recurring service"
        " billing events (utilities/landscaping/pest/pool) — model these separately",
        "",
        "## Grain shift (why this table exists)",
        "",
        "| statistic | line-item amount | job total |",
        "|---|---:|---:|",
        f"| median | {line_amt.median():,.2f} | {job_amt.median():,.2f} |",
        f"| mean | {line_amt.mean():,.2f} | {job_amt.mean():,.2f} |",
        f"| p90 | {line_amt.quantile(0.9):,.2f} | {job_amt.quantile(0.9):,.2f} |",
        f"| max | {line_amt.max():,.2f} | {job_amt.max():,.2f} |",
        "",
        "## Episode-gap sensitivity (provisional constant)",
        "",
        "| gap_days | job episodes |",
        "|---:|---:|",
        *gap_rows,
        "",
        "## Caveats",
        "",
        "- `EPISODE_GAP_DAYS` is an engineering choice; episode boundaries are",
        "  heuristic, not ground-truth job boundaries. Treat downstream results",
        "  accordingly and report them against the gap sensitivity above.",
        f"- Audit-only columns (never model features): {', '.join(AUDIT_ONLY_COLUMNS)}.",
        "- Same no-overclaim rules as `docs/EVALUATION_PROTOCOL.md`; grouped",
        "  validation at this grain must hold out entire properties.",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    df = pd.read_csv(INPUT_CSV)
    with_jobs = assign_job_episodes(df)
    jobs = aggregate_jobs(with_jobs)
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    jobs.to_csv(OUTPUT_CSV, index=False)
    write_summary_report(with_jobs, jobs)
    print(f"{len(df)} line items -> {len(jobs)} job episodes -> {OUTPUT_CSV}")
    print(f"Summary: {REPORT_MD}")


if __name__ == "__main__":
    main()
