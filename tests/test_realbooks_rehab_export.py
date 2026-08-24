from __future__ import annotations

import hashlib
import json
import stat
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from realbooks_cost_model.integration.realbooks_rehab import (
    SourceSnapshotIntegrityError,
    compute_source_snapshot_sha256,
    load_rehab_export,
)
from realbooks_cost_model.integration.realbooks_rehab_export import (
    CURRENT_AUDITED_COHORT,
    RECONSTRUCTED_HISTORICAL_COHORT,
    CohortSpec,
    ExportDriftError,
    PrivateOutputError,
    ReadOnlyTransactionError,
    TABLE_FIELDS,
    build_canonical_export,
    export_from_connection,
    render_export_transport,
    validate_private_output_path,
    write_private_export,
)


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
STAMP = datetime(2026, 8, 18, 12, tzinfo=timezone.utc)
NAIVE_STAMP = STAMP.replace(tzinfo=None)


def _soft_delete(*, archived: bool = False) -> dict[str, Any]:
    return {
        "create_timestamp": NAIVE_STAMP,
        "update_timestamp": None,
        "delete_timestamp": None,
        "is_archived": 1 if archived else 0,
    }


def _source_rows() -> dict[str, list[dict[str, Any]]]:
    return {
        "project": [
            {
                "uid": 100,
                "account_id": 7,
                "asset_id": 200,
                "project_name": "Synthetic project",
                "project_budget_total": Decimal("123.45"),
                "project_room_breakout": 1,
                "project_id": None,
                "project_status_id": None,
                "file_ids": "[]",
                **_soft_delete(archived=True),
            }
        ],
        "asset": [
            {
                "uid": 200,
                "account_id": 7,
                "entity_id": None,
                "address_1": "Synthetic fixture address",
                "address_2": None,
                "display_name": "Synthetic asset",
                "city": "St Louis",
                "state": "MO",
                "zip": "00601",
                "purchase_price": Decimal("100000.00"),
                "purchase_date": NAIVE_STAMP,
                "estimated_rehab_cost": None,
                "arv": None,
                "property_tax": None,
                "in_service_date": None,
                "insurance_amount": None,
                "status_code_id": None,
                "asset_type": "fix_and_flip",
                "file_ids": "[]",
                "asset_metadata": "{}",
                "property_type": "single_family_home",
                "year_built": 1950,
                "square_footage": 1200.0,
                "number_of_bedrooms": 3,
                "number_of_bathrooms": 2.0,
                "number_of_units": 1,
                "number_of_stories": 1,
                "garage_type": "detached",
                "garage_cars": 1,
                "acquisition_method": "unrelated_party",
                "land_value": 20000.0,
                "building_value": 80000.0,
                "personal_property_value": None,
                "not_allocated_separately": 0,
                **_soft_delete(),
            }
        ],
        "rehab_regions": [],
        "rehab_categories": [
            {
                "uid": 400,
                "name": "Kitchen",
                "display_name": "Kitchen",
                "description": None,
                **_soft_delete(),
            }
        ],
        "rehab_properties": [
            {
                "uid": 500,
                "category_id": 400,
                "name": "Unresolved unit property",
                "display_name": "Unresolved unit property",
                "cost_type": "fixed",
                "unit": None,
                "typical_cost": Decimal("100.00"),
                **_soft_delete(),
            }
        ],
        "rehab_calculations": [
            {
                "uid": 600,
                "project_id": 100,
                "account_id": 7,
                "calculation_name": "Synthetic calculation",
                "region_id": None,
                "estimated_duration_months": 3,
                "misc_percentage": Decimal("0.10"),
                "holding_costs": "{}",
                "finance_costs": None,
                **_soft_delete(),
            }
        ],
        "rehab_calculation_items": [
            {
                "uid": 700,
                "calculation_id": 600,
                "category_name": "Kitchen",
                "property_name": "Unresolved unit property",
                "property_display_name": "Unresolved unit property",
                "typical_cost": Decimal("100.00"),
                "quantity": Decimal("1"),
                "notes": None,
                **_soft_delete(),
            }
        ],
    }


def _cohort() -> CohortSpec:
    return CohortSpec(
        name="synthetic_test_cohort",
        expected_item_count=1,
        expected_calculation_count=1,
    )


def _export():
    return build_canonical_export(
        source_rows=_source_rows(),
        cohort=_cohort(),
        catalog_version="scope-catalog.test.v1",
        snapshot_as_of=STAMP,
        exported_at=STAMP + timedelta(seconds=1),
    )


def test_audited_cohort_specs_preserve_current_vs_reconstruction() -> None:
    assert RECONSTRUCTED_HISTORICAL_COHORT.expected_item_count == 613
    assert RECONSTRUCTED_HISTORICAL_COHORT.expected_calculation_count == 116
    assert RECONSTRUCTED_HISTORICAL_COHORT.cutoff_exclusive == datetime(
        2026, 8, 17, tzinfo=timezone.utc
    )
    assert "not an immutable" in (
        RECONSTRUCTED_HISTORICAL_COHORT.reconstruction_note or ""
    )
    assert CURRENT_AUDITED_COHORT.expected_item_count == 652
    assert CURRENT_AUDITED_COHORT.expected_calculation_count == 124
    assert CURRENT_AUDITED_COHORT.cutoff_exclusive is None


def test_export_preserves_nulls_inactive_parents_and_unreviewed_identity() -> None:
    export = _export()

    assert export.projects[0].is_archived is True
    assert export.assets[0].entity_id is None
    assert export.rehab_calculations[0].region_id is None
    assert export.rehab_properties[0].unit is None
    assert export.assets[0].zip == "00601"
    identity = export.source_identities[0]
    assert identity.source_record_id == "realbooks:rehab_calculation_items:700"
    assert identity.source_row is None
    assert identity.governed_scope_id is None
    assert identity.scope_mapping_method is None
    export.verify_source_snapshot_sha256()


def test_source_snapshot_hash_excludes_transport_and_sidecar_but_not_rows() -> None:
    export = _export()
    later_transport = export.model_copy(
        update={"exported_at": export.exported_at + timedelta(hours=1)}
    )
    changed_identity = export.source_identities[0].model_copy(
        update={"source_record_id": "different-transport-identity"}
    )
    later_transport = later_transport.model_copy(
        update={"source_identities": [changed_identity]}
    )
    assert compute_source_snapshot_sha256(later_transport) == (
        export.source_snapshot_sha256
    )

    changed_item = export.rehab_calculation_items[0].model_copy(
        update={"notes": "canonical source changed"}
    )
    changed_rows = export.model_copy(update={"rehab_calculation_items": [changed_item]})
    assert compute_source_snapshot_sha256(changed_rows) != export.source_snapshot_sha256

    original_bytes, original_transport = render_export_transport(export)
    changed_bytes = (
        json.dumps(later_transport.model_dump(mode="json"), indent=2, sort_keys=True)
        + "\n"
    ).encode("utf-8")
    assert hashlib.sha256(changed_bytes).hexdigest() != original_transport
    assert hashlib.sha256(original_bytes).hexdigest() == original_transport


def test_loader_recomputes_source_snapshot_hash(tmp_path: Path) -> None:
    export = _export()
    payload = export.model_dump(mode="json")
    payload["rehab_calculation_items"][0]["notes"] = "tampered"
    path = tmp_path / "private_export.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(SourceSnapshotIntegrityError, match="snapshot SHA-256"):
        load_rehab_export(path)


def test_rendered_export_round_trips_without_temporal_hash_drift(
    tmp_path: Path,
) -> None:
    export = _export()
    payload, _ = render_export_transport(export)
    path = tmp_path / "private_export.json"
    path.write_bytes(payload)

    loaded = load_rehab_export(path)

    assert loaded.source_snapshot_sha256 == export.source_snapshot_sha256
    assert loaded.assets[0].purchase_date == export.assets[0].purchase_date


def test_count_and_active_taxonomy_drift_fail_closed() -> None:
    rows = _source_rows()
    rows["rehab_calculation_items"] = []
    with pytest.raises(ExportDriftError, match="item-count drift"):
        build_canonical_export(
            source_rows=rows,
            cohort=_cohort(),
            catalog_version="scope-catalog.test.v1",
            snapshot_as_of=STAMP,
        )

    rows = _source_rows()
    rows["rehab_categories"] = []
    with pytest.raises(ExportDriftError, match="missing active category"):
        build_canonical_export(
            source_rows=rows,
            cohort=_cohort(),
            catalog_version="scope-catalog.test.v1",
            snapshot_as_of=STAMP,
        )


class _FakeCursor:
    def __init__(self, connection: "_FakeConnection") -> None:
        self.connection = connection
        self.description: list[tuple[str]] | None = None
        self._rows: list[tuple[Any, ...]] = []

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, query: str, params: tuple[Any, ...] = ()) -> None:
        normalized = " ".join(query.split())
        self.connection.statements.append(normalized)
        self.description = None
        self._rows = []
        if normalized.startswith("SET SESSION TRANSACTION READ ONLY"):
            return
        if normalized.startswith("START TRANSACTION READ ONLY"):
            return
        if normalized.startswith("SELECT @@tx_read_only"):
            self._rows = [
                (
                    self.connection.read_only_value,
                    "REPEATABLE-READ",
                    "UTC",
                    "UTC",
                )
            ]
            return
        if normalized.startswith("SELECT UTC_TIMESTAMP"):
            self._rows = [(NAIVE_STAMP,)]
            return
        if "FROM information_schema.COLUMNS" in normalized:
            self.description = [("TABLE_NAME",), ("COLUMN_NAME",)]
            self._rows = [
                (table, field)
                for table, fields in TABLE_FIELDS.items()
                for field in fields
            ]
            return
        if normalized.startswith("SELECT COUNT(*) AS item_count"):
            self.description = [("item_count",), ("calculation_count",)]
            self._rows = [self.connection.counts]
            return
        rows = _source_rows()
        table = next(
            (
                name
                for name in TABLE_FIELDS
                if f"FROM `{name}` AS source" in normalized
                or f"FROM {name} AS source" in normalized
            ),
            None,
        )
        if "FROM rehab_calculation_items AS i" in normalized:
            table = "rehab_calculation_items"
        if table is None:
            raise AssertionError(f"unexpected query shape: {normalized}")
        fields = TABLE_FIELDS[table]
        self.description = [(field,) for field in fields]
        self._rows = [tuple(row[field] for field in fields) for row in rows[table]]

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)


class _FakeConnection:
    def __init__(
        self,
        *,
        read_only_value: int = 1,
        counts: tuple[int, int] = (1, 1),
    ) -> None:
        self.read_only_value = read_only_value
        self.counts = counts
        self.statements: list[str] = []
        self.rollback_count = 0

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self)

    def rollback(self) -> None:
        self.rollback_count += 1


def test_connection_export_asserts_read_only_before_every_source_select() -> None:
    connection = _FakeConnection()
    export = export_from_connection(
        connection,
        cohort=_cohort(),
        catalog_version="scope-catalog.test.v1",
        exported_at=STAMP + timedelta(seconds=1),
    )

    assert len(export.rehab_calculation_items) == 1
    assert connection.statements[:4] == [
        "SET SESSION TRANSACTION READ ONLY",
        "START TRANSACTION READ ONLY",
        "SELECT @@tx_read_only AS tx_read_only, @@tx_isolation AS tx_isolation, @@session.time_zone AS session_time_zone, @@system_time_zone AS system_time_zone",
        "SELECT UTC_TIMESTAMP(6) AS snapshot_as_of",
    ]
    assert connection.rollback_count == 1
    assert all(
        statement.startswith("SELECT")
        for statement in connection.statements[2:]
    )


def test_connection_export_rejects_unproven_read_only_and_count_drift() -> None:
    unsafe = _FakeConnection(read_only_value=0)
    with pytest.raises(ReadOnlyTransactionError, match="read-only"):
        export_from_connection(
            unsafe,
            cohort=_cohort(),
            catalog_version="scope-catalog.test.v1",
        )
    assert unsafe.rollback_count == 1
    assert not any("information_schema" in query for query in unsafe.statements)

    drifted = _FakeConnection(counts=(2, 1))
    with pytest.raises(ExportDriftError, match="count drift before extraction"):
        export_from_connection(
            drifted,
            cohort=_cohort(),
            catalog_version="scope-catalog.test.v1",
        )
    assert drifted.rollback_count == 1


def test_private_writer_requires_untracked_target_and_never_overwrites(
    tmp_path: Path,
) -> None:
    unsafe = REPOSITORY_ROOT / "private_rehab_export_should_not_be_tracked.json"
    with pytest.raises(PrivateOutputError, match="ignored by git"):
        validate_private_output_path(output=unsafe, repository_root=REPOSITORY_ROOT)

    output = tmp_path / "canonical_private_export.json"
    digest = write_private_export(
        _export(),
        output=output,
        repository_root=REPOSITORY_ROOT,
    )
    assert digest == hashlib.sha256(output.read_bytes()).hexdigest()
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    with pytest.raises(PrivateOutputError, match="refusing to overwrite"):
        write_private_export(
            _export(),
            output=output,
            repository_root=REPOSITORY_ROOT,
        )


@pytest.mark.skipif(
    not (REPOSITORY_ROOT / ".git").exists(),
    reason="tracked-path precedence assertion requires Git metadata",
)
def test_private_output_rejects_git_tracked_path_before_ignore_acceptance() -> None:
    tracked = (
        REPOSITORY_ROOT
        / "data/external/bls_ppi_construction_materials_provisional.csv"
    )
    with pytest.raises(PrivateOutputError, match="tracked by git"):
        validate_private_output_path(
            output=tracked,
            repository_root=REPOSITORY_ROOT,
        )
