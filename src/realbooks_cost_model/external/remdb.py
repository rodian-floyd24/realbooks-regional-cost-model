"""Normalize the official REMDB machine-readable workbook as benchmark priors."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Iterable, Sequence

from openpyxl import load_workbook


SOURCE_ID = "doe_nlr_remdb"
SOURCE_NAME = "National Residential Efficiency Measures Database (REMDB)"
SOURCE_URL = "https://data.openei.org/submissions/8336"
TERMS_URL = "https://remdb.nlr.gov/disclaimer"
LICENSE_NAME = "CC BY 4.0 / REMDB data-use notice"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
SOURCE_VERSION = "4.0.0"
PUBLICATION_DATE = "2025-04-03"
MACHINE_SHEET = "Machine Read"
EXPECTED_HEADER = (
    "Name",
    "Class",
    "Class - additional description",
    "Output Units",
    "Coefficient-Low",
    "Coefficient-Mid",
    "Coefficient-High",
    "Metric",
    "Unit",
    "Lower Bound",
    "Upper Bound",
    "Coefficient-Low",
    "Coefficient-Mid",
    "Coefficient-High",
    "Metric",
    "Unit",
    "Lower Bound",
    "Upper Bound",
    "Int-Low",
    "Int-Mid",
    "Int-High",
    "New Construction",
    "Retrofit",
    "New Construction",
    "Retrofit",
)


OUTPUT_FIELDS = (
    "benchmark_id",
    "source_id",
    "source_name",
    "source_url",
    "source_version",
    "publication_date",
    "retrieved_at",
    "source_artifact",
    "source_artifact_sha256",
    "terms_url",
    "license_name",
    "license_url",
    "component_name",
    "component_class",
    "class_additional_description",
    "output_units",
    "unit",
    "metric_1_name",
    "metric_1_unit",
    "metric_1_lower_bound",
    "metric_1_upper_bound",
    "metric_1_reference_value",
    "metric_1_coefficient_low",
    "metric_1_coefficient_mid",
    "metric_1_coefficient_high",
    "metric_2_name",
    "metric_2_unit",
    "metric_2_lower_bound",
    "metric_2_upper_bound",
    "metric_2_reference_value",
    "metric_2_coefficient_low",
    "metric_2_coefficient_mid",
    "metric_2_coefficient_high",
    "intercept_low",
    "intercept_mid",
    "intercept_high",
    "installation_multiplier_new_construction",
    "installation_multiplier_retrofit",
    "installation_adder_new_construction",
    "installation_adder_retrofit",
    "reference_material_low",
    "reference_material_mid",
    "reference_material_high",
    "reference_retrofit_low",
    "reference_retrofit_mid",
    "reference_retrofit_high",
    "reference_quantile_order_valid",
    "reference_calculation_method",
    "lifetime_years",
    "cost_variation_considerations",
    "publisher_data_source_ids",
    "qualitative_rank",
    "publisher_notes",
    "taxonomy_category",
    "taxonomy_node",
    "mapping_confidence",
    "mapping_method",
    "manual_review_required",
    "geography",
    "geography_precision",
    "cost_role",
    "evidence_role",
    "calculated_not_observed",
    "eligible_for_training_truth",
    "eligible_for_geo_support",
    "record_hash",
)


def _text(value: object) -> str:
    return " ".join(str(value or "").strip().split())


def _number(value: object, *, field: str) -> float:
    if value is None or value == "":
        raise ValueError(f"REMDB field {field!r} is missing")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"REMDB field {field!r} is not finite")
    return number


def _metric_reference(name: str, lower: float, upper: float) -> float:
    if not name or name.strip().lower() in {"n/a", "na", "none"}:
        return 0.0
    return (lower + upper) / 2.0


def _reference_price(
    coefficient_1: float,
    metric_1: float,
    coefficient_2: float,
    metric_2: float,
    intercept: float,
) -> float:
    return coefficient_1 * metric_1 + coefficient_2 * metric_2 + intercept


def _unit(output_units: str) -> str:
    normalized = output_units.strip().lower().replace(" ", "")
    return {
        "2023$": "component",
        "2023$/sqft": "sqft",
        "2023$/ton": "ton",
        "2023$/watt": "watt",
    }.get(normalized, output_units.strip())


def _record_hash(identity: dict[str, object]) -> str:
    payload = json.dumps(identity, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _benchmark_id(component: str, component_class: str, record_hash: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", f"{component}_{component_class}".lower()).strip("_")
    return f"remdb_{slug}_{record_hash[:12]}"


def normalize_machine_read_row(
    row: Sequence[object],
    *,
    retrieved_at: str,
    source_artifact: str,
    source_artifact_sha256: str,
) -> dict[str, object]:
    """Normalize one populated REMDB row without discarding publisher fields."""
    if len(row) < 31:
        raise ValueError(f"REMDB row has {len(row)} columns; expected at least 31")
    component = _text(row[0])
    component_class = _text(row[1])
    if not component:
        raise ValueError("REMDB component name is missing")
    output_units = _text(row[3])

    c1_low = _number(row[4], field="metric_1_coefficient_low")
    c1_mid = _number(row[5], field="metric_1_coefficient_mid")
    c1_high = _number(row[6], field="metric_1_coefficient_high")
    metric_1_name = _text(row[7])
    metric_1_unit = _text(row[8])
    metric_1_low = _number(row[9], field="metric_1_lower_bound")
    metric_1_high = _number(row[10], field="metric_1_upper_bound")

    c2_low = _number(row[11], field="metric_2_coefficient_low")
    c2_mid = _number(row[12], field="metric_2_coefficient_mid")
    c2_high = _number(row[13], field="metric_2_coefficient_high")
    metric_2_name = _text(row[14])
    metric_2_unit = _text(row[15])
    metric_2_low = _number(row[16], field="metric_2_lower_bound")
    metric_2_high = _number(row[17], field="metric_2_upper_bound")

    intercept_low = _number(row[18], field="intercept_low")
    intercept_mid = _number(row[19], field="intercept_mid")
    intercept_high = _number(row[20], field="intercept_high")
    multiplier_new = _number(row[21], field="installation_multiplier_new_construction")
    multiplier_retrofit = _number(row[22], field="installation_multiplier_retrofit")
    adder_new = _number(row[23], field="installation_adder_new_construction")
    adder_retrofit = _number(row[24], field="installation_adder_retrofit")

    metric_1_reference = _metric_reference(metric_1_name, metric_1_low, metric_1_high)
    metric_2_reference = _metric_reference(metric_2_name, metric_2_low, metric_2_high)
    material = {
        "low": _reference_price(c1_low, metric_1_reference, c2_low, metric_2_reference, intercept_low),
        "mid": _reference_price(c1_mid, metric_1_reference, c2_mid, metric_2_reference, intercept_mid),
        "high": _reference_price(c1_high, metric_1_reference, c2_high, metric_2_reference, intercept_high),
    }
    retrofit = {
        quantile: value * multiplier_retrofit + adder_retrofit
        for quantile, value in material.items()
    }
    if any(not math.isfinite(value) for value in (*material.values(), *retrofit.values())):
        raise ValueError("REMDB reference scenario produced a non-finite price")

    from realbooks_cost_model.taxonomy.rehab_taxonomy import map_project_to_category

    scope_label = " ".join(part for part in (component, component_class) if part)
    mapping = map_project_to_category(scope_label)
    identity = {
        "source_id": SOURCE_ID,
        "component_name": component,
        "component_class": component_class,
        "output_units": output_units,
        "source_version": SOURCE_VERSION,
    }
    record_hash = _record_hash(identity)
    return {
        "benchmark_id": _benchmark_id(component, component_class, record_hash),
        "source_id": SOURCE_ID,
        "source_name": SOURCE_NAME,
        "source_url": SOURCE_URL,
        "source_version": SOURCE_VERSION,
        "publication_date": PUBLICATION_DATE,
        "retrieved_at": retrieved_at,
        "source_artifact": source_artifact,
        "source_artifact_sha256": source_artifact_sha256,
        "terms_url": TERMS_URL,
        "license_name": LICENSE_NAME,
        "license_url": LICENSE_URL,
        "component_name": component,
        "component_class": component_class,
        "class_additional_description": _text(row[2]),
        "output_units": output_units,
        "unit": _unit(output_units),
        "metric_1_name": metric_1_name,
        "metric_1_unit": metric_1_unit,
        "metric_1_lower_bound": metric_1_low,
        "metric_1_upper_bound": metric_1_high,
        "metric_1_reference_value": metric_1_reference,
        "metric_1_coefficient_low": c1_low,
        "metric_1_coefficient_mid": c1_mid,
        "metric_1_coefficient_high": c1_high,
        "metric_2_name": metric_2_name,
        "metric_2_unit": metric_2_unit,
        "metric_2_lower_bound": metric_2_low,
        "metric_2_upper_bound": metric_2_high,
        "metric_2_reference_value": metric_2_reference,
        "metric_2_coefficient_low": c2_low,
        "metric_2_coefficient_mid": c2_mid,
        "metric_2_coefficient_high": c2_high,
        "intercept_low": intercept_low,
        "intercept_mid": intercept_mid,
        "intercept_high": intercept_high,
        "installation_multiplier_new_construction": multiplier_new,
        "installation_multiplier_retrofit": multiplier_retrofit,
        "installation_adder_new_construction": adder_new,
        "installation_adder_retrofit": adder_retrofit,
        "reference_material_low": round(material["low"], 6),
        "reference_material_mid": round(material["mid"], 6),
        "reference_material_high": round(material["high"], 6),
        "reference_retrofit_low": round(retrofit["low"], 6),
        "reference_retrofit_mid": round(retrofit["mid"], 6),
        "reference_retrofit_high": round(retrofit["high"], 6),
        "reference_quantile_order_valid": retrofit["low"] <= retrofit["mid"] <= retrofit["high"],
        "reference_calculation_method": (
            "Publisher quantile regression evaluated at the midpoint of each published "
            "performance-metric bound; retrofit = material * published retrofit "
            "multiplier + published retrofit adder. Calculated scenario, not an observation."
        ),
        "lifetime_years": _number(row[26], field="lifetime_years"),
        "cost_variation_considerations": _text(row[27]),
        "publisher_data_source_ids": _text(row[28]),
        "qualitative_rank": _text(row[29]),
        "publisher_notes": _text(row[30]),
        "taxonomy_category": mapping.controlled_category,
        "taxonomy_node": mapping.controlled_subcategory or mapping.controlled_category,
        "mapping_confidence": mapping.mapping_confidence,
        "mapping_method": mapping.mapping_method,
        "manual_review_required": mapping.manual_review_required,
        "geography": "US",
        "geography_precision": "national",
        "cost_role": "benchmark_prior",
        "evidence_role": "external_seed_prior",
        "calculated_not_observed": True,
        "eligible_for_training_truth": False,
        "eligible_for_geo_support": False,
        "record_hash": record_hash,
    }


def read_machine_read_rows(path: str | Path) -> tuple[tuple[object, ...], ...]:
    """Read all 133 publisher rows from the machine-readable workbook."""
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if MACHINE_SHEET not in workbook.sheetnames:
            raise ValueError(f"REMDB workbook has no {MACHINE_SHEET!r} sheet")
        sheet = workbook[MACHINE_SHEET]
        header = tuple(sheet.iter_rows(min_row=2, max_row=2, values_only=True))[0]
        if tuple(header[:25]) != EXPECTED_HEADER:
            raise ValueError("REMDB machine-readable header drifted; refusing silent remap")
        rows = tuple(
            tuple(row)
            for row in sheet.iter_rows(min_row=3, values_only=True)
            if any(value not in (None, "") for value in row)
        )
    finally:
        workbook.close()
    return rows


def normalize_remdb_workbook(
    path: str | Path,
    *,
    retrieved_at: str,
    source_artifact_sha256: str,
) -> list[dict[str, object]]:
    """Normalize the complete official table; duplicate identities are fatal."""
    source_artifact = Path(path).name
    records = [
        normalize_machine_read_row(
            row,
            retrieved_at=retrieved_at,
            source_artifact=source_artifact,
            source_artifact_sha256=source_artifact_sha256,
        )
        for row in read_machine_read_rows(path)
    ]
    hashes = [record["record_hash"] for record in records]
    if len(hashes) != len(set(hashes)):
        raise ValueError("REMDB machine-readable table has duplicate component/class identities")
    return records


def write_remdb_csv(records: Iterable[dict[str, object]], path: str | Path) -> int:
    rows = list(records)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=OUTPUT_FIELDS,
            extrasaction="raise",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)
