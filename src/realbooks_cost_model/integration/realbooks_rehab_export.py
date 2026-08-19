"""Read-only extraction of canonical RealBooks rehab rows to a private transport.

The extraction cohort is anchored on active ``RehabCalculationItem`` rows whose
``RehabCalculation`` parent is active. Referenced Project, Asset, and Region
rows are fetched without activity filters so downstream ingestion can assign
honest row-level dispositions for inactive parents. Taxonomy reference rows are
an independent active snapshot; labels are never joined to production UIDs.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import subprocess
from typing import Any, Mapping, Sequence

from pydantic import ValidationError

from realbooks_cost_model.integration.realbooks_rehab import (
    AssetRecord,
    COHORT_QUERY_VERSION,
    CanonicalRealBooksRehabExport,
    ProjectRecord,
    RehabCalculationItemRecord,
    RehabCalculationRecord,
    RehabCategoryRecord,
    RehabPropertyRecord,
    RehabRegionRecord,
    SCHEMA_VERSION,
    SNAPSHOT_CANONICALIZATION_VERSION,
    SourceIdentity,
    compute_source_snapshot_sha256,
)


SOURCE_SYSTEM = "RealBooks shared MariaDB canonical rehab export"


@dataclass(frozen=True)
class CohortSpec:
    """Audited count and optional exclusive item-creation cutoff."""

    name: str
    expected_item_count: int
    expected_calculation_count: int
    cutoff_exclusive: datetime | None = None
    reconstruction_note: str | None = None

    def __post_init__(self) -> None:
        if self.expected_item_count <= 0 or self.expected_calculation_count <= 0:
            raise ValueError("cohort expected counts must be positive")
        if self.cutoff_exclusive is not None:
            cutoff = self.cutoff_exclusive
            if cutoff.tzinfo is None or cutoff.utcoffset() != timezone.utc.utcoffset(cutoff):
                raise ValueError("cohort cutoff must be timezone-aware UTC")


RECONSTRUCTED_HISTORICAL_COHORT = CohortSpec(
    name="reconstructed_historical_cohort_2026-08-16",
    expected_item_count=613,
    expected_calculation_count=116,
    cutoff_exclusive=datetime(2026, 8, 17, tzinfo=timezone.utc),
    reconstruction_note=(
        "Reconstructed from current active item/calculation state plus an exclusive "
        "item create_timestamp cutoff; not an immutable 2026-08-16 database snapshot."
    ),
)
CURRENT_AUDITED_COHORT = CohortSpec(
    name="current_active_linked_cohort_2026-08-18",
    expected_item_count=652,
    expected_calculation_count=124,
    cutoff_exclusive=None,
)
COHORTS = {
    RECONSTRUCTED_HISTORICAL_COHORT.name: RECONSTRUCTED_HISTORICAL_COHORT,
    CURRENT_AUDITED_COHORT.name: CURRENT_AUDITED_COHORT,
}


class ReadOnlyTransactionError(RuntimeError):
    """Raised before source reads when database read-only safety is not proven."""


class ExportDriftError(RuntimeError):
    """Raised when schema, cohort, or extracted graph counts have drifted."""


class PrivateOutputError(ValueError):
    """Raised when an output target is not an explicit private/ignored path."""


_SOFT_DELETE_FIELDS = (
    "create_timestamp",
    "update_timestamp",
    "delete_timestamp",
    "is_archived",
)
TABLE_FIELDS: dict[str, tuple[str, ...]] = {
    "project": (
        "uid",
        "account_id",
        "asset_id",
        "project_name",
        "project_budget_total",
        "project_room_breakout",
        "project_id",
        "project_status_id",
        "file_ids",
        *_SOFT_DELETE_FIELDS,
    ),
    "asset": (
        "uid",
        "account_id",
        "entity_id",
        "address_1",
        "address_2",
        "display_name",
        "city",
        "state",
        "zip",
        "purchase_price",
        "purchase_date",
        "estimated_rehab_cost",
        "arv",
        "property_tax",
        "in_service_date",
        "insurance_amount",
        "status_code_id",
        "asset_type",
        "file_ids",
        "asset_metadata",
        "property_type",
        "year_built",
        "square_footage",
        "number_of_bedrooms",
        "number_of_bathrooms",
        "number_of_units",
        "number_of_stories",
        "garage_type",
        "garage_cars",
        "acquisition_method",
        "land_value",
        "building_value",
        "personal_property_value",
        "not_allocated_separately",
        *_SOFT_DELETE_FIELDS,
    ),
    "rehab_regions": (
        "uid",
        "name",
        "is_default",
        *_SOFT_DELETE_FIELDS,
    ),
    "rehab_categories": (
        "uid",
        "name",
        "display_name",
        "description",
        *_SOFT_DELETE_FIELDS,
    ),
    "rehab_properties": (
        "uid",
        "category_id",
        "name",
        "display_name",
        "cost_type",
        "unit",
        "typical_cost",
        *_SOFT_DELETE_FIELDS,
    ),
    "rehab_calculations": (
        "uid",
        "project_id",
        "account_id",
        "calculation_name",
        "region_id",
        "estimated_duration_months",
        "misc_percentage",
        "holding_costs",
        "finance_costs",
        *_SOFT_DELETE_FIELDS,
    ),
    "rehab_calculation_items": (
        "uid",
        "calculation_id",
        "category_name",
        "property_name",
        "property_display_name",
        "typical_cost",
        "quantity",
        "notes",
        *_SOFT_DELETE_FIELDS,
    ),
}

_TABLE_MODELS = {
    "project": ProjectRecord,
    "asset": AssetRecord,
    "rehab_regions": RehabRegionRecord,
    "rehab_categories": RehabCategoryRecord,
    "rehab_properties": RehabPropertyRecord,
    "rehab_calculations": RehabCalculationRecord,
    "rehab_calculation_items": RehabCalculationItemRecord,
}
_JSON_FIELDS = {
    "project": {"file_ids"},
    "asset": {"file_ids", "asset_metadata"},
    "rehab_calculations": {"holding_costs", "finance_costs"},
}
_BOOLEAN_FIELDS = {
    "project": {"project_room_breakout", "is_archived"},
    "asset": {"not_allocated_separately", "is_archived"},
    "rehab_regions": {"is_default", "is_archived"},
    "rehab_categories": {"is_archived"},
    "rehab_properties": {"is_archived"},
    "rehab_calculations": {"is_archived"},
    "rehab_calculation_items": {"is_archived"},
}

_COHORT_FROM = """
FROM rehab_calculation_items AS i
JOIN rehab_calculations AS c ON c.uid = i.calculation_id
WHERE i.delete_timestamp IS NULL AND i.is_archived = 0
  AND c.delete_timestamp IS NULL AND c.is_archived = 0
"""


def _cohort_clause(cohort: CohortSpec) -> tuple[str, tuple[Any, ...]]:
    if cohort.cutoff_exclusive is None:
        return _COHORT_FROM, ()
    cutoff = cohort.cutoff_exclusive.astimezone(timezone.utc).replace(tzinfo=None)
    return _COHORT_FROM + "  AND i.create_timestamp < %s\n", (cutoff,)


def _select_rows(cursor: Any, query: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    if not query.lstrip().upper().startswith("SELECT"):
        raise ReadOnlyTransactionError("source extraction attempted a non-SELECT query")
    cursor.execute(query, tuple(params))
    description = cursor.description
    if description is None:
        raise ExportDriftError("source SELECT returned no column metadata")
    columns = [column[0] for column in description]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def _projection(alias: str, fields: Sequence[str]) -> str:
    return ", ".join(f"{alias}.`{field}` AS `{field}`" for field in fields)


def _validate_required_schema(cursor: Any) -> None:
    placeholders = ", ".join(["%s"] * len(TABLE_FIELDS))
    rows = _select_rows(
        cursor,
        "SELECT TABLE_NAME, COLUMN_NAME FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() "
        f"AND TABLE_NAME IN ({placeholders}) "
        "ORDER BY TABLE_NAME, ORDINAL_POSITION",
        tuple(TABLE_FIELDS),
    )
    observed: dict[str, set[str]] = {table: set() for table in TABLE_FIELDS}
    for row in rows:
        table = str(row["TABLE_NAME"])
        if table in observed:
            observed[table].add(str(row["COLUMN_NAME"]))
    missing = {
        table: sorted(set(fields) - observed[table])
        for table, fields in TABLE_FIELDS.items()
        if set(fields) - observed[table]
    }
    if missing:
        summary = ", ".join(
            f"{table}({len(columns)} missing)" for table, columns in sorted(missing.items())
        )
        raise ExportDriftError(f"canonical source schema drift: {summary}")


def _begin_asserted_read_only_snapshot(cursor: Any) -> datetime:
    cursor.execute("SET SESSION TRANSACTION READ ONLY")
    cursor.execute("START TRANSACTION READ ONLY")
    cursor.execute(
        "SELECT @@tx_read_only AS tx_read_only, @@tx_isolation AS tx_isolation, "
        "@@session.time_zone AS session_time_zone, "
        "@@system_time_zone AS system_time_zone"
    )
    row = cursor.fetchone()
    if row is None or int(row[0]) != 1:
        raise ReadOnlyTransactionError("database did not confirm a read-only transaction")
    if str(row[1]).upper().replace("_", "-") != "REPEATABLE-READ":
        raise ReadOnlyTransactionError("database transaction is not REPEATABLE READ")
    session_zone = str(row[2]).upper()
    system_zone = str(row[3]).upper()
    utc_session = session_zone in {"UTC", "+00:00"} or (
        session_zone == "SYSTEM" and system_zone in {"UTC", "+00:00"}
    )
    if not utc_session:
        raise ReadOnlyTransactionError("database session time zone is not UTC")
    cursor.execute("SELECT UTC_TIMESTAMP(6) AS snapshot_as_of")
    snapshot_row = cursor.fetchone()
    if snapshot_row is None or not isinstance(snapshot_row[0], datetime):
        raise ExportDriftError("database did not return a valid snapshot timestamp")
    snapshot_as_of = snapshot_row[0]
    if snapshot_as_of.tzinfo is None:
        snapshot_as_of = snapshot_as_of.replace(tzinfo=timezone.utc)
    return snapshot_as_of.astimezone(timezone.utc)


def _select_by_uids(
    cursor: Any,
    *,
    table: str,
    uids: set[int],
) -> list[dict[str, Any]]:
    if not uids:
        return []
    fields = TABLE_FIELDS[table]
    placeholders = ", ".join(["%s"] * len(uids))
    return _select_rows(
        cursor,
        f"SELECT {_projection('source', fields)} FROM `{table}` AS source "
        f"WHERE source.uid IN ({placeholders}) ORDER BY source.uid",
        tuple(sorted(uids)),
    )


def _decode_json(value: Any, *, table: str, field: str) -> Any:
    if value is None or not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError as exc:
        raise ExportDriftError(
            f"canonical JSON field is invalid: {table}.{field}"
        ) from exc


def _normalize_source_row(table: str, row: Mapping[str, Any]) -> dict[str, Any]:
    normalized = dict(row)
    for field in _JSON_FIELDS.get(table, set()):
        normalized[field] = _decode_json(normalized.get(field), table=table, field=field)
    for field in _BOOLEAN_FIELDS[table]:
        value = normalized.get(field)
        if value is None:
            normalized[field] = None
        elif value in (0, 1, False, True):
            normalized[field] = bool(value)
        else:
            raise ExportDriftError(f"canonical Boolean field is invalid: {table}.{field}")
    return normalized


def _model_rows(table: str, rows: Sequence[Mapping[str, Any]]) -> list[Any]:
    model = _TABLE_MODELS[table]
    validated: list[Any] = []
    for row in rows:
        try:
            validated.append(model.model_validate(_normalize_source_row(table, row)))
        except ValidationError as exc:
            # Production rows can contain names, addresses, notes, and tenant IDs.
            # Report only the table, field paths, and validation classes so the
            # operator can diagnose schema drift without leaking row values.
            error_shapes = sorted(
                {
                    f"{'.'.join(str(part) for part in error['loc'])}:{error['type']}"
                    for error in exc.errors(include_url=False, include_context=False)
                }
            )
            raise ExportDriftError(
                "canonical row validation failed: "
                f"table={table}; errors={len(exc.errors())}; "
                f"shapes={','.join(error_shapes)}"
            ) from exc
    return validated


def _validate_extracted_graph(
    *,
    cohort: CohortSpec,
    projects: Sequence[ProjectRecord],
    assets: Sequence[AssetRecord],
    regions: Sequence[RehabRegionRecord],
    categories: Sequence[RehabCategoryRecord],
    properties: Sequence[RehabPropertyRecord],
    calculations: Sequence[RehabCalculationRecord],
    items: Sequence[RehabCalculationItemRecord],
) -> None:
    del projects, assets, regions  # Missing/inactive parents remain disposition evidence.
    if len(items) != cohort.expected_item_count:
        raise ExportDriftError(
            "cohort item-count drift: "
            f"expected {cohort.expected_item_count}, observed {len(items)}"
        )
    calculation_ids = {item.calculation_id for item in items}
    if len(calculation_ids) != cohort.expected_calculation_count:
        raise ExportDriftError(
            "cohort calculation-count drift: "
            f"expected {cohort.expected_calculation_count}, observed {len(calculation_ids)}"
        )
    if {row.uid for row in calculations} != calculation_ids:
        raise ExportDriftError("calculation extraction does not cover the anchor item cohort")
    if any(not row.is_active for row in items) or any(
        not row.is_active for row in calculations
    ):
        raise ExportDriftError("anchor cohort contains inactive items or calculations")
    if any(not row.is_active for row in categories) or any(
        not row.is_active for row in properties
    ):
        raise ExportDriftError("active taxonomy snapshot contains inactive records")
    category_ids = {row.uid for row in categories}
    if any(row.category_id not in category_ids for row in properties):
        raise ExportDriftError("active RehabProperty graph has a missing active category")


def build_canonical_export(
    *,
    source_rows: Mapping[str, Sequence[Mapping[str, Any]]],
    cohort: CohortSpec,
    catalog_version: str,
    snapshot_as_of: datetime,
    exported_at: datetime | None = None,
) -> CanonicalRealBooksRehabExport:
    """Validate raw query rows and create a self-verifying separated export."""

    missing_tables = sorted(set(TABLE_FIELDS) - set(source_rows))
    if missing_tables:
        raise ExportDriftError(
            "source extraction omitted canonical tables: " + ", ".join(missing_tables)
        )
    projects = _model_rows("project", source_rows["project"])
    assets = _model_rows("asset", source_rows["asset"])
    regions = _model_rows("rehab_regions", source_rows["rehab_regions"])
    categories = _model_rows("rehab_categories", source_rows["rehab_categories"])
    properties = _model_rows("rehab_properties", source_rows["rehab_properties"])
    calculations = _model_rows("rehab_calculations", source_rows["rehab_calculations"])
    items = _model_rows(
        "rehab_calculation_items", source_rows["rehab_calculation_items"]
    )
    _validate_extracted_graph(
        cohort=cohort,
        projects=projects,
        assets=assets,
        regions=regions,
        categories=categories,
        properties=properties,
        calculations=calculations,
        items=items,
    )
    identities = [
        SourceIdentity(
            rehab_calculation_item_uid=item.uid,
            source_record_id=f"realbooks:rehab_calculation_items:{item.uid}",
            source_row=None,
            governed_scope_id=None,
            scope_mapping_method=None,
            scope_mapping_reviewed_by=None,
            scope_mapping_reviewed_at=None,
        )
        for item in sorted(items, key=lambda row: row.uid)
    ]
    draft = CanonicalRealBooksRehabExport(
        schema_version=SCHEMA_VERSION,
        catalog_version=catalog_version,
        source_system=SOURCE_SYSTEM,
        source_snapshot_sha256="0" * 64,
        snapshot_canonicalization_version=SNAPSHOT_CANONICALIZATION_VERSION,
        cohort_name=cohort.name,
        cohort_query_version=COHORT_QUERY_VERSION,
        cohort_cutoff_exclusive=cohort.cutoff_exclusive,
        snapshot_as_of=snapshot_as_of,
        exported_at=exported_at or datetime.now(timezone.utc),
        projects=sorted(projects, key=lambda row: row.uid),
        assets=sorted(assets, key=lambda row: row.uid),
        rehab_regions=sorted(regions, key=lambda row: row.uid),
        rehab_categories=sorted(categories, key=lambda row: row.uid),
        rehab_properties=sorted(properties, key=lambda row: row.uid),
        rehab_calculations=sorted(calculations, key=lambda row: row.uid),
        rehab_calculation_items=sorted(items, key=lambda row: row.uid),
        source_identities=identities,
        item_unit_assertions=[],
    )
    export = draft.model_copy(
        update={"source_snapshot_sha256": compute_source_snapshot_sha256(draft)}
    )
    export.verify_source_snapshot_sha256()
    return export


def export_from_connection(
    connection: Any,
    *,
    cohort: CohortSpec,
    catalog_version: str,
    exported_at: datetime | None = None,
) -> CanonicalRealBooksRehabExport:
    """Extract within an asserted read-only snapshot and always roll it back."""

    try:
        with connection.cursor() as cursor:
            snapshot_as_of = _begin_asserted_read_only_snapshot(cursor)
            _validate_required_schema(cursor)
            cohort_from, cohort_params = _cohort_clause(cohort)
            counts = _select_rows(
                cursor,
                "SELECT COUNT(*) AS item_count, "
                "COUNT(DISTINCT i.calculation_id) AS calculation_count "
                + cohort_from,
                cohort_params,
            )[0]
            if (
                int(counts["item_count"]) != cohort.expected_item_count
                or int(counts["calculation_count"])
                != cohort.expected_calculation_count
            ):
                raise ExportDriftError(
                    "cohort count drift before extraction: "
                    f"expected {cohort.expected_item_count}/"
                    f"{cohort.expected_calculation_count}, observed "
                    f"{counts['item_count']}/{counts['calculation_count']}"
                )
            items = _select_rows(
                cursor,
                f"SELECT {_projection('i', TABLE_FIELDS['rehab_calculation_items'])} "
                + cohort_from
                + "ORDER BY i.uid",
                cohort_params,
            )
            calculation_uids = {int(row["calculation_id"]) for row in items}
            calculations = _select_by_uids(
                cursor, table="rehab_calculations", uids=calculation_uids
            )
            project_uids = {int(row["project_id"]) for row in calculations}
            projects = _select_by_uids(cursor, table="project", uids=project_uids)
            asset_uids = {int(row["asset_id"]) for row in projects}
            assets = _select_by_uids(cursor, table="asset", uids=asset_uids)
            region_uids = {
                int(row["region_id"])
                for row in calculations
                if row["region_id"] is not None
            }
            regions = _select_by_uids(
                cursor, table="rehab_regions", uids=region_uids
            )
            categories = _select_rows(
                cursor,
                f"SELECT {_projection('source', TABLE_FIELDS['rehab_categories'])} "
                "FROM rehab_categories AS source "
                "WHERE source.delete_timestamp IS NULL AND source.is_archived = 0 "
                "ORDER BY source.uid",
            )
            properties = _select_rows(
                cursor,
                f"SELECT {_projection('source', TABLE_FIELDS['rehab_properties'])} "
                "FROM rehab_properties AS source "
                "WHERE source.delete_timestamp IS NULL AND source.is_archived = 0 "
                "ORDER BY source.uid",
            )
            source_rows = {
                "project": projects,
                "asset": assets,
                "rehab_regions": regions,
                "rehab_categories": categories,
                "rehab_properties": properties,
                "rehab_calculations": calculations,
                "rehab_calculation_items": items,
            }
            return build_canonical_export(
                source_rows=source_rows,
                cohort=cohort,
                catalog_version=catalog_version,
                snapshot_as_of=snapshot_as_of,
                exported_at=exported_at,
            )
    finally:
        connection.rollback()


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def connect_database_from_environment(*, dotenv_path: Path | None = None) -> Any:
    """Open the source connection without ever rendering credential values."""

    if dotenv_path is not None:
        _load_dotenv(dotenv_path)
    names = (
        "REALBOOKS_DB_HOST",
        "REALBOOKS_DB_PORT",
        "REALBOOKS_DB_NAME",
        "REALBOOKS_DB_USER",
        "REALBOOKS_DB_PASSWORD",
    )
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        raise RuntimeError("missing database environment variables: " + ", ".join(missing))
    try:
        port = int(os.environ["REALBOOKS_DB_PORT"])
    except ValueError as exc:
        raise RuntimeError("REALBOOKS_DB_PORT must be an integer") from exc
    if not 1 <= port <= 65535:
        raise RuntimeError("REALBOOKS_DB_PORT must be between 1 and 65535")
    try:
        import pymysql
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise RuntimeError(
            "install the realbooks-database optional dependency before export"
        ) from exc
    return pymysql.connect(
        host=os.environ["REALBOOKS_DB_HOST"],
        port=port,
        database=os.environ["REALBOOKS_DB_NAME"],
        user=os.environ["REALBOOKS_DB_USER"],
        password=os.environ["REALBOOKS_DB_PASSWORD"],
        charset="utf8mb4",
        connect_timeout=10,
        read_timeout=30,
        write_timeout=30,
        autocommit=False,
    )


def export_from_environment(
    *,
    cohort: CohortSpec,
    catalog_version: str,
    dotenv_path: Path | None = None,
) -> CanonicalRealBooksRehabExport:
    """Own, roll back, and close a source connection for one extraction."""

    connection = connect_database_from_environment(dotenv_path=dotenv_path)
    try:
        return export_from_connection(
            connection,
            cohort=cohort,
            catalog_version=catalog_version,
        )
    finally:
        connection.close()


def _is_ignored_repo_path(path: Path, repository_root: Path) -> bool:
    try:
        relative = path.relative_to(repository_root)
    except ValueError:
        return True
    completed = subprocess.run(
        ["git", "check-ignore", "--quiet", "--no-index", "--", str(relative)],
        cwd=repository_root,
        check=False,
        capture_output=True,
        text=False,
    )
    return completed.returncode == 0


def _is_tracked_repo_path(path: Path, repository_root: Path) -> bool:
    try:
        relative = path.relative_to(repository_root)
    except ValueError:
        return False
    completed = subprocess.run(
        ["git", "ls-files", "--error-unmatch", "--", str(relative)],
        cwd=repository_root,
        check=False,
        capture_output=True,
        text=False,
    )
    return completed.returncode == 0


def validate_private_output_path(*, output: Path, repository_root: Path) -> Path:
    """Resolve and validate a new private output path without creating it."""

    resolved_root = repository_root.resolve()
    resolved_output = output.resolve(strict=False)
    if not resolved_output.parent.is_dir():
        raise PrivateOutputError("private output parent directory does not exist")
    if _is_tracked_repo_path(resolved_output, resolved_root):
        raise PrivateOutputError("private output path is tracked by git")
    if resolved_output.exists():
        raise PrivateOutputError("private output already exists; refusing to overwrite")
    if not _is_ignored_repo_path(resolved_output, resolved_root):
        raise PrivateOutputError(
            "repository-local output must be ignored by git (for example data/private/)"
        )
    return resolved_output


def render_export_transport(
    export: CanonicalRealBooksRehabExport,
) -> tuple[bytes, str]:
    """Return private JSON bytes and their separate transport SHA-256."""

    export.verify_source_snapshot_sha256()
    data = (
        json.dumps(export.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    return data, hashlib.sha256(data).hexdigest()


def write_private_export(
    export: CanonicalRealBooksRehabExport,
    *,
    output: Path,
    repository_root: Path,
) -> str:
    """Create exactly one new 0600 file at an ignored or external path."""

    resolved_output = validate_private_output_path(
        output=output,
        repository_root=repository_root,
    )
    data, transport_sha256 = render_export_transport(export)
    descriptor = os.open(
        resolved_output,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        # Preserve a partial private file for explicit operator inspection;
        # never broaden the mutation by deleting or overwriting automatically.
        raise
    return transport_sha256


__all__ = [
    "COHORTS",
    "CURRENT_AUDITED_COHORT",
    "CohortSpec",
    "ExportDriftError",
    "PrivateOutputError",
    "RECONSTRUCTED_HISTORICAL_COHORT",
    "ReadOnlyTransactionError",
    "TABLE_FIELDS",
    "build_canonical_export",
    "connect_database_from_environment",
    "export_from_connection",
    "export_from_environment",
    "render_export_transport",
    "validate_private_output_path",
    "write_private_export",
]
