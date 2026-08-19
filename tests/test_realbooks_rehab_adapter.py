from __future__ import annotations

import csv
import hashlib
import json
import stat
import subprocess
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from realbooks_cost_model.integration.realbooks_rehab import (
    CROSSWALK_COLUMNS,
    CanonicalGraphIntegrityError,
    CanonicalRealBooksRehabExport,
    CrosswalkIntegrityError,
    CrosswalkMappingStatus,
    DispositionReason,
    DispositionStatus,
    RealBooksRehabAdapter,
    ScopePropertyCrosswalk,
    ScopePropertyCrosswalkEntry,
    compute_source_snapshot_sha256,
    compute_taxonomy_snapshot_sha256,
    load_rehab_export,
    load_scope_property_crosswalk,
)


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
STAMP = "2026-08-16T12:00:00Z"


def _soft_delete_fields() -> dict[str, object]:
    return {
        "create_timestamp": STAMP,
        "update_timestamp": STAMP,
        "delete_timestamp": None,
        "is_archived": False,
    }


def _export_payload() -> dict[str, object]:
    return {
        "schema_version": "realbooks-rehab-export.v1",
        "catalog_version": "scope-catalog.test.v1",
        "source_system": "RealBooks synthetic contract fixture",
        "source_snapshot_sha256": "0" * 64,
        "snapshot_canonicalization_version": "realbooks-rehab-snapshot-c14n.v1",
        "cohort_name": "synthetic_contract_fixture",
        "cohort_query_version": "realbooks-rehab-active-item-calculation.v1",
        "cohort_cutoff_exclusive": None,
        "snapshot_as_of": STAMP,
        "exported_at": STAMP,
        "projects": [
            {
                **_soft_delete_fields(),
                "uid": 100,
                "account_id": 7,
                "asset_id": 200,
                "project_name": "Fixture rehab",
                "project_budget_total": 25000.0,
                "project_room_breakout": True,
                "project_id": None,
                "project_status_id": 3,
                "file_ids": [],
            }
        ],
        "assets": [
            {
                **_soft_delete_fields(),
                "uid": 200,
                "account_id": 7,
                "entity_id": 8,
                "address_1": "Private fixture address",
                "address_2": None,
                "display_name": "Fixture asset",
                "city": "St Louis",
                "state": "MO",
                "zip": "00601",
                "purchase_price": 100000.0,
                "purchase_date": "2025-01-01",
                "estimated_rehab_cost": None,
                "arv": None,
                "property_tax": None,
                "in_service_date": None,
                "insurance_amount": None,
                "status_code_id": None,
                "asset_type": "fix_and_flip",
                "file_ids": [],
                "asset_metadata": {},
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
                "land_value": "20000.00",
                "building_value": "80000.00",
                "personal_property_value": None,
                "not_allocated_separately": False,
            }
        ],
        "rehab_regions": [
            {
                **_soft_delete_fields(),
                "uid": 300,
                "name": "Default",
                "is_default": True,
            }
        ],
        "rehab_categories": [
            {
                **_soft_delete_fields(),
                "uid": 400,
                "name": "Kitchen",
                "display_name": "Kitchen",
                "description": "Fixture category",
            }
        ],
        "rehab_properties": [
            {
                **_soft_delete_fields(),
                "uid": 500,
                "category_id": 400,
                "name": "Full Replacement",
                "display_name": "Full Replacement",
                "cost_type": "fixed",
                "unit": "job",
                "typical_cost": "10000.00",
            }
        ],
        "rehab_calculations": [
            {
                **_soft_delete_fields(),
                "uid": 600,
                "project_id": 100,
                "account_id": 7,
                "calculation_name": "Initial rehab estimate",
                "region_id": 300,
                "estimated_duration_months": 3.0,
                "misc_percentage": "0.10",
                "holding_costs": {"monthly": "1000.00"},
                "finance_costs": None,
            }
        ],
        "rehab_calculation_items": [
            {
                **_soft_delete_fields(),
                "uid": 700,
                "calculation_id": 600,
                "category_name": "Kitchen",
                "property_name": "Full Replacement",
                "property_display_name": "Full Replacement",
                "typical_cost": "10000.00",
                "quantity": "1",
                "notes": "Preserve this raw note",
            }
        ],
        "source_identities": [
            {
                "rehab_calculation_item_uid": 700,
                "source_record_id": "rehab_calculation_items:700",
                "source_row": 2,
                "governed_scope_id": "kitchen__full_replacement",
                "scope_mapping_method": "reviewed_item_to_scope",
                "scope_mapping_reviewed_by": "Fixture reviewer",
                "scope_mapping_reviewed_at": STAMP,
            }
        ],
        "item_unit_assertions": [],
    }


def _export(**mutations: object) -> CanonicalRealBooksRehabExport:
    payload = _export_payload()
    payload.update(mutations)
    draft = CanonicalRealBooksRehabExport.model_validate(payload)
    return draft.model_copy(
        update={"source_snapshot_sha256": compute_source_snapshot_sha256(draft)}
    )


def _crosswalk(
    *,
    status: CrosswalkMappingStatus = CrosswalkMappingStatus.approved,
    source_hash: str | None = None,
) -> ScopePropertyCrosswalk:
    return ScopePropertyCrosswalk(
        [
            ScopePropertyCrosswalkEntry(
                catalog_version="scope-catalog.test.v1",
                scope_id="kitchen__full_replacement",
                rehab_category_uid=400,
                rehab_category_name="Kitchen",
                rehab_property_uid=500,
                rehab_property_name="Full Replacement",
                rehab_property_display_name="Full Replacement",
                rehab_property_unit="job",
                mapping_status=status,
                mapping_confidence=(
                    Decimal("1.0")
                    if status is CrosswalkMappingStatus.approved
                    else None
                ),
                mapping_method="authorized_export_uid_join",
                manual_review_required=status is not CrosswalkMappingStatus.approved,
                reviewed_by=(
                    "Fixture reviewer"
                    if status is CrosswalkMappingStatus.approved
                    else None
                ),
                reviewed_at=(
                    datetime(2026, 8, 16, tzinfo=timezone.utc)
                    if status is CrosswalkMappingStatus.approved
                    else None
                ),
                effective_from="2026-08-16",
                effective_to=None,
                source_hash=(
                    source_hash or compute_taxonomy_snapshot_sha256(_export())
                ),
                notes="Synthetic contract fixture",
            )
        ]
    )


def _adapt(export: CanonicalRealBooksRehabExport, crosswalk=None):
    export = export.model_copy(
        update={"source_snapshot_sha256": compute_source_snapshot_sha256(export)}
    )
    return RealBooksRehabAdapter(
        crosswalk
        or _crosswalk(source_hash=compute_taxonomy_snapshot_sha256(export))
    ).ingest(export)


def test_admitted_record_preserves_canonical_lineage_and_maps_allowance() -> None:
    result = _adapt(_export())

    assert result.counts.model_dump() == {
        "admitted": 1,
        "quarantined": 0,
        "unmatched": 0,
        "rejected": 0,
        "total": 1,
    }
    record = result.admitted_records[0]
    canonical = record.canonical_realbooks_fields
    assert canonical.rehab_calculation_item.uid == 700
    assert canonical.rehab_calculation_item.notes == "Preserve this raw note"
    assert canonical.project.uid == 100
    assert canonical.asset.uid == 200
    assert canonical.asset.zip == "00601"
    assert canonical.rehab_calculation.create_timestamp.isoformat().startswith("2026-08-16")
    derived = record.derived_estimator_fields
    assert derived.cost_evidence_stage == "system_allowance"
    assert derived.system_allowance == Decimal("10000.00")
    assert derived.scope_line_input.unit == "job"
    assert derived.scope_line_input.quantity == 1
    assert record.governed_sidecar_evidence.item_scope_mapping_method == (
        "reviewed_item_to_scope"
    )
    assert record.proposed_future_production_fields.status == (
        "proposed_not_in_canonical_schema"
    )
    estimate = result.property_estimates[0]
    assert estimate.property_id == "200"
    assert estimate.project_id == "100"
    assert estimate.property_zip == "00601"
    assert estimate.scope_lines[0].line_id == "realbooks_rehab_item:700"


def test_canonical_numeric_asset_fields_preserve_decimal_precision() -> None:
    payload = _export_payload()
    asset = payload["assets"][0]  # type: ignore[index]
    asset.update(  # type: ignore[union-attr]
        estimated_rehab_cost="12345.678901",
        arv="234567.890123",
        property_tax="3456.789012",
        insurance_amount="4567.890123",
        square_footage="1200.125",
    )

    export = CanonicalRealBooksRehabExport.model_validate(payload)

    canonical_asset = export.assets[0]
    assert canonical_asset.estimated_rehab_cost == Decimal("12345.678901")
    assert canonical_asset.arv == Decimal("234567.890123")
    assert canonical_asset.property_tax == Decimal("3456.789012")
    assert canonical_asset.insurance_amount == Decimal("4567.890123")
    assert canonical_asset.square_footage == Decimal("1200.125")


def test_integer_production_identifiers_are_strict() -> None:
    payload = _export_payload()
    payload["projects"][0]["uid"] = "100"  # type: ignore[index]

    with pytest.raises(ValidationError, match="valid integer"):
        CanonicalRealBooksRehabExport.model_validate(payload)


def test_asset_dates_reject_arbitrary_strings() -> None:
    payload = _export_payload()
    payload["assets"][0]["purchase_date"] = "not-a-date"  # type: ignore[index]

    with pytest.raises(ValidationError, match="purchase_date"):
        CanonicalRealBooksRehabExport.model_validate(payload)


@pytest.mark.parametrize("identity_field", ["source_record_id", "source_row"])
def test_source_identity_values_are_unique(identity_field: str) -> None:
    payload = _export_payload()
    duplicate_item = dict(payload["rehab_calculation_items"][0])  # type: ignore[index]
    duplicate_item["uid"] = 701
    payload["rehab_calculation_items"].append(duplicate_item)  # type: ignore[union-attr]
    duplicate_identity = dict(payload["source_identities"][0])  # type: ignore[index]
    duplicate_identity["rehab_calculation_item_uid"] = 701
    duplicate_identity["source_record_id"] = "realbooks-item-701"
    duplicate_identity["source_row"] = 701
    duplicate_identity[identity_field] = payload["source_identities"][0][identity_field]  # type: ignore[index]
    payload["source_identities"].append(duplicate_identity)  # type: ignore[union-attr]

    with pytest.raises(ValidationError, match=f"duplicate.*{identity_field}"):
        CanonicalRealBooksRehabExport.model_validate(payload)


@pytest.mark.parametrize(
    ("collection", "field"),
    [
        ("projects", "project_id"),
        ("projects", "project_status_id"),
        ("assets", "status_code_id"),
    ],
)
def test_optional_production_identifiers_are_positive_when_present(
    collection: str, field: str
) -> None:
    payload = _export_payload()
    payload[collection][0][field] = 0  # type: ignore[index]

    with pytest.raises(ValidationError, match="greater than 0"):
        CanonicalRealBooksRehabExport.model_validate(payload)


@pytest.mark.parametrize(
    ("collection", "expected_reason"),
    [
        ("rehab_calculation_items", DispositionReason.source_item_inactive),
        ("rehab_calculations", DispositionReason.calculation_inactive),
        ("projects", DispositionReason.project_inactive),
        ("assets", DispositionReason.asset_inactive),
        ("rehab_regions", DispositionReason.region_inactive),
        ("rehab_categories", DispositionReason.category_inactive),
        ("rehab_properties", DispositionReason.property_inactive),
    ],
)
def test_soft_deleted_or_archived_records_are_rejected(
    collection: str, expected_reason: DispositionReason
) -> None:
    payload = _export_payload()
    payload[collection][0]["is_archived"] = True  # type: ignore[index]

    result = _adapt(CanonicalRealBooksRehabExport.model_validate(payload))

    assert result.dispositions[0].status is DispositionStatus.rejected
    assert result.dispositions[0].reason_codes == [expected_reason]


def test_nonnull_delete_timestamp_is_rejected() -> None:
    payload = _export_payload()
    payload["rehab_calculation_items"][0]["delete_timestamp"] = (  # type: ignore[index]
        "2026-08-18T12:00:00Z"
    )

    result = _adapt(CanonicalRealBooksRehabExport.model_validate(payload))

    assert result.dispositions[0].status is DispositionStatus.rejected
    assert result.dispositions[0].reason_codes == [
        DispositionReason.source_item_inactive
    ]


def test_tenant_mismatch_is_rejected() -> None:
    payload = _export_payload()
    payload["rehab_calculations"][0]["account_id"] = 99  # type: ignore[index]

    result = _adapt(CanonicalRealBooksRehabExport.model_validate(payload))

    assert result.dispositions[0].reason_codes == [DispositionReason.tenant_mismatch]


def test_missing_asset_entity_id_is_preserved_and_rejected() -> None:
    payload = _export_payload()
    payload["assets"][0]["entity_id"] = None  # type: ignore[index]

    result = _adapt(CanonicalRealBooksRehabExport.model_validate(payload))

    assert result.dispositions[0].reason_codes == [
        DispositionReason.missing_asset_entity_id
    ]


def test_null_region_is_preserved_and_rejected_at_item_grain() -> None:
    payload = _export_payload()
    payload["rehab_calculations"][0]["region_id"] = None  # type: ignore[index]

    export = CanonicalRealBooksRehabExport.model_validate(payload)
    assert export.rehab_calculations[0].region_id is None

    result = _adapt(export)
    assert result.dispositions[0].status is DispositionStatus.rejected
    assert result.dispositions[0].reason_codes == [
        DispositionReason.missing_region_link
    ]


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        (("projects", "asset_id", 999), DispositionReason.missing_asset_link),
        (("rehab_calculations", "project_id", 999), DispositionReason.missing_project_link),
        (
            ("rehab_calculation_items", "calculation_id", 999),
            DispositionReason.missing_calculation_link,
        ),
        (("rehab_calculations", "region_id", 999), DispositionReason.missing_region_link),
        (
            ("rehab_properties", "category_id", 999),
            DispositionReason.property_category_mismatch,
        ),
    ],
)
def test_canonical_relationship_breaks_are_rejected(mutation, reason) -> None:
    payload = _export_payload()
    collection, field, value = mutation
    payload[collection][0][field] = value  # type: ignore[index]

    result = _adapt(CanonicalRealBooksRehabExport.model_validate(payload))

    assert result.dispositions[0].status is DispositionStatus.rejected
    assert result.dispositions[0].reason_codes == [reason]


def test_unreferenced_project_with_missing_asset_fails_closed() -> None:
    payload = _export_payload()
    orphan = dict(payload["projects"][0])  # type: ignore[index]
    orphan.update(uid=101, asset_id=999)
    payload["projects"].append(orphan)  # type: ignore[union-attr]

    with pytest.raises(CanonicalGraphIntegrityError, match="missing Asset uid 999"):
        _adapt(CanonicalRealBooksRehabExport.model_validate(payload))


def test_unreferenced_project_tenant_mismatch_fails_closed() -> None:
    payload = _export_payload()
    asset = dict(payload["assets"][0])  # type: ignore[index]
    asset.update(uid=201, account_id=8)
    payload["assets"].append(asset)  # type: ignore[union-attr]
    project = dict(payload["projects"][0])  # type: ignore[index]
    project.update(uid=101, asset_id=201)
    payload["projects"].append(project)  # type: ignore[union-attr]

    with pytest.raises(CanonicalGraphIntegrityError, match="different account_id"):
        _adapt(CanonicalRealBooksRehabExport.model_validate(payload))


@pytest.mark.parametrize(
    ("field", "expected"),
    [
        ("project_id", "missing Project uid 999"),
        ("region_id", "missing RehabRegion uid 999"),
    ],
)
def test_unreferenced_calculation_relationships_fail_closed(
    field: str, expected: str
) -> None:
    payload = _export_payload()
    calculation = dict(payload["rehab_calculations"][0])  # type: ignore[index]
    calculation.update(uid=601)
    calculation[field] = 999
    payload["rehab_calculations"].append(calculation)  # type: ignore[union-attr]

    with pytest.raises(CanonicalGraphIntegrityError, match=expected):
        _adapt(CanonicalRealBooksRehabExport.model_validate(payload))


def test_unreferenced_calculation_tenant_mismatch_fails_closed() -> None:
    payload = _export_payload()
    calculation = dict(payload["rehab_calculations"][0])  # type: ignore[index]
    calculation.update(uid=601, account_id=8)
    payload["rehab_calculations"].append(calculation)  # type: ignore[union-attr]

    with pytest.raises(CanonicalGraphIntegrityError, match="different account_id"):
        _adapt(CanonicalRealBooksRehabExport.model_validate(payload))


def test_unreferenced_property_with_missing_category_fails_closed() -> None:
    payload = _export_payload()
    rehab_property = dict(payload["rehab_properties"][0])  # type: ignore[index]
    rehab_property.update(uid=501, category_id=999)
    payload["rehab_properties"].append(rehab_property)  # type: ignore[union-attr]

    with pytest.raises(
        CanonicalGraphIntegrityError, match="missing RehabCategory uid 999"
    ):
        _adapt(CanonicalRealBooksRehabExport.model_validate(payload))


def test_unreferenced_inactive_record_fails_closed() -> None:
    payload = _export_payload()
    asset = dict(payload["assets"][0])  # type: ignore[index]
    asset.update(uid=201, is_archived=True)
    payload["assets"].append(asset)  # type: ignore[union-attr]

    with pytest.raises(CanonicalGraphIntegrityError, match="archived or soft-deleted"):
        _adapt(CanonicalRealBooksRehabExport.model_validate(payload))


def test_unreferenced_asset_without_entity_id_fails_closed() -> None:
    payload = _export_payload()
    asset = dict(payload["assets"][0])  # type: ignore[index]
    asset.update(uid=201, entity_id=None)
    payload["assets"].append(asset)  # type: ignore[union-attr]

    with pytest.raises(CanonicalGraphIntegrityError, match="has no entity_id"):
        _adapt(CanonicalRealBooksRehabExport.model_validate(payload))


def test_unit_is_derived_from_property_and_conflicts_are_quarantined() -> None:
    payload = _export_payload()
    payload["item_unit_assertions"] = [
        {
            "rehab_calculation_item_uid": 700,
            "reported_unit": "sqft",
            "evidence_reference": "authorized-export:row-2",
        }
    ]

    result = _adapt(CanonicalRealBooksRehabExport.model_validate(payload))

    assert result.dispositions[0].status is DispositionStatus.quarantined
    assert result.dispositions[0].reason_codes == [DispositionReason.unit_conflict]
    assert not result.admitted_records


def test_missing_values_are_not_converted_to_false_zeros() -> None:
    missing = _export_payload()
    missing["rehab_calculation_items"][0]["typical_cost"] = None  # type: ignore[index]
    missing_result = _adapt(CanonicalRealBooksRehabExport.model_validate(missing))
    assert missing_result.dispositions[0].reason_codes == [
        DispositionReason.missing_typical_cost
    ]

    supplied_zero = _export_payload()
    supplied_zero["rehab_calculation_items"][0]["typical_cost"] = "0.00"  # type: ignore[index]
    zero_result = _adapt(CanonicalRealBooksRehabExport.model_validate(supplied_zero))
    assert zero_result.admitted_records[0].derived_estimator_fields.system_allowance == 0


def test_unmapped_labels_remain_explicitly_unmatched() -> None:
    result = _adapt(_export(), ScopePropertyCrosswalk([]))

    assert result.dispositions[0].status is DispositionStatus.unmatched
    assert result.dispositions[0].reason_codes == [
        DispositionReason.no_governed_scope_mapping
    ]
    assert result.dispositions[0].canonical_item.calculation_id == 600
    assert result.dispositions[0].canonical_item.create_timestamp.isoformat().startswith(
        "2026-08-16"
    )
    lineage = result.dispositions[0].resolved_relationship_lineage
    assert lineage.rehab_calculation is not None
    assert lineage.rehab_calculation.uid == 600
    assert lineage.project is not None and lineage.project.uid == 100
    assert lineage.asset is not None and lineage.asset.uid == 200
    assert lineage.rehab_category is None
    assert lineage.rehab_property is None


def test_name_only_mapping_cannot_be_approved() -> None:
    with pytest.raises(ValidationError, match="name-only"):
        ScopePropertyCrosswalkEntry(
            catalog_version="scope-catalog.test.v1",
            scope_id="kitchen__full_replacement",
            rehab_category_uid=400,
            rehab_category_name="Kitchen",
            rehab_property_uid=500,
            rehab_property_name="Full Replacement",
            rehab_property_display_name="Full Replacement",
            rehab_property_unit="job",
            mapping_status="approved",
            mapping_confidence=Decimal("1"),
            mapping_method="name_only",
            manual_review_required=False,
            reviewed_by="Fixture reviewer",
            reviewed_at=STAMP,
            effective_from="2026-08-16",
            effective_to=None,
            source_hash="b" * 64,
            notes=None,
        )


def test_crosswalk_source_hash_must_match_production_taxonomy() -> None:
    crosswalk = _crosswalk()
    crosswalk.entries[0] = crosswalk.entries[0].model_copy(
        update={"source_hash": "b" * 64}
    )

    with pytest.raises(CrosswalkIntegrityError, match="source_hash"):
        _adapt(_export(), crosswalk)


def test_crosswalk_survives_unrelated_rows_and_later_snapshot_time() -> None:
    export = _export(exported_at="2026-08-18T12:00:00Z")
    crosswalk = _crosswalk(
        source_hash=compute_taxonomy_snapshot_sha256(export)
    )
    changed_item = export.rehab_calculation_items[0].model_copy(
        update={"notes": "Unrelated canonical item update"}
    )
    later = export.model_copy(
        update={
            "snapshot_as_of": datetime(2026, 8, 18, 12, tzinfo=timezone.utc),
            "exported_at": datetime(2026, 8, 18, 12, 1, tzinfo=timezone.utc),
            "rehab_calculation_items": [changed_item],
        }
    )
    crosswalk.entries[0] = crosswalk.entries[0].model_copy(
        update={"effective_to": date(2026, 8, 18)}
    )

    assert later.source_snapshot_sha256 != compute_source_snapshot_sha256(later)
    assert compute_taxonomy_snapshot_sha256(later) == (
        compute_taxonomy_snapshot_sha256(export)
    )
    result = _adapt(later, crosswalk)

    assert result.counts.admitted == 1


def test_crosswalk_fails_closed_on_taxonomy_semantic_drift() -> None:
    export = _export()
    crosswalk = _crosswalk(
        source_hash=compute_taxonomy_snapshot_sha256(export)
    )
    changed_property = export.rehab_properties[0].model_copy(
        update={"unit": "sf"}
    )
    drifted = export.model_copy(update={"rehab_properties": [changed_property]})

    assert compute_taxonomy_snapshot_sha256(drifted) != (
        compute_taxonomy_snapshot_sha256(export)
    )
    with pytest.raises(CrosswalkIntegrityError, match="production taxonomy"):
        _adapt(drifted, crosswalk)


def test_unused_approved_crosswalk_uids_are_validated() -> None:
    base = _crosswalk().entries[0]
    unused = base.model_copy(
        update={
            "scope_id": "unused__scope",
            "rehab_category_uid": 998,
            "rehab_property_uid": 999,
        }
    )
    crosswalk = ScopePropertyCrosswalk([base, unused])

    with pytest.raises(CrosswalkIntegrityError, match="missing production UID"):
        _adapt(_export(), crosswalk)


def test_name_only_item_to_scope_evidence_is_rejected() -> None:
    payload = _export_payload()
    payload["source_identities"][0]["scope_mapping_method"] = "name_only"  # type: ignore[index]

    with pytest.raises(ValidationError, match="name-only"):
        CanonicalRealBooksRehabExport.model_validate(payload)


def test_missing_private_export_fails_with_clear_message(tmp_path: Path) -> None:
    missing = tmp_path / "authorized_realbooks_export.json"

    with pytest.raises(FileNotFoundError, match="Authorized private RealBooks rehab export"):
        load_rehab_export(missing)


def test_flattened_csv_is_not_an_accepted_canonical_transport(
    tmp_path: Path,
) -> None:
    source = tmp_path / "legacy-flat-export.csv"
    source.write_text("schema_version\nrealbooks-rehab-export.v1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="must use separated JSON"):
        load_rehab_export(source)


def test_reconciliation_cli_writes_owner_only_and_refuses_overwrite(
    tmp_path: Path,
) -> None:
    source = tmp_path / "authorized-export.json"
    source.write_text(
        json.dumps(_export().model_dump(mode="json"), sort_keys=True) + "\n",
        encoding="utf-8",
    )
    output = tmp_path / "reconciliation.json"
    command = [
        sys.executable,
        "scripts/reconcile_realbooks_rehab_export.py",
        "--input",
        str(source),
        "--output",
        str(output),
    ]

    completed = subprocess.run(
        command,
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == {
        "admitted": 0,
        "quarantined": 0,
        "rejected": 0,
        "total": 1,
        "unmatched": 1,
    }
    assert output.stat().st_mode & 0o777 == 0o600
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert "input_transport_path" not in payload
    assert payload["cohort_name"] == "synthetic_contract_fixture"

    repeated = subprocess.run(
        command,
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert repeated.returncode == 2
    assert "refusing to overwrite" in repeated.stderr


def test_committed_templates_contain_no_fabricated_uid_rows() -> None:
    crosswalk_path = (
        REPOSITORY_ROOT
        / "data/crosswalks/realbooks_scope_to_rehab_property_crosswalk.v1.csv"
    )
    with crosswalk_path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        assert tuple(reader.fieldnames or ()) == CROSSWALK_COLUMNS
        assert list(reader) == []
    loaded = load_scope_property_crosswalk(crosswalk_path)
    assert loaded.entries == []

    export_template = (
        REPOSITORY_ROOT / "data/templates/realbooks_rehab_export_template.v1.csv"
    )
    with export_template.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames
        assert list(reader) == []

    export_contract = json.loads(
        (
            REPOSITORY_ROOT
            / "data/contracts/realbooks/realbooks_rehab_export_contract.v1.json"
        ).read_text(encoding="utf-8")
    )
    assert set(export_contract["accepted_transports"]) == {"separated_json"}
    assert export_contract["deprecated_transports"]["flattened_csv"]["status"] == (
        "not_accepted_canonical_transport"
    )


def test_contract_separates_physical_and_logical_relationships() -> None:
    contract = json.loads(
        (
            REPOSITORY_ROOT
            / "data/contracts/realbooks/realbooks_rehab_schema_contract.v1.json"
        ).read_text(encoding="utf-8")
    )
    physical = {(row["from"], row["to"]) for row in contract["physical_foreign_keys"]}
    logical = {
        (row["from"], row["to"])
        for row in contract["logical_relationships_not_database_enforced"]
    }
    assert ("RehabCalculation.project_id", "Project.uid") in physical
    assert ("Project.asset_id", "Asset.uid") in logical
    assert ("RehabCalculation.account_id", "Account.uid") in logical
    assert contract["explicit_non_relationships"][0]["from"] == (
        "RehabCalculationItem"
    )
    assert contract["cost_evidence_stage_registry"]["stages"] == [
        "system_allowance",
        "user_override",
        "contractor_bid",
        "approved_contract",
        "final_invoice",
        "final_paid",
    ]


def test_generated_realbooks_export_schema_is_current() -> None:
    completed = subprocess.run(
        [sys.executable, "scripts/build_realbooks_rehab_export_schema.py", "--check"],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr


def test_manifest_records_safe_reconciliation_without_committing_private_rows() -> None:
    manifest = json.loads(
        (
            REPOSITORY_ROOT
            / "data/manifests/realbooks_rehab_ingestion_manifest.v1.json"
        ).read_text(encoding="utf-8")
    )
    assert manifest["status"] == "row_level_reconciled_mapping_review_required"
    assert manifest["private_input_committed"] is False
    historical = manifest["row_level_reconciliation"][
        "reconstructed_historical_cohort"
    ]
    assert historical["complete"] is True
    assert historical["total"] == 613
    assert sum(historical["reason_counts"].values()) == 613
    assert historical["admitted"] == 0
    assert historical["taxonomy_snapshot_sha256"] == (
        "abdd93f69b64f858ddb2c1a5e93fd3dcfc27c1788985f55ff412c0e75b846178"
    )
    current = manifest["row_level_reconciliation"][
        "current_active_linked_cohort"
    ]
    assert current["complete"] is True
    assert current["total"] == 652
    assert current["taxonomy_snapshot_sha256"] == historical[
        "taxonomy_snapshot_sha256"
    ]
    assert manifest["authoritative_population_claim"]["rehab_calculation_item_count"] == 613
    assert manifest["read_only_live_verification_2026_08_18"][
        "production_snapshot_claimed"
    ] is False

    artifacts = manifest["final_code_private_artifacts"]
    assert artifacts["tracked_in_git"] is False
    for cohort in ("reconstructed_613", "current_652"):
        for artifact in artifacts[cohort].values():
            assert len(artifact["sha256"]) == 64
            local_path = REPOSITORY_ROOT / artifact["path"]
            if not local_path.exists():
                continue
            assert hashlib.sha256(local_path.read_bytes()).hexdigest() == artifact[
                "sha256"
            ]
            assert stat.S_IMODE(local_path.stat().st_mode) == 0o600
