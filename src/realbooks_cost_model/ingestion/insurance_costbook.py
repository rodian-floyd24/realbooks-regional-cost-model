"""Hash-gated ingestion for Aaron's authoritative 2026 Q2 costbook.

The approved workbook is authoritative *costbook training truth*.  It is not an
observed transaction, bid, invoice, final-paid outcome, or geographic signal.
The adapter therefore has two levels of control:

* workbook gates reject a different or structurally changed artifact; and
* row gates preserve every source row while separating training rows from a
  reviewable quarantine.

The loader reads OOXML directly so shared empty strings remain empty instead of
being exposed as their shared-string index (``22`` in the approved snapshot).
Money and reconciliation arithmetic use :class:`decimal.Decimal` throughout.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping, Sequence
from xml.etree import ElementTree as ET

import pandas as pd

from realbooks_cost_model.taxonomy.rehab_taxonomy import map_project_to_category


PIPELINE_VERSION = "insurance-costbook-adapter.v1"
SOURCE_AUTHORITY = "RealBooks_Aaron"
SOURCE_ROLE = "authoritative_costbook_training_truth"
REPORTING_SOURCE_ROLE = "authoritative_reporting_costbook"
SOURCE_TYPE = "authoritative_costbook"
TRAINING_TRUTH_KIND = "unit_costbook"
GEOGRAPHY_PRECISION = "unknown"
SHEET_NAME = "Costbook Export"
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MANIFEST_PATH = (
    REPOSITORY_ROOT / "data/manifests/insurance_2026_q2_costbook_manifest.v1.json"
)
DEFAULT_UNIT_CROSSWALK_PATH = (
    REPOSITORY_ROOT / "data/crosswalks/insurance_2026_q2_unit_crosswalk.v1.csv"
)
DEFAULT_CONTRACT_PATH = (
    REPOSITORY_ROOT
    / "data/contracts/insurance/insurance_costbook_training_table.v1.json"
)
DEFAULT_PRIVATE_WORKBOOK_PATH = (
    REPOSITORY_ROOT / "data/private/source_documents/insurance-2026-q2.xlsx"
)
DEFAULT_OUTPUT_DIR = REPOSITORY_ROOT / "data/processed/insurance_costbook"

SOURCE_COLUMNS = (
    "Category",
    "Description",
    "Material cost per unit",
    "Labor cost per unit",
    "Lump sum cost",
    "Manhours per unit",
    "Equipment cost per unit",
    "Unit of measure",
    "Crew code and detail",
    "Crew Code",
)
RAW_COLUMN_NAMES = {
    "Category": "raw_category",
    "Description": "raw_description",
    "Material cost per unit": "raw_material_cost_per_unit",
    "Labor cost per unit": "raw_labor_cost_per_unit",
    "Lump sum cost": "raw_lump_sum_cost",
    "Manhours per unit": "raw_manhours_per_unit",
    "Equipment cost per unit": "raw_equipment_cost_per_unit",
    "Unit of measure": "raw_unit_of_measure",
    "Crew code and detail": "raw_crew_code_and_detail",
    "Crew Code": "raw_crew_code",
}
NUMERIC_SOURCE_COLUMNS = {
    "Material cost per unit": "material_cost_per_unit",
    "Labor cost per unit": "labor_cost_per_unit",
    "Lump sum cost": "lump_sum_cost",
    "Manhours per unit": "manhours_per_unit",
    "Equipment cost per unit": "equipment_cost_per_unit",
}

CANONICAL_COLUMNS = (
    "source_record_id",
    "snapshot_id",
    "source_authority",
    "authority",
    "source_role",
    "reporting_source_role",
    "source_type",
    "training_truth_kind",
    "source_artifact_file",
    "source_artifact_sha256",
    "source_file_sha256",
    "source_sheet",
    "source_excel_row",
    "effective_period",
    "costbook_version",
    "currency",
    "geography",
    "geography_precision",
    "eligible_for_geographic_evidence",
    "is_observed_transaction",
    "is_observed_bid",
    "is_observed_invoice",
    "is_observed_final_paid",
    "raw_category",
    "category_raw",
    "raw_description",
    "description_raw",
    "raw_material_cost_per_unit",
    "raw_labor_cost_per_unit",
    "raw_lump_sum_cost",
    "raw_manhours_per_unit",
    "raw_equipment_cost_per_unit",
    "raw_unit_of_measure",
    "raw_crew_code_and_detail",
    "raw_crew_code",
    "category_normalized",
    "description_normalized",
    "item_label",
    "raw_unit_token",
    "raw_unit",
    "unit_normalized",
    "controlled_unit",
    "normalized_unit",
    "unit_dimension",
    "unit_crosswalk_status",
    "unit_crosswalk_version",
    "work_action",
    "adjustment_semantic",
    "finish_tier",
    "material_class",
    "crew_code",
    "crew_trade",
    "crew_hourly_rate",
    "embedded_hourly_rate",
    "crew_detail_parsed",
    "crew_code_matches_detail",
    "material_cost_per_unit",
    "labor_cost_per_unit",
    "lump_sum_cost",
    "normalized_unit_cost",
    "manhours_per_unit",
    "equipment_cost_per_unit",
    "has_any_component",
    "component_sum",
    "component_reconciliation_delta",
    "component_reconciliation_difference",
    "component_reconciles_within_one_cent",
    "implied_crew_hourly_rate",
    "crew_rate_relative_delta",
    "labor_reproduction_relative_error",
    "crew_rate_gate_pass",
    "controlled_category",
    "scope_id",
    "controlled_subcategory",
    "reporting_category",
    "taxonomy_mapping_method",
    "taxonomy_mapping_status",
    "taxonomy_mapping_confidence",
    "taxonomy_manual_review_required",
    "natural_key",
    "duplicate_family_id",
    "duplicate_group_id",
    "identity_conflict_group_id",
    "duplicate_group_size",
    "distinct_full_vectors",
    "exact_duplicate_group_id",
    "exact_duplicate_group_size",
    "exact_duplicate_rank",
    "is_exact_duplicate_redundant",
    "duplicate_status",
    "eligible_for_training",
    "eligible_for_training_truth",
    "training_eligible",
    "eligible_for_reporting",
    "reporting_eligible",
    "eligible_for_internal_costbook_validation",
    "training_mass",
    "row_disposition",
    "reason_codes",
)

DECIMAL_OUTPUT_COLUMNS = frozenset(
    {
        "crew_hourly_rate",
        "embedded_hourly_rate",
        "material_cost_per_unit",
        "labor_cost_per_unit",
        "lump_sum_cost",
        "normalized_unit_cost",
        "manhours_per_unit",
        "equipment_cost_per_unit",
        "component_sum",
        "component_reconciliation_delta",
        "component_reconciliation_difference",
        "implied_crew_hourly_rate",
        "crew_rate_relative_delta",
        "labor_reproduction_relative_error",
        "training_mass",
    }
)

_NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_PACKAGE_REL_NS = {
    "r": "http://schemas.openxmlformats.org/package/2006/relationships"
}
_OFFICE_REL_NS = {
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
}
_CENT = Decimal("0.01")
_CREW_PATTERN = re.compile(
    r"^\s*(?P<code>[^:]+):\s*\[(?P<rate>-?\d+(?:\.\d+)?)\]\s*-\s*\((?P<trade>.*)\)\s*$"
)


class InsuranceCostbookError(ValueError):
    """Base exception for a rejected Insurance costbook build."""


class WorkbookIntegrityError(InsuranceCostbookError):
    """Raised when a workbook-level identity or structure gate fails."""


@dataclass(frozen=True)
class WorkbookSnapshot:
    """OOXML-resolved source rows plus workbook integrity metadata."""

    rows: tuple[dict[str, object], ...]
    source_sha256: str
    file_size_bytes: int
    sheet_names: tuple[str, ...]
    sheet_dimension: str | None
    formula_cell_count: int
    shared_empty_string_indexes: tuple[int, ...]
    shared_empty_cell_count: int
    shared_empty_cells_by_column: Mapping[str, int]


@dataclass(frozen=True)
class InsuranceCostbookBuildResult:
    """Canonical rows and deterministic artifacts from one successful build."""

    all_rows: pd.DataFrame
    training_rows: pd.DataFrame
    quarantine_rows: pd.DataFrame
    summary: Mapping[str, Any]
    output_manifest: Mapping[str, Any] | None = None
    output_paths: Mapping[str, Path] | None = None


def sha256_file(path: str | Path) -> str:
    """Return the SHA-256 digest of one file."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def make_source_record_id(
    source_artifact_sha256: str,
    sheet_name: str,
    source_excel_row: int,
) -> str:
    """Build the immutable record ID from hash, sheet, and Excel row."""

    identity = {
        "source_artifact_sha256": source_artifact_sha256,
        "source_excel_row": int(source_excel_row),
        "source_sheet": str(sheet_name),
    }
    payload = json.dumps(identity, sort_keys=True, separators=(",", ":"))
    return f"icb_{hashlib.sha256(payload.encode('utf-8')).hexdigest()}"


def make_duplicate_family_id(natural_key: str) -> str:
    """Return a stable duplicate-family ID for one normalized natural key."""

    payload = f"insurance-duplicate-family.v1|{natural_key}"
    return f"icf_{hashlib.sha256(payload.encode('utf-8')).hexdigest()}"


def load_manifest(path: str | Path = DEFAULT_MANIFEST_PATH) -> dict[str, Any]:
    """Load and minimally validate the immutable source manifest."""

    manifest_path = Path(path)
    if not manifest_path.exists():
        raise WorkbookIntegrityError(f"Insurance source manifest not found: {manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WorkbookIntegrityError(
            f"Insurance source manifest is unreadable: {manifest_path}"
        ) from exc

    required = {
        "manifest_version",
        "snapshot_id",
        "source_authority",
        "source_role",
        "reporting_source_role",
        "source_type",
        "training_truth_kind",
        "training_truth_eligible_after_row_gates",
        "reporting_eligible_after_row_gates",
        "internal_costbook_validation_eligible_after_row_gates",
        "costbook_version",
        "currency",
        "effective_period",
        "geography_precision",
        "expected_artifact",
        "workbook",
        "unit_crosswalk",
        "output_contract",
    }
    missing = sorted(required.difference(manifest))
    if missing:
        raise WorkbookIntegrityError(f"Insurance manifest missing keys: {missing}")
    expected_values = {
        "source_authority": SOURCE_AUTHORITY,
        "source_role": SOURCE_ROLE,
        "reporting_source_role": REPORTING_SOURCE_ROLE,
        "source_type": SOURCE_TYPE,
        "training_truth_kind": TRAINING_TRUTH_KIND,
        "geography_precision": GEOGRAPHY_PRECISION,
        "currency": "USD",
        "training_truth_eligible_after_row_gates": True,
        "reporting_eligible_after_row_gates": True,
        "internal_costbook_validation_eligible_after_row_gates": True,
    }
    for key, expected in expected_values.items():
        if manifest.get(key) != expected:
            raise WorkbookIntegrityError(
                f"Insurance manifest {key!r} must be {expected!r}; "
                f"got {manifest.get(key)!r}"
            )
    return manifest


def read_insurance_costbook_snapshot(
    path: str | Path,
    *,
    manifest: Mapping[str, Any] | None = None,
    manifest_path: str | Path = DEFAULT_MANIFEST_PATH,
) -> WorkbookSnapshot:
    """Read and validate the exact approved workbook through OOXML.

    A custom manifest may be supplied for recorded-fixture tests.  Production
    callers should use the repository manifest through ``manifest_path``.
    """

    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(
            f"Insurance costbook workbook not found: {source}. The private workbook "
            "is not stored in git; pass --input with the approved local file."
        )
    source_manifest = dict(manifest) if manifest is not None else load_manifest(manifest_path)
    expected_artifact = _mapping(source_manifest, "expected_artifact")
    workbook_manifest = _mapping(source_manifest, "workbook")
    actual_sha256 = sha256_file(source)
    expected_sha256 = str(expected_artifact.get("sha256", ""))
    if actual_sha256 != expected_sha256:
        raise WorkbookIntegrityError(
            "Insurance workbook SHA-256 mismatch: "
            f"expected {expected_sha256}, got {actual_sha256}. "
            "Only the explicitly approved snapshot may enter this pipeline."
        )
    expected_size = int(expected_artifact.get("file_size_bytes", source.stat().st_size))
    if source.stat().st_size != expected_size:
        raise WorkbookIntegrityError(
            f"Insurance workbook size mismatch: expected {expected_size}, "
            f"got {source.stat().st_size}"
        )

    try:
        with zipfile.ZipFile(source) as archive:
            snapshot = _read_validated_archive(
                archive,
                source_sha256=actual_sha256,
                file_size_bytes=source.stat().st_size,
                workbook_manifest=workbook_manifest,
            )
    except zipfile.BadZipFile as exc:
        raise WorkbookIntegrityError(f"Insurance workbook is not a valid XLSX: {source}") from exc
    return snapshot


def load_insurance_costbook(
    path: str | Path,
    *,
    manifest: Mapping[str, Any] | None = None,
    manifest_path: str | Path = DEFAULT_MANIFEST_PATH,
) -> pd.DataFrame:
    """Return the strictly validated raw source rows as a DataFrame."""

    snapshot = read_insurance_costbook_snapshot(
        path,
        manifest=manifest,
        manifest_path=manifest_path,
    )
    frame = pd.DataFrame(snapshot.rows, columns=("source_excel_row", *SOURCE_COLUMNS))
    frame.attrs["workbook_snapshot"] = snapshot
    return frame


def load_unit_crosswalk(path: str | Path = DEFAULT_UNIT_CROSSWALK_PATH) -> dict[str, dict[str, str]]:
    """Load the versioned exact-token unit crosswalk."""

    crosswalk_path = Path(path)
    if not crosswalk_path.exists():
        raise InsuranceCostbookError(f"Insurance unit crosswalk not found: {crosswalk_path}")
    required = (
        "crosswalk_version",
        "raw_unit",
        "normalized_token",
        "controlled_unit",
        "unit_dimension",
        "status",
        "training_eligible",
        "notes",
    )
    with crosswalk_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != required:
            raise InsuranceCostbookError(
                "Insurance unit crosswalk schema mismatch: "
                f"expected {list(required)}, got {reader.fieldnames}"
            )
        rows = list(reader)
    result: dict[str, dict[str, str]] = {}
    for row_number, row in enumerate(rows, start=2):
        raw_unit = row["raw_unit"].strip()
        if not raw_unit:
            raise InsuranceCostbookError(f"Unit crosswalk row {row_number} has no raw_unit")
        if raw_unit in result:
            raise InsuranceCostbookError(f"Duplicate unit crosswalk raw_unit: {raw_unit!r}")
        status = row["status"].strip()
        eligible = row["training_eligible"].strip().lower()
        if status not in {"approved", "quarantine"} or eligible not in {"true", "false"}:
            raise InsuranceCostbookError(
                f"Invalid unit disposition at crosswalk row {row_number}: {status}/{eligible}"
            )
        if (status == "approved") != (eligible == "true"):
            raise InsuranceCostbookError(
                f"Unit crosswalk row {row_number} has inconsistent status/training_eligible"
            )
        if status == "approved" and not row["controlled_unit"].strip():
            raise InsuranceCostbookError(
                f"Approved unit crosswalk row {row_number} has no controlled_unit"
            )
        result[raw_unit] = {key: value.strip() for key, value in row.items()}
    return result


def validate_output_contract(
    path: str | Path = DEFAULT_CONTRACT_PATH,
) -> dict[str, Any]:
    """Ensure the versioned JSON contract exactly names canonical columns."""

    contract_path = Path(path)
    if not contract_path.exists():
        raise InsuranceCostbookError(f"Insurance output contract not found: {contract_path}")
    try:
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InsuranceCostbookError(
            f"Insurance output contract is unreadable: {contract_path}"
        ) from exc
    contract_columns = tuple(contract.get("canonical_columns", ()))
    if contract_columns != CANONICAL_COLUMNS:
        raise InsuranceCostbookError(
            "Insurance output contract canonical_columns do not match adapter columns"
        )
    properties = tuple(contract.get("record_schema", {}).get("properties", {}))
    if properties != CANONICAL_COLUMNS:
        raise InsuranceCostbookError(
            "Insurance output contract properties do not match canonical column order"
        )
    return contract


def prepare_insurance_costbook_rows(
    snapshot: WorkbookSnapshot,
    *,
    source_file_name: str,
    manifest: Mapping[str, Any],
    unit_crosswalk: Mapping[str, Mapping[str, str]],
) -> pd.DataFrame:
    """Normalize source rows, extract features, and apply all row gates."""

    records = [
        _prepare_source_row(
            row,
            snapshot=snapshot,
            source_file_name=source_file_name,
            manifest=manifest,
            unit_crosswalk=unit_crosswalk,
        )
        for row in snapshot.rows
    ]
    _apply_duplicate_family_gates(records)
    for record in records:
        reasons = sorted(set(record.pop("_reason_codes")))
        eligible = not reasons
        record["eligible_for_training"] = eligible
        record["eligible_for_training_truth"] = eligible
        record["training_eligible"] = eligible
        record["eligible_for_reporting"] = eligible
        record["reporting_eligible"] = eligible
        record["eligible_for_internal_costbook_validation"] = eligible
        record["training_mass"] = Decimal("1") if eligible else Decimal("0")
        record["row_disposition"] = "training" if eligible else "quarantine"
        record["reason_codes"] = ";".join(reasons)
    frame = pd.DataFrame(records)
    missing = [column for column in CANONICAL_COLUMNS if column not in frame.columns]
    unexpected = [column for column in frame.columns if column not in CANONICAL_COLUMNS]
    if missing or unexpected:
        raise InsuranceCostbookError(
            f"Internal canonical schema error; missing={missing}, unexpected={unexpected}"
        )
    return frame.loc[:, list(CANONICAL_COLUMNS)].sort_values(
        "source_excel_row", kind="mergesort"
    ).reset_index(drop=True)


def build_insurance_costbook_training(
    input_path: str | Path,
    *,
    output_dir: str | Path | None = DEFAULT_OUTPUT_DIR,
    manifest_path: str | Path = DEFAULT_MANIFEST_PATH,
    unit_crosswalk_path: str | Path | None = None,
    contract_path: str | Path | None = None,
    write_outputs: bool = True,
) -> InsuranceCostbookBuildResult:
    """Build deterministic all-row, training, and quarantine artifacts."""

    manifest = load_manifest(manifest_path)
    resolved_crosswalk = Path(
        unit_crosswalk_path
        or _dependency_path(manifest["unit_crosswalk"], DEFAULT_UNIT_CROSSWALK_PATH)
    )
    resolved_contract = Path(
        contract_path
        or _dependency_path(manifest["output_contract"], DEFAULT_CONTRACT_PATH)
    )
    crosswalk = load_unit_crosswalk(resolved_crosswalk)
    validate_output_contract(resolved_contract)
    _validate_dependency_versions(manifest, crosswalk)

    source = Path(input_path)
    snapshot = read_insurance_costbook_snapshot(source, manifest=manifest)
    all_rows = prepare_insurance_costbook_rows(
        snapshot,
        source_file_name=source.name,
        manifest=manifest,
        unit_crosswalk=crosswalk,
    )
    training = all_rows.loc[all_rows["eligible_for_training_truth"]].copy()
    quarantine = all_rows.loc[~all_rows["eligible_for_training_truth"]].copy()
    summary = _build_summary(all_rows, snapshot, manifest)
    _validate_expected_audit(summary, manifest)

    base_result = InsuranceCostbookBuildResult(
        all_rows=all_rows,
        training_rows=training,
        quarantine_rows=quarantine,
        summary=summary,
    )
    if not write_outputs:
        return base_result
    if output_dir is None:
        raise InsuranceCostbookError("output_dir is required when write_outputs=True")
    output_manifest, output_paths = write_insurance_costbook_outputs(
        base_result,
        output_dir=output_dir,
        source_path=source,
        source_manifest_path=manifest_path,
        unit_crosswalk_path=resolved_crosswalk,
        contract_path=resolved_contract,
        manifest=manifest,
    )
    return InsuranceCostbookBuildResult(
        all_rows=all_rows,
        training_rows=training,
        quarantine_rows=quarantine,
        summary=summary,
        output_manifest=output_manifest,
        output_paths=output_paths,
    )


def build_training_table(
    input_path: str | Path,
    **kwargs: Any,
) -> InsuranceCostbookBuildResult:
    """Compatibility alias for :func:`build_insurance_costbook_training`."""

    return build_insurance_costbook_training(input_path, **kwargs)


def write_insurance_costbook_outputs(
    result: InsuranceCostbookBuildResult,
    *,
    output_dir: str | Path,
    source_path: str | Path,
    source_manifest_path: str | Path,
    unit_crosswalk_path: str | Path,
    contract_path: str | Path,
    manifest: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Path]]:
    """Write byte-deterministic CSVs and their hash manifest."""

    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    snapshot_id = str(manifest["snapshot_id"])
    names = {
        "all_rows": f"{snapshot_id}_costbook_all_rows.v1.csv",
        "training": f"{snapshot_id}_costbook_training.v1.csv",
        "quarantine": f"{snapshot_id}_costbook_quarantine.v1.csv",
        "manifest": f"{snapshot_id}_costbook_output_manifest.v1.json",
    }
    paths = {key: destination / name for key, name in names.items()}
    _write_canonical_csv(paths["all_rows"], result.all_rows)
    _write_canonical_csv(paths["training"], result.training_rows)
    _write_canonical_csv(paths["quarantine"], result.quarantine_rows)

    output_files = {
        key: {
            "file_name": paths[key].name,
            "row_count": int(len(frame)),
            "sha256": sha256_file(paths[key]),
        }
        for key, frame in (
            ("all_rows", result.all_rows),
            ("training", result.training_rows),
            ("quarantine", result.quarantine_rows),
        )
    }
    expected_outputs = manifest.get("validated_derived_artifacts")
    if expected_outputs is not None:
        if not isinstance(expected_outputs, Mapping):
            raise WorkbookIntegrityError("validated_derived_artifacts must be a mapping")
        if expected_outputs.get("pipeline_version") != PIPELINE_VERSION:
            raise WorkbookIntegrityError("validated derived-artifact pipeline version changed")
        differences: list[str] = []
        for key in ("all_rows", "training", "quarantine"):
            expected = expected_outputs.get(key)
            if not isinstance(expected, Mapping):
                differences.append(f"{key}=missing")
                continue
            for field in ("file_name", "row_count", "sha256"):
                if output_files[key][field] != expected.get(field):
                    differences.append(
                        f"{key}.{field}: expected {expected.get(field)!r}, "
                        f"got {output_files[key][field]!r}"
                    )
        if differences:
            raise WorkbookIntegrityError(
                "Deterministic derived costbook artifacts changed: "
                + "; ".join(differences)
            )
    output_manifest: dict[str, Any] = {
        "manifest_version": "insurance-costbook-output-manifest.v1",
        "pipeline_version": PIPELINE_VERSION,
        "snapshot_id": manifest["snapshot_id"],
        "source_authority": SOURCE_AUTHORITY,
        "source_role": SOURCE_ROLE,
        "reporting_source_role": REPORTING_SOURCE_ROLE,
        "source": {
            "file_name": Path(source_path).name,
            "sha256": sha256_file(source_path),
            "sheet_name": _mapping(manifest, "workbook")["target_sheet"],
        },
        "dependencies": {
            "source_manifest_sha256": sha256_file(source_manifest_path),
            "unit_crosswalk_sha256": sha256_file(unit_crosswalk_path),
            "output_contract_sha256": sha256_file(contract_path),
        },
        "summary": dict(result.summary),
        "output_files": output_files,
    }
    _atomic_write_text(
        paths["manifest"],
        json.dumps(output_manifest, indent=2, sort_keys=True) + "\n",
    )
    return output_manifest, paths


def extract_work_action(text: str) -> str:
    """Extract one conservative work action from source item text."""

    normalized = _normalize_text(text)
    deduction = _contains(normalized, r"\b(?:deduct|deduction|credit)\b")
    minimum = _contains(normalized, r"\bminimum\s+charge\b")
    replacement = _contains(normalized, r"\breplac(?:e|es|ed|ing|ement)\b")
    removal = _contains(
        normalized,
        r"\b(?:remov(?:e|es|ed|ing|al)|demolition|demolish|tear[ -]?out)\b",
    )
    reinstall = _contains(
        normalized,
        r"\b(?:reinstall(?:ation|ed|ing|s)?|re-install(?:ation|ed|ing|s)?|re-lay|relay)\b",
    )
    if deduction:
        return "deduction_or_credit"
    if minimum:
        return "minimum_charge"
    if removal and replacement:
        return "removal_plus_replacement"
    if removal and reinstall:
        return "remove_then_reinstall"
    if removal:
        return "removal_or_demolition"
    if replacement:
        return "replacement"
    if _contains(normalized, r"\brepair(?:ed|ing|s)?\b"):
        return "repair"
    if _contains(normalized, r"\brefinish(?:ed|ing|es)?\b"):
        return "refinishing"
    if _contains(normalized, r"\binstall(?:ation|ed|ing|s)?\b"):
        return "installation"
    if _contains(normalized, r"\b(?:clean|cleaning|wash(?:ing)?)\b"):
        return "cleaning"
    if _contains(normalized, r"\b(?:add|addition|upgrade)\b"):
        return "add_or_upgrade"
    return "unspecified"


def extract_finish_tier(text: str) -> str:
    """Extract an explicit finish/quality tier; never infer one from price."""

    normalized = _normalize_text(text)
    if _contains(
        normalized,
        r"\b(?:deluxe|premium|luxury|high[- ]?end|high grade|top grade|best quality)\b",
    ):
        return "premium"
    if _contains(
        normalized,
        r"\b(?:economy|budget|builder grade|basic|low grade|low cost)\b",
    ):
        return "budget"
    if _contains(
        normalized,
        r"\b(?:standard(?: grade)?|mid[- ]?grade|medium grade|average quality)\b",
    ):
        return "standard"
    return "unspecified"


_MATERIAL_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bacoustic (?:ceiling )?tile\b", "acoustic_tile"),
    (r"\basphalt shingles?\b", "asphalt_shingle"),
    (r"\bfiber cement\b", "fiber_cement"),
    (r"\bcast iron\b", "cast_iron"),
    (r"\bstainless steel\b", "stainless_steel"),
    (r"\bconcrete block\b", "concrete_block"),
    (r"\bvinyl plank\b|\blvp\b", "luxury_vinyl_plank"),
    (r"\bsheet vinyl\b", "sheet_vinyl"),
    (r"\bengineered wood\b", "engineered_wood"),
    (r"\bhardwood\b", "hardwood"),
    (r"\blaminate\b", "laminate"),
    (r"\bcarpet\b", "carpet"),
    (r"\bporcelain\b", "porcelain"),
    (r"\bceramic\b", "ceramic"),
    (r"\bgranite\b", "granite"),
    (r"\bquartz\b", "quartz"),
    (r"\bmarble\b", "marble"),
    (r"\bfiberglass\b", "fiberglass"),
    (r"\bdrywall\b|\bsheetrock\b", "drywall"),
    (r"\bplaster\b", "plaster"),
    (r"\bstucco\b", "stucco"),
    (r"\bbrick\b", "brick"),
    (r"\bconcrete\b", "concrete"),
    (r"\baluminum\b", "aluminum"),
    (r"\bcopper\b", "copper"),
    (r"\bsteel\b", "steel"),
    (r"\bmetal\b", "metal"),
    (r"\bcpvc\b", "cpvc"),
    (r"\bpvc\b", "pvc"),
    (r"\bpex\b", "pex"),
    (r"\bvinyl\b", "vinyl"),
    (r"\bwood\b|\bredwood\b|\bcedar\b", "wood"),
    (r"\bglass\b", "glass"),
    (r"\brubber\b", "rubber"),
    (r"\bcomposite\b", "composite"),
)


def extract_material_class(text: str) -> str:
    """Extract the first explicit controlled material token from source text."""

    normalized = _normalize_text(text)
    for pattern, material in _MATERIAL_PATTERNS:
        if re.search(pattern, normalized):
            return material
    return "unspecified"


def classify_adjustment_semantic(
    *, work_action: str, has_any_component: bool
) -> str:
    """Classify governed nonstandard price semantics without changing value.

    Component-blank rows in the approved workbook are permit, connection,
    estimating, engineering, or plan-drawing charges.  They remain distinct
    from componentized unit prices even when their work action is unresolved.
    Minimum charges and deductions likewise retain their own semantics so no
    downstream target needs to infer meaning from a description or sign.
    """

    if work_action == "deduction_or_credit":
        return "deduction_or_credit"
    if not has_any_component:
        return "lump_sum_soft_cost"
    if work_action == "minimum_charge":
        return "minimum_charge"
    return "none"


def parse_crew_detail(value: object) -> tuple[str, Decimal, str] | None:
    """Parse ``code: [hourly rate] - (trade)`` without binary float math."""

    if value is None or str(value).strip() == "":
        return None
    match = _CREW_PATTERN.fullmatch(str(value))
    if match is None:
        return None
    return (
        match.group("code").strip(),
        Decimal(match.group("rate")),
        match.group("trade").strip(),
    )


def _read_validated_archive(
    archive: zipfile.ZipFile,
    *,
    source_sha256: str,
    file_size_bytes: int,
    workbook_manifest: Mapping[str, Any],
) -> WorkbookSnapshot:
    workbook = _xml(archive, "xl/workbook.xml")
    relationships = _xml(archive, "xl/_rels/workbook.xml.rels")
    sheet_nodes = workbook.findall("x:sheets/x:sheet", _NS)
    sheet_names = tuple(node.attrib["name"] for node in sheet_nodes)
    expected_sheet_names = tuple(str(value) for value in workbook_manifest["sheet_names"])
    if sheet_names != expected_sheet_names:
        raise WorkbookIntegrityError(
            f"Insurance workbook sheets changed: expected {expected_sheet_names}, got {sheet_names}"
        )
    target_sheet = str(workbook_manifest["target_sheet"])
    if target_sheet not in sheet_names:
        raise WorkbookIntegrityError(f"Required sheet {target_sheet!r} is missing")

    relation_targets = {
        node.attrib["Id"]: node.attrib["Target"]
        for node in relationships.findall("r:Relationship", _PACKAGE_REL_NS)
    }
    target_node = next(node for node in sheet_nodes if node.attrib["name"] == target_sheet)
    relation_id = target_node.attrib[f"{{{_OFFICE_REL_NS['r']}}}id"]
    target_path = _normalize_xlsx_target(relation_targets[relation_id])

    shared_strings = _read_shared_strings(archive)
    empty_indexes = tuple(index for index, value in enumerate(shared_strings) if value == "")
    expected_empty_indexes = tuple(
        int(index) for index in workbook_manifest.get("shared_empty_string_indexes", ())
    )
    if empty_indexes != expected_empty_indexes:
        raise WorkbookIntegrityError(
            "Shared empty-string indexes changed: "
            f"expected {expected_empty_indexes}, got {empty_indexes}"
        )

    formula_count = 0
    for name in sorted(archive.namelist()):
        if name.startswith("xl/worksheets/") and name.endswith(".xml"):
            formula_count += len(_xml(archive, name).findall(".//x:f", _NS))
    expected_formulas = int(workbook_manifest.get("formula_cell_count", 0))
    if formula_count != expected_formulas or formula_count != 0:
        raise WorkbookIntegrityError(
            f"Insurance workbook formula gate failed: expected 0, got {formula_count}"
        )

    worksheet = _xml(archive, target_path)
    dimension_node = worksheet.find("x:dimension", _NS)
    dimension = dimension_node.attrib.get("ref") if dimension_node is not None else None
    expected_dimension = workbook_manifest.get("expected_dimension")
    if expected_dimension is not None and dimension != expected_dimension:
        raise WorkbookIntegrityError(
            f"Insurance sheet dimension changed: expected {expected_dimension}, got {dimension}"
        )

    empty_index_set = set(empty_indexes)
    empty_counts: Counter[str] = Counter()
    decoded_rows: dict[int, dict[int, object]] = {}
    sheet_data = worksheet.find("x:sheetData", _NS)
    if sheet_data is None:
        raise WorkbookIntegrityError(f"Sheet {target_sheet!r} has no sheetData")
    for row_node in sheet_data.findall("x:row", _NS):
        excel_row = int(row_node.attrib.get("r", "0"))
        row_values: dict[int, object] = {}
        for cell in row_node.findall("x:c", _NS):
            reference = cell.attrib.get("r", "")
            column_index = _column_index(reference)
            value, shared_empty = _decode_cell(cell, shared_strings, empty_index_set)
            if shared_empty:
                empty_counts[_column_letters(reference)] += 1
            row_values[column_index] = value
        decoded_rows[excel_row] = row_values

    header_row = int(workbook_manifest.get("header_row", 1))
    header_values = decoded_rows.get(header_row, {})
    actual_header = tuple(
        str(header_values.get(index, "")).strip() for index in range(len(SOURCE_COLUMNS))
    )
    expected_header = tuple(str(value) for value in workbook_manifest["expected_headers"])
    if actual_header != expected_header or actual_header != SOURCE_COLUMNS:
        raise WorkbookIntegrityError(
            f"Insurance sheet schema changed: expected {expected_header}, got {actual_header}"
        )
    extra_header_cells = {
        index: value
        for index, value in header_values.items()
        if index >= len(SOURCE_COLUMNS) and value not in (None, "")
    }
    if extra_header_cells:
        raise WorkbookIntegrityError(
            f"Insurance sheet has unexpected header cells: {extra_header_cells}"
        )

    expected_data_rows = int(workbook_manifest["expected_data_rows"])
    first_data_row = header_row + 1
    last_data_row = header_row + expected_data_rows
    populated_after_expected = [
        row_number
        for row_number, values in decoded_rows.items()
        if row_number > last_data_row and any(value not in (None, "") for value in values.values())
    ]
    if populated_after_expected:
        raise WorkbookIntegrityError(
            "Insurance sheet has populated rows beyond the manifest range: "
            f"{populated_after_expected[:5]}"
        )
    rows: list[dict[str, object]] = []
    for excel_row in range(first_data_row, last_data_row + 1):
        values = decoded_rows.get(excel_row, {})
        unexpected_cells = {
            index: value
            for index, value in values.items()
            if index >= len(SOURCE_COLUMNS) and value not in (None, "")
        }
        if unexpected_cells:
            raise WorkbookIntegrityError(
                f"Excel row {excel_row} has cells beyond the approved schema"
            )
        record: dict[str, object] = {"source_excel_row": excel_row}
        for index, column in enumerate(SOURCE_COLUMNS):
            record[column] = values.get(index)
        rows.append(record)
    if len(rows) != expected_data_rows:
        raise WorkbookIntegrityError(
            f"Insurance data row count changed: expected {expected_data_rows}, got {len(rows)}"
        )

    expected_empty_count = int(workbook_manifest.get("shared_empty_cell_count", 0))
    if sum(empty_counts.values()) != expected_empty_count:
        raise WorkbookIntegrityError(
            "Shared empty-cell count changed: "
            f"expected {expected_empty_count}, got {sum(empty_counts.values())}"
        )
    expected_by_column = {
        str(key): int(value)
        for key, value in workbook_manifest.get("shared_empty_cells_by_column", {}).items()
    }
    if dict(sorted(empty_counts.items())) != dict(sorted(expected_by_column.items())):
        raise WorkbookIntegrityError(
            "Shared empty-cell column counts changed: "
            f"expected {expected_by_column}, got {dict(empty_counts)}"
        )

    return WorkbookSnapshot(
        rows=tuple(rows),
        source_sha256=source_sha256,
        file_size_bytes=file_size_bytes,
        sheet_names=sheet_names,
        sheet_dimension=dimension,
        formula_cell_count=formula_count,
        shared_empty_string_indexes=empty_indexes,
        shared_empty_cell_count=sum(empty_counts.values()),
        shared_empty_cells_by_column=dict(sorted(empty_counts.items())),
    )


def _prepare_source_row(
    source_row: Mapping[str, object],
    *,
    snapshot: WorkbookSnapshot,
    source_file_name: str,
    manifest: Mapping[str, Any],
    unit_crosswalk: Mapping[str, Mapping[str, str]],
) -> dict[str, Any]:
    excel_row = int(source_row["source_excel_row"])
    reasons: list[str] = []
    raw = {RAW_COLUMN_NAMES[column]: source_row.get(column) for column in SOURCE_COLUMNS}
    category = _raw_text(source_row.get("Category"))
    description = _raw_text(source_row.get("Description"))
    category_normalized = _normalize_text(category)
    description_normalized = _normalize_text(description)
    item_label = " ".join(part for part in (category.strip(), description.strip()) if part).strip()
    if not category_normalized:
        reasons.append("missing_category")
    if not description_normalized:
        reasons.append("missing_description")

    numeric: dict[str, Decimal | None] = {}
    for source_column, output_column in NUMERIC_SOURCE_COLUMNS.items():
        value, error = _parse_decimal(source_row.get(source_column))
        numeric[output_column] = value
        if error is not None:
            reasons.append(f"invalid_numeric_{output_column}")
    lump_sum = numeric["lump_sum_cost"]
    if lump_sum is None:
        reasons.append("missing_lump_sum_cost")

    raw_unit = _raw_text(source_row.get("Unit of measure")).strip()
    crosswalk_row = unit_crosswalk.get(raw_unit)
    if crosswalk_row is None:
        unit_normalized = _normalize_text(raw_unit)
        controlled_unit = ""
        unit_dimension = ""
        unit_status = "quarantine"
        unit_version = str(_manifest_unit_version(manifest))
        reasons.append("unit_not_in_crosswalk")
    else:
        unit_normalized = crosswalk_row["normalized_token"]
        controlled_unit = crosswalk_row["controlled_unit"]
        unit_dimension = crosswalk_row["unit_dimension"]
        unit_status = crosswalk_row["status"]
        unit_version = crosswalk_row["crosswalk_version"]
        if unit_status != "approved" or crosswalk_row["training_eligible"].lower() != "true":
            reasons.append("unit_not_approved")

    combined_text = item_label
    work_action = extract_work_action(combined_text)
    if work_action == "unspecified":
        reasons.append("unresolved_work_action")
    finish_tier = extract_finish_tier(combined_text)
    material_class = extract_material_class(combined_text)

    raw_crew_detail = source_row.get("Crew code and detail")
    raw_crew_code = _raw_text(source_row.get("Crew Code")).strip()
    parsed_crew = parse_crew_detail(raw_crew_detail)
    crew_code = parsed_crew[0] if parsed_crew else raw_crew_code
    crew_rate = parsed_crew[1] if parsed_crew else None
    crew_trade = parsed_crew[2] if parsed_crew else ""
    crew_detail_parsed = parsed_crew is not None
    crew_code_matches = bool(
        parsed_crew is not None
        and raw_crew_code
        and parsed_crew[0].strip().casefold() == raw_crew_code.casefold()
    )

    labor = numeric["labor_cost_per_unit"]
    manhours = numeric["manhours_per_unit"]
    crew_fields_present = any(
        value not in (None, "")
        for value in (labor, manhours, raw_crew_detail, raw_crew_code)
    )
    implied_rate: Decimal | None = None
    relative_delta: Decimal | None = None
    crew_rate_gate_pass = True
    if crew_fields_present:
        if labor is None:
            reasons.append("missing_labor_cost")
        if manhours is None:
            reasons.append("missing_manhours")
        elif manhours <= 0:
            reasons.append("nonpositive_manhours")
        if raw_crew_detail in (None, ""):
            reasons.append("missing_crew_detail")
        elif parsed_crew is None:
            reasons.append("unparseable_crew_detail")
        if not raw_crew_code:
            reasons.append("missing_crew_code")
        elif parsed_crew is not None and not crew_code_matches:
            reasons.append("crew_code_mismatch")
        if labor is not None and manhours is not None and manhours > 0:
            implied_rate = labor / manhours
            if crew_rate is not None and crew_rate > 0:
                relative_delta = abs(implied_rate - crew_rate) / crew_rate
                crew_rate_gate_pass = relative_delta <= Decimal("0.05") or manhours <= Decimal(
                    "0.001"
                )
                if not crew_rate_gate_pass:
                    reasons.append("crew_rate_residual_over_tolerance")
            else:
                crew_rate_gate_pass = False
        else:
            crew_rate_gate_pass = False

    components = (
        numeric["material_cost_per_unit"],
        numeric["labor_cost_per_unit"],
        numeric["equipment_cost_per_unit"],
    )
    has_any_component = any(value is not None for value in components)
    component_sum = sum((value or Decimal("0") for value in components), Decimal("0"))
    component_delta = lump_sum - component_sum if lump_sum is not None else None
    reconciles = bool(
        has_any_component and component_delta is not None and abs(component_delta) <= _CENT
    )
    if has_any_component and not reconciles:
        reasons.append("component_reconciliation_over_one_cent")

    negative_fields = [
        name
        for name, value in numeric.items()
        if value is not None and value < 0
    ]
    if negative_fields and work_action != "deduction_or_credit":
        reasons.append("unexpected_negative_without_deduction_semantic")
    for name in ("labor_cost_per_unit", "manhours_per_unit", "equipment_cost_per_unit"):
        value = numeric[name]
        if value is not None and value < 0:
            reasons.append(f"negative_{name}")

    taxonomy = map_project_to_category(item_label, None)
    reporting_category = taxonomy.controlled_category
    taxonomy_mapping_approved = not taxonomy.manual_review_required
    if not taxonomy_mapping_approved:
        reasons.append("taxonomy_mapping_requires_review")
    sheet_name = str(_mapping(manifest, "workbook")["target_sheet"])
    natural_key = _canonical_json(
        [
            category_normalized or "<missing>",
            description_normalized or "<missing>",
            controlled_unit or f"unresolved:{unit_normalized or '<missing>'}",
            raw_crew_code.strip().casefold() or "<missing>",
        ]
    )

    record: dict[str, Any] = {
        "source_record_id": make_source_record_id(
            snapshot.source_sha256, sheet_name, excel_row
        ),
        "snapshot_id": manifest["snapshot_id"],
        "source_authority": SOURCE_AUTHORITY,
        "authority": SOURCE_AUTHORITY,
        "source_role": SOURCE_ROLE,
        "reporting_source_role": REPORTING_SOURCE_ROLE,
        "source_type": SOURCE_TYPE,
        "training_truth_kind": TRAINING_TRUTH_KIND,
        "source_artifact_file": source_file_name,
        "source_artifact_sha256": snapshot.source_sha256,
        "source_file_sha256": snapshot.source_sha256,
        "source_sheet": sheet_name,
        "source_excel_row": excel_row,
        "effective_period": manifest["effective_period"],
        "costbook_version": manifest["costbook_version"],
        "currency": manifest["currency"],
        "geography": "",
        "geography_precision": GEOGRAPHY_PRECISION,
        "eligible_for_geographic_evidence": False,
        "is_observed_transaction": False,
        "is_observed_bid": False,
        "is_observed_invoice": False,
        "is_observed_final_paid": False,
        **raw,
        "category_raw": raw["raw_category"],
        "description_raw": raw["raw_description"],
        "category_normalized": category_normalized,
        "description_normalized": description_normalized,
        "item_label": item_label,
        "raw_unit_token": raw_unit,
        "raw_unit": raw_unit,
        "unit_normalized": unit_normalized,
        "controlled_unit": controlled_unit,
        "normalized_unit": controlled_unit,
        "unit_dimension": unit_dimension,
        "unit_crosswalk_status": unit_status,
        "unit_crosswalk_version": unit_version,
        "work_action": work_action,
        "adjustment_semantic": classify_adjustment_semantic(
            work_action=work_action,
            has_any_component=has_any_component,
        ),
        "finish_tier": finish_tier,
        "material_class": material_class,
        "crew_code": crew_code,
        "crew_trade": crew_trade,
        "crew_hourly_rate": crew_rate,
        "embedded_hourly_rate": crew_rate,
        "crew_detail_parsed": crew_detail_parsed,
        "crew_code_matches_detail": crew_code_matches if crew_fields_present else True,
        **numeric,
        "normalized_unit_cost": lump_sum,
        "has_any_component": has_any_component,
        "component_sum": component_sum,
        "component_reconciliation_delta": component_delta,
        "component_reconciliation_difference": component_delta,
        "component_reconciles_within_one_cent": reconciles if has_any_component else True,
        "implied_crew_hourly_rate": implied_rate,
        "crew_rate_relative_delta": relative_delta,
        "labor_reproduction_relative_error": relative_delta,
        "crew_rate_gate_pass": crew_rate_gate_pass,
        "controlled_category": taxonomy.controlled_category,
        "scope_id": reporting_category if taxonomy_mapping_approved else "",
        "controlled_subcategory": taxonomy.controlled_subcategory or "",
        "reporting_category": reporting_category,
        "taxonomy_mapping_method": taxonomy.mapping_method,
        "taxonomy_mapping_status": (
            "approved_controlled_taxonomy_mapping"
            if taxonomy_mapping_approved
            else "manual_review_required"
        ),
        "taxonomy_mapping_confidence": taxonomy.mapping_confidence,
        "taxonomy_manual_review_required": taxonomy.manual_review_required,
        "natural_key": natural_key,
        "duplicate_family_id": make_duplicate_family_id(natural_key),
        "duplicate_group_id": "",
        "identity_conflict_group_id": "",
        "duplicate_group_size": 1,
        "distinct_full_vectors": 1,
        "duplicate_status": "unique",
        "_reason_codes": reasons,
    }
    record["_full_vector"] = _canonical_json(
        [
            _decimal_text(numeric["material_cost_per_unit"]),
            _decimal_text(numeric["labor_cost_per_unit"]),
            _decimal_text(numeric["lump_sum_cost"]),
            _decimal_text(numeric["manhours_per_unit"]),
            _decimal_text(numeric["equipment_cost_per_unit"]),
            crew_code.casefold(),
            _decimal_text(crew_rate),
            _normalize_text(crew_trade),
        ]
    )
    record["_exact_source_vector"] = _canonical_json(
        [
            _raw_text(source_row.get(column))
            for column in SOURCE_COLUMNS
        ]
    )
    return record


def _apply_duplicate_family_gates(records: list[dict[str, Any]]) -> None:
    exact_groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        exact_groups[str(record["_exact_source_vector"])].append(record)
    for source_vector, members in exact_groups.items():
        ordered = sorted(members, key=lambda record: int(record["source_excel_row"]))
        size = len(ordered)
        group_id = (
            f"iced_{hashlib.sha256(source_vector.encode('utf-8')).hexdigest()}"
            if size > 1
            else ""
        )
        for rank, record in enumerate(ordered, start=1):
            record["exact_duplicate_group_id"] = group_id
            record["exact_duplicate_group_size"] = size
            record["exact_duplicate_rank"] = rank
            record["is_exact_duplicate_redundant"] = size > 1 and rank > 1
            if size > 1 and rank > 1:
                record["_reason_codes"].append("exact_duplicate_redundant")

    groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        groups[str(record["natural_key"])].append(record)
    for members in groups.values():
        vectors = {str(record["_full_vector"]) for record in members}
        size = len(members)
        vector_count = len(vectors)
        ordered = sorted(members, key=lambda record: int(record["source_excel_row"]))
        if size == 1:
            ordered[0]["duplicate_status"] = "unique"
        elif vector_count > 1:
            for record in ordered:
                record["duplicate_status"] = "conflicting_natural_key"
                record["identity_conflict_group_id"] = record["duplicate_family_id"]
                record["_reason_codes"].append("conflicting_natural_key")
        else:
            ordered[0]["duplicate_status"] = "exact_duplicate_representative"
            for record in ordered[1:]:
                record["duplicate_status"] = "exact_duplicate_redundant"
        for record in ordered:
            record["duplicate_group_id"] = (
                record["duplicate_family_id"] if size > 1 else ""
            )
            record["duplicate_group_size"] = size
            record["distinct_full_vectors"] = vector_count
            record.pop("_full_vector", None)
            record.pop("_exact_source_vector", None)


def _build_summary(
    frame: pd.DataFrame,
    snapshot: WorkbookSnapshot,
    manifest: Mapping[str, Any],
) -> dict[str, Any]:
    reason_counts: Counter[str] = Counter()
    for value in frame["reason_codes"].astype(str):
        reason_counts.update(reason for reason in value.split(";") if reason)
    family = frame.groupby("duplicate_family_id", sort=True, dropna=False).agg(
        row_count=("source_record_id", "size"),
        vector_count=("distinct_full_vectors", "max"),
        duplicate_status=("duplicate_status", lambda values: "|".join(sorted(set(values)))),
    )
    exact_group_sizes = frame.loc[
        frame["exact_duplicate_group_id"].ne("")
    ].groupby("exact_duplicate_group_id", sort=True).size()
    exact_groups = int(len(exact_group_sizes))
    conflicting_groups = int(family["vector_count"].gt(1).sum())
    componentized = frame["has_any_component"].astype(bool)
    crew_relative_error = frame["labor_reproduction_relative_error"]

    def is_negative(value: object) -> bool:
        return value is not None and not pd.isna(value) and Decimal(value) < 0

    def within_five_percent(value: object) -> bool:
        return (
            value is not None
            and not pd.isna(value)
            and Decimal(value) <= Decimal("0.05")
        )

    return {
        "source_rows": int(len(frame)),
        "training_rows": int(frame["eligible_for_training_truth"].sum()),
        "quarantine_rows": int((~frame["eligible_for_training_truth"]).sum()),
        "training_mass": int(sum(frame["training_mass"], Decimal("0"))),
        "source_rows_preserved": bool(len(frame) == len(snapshot.rows)),
        "exact_duplicate_groups": exact_groups,
        "exact_duplicate_rows": int(exact_group_sizes.sum()),
        "redundant_exact_rows": int(frame["is_exact_duplicate_redundant"].sum()),
        "conflicting_natural_key_groups": conflicting_groups,
        "conflicting_natural_key_rows": int(
            frame["duplicate_status"].eq("conflicting_natural_key").sum()
        ),
        "componentized_rows": int(componentized.sum()),
        "componentized_reconciled_within_one_cent_rows": int(
            (componentized & frame["component_reconciles_within_one_cent"].astype(bool)).sum()
        ),
        "component_blank_soft_cost_candidate_rows": int((~componentized).sum()),
        "parseable_crew_rows": int(frame["crew_detail_parsed"].astype(bool).sum()),
        "labor_reproduction_within_five_percent_rows": int(
            crew_relative_error.map(within_five_percent).sum()
        ),
        "source_unit_count": int(frame["raw_unit"].nunique(dropna=True)),
        "negative_material_value_rows": int(
            frame["material_cost_per_unit"].map(is_negative).sum()
        ),
        "negative_lump_sum_rows": int(frame["lump_sum_cost"].map(is_negative).sum()),
        "formula_cell_count": snapshot.formula_cell_count,
        "shared_empty_cell_count": snapshot.shared_empty_cell_count,
        "reason_counts": dict(sorted(reason_counts.items())),
        "source_role": manifest["source_role"],
        "reporting_source_role": manifest["reporting_source_role"],
        "geography_precision": GEOGRAPHY_PRECISION,
        "eligible_for_geographic_evidence": False,
        "observed_outcome_claimed": False,
    }


def _validate_expected_audit(
    summary: Mapping[str, Any], manifest: Mapping[str, Any]
) -> None:
    """Fail closed when an approved workbook's recomputed audit drifts."""

    expected = manifest.get("expected_audit")
    if expected is None:
        return
    if not isinstance(expected, Mapping):
        raise WorkbookIntegrityError("expected_audit must be a mapping")
    differences: list[str] = []
    for field, expected_value in sorted(expected.items()):
        if field not in summary:
            differences.append(f"{field}=missing")
            continue
        actual_value = summary[field]
        if actual_value != expected_value:
            differences.append(f"{field}: expected {expected_value!r}, got {actual_value!r}")
    if differences:
        raise WorkbookIntegrityError(
            "Approved workbook numeric/audit facts changed: " + "; ".join(differences)
        )


def _write_canonical_csv(path: Path, frame: pd.DataFrame) -> None:
    if tuple(frame.columns) != CANONICAL_COLUMNS:
        raise InsuranceCostbookError("Refusing to write a frame outside the canonical contract")
    rows: list[dict[str, str]] = []
    for record in frame.sort_values("source_excel_row", kind="mergesort").to_dict(
        orient="records"
    ):
        rows.append(
            {
                column: _output_text(record.get(column), decimal=column in DECIMAL_OUTPUT_COLUMNS)
                for column in CANONICAL_COLUMNS
            }
        )
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=list(CANONICAL_COLUMNS),
            lineterminator="\n",
            extrasaction="raise",
        )
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def _atomic_write_text(path: Path, text: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    temporary.replace(path)


def _read_shared_strings(archive: zipfile.ZipFile) -> list[str]:
    try:
        root = _xml(archive, "xl/sharedStrings.xml")
    except KeyError:
        return []
    return [
        "".join(node.text or "" for node in item.iter(f"{{{_NS['x']}}}t"))
        for item in root.findall("x:si", _NS)
    ]


def _decode_cell(
    cell: ET.Element,
    shared_strings: Sequence[str],
    empty_indexes: set[int],
) -> tuple[object, bool]:
    cell_type = cell.attrib.get("t")
    value_node = cell.find("x:v", _NS)
    if cell_type == "s":
        if value_node is None or value_node.text is None:
            return None, False
        try:
            shared_index = int(value_node.text)
            value = shared_strings[shared_index]
        except (ValueError, IndexError) as exc:
            raise WorkbookIntegrityError(
                f"Invalid shared-string reference in cell {cell.attrib.get('r', '?')}"
            ) from exc
        return value, shared_index in empty_indexes
    if cell_type == "inlineStr":
        inline = cell.find("x:is", _NS)
        if inline is None:
            return None, False
        return "".join(node.text or "" for node in inline.iter(f"{{{_NS['x']}}}t")), False
    if value_node is None or value_node.text is None:
        return None, False
    if cell_type == "b":
        return value_node.text == "1", False
    return value_node.text, False


def _xml(archive: zipfile.ZipFile, name: str) -> ET.Element:
    return ET.fromstring(archive.read(name))


def _normalize_xlsx_target(target: str) -> str:
    normalized = str(PurePosixPath(target.lstrip("/")))
    return normalized if normalized.startswith("xl/") else f"xl/{normalized}"


def _column_index(reference: str) -> int:
    letters = _column_letters(reference)
    if not letters:
        raise WorkbookIntegrityError(f"Cell has invalid reference: {reference!r}")
    result = 0
    for character in letters:
        result = result * 26 + (ord(character.upper()) - ord("A") + 1)
    return result - 1


def _column_letters(reference: str) -> str:
    return "".join(character for character in reference if character.isalpha()).upper()


def _mapping(parent: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    value = parent.get(key)
    if not isinstance(value, Mapping):
        raise WorkbookIntegrityError(f"Insurance manifest key {key!r} must be an object")
    return value


def _dependency_path(specification: object, default: Path) -> Path:
    if not isinstance(specification, Mapping):
        return default
    value = specification.get("path")
    if not value:
        return default
    candidate = Path(str(value))
    return candidate if candidate.is_absolute() else REPOSITORY_ROOT / candidate


def _manifest_unit_version(manifest: Mapping[str, Any]) -> str:
    return str(_mapping(manifest, "unit_crosswalk").get("version", ""))


def _validate_dependency_versions(
    manifest: Mapping[str, Any],
    crosswalk: Mapping[str, Mapping[str, str]],
) -> None:
    expected_version = _manifest_unit_version(manifest)
    actual_versions = sorted({row["crosswalk_version"] for row in crosswalk.values()})
    if actual_versions != [expected_version]:
        raise InsuranceCostbookError(
            f"Unit crosswalk version mismatch: expected {expected_version!r}, got {actual_versions}"
        )


def _parse_decimal(value: object) -> tuple[Decimal | None, str | None]:
    if value is None or str(value).strip() == "":
        return None, None
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        return None, "invalid"
    if not number.is_finite():
        return None, "nonfinite"
    return number, None


def _decimal_text(value: Decimal | None) -> str:
    if value is None:
        return "<missing>"
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _output_text(value: object, *, decimal: bool = False) -> str:
    if value is None or value is pd.NA:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if decimal:
        if isinstance(value, Decimal):
            return _decimal_text(value).replace("<missing>", "")
        parsed, error = _parse_decimal(value)
        return "" if error or parsed is None else _decimal_text(parsed)
    return str(value)


def _raw_text(value: object) -> str:
    return "" if value is None else str(value)


def _normalize_text(value: object) -> str:
    return " ".join(_raw_text(value).strip().casefold().split())


def _contains(text: str, pattern: str) -> bool:
    return re.search(pattern, text) is not None


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def main(argv: Iterable[str] | None = None) -> int:
    """CLI entry point for the authoritative Insurance costbook build."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_PRIVATE_WORKBOOK_PATH)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_PATH)
    parser.add_argument("--unit-crosswalk", type=Path)
    parser.add_argument("--contract", type=Path)
    args = parser.parse_args(list(argv) if argv is not None else None)
    if not args.input.exists():
        print(
            f"Insurance costbook workbook not found: {args.input}. "
            "The private workbook is not stored in git; provide --input with "
            "the approved insurance-2026-q2.xlsx snapshot.",
            file=sys.stderr,
        )
        return 2
    try:
        result = build_insurance_costbook_training(
            args.input,
            output_dir=args.output_dir,
            manifest_path=args.manifest,
            unit_crosswalk_path=args.unit_crosswalk,
            contract_path=args.contract,
        )
    except (InsuranceCostbookError, FileNotFoundError) as exc:
        print(f"Insurance costbook build failed: {exc}", file=sys.stderr)
        return 2
    print(
        "Built authoritative Insurance costbook: "
        f"{result.summary['source_rows']} source rows, "
        f"{result.summary['training_rows']} training rows, "
        f"{result.summary['quarantine_rows']} quarantine rows -> {args.output_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
