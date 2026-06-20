"""Idempotent CSV persistence keyed by external-seed record hash."""

from __future__ import annotations

import csv
from pathlib import Path

from realbooks_cost_model.seed.external_ingestion.models import ExternalSeedRecord


CSV_COLUMNS = tuple(ExternalSeedRecord.model_fields)


def upsert_records(
    path: str | Path, records: list[ExternalSeedRecord]
) -> tuple[int, int]:
    """Insert or update records atomically by stable ``record_hash``.

    Returns ``(inserted, updated)``. Existing rows from unrelated sources are
    preserved and output ordering is deterministic.
    """
    output_path = Path(path)
    existing: dict[str, dict[str, object]] = {}
    if output_path.exists():
        with output_path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                record_hash = row.get("record_hash")
                if record_hash:
                    existing[record_hash] = dict(row)

    inserted = 0
    updated = 0
    for record in records:
        row = record.csv_row()
        if record.record_hash in existing:
            updated += 1
        else:
            inserted += 1
        existing[record.record_hash] = row

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_suffix(f"{output_path.suffix}.tmp")
    with temporary_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for record_hash in sorted(existing):
            writer.writerow(existing[record_hash])
    temporary_path.replace(output_path)
    return inserted, updated
