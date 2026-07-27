"""SQLite rehearsal of operational lifecycle ingestion and outcome assembly."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from realbooks_cost_model.research.operational_features import OperationalTables


def load_operational_simulation_sqlite(
    tables: OperationalTables,
    database: str | Path = ":memory:",
) -> sqlite3.Connection:
    """Load simulated lifecycle tables into a relational rehearsal database."""
    connection = sqlite3.connect(str(database))
    connection.execute("PRAGMA foreign_keys = ON")
    for name in (
        "projects",
        "jobs",
        "line_items",
        "scope_revisions",
        "documents",
    ):
        getattr(tables, name).to_sql(
            name,
            connection,
            if_exists="replace",
            index=False,
        )
    connection.executescript(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS ux_projects_id
          ON projects(synthetic_project_id);
        CREATE UNIQUE INDEX IF NOT EXISTS ux_jobs_id
          ON jobs(synthetic_job_id);
        CREATE UNIQUE INDEX IF NOT EXISTS ux_line_items_id
          ON line_items(synthetic_line_item_id);
        CREATE UNIQUE INDEX IF NOT EXISTS ux_scope_revisions_id
          ON scope_revisions(synthetic_scope_revision_id);
        CREATE UNIQUE INDEX IF NOT EXISTS ux_documents_id
          ON documents(synthetic_document_id);
        CREATE INDEX IF NOT EXISTS ix_jobs_project
          ON jobs(synthetic_project_id);
        CREATE INDEX IF NOT EXISTS ix_documents_job
          ON documents(synthetic_job_id);
        CREATE INDEX IF NOT EXISTS ix_revisions_job
          ON scope_revisions(synthetic_job_id);
        """
    )
    connection.commit()
    return connection


def assemble_job_outcomes(connection: sqlite3.Connection) -> pd.DataFrame:
    """Assemble current quote, invoice, payment, and revision evidence per job."""
    query = """
    WITH current_quote AS (
      SELECT synthetic_job_id, synthetic_document_id AS current_quote_id,
             document_amount AS current_quote_amount
      FROM documents
      WHERE document_type = 'quote' AND document_status <> 'superseded'
    ),
    current_invoice AS (
      SELECT synthetic_job_id, synthetic_document_id AS current_invoice_id,
             document_amount AS current_invoice_amount,
             issue_date AS current_invoice_date
      FROM documents
      WHERE document_type = 'final_invoice'
        AND document_status <> 'superseded'
    ),
    payments AS (
      SELECT synthetic_job_id,
             SUM(document_amount) AS assembled_paid_to_date,
             COUNT(*) AS payment_event_count,
             MAX(CASE WHEN document_type = 'final_payment' THEN 1 ELSE 0 END)
               AS has_final_payment
      FROM documents
      WHERE document_type IN ('progress_payment', 'final_payment')
      GROUP BY synthetic_job_id
    ),
    revisions AS (
      SELECT synthetic_job_id,
             SUM(CASE WHEN revision_status = 'approved'
                      THEN approved_total_delta ELSE 0 END)
               AS assembled_approved_change_total,
             COUNT(*) AS revision_count
      FROM scope_revisions
      GROUP BY synthetic_job_id
    )
    SELECT j.synthetic_property_id, j.synthetic_project_id, j.synthetic_job_id,
           j.service_category, j.work_action, j.job_outcome_status,
           j.initial_quote_total, j.approved_change_order_total,
           j.final_invoice_total, j.amount_paid_to_date,
           q.current_quote_id, q.current_quote_amount,
           i.current_invoice_id, i.current_invoice_amount,
           i.current_invoice_date,
           COALESCE(p.assembled_paid_to_date, 0) AS assembled_paid_to_date,
           COALESCE(p.payment_event_count, 0) AS payment_event_count,
           COALESCE(p.has_final_payment, 0) AS has_final_payment,
           COALESCE(r.assembled_approved_change_total, 0)
             AS assembled_approved_change_total,
           COALESCE(r.revision_count, 0) AS assembled_revision_count
    FROM jobs j
    LEFT JOIN current_quote q USING (synthetic_job_id)
    LEFT JOIN current_invoice i USING (synthetic_job_id)
    LEFT JOIN payments p USING (synthetic_job_id)
    LEFT JOIN revisions r USING (synthetic_job_id)
    ORDER BY j.synthetic_job_id
    """
    return pd.read_sql_query(query, connection)


def assemble_project_outcomes(connection: sqlite3.Connection) -> pd.DataFrame:
    """Aggregate the assembled job lifecycle to stable property/project grain."""
    jobs = assemble_job_outcomes(connection)
    return (
        jobs.groupby(["synthetic_property_id", "synthetic_project_id"], as_index=False)
        .agg(
            job_count=("synthetic_job_id", "nunique"),
            initial_quote_total=("initial_quote_total", "sum"),
            final_invoice_total=("current_invoice_amount", "sum"),
            amount_paid_to_date=("assembled_paid_to_date", "sum"),
            approved_change_order_total=(
                "assembled_approved_change_total",
                "sum",
            ),
            payment_event_count=("payment_event_count", "sum"),
            revision_count=("assembled_revision_count", "sum"),
        )
    )


def lifecycle_events(connection: sqlite3.Connection) -> pd.DataFrame:
    """Return a normalized chronological event stream for pipeline testing."""
    documents = pd.read_sql_query(
        """
        SELECT synthetic_property_id, synthetic_project_id, synthetic_job_id,
               issue_date AS event_date, document_type AS event_type,
               synthetic_document_id AS event_id, document_amount AS amount
        FROM documents
        """,
        connection,
    )
    revisions = pd.read_sql_query(
        """
        SELECT synthetic_property_id, synthetic_project_id, synthetic_job_id,
               decision_date AS event_date,
               'scope_revision_' || revision_status AS event_type,
               synthetic_scope_revision_id AS event_id,
               approved_total_delta AS amount
        FROM scope_revisions
        """,
        connection,
    )
    events = pd.concat([documents, revisions], ignore_index=True)
    events["event_date"] = pd.to_datetime(events["event_date"], errors="raise")
    return events.sort_values(
        ["synthetic_project_id", "synthetic_job_id", "event_date", "event_id"]
    ).reset_index(drop=True)
