"""Build the governed Faster Freedom static scope catalog.

The source workbook remains private and gitignored. This script exports only
the reusable scope names, transparent static prices, units, and provenance
needed by the internal planning catalog. The resulting reference file is a
seed prior, never an observed RealBooks outcome.

Usage:
    python scripts/build_faster_freedom_scope_catalog.py
    python scripts/build_faster_freedom_scope_catalog.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd


DEFAULT_WORKBOOK = Path("data/raw/BRRRS Calculator (1).xlsx")
DEFAULT_OUTPUT = Path("data/reference/faster_freedom_scope_catalog.csv")
CATALOG_VERSION = "faster-freedom-scope-catalog.v2"
EFFECTIVE_DATE = "2026-07-28"
SOURCE_NAME = "Faster Freedom rehab workbook (local BRRRS Calculator export)"

_CATEGORY_ALIASES = {
    "bathroom 1": "Bathroom",
    "bathroom 2": "Bathroom",
    "misc. costs": "Miscellaneous",
}
_LABOR_TRADES = {
    "Kitchen": "general_contractor",
    "Bathroom": "plumbing_and_tile",
    "Basement/Foundation": "foundation_contractor",
    "Paint": "painter",
    "Flooring": "flooring_installer",
    "Mechanical": "hvac_contractor",
    "Plumbing": "plumber",
    "Electrical": "electrician",
    "Millwork and Trim": "carpenter",
    "Garage": "garage_door_contractor",
    "Exterior": "exterior_contractor",
    "Miscellaneous": "general_labor",
}
_PHYSICAL_SCOPE = {
    "Kitchen": "interior",
    "Bathroom": "interior",
    "Basement/Foundation": "both",
    "Paint": "interior",
    "Flooring": "interior",
    "Mechanical": "building_system",
    "Plumbing": "building_system",
    "Electrical": "building_system",
    "Millwork and Trim": "interior",
    "Garage": "both",
    "Exterior": "exterior",
    "Miscellaneous": "both",
}


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_category(value: str) -> str:
    text = value.strip()
    return _CATEGORY_ALIASES.get(text.lower(), text)


def _parse_price(value: object) -> dict[str, Any]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return {
            "basis_quantity": 1.0,
            "unit": "job",
            "static_unit_cost": float(value),
            "static_low_cost": None,
            "static_high_cost": None,
            "source_cost_text": str(value),
        }
    text = str(value).strip()
    numbers = [float(number.replace(",", "")) for number in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]
    if not numbers:
        raise ValueError(f"unparseable scope price: {text!r}")
    if re.search(r"\s-\s", text) and len(numbers) >= 2:
        low, high = numbers[0], numbers[1]
        return {
            "basis_quantity": 1.0,
            "unit": "job",
            "static_unit_cost": (low + high) / 2.0,
            "static_low_cost": low,
            "static_high_cost": high,
            "source_cost_text": text,
        }
    denominator = numbers[1] if len(numbers) > 1 and "/" in text else 1.0
    lowered = text.lower()
    unit = "job"
    if "sf" in lowered or "sq" in lowered:
        unit = "sqft"
    elif "door" in lowered or "window" in lowered:
        unit = "opening"
    elif "crack" in lowered:
        unit = "each"
    elif "yard" in lowered:
        unit = "cubic_yard"
    return {
        "basis_quantity": denominator,
        "unit": unit,
        "static_unit_cost": numbers[0],
        "static_low_cost": None,
        "static_high_cost": None,
        "source_cost_text": text,
    }


def _operation(category: str, scope_name: str) -> tuple[str, str]:
    lowered = scope_name.lower()
    if "full replacement" in lowered or "replacement" in lowered:
        return "replacement", "full_replacement"
    if "tear off" in lowered:
        return "replacement", "full_replacement"
    if "overlay" in lowered:
        return "replacement", "partial_replacement"
    if category == "Paint" or "paint" in lowered:
        return "painting", "maintenance"
    if "spray" in lowered or "refinish" in lowered:
        return "refinishing", "maintenance"
    if "service hvac" in lowered:
        return "maintenance", "maintenance"
    if "crack injection" in lowered:
        return "repair", "repair"
    if "junk removal" in lowered or "demo" in lowered:
        return "demolition", "not_applicable"
    if "clean" in lowered:
        return "cleaning", "maintenance"
    if any(token in lowered for token in ("seal ", "powerwash", "landscaping")):
        return "maintenance", "maintenance"
    if "pictures" in lowered:
        return "documentation", "not_applicable"
    return "installation", "new_installation"


def _labor_trade(category: str, scope_name: str) -> str:
    """Infer a controlled trade from category and component label."""

    lowered = scope_name.lower()
    if "water heater" in lowered:
        return "plumber"
    if category == "Exterior":
        mappings = (
            (r"concrete", "concrete_contractor"),
            (r"ashphalt|asphalt|driveway", "paving_contractor"),
            (r"landscaping", "landscaper"),
            (r"paint", "painter"),
            (r"light fixture", "electrician"),
            (r"door handle", "carpenter"),
        )
        match = next(
            (trade for pattern, trade in mappings if re.search(pattern, lowered)),
            None,
        )
        if match:
            return match
    if category == "Miscellaneous":
        if "junk removal" in lowered or "demo" in lowered:
            return "demolition_and_hauling"
        if "clean" in lowered:
            return "cleaner"
        if "pictures" in lowered:
            return "photographer"
    return _LABOR_TRADES[category]


def _material_class(category: str, scope_name: str) -> str:
    lowered = scope_name.lower()
    if category == "Paint":
        return "paint"
    mappings = (
        (r"laminate", "laminate"),
        (r"granite", "granite"),
        (r"carpet", "carpet"),
        (r"luxury vinyl plank", "luxury_vinyl_plank"),
        (r"sheet vinyl", "sheet_vinyl"),
        (r"hardwood", "hardwood"),
        (r"vinyl siding", "vinyl_siding"),
        (r"concrete", "concrete"),
        (r"ashphalt|asphalt", "asphalt"),
        (r"roof", "roofing"),
        (r"gutter", "gutter"),
        (r"soffit", "soffit"),
        (r"window", "window"),
        (r"door hardware", "door_hardware"),
        (r"\bdoor\b", "door"),
        (r"baseboard", "baseboard"),
        (r"furnace|\bac\b", "hvac_equipment"),
        (r"water heater", "water_heater"),
        (r"panel", "electrical_panel"),
        (r"outlets", "electrical_device"),
        (r"light fixture", "light_fixture"),
        (r"appliance", "appliance_package"),
        (r"countertop", "countertop"),
        (r"cabinet", "cabinet"),
        (r"flooring", "flooring"),
        (r"paint", "paint"),
    )
    return next(
        (label for pattern, label in mappings if re.search(pattern, lowered)),
        "unspecified",
    )


def _labor_share_prior(category: str, scope_name: str, operation: str) -> float:
    """Return a documented engineering prior, never an observed cost split."""

    if operation == "documentation":
        return 0.90
    if operation == "cleaning":
        return 0.85
    if operation == "demolition":
        return 0.65
    lowered = scope_name.lower()
    if "appliance" in lowered:
        return 0.25
    if "countertop" in lowered or "cabinet" in lowered:
        return 0.40
    by_category = {
        "Kitchen": 0.45,
        "Bathroom": 0.50,
        "Basement/Foundation": 0.55,
        "Paint": 0.65,
        "Flooring": 0.40,
        "Mechanical": 0.45,
        "Plumbing": 0.60,
        "Electrical": 0.60,
        "Millwork and Trim": 0.50,
        "Garage": 0.45,
        "Exterior": 0.50,
        "Miscellaneous": 0.60,
    }
    return by_category[category]


def _realbooks_proxy(
    category: str,
    scope_name: str,
) -> tuple[str, str, str, str]:
    """Map a new scope to the narrowest available historical accounting bucket."""

    lowered = scope_name.lower()
    if category in {"Kitchen", "Bathroom"}:
        return (
            "repairs_maintenance",
            "kitchen_bath_materials",
            "category_proxy",
            "Shared kitchen/bath materials accounting bucket; not direct scope truth.",
        )
    if category == "Paint":
        return (
            "contractor_labor",
            "painting",
            "subcategory_proxy",
            "Painting labor proxy; materials and exact painted scope are unresolved.",
        )
    if category == "Flooring":
        return (
            "repairs_maintenance",
            "flooring_materials",
            "subcategory_proxy",
            "Flooring-materials proxy; labor and exact flooring system are unresolved.",
        )
    if category == "Mechanical":
        if "water heater" in lowered:
            return (
                "plumbing",
                "service",
                "category_proxy",
                "Plumbing-service proxy; water-heater scope is not directly identified.",
            )
        return (
            "hvac",
            "service",
            "subcategory_proxy",
            "HVAC service proxy; replacement versus maintenance is unresolved.",
        )
    if category == "Plumbing":
        return (
            "plumbing",
            "service",
            "subcategory_proxy",
            "Plumbing-service proxy; stack replacement is not directly identified.",
        )
    if category == "Electrical":
        return (
            "electrical",
            "service",
            "subcategory_proxy",
            "Electrical-service proxy; component and action are unresolved.",
        )
    if category == "Millwork and Trim":
        return (
            "contractor_labor",
            "handyman",
            "category_proxy",
            "Handyman labor proxy shared across millwork scopes.",
        )
    if category == "Exterior":
        if "roof" in lowered:
            return (
                "contractor_labor",
                "roofing",
                "subcategory_proxy",
                "Roofing labor proxy; roof quantity and material system are unresolved.",
            )
        if "landscaping" in lowered:
            return (
                "contractor_labor",
                "landscaping",
                "subcategory_proxy",
                "Landscaping labor proxy; exact landscape scope is unresolved.",
            )
        return (
            "contractor_labor",
            "general_contractor",
            "category_proxy",
            "General-contractor proxy shared across exterior scopes.",
        )
    if category == "Miscellaneous":
        if "junk removal" in lowered or "demo" in lowered:
            return (
                "debris_removal",
                "dumpster",
                "subcategory_proxy",
                "Dumpster/debris proxy; demolition labor is unresolved.",
            )
        if "clean" in lowered:
            return (
                "repairs_maintenance",
                "general",
                "category_proxy",
                "General maintenance proxy; cleaning is not directly identified.",
            )
        return (
            "contractor_labor",
            "handyman",
            "category_proxy",
            "Handyman labor proxy; professional photography is not directly identified.",
        )
    return (
        "contractor_labor",
        "general_contractor",
        "category_proxy",
        "General-contractor proxy shared across broad project scopes.",
    )


def build_catalog(workbook_path: Path = DEFAULT_WORKBOOK) -> pd.DataFrame:
    """Extract the reusable scope-price table from the workbook's Rehab sheet."""

    if not workbook_path.exists():
        raise FileNotFoundError(workbook_path)
    workbook = openpyxl.load_workbook(workbook_path, data_only=True, read_only=True)
    if "Rehab" not in workbook.sheetnames:
        raise ValueError("source workbook is missing required Rehab sheet")
    sheet = workbook["Rehab"]
    source_sha = _file_sha256(workbook_path)
    current_category: str | None = None
    extracted: list[dict[str, Any]] = []

    for row_number in range(5, 90):
        label = sheet.cell(row=row_number, column=1).value
        input_value = sheet.cell(row=row_number, column=2).value
        typical_cost = sheet.cell(row=row_number, column=3).value
        if label is None:
            continue
        label_text = str(label).strip()
        if input_value is None and (
            typical_cost is None or label_text.lower() == "kitchen"
        ):
            current_category = _normalize_category(label_text)
            continue
        if current_category is None or typical_cost in {None, ""}:
            continue

        price = _parse_price(typical_cost)
        operation, work_action = _operation(current_category, label_text)
        (
            proxy_category,
            proxy_subcategory,
            proxy_match_level,
            proxy_rationale,
        ) = _realbooks_proxy(current_category, label_text)
        labor_share_prior = _labor_share_prior(
            current_category,
            label_text,
            operation,
        )
        extracted.append(
            {
                "catalog_version": CATALOG_VERSION,
                "effective_date": EFFECTIVE_DATE,
                "scope_id": f"{_slug(current_category)}__{_slug(label_text)}",
                "category": current_category,
                "scope_name": label_text,
                "component": label_text,
                "operation": operation,
                "work_action": work_action,
                "labor_trade": _labor_trade(current_category, label_text),
                "material_class": _material_class(current_category, label_text),
                "cost_composition": "unknown",
                "finish_tier": "unknown",
                "physical_scope": _PHYSICAL_SCOPE[current_category],
                "basis_quantity": price["basis_quantity"],
                "unit": price["unit"],
                "static_unit_cost": price["static_unit_cost"],
                "static_low_cost": price["static_low_cost"],
                "static_high_cost": price["static_high_cost"],
                "labor_share_prior": labor_share_prior,
                "material_share_prior": 1.0 - labor_share_prior,
                "realbooks_proxy_service_category": proxy_category,
                "realbooks_proxy_sub_category": proxy_subcategory,
                "realbooks_proxy_match_level": proxy_match_level,
                "realbooks_proxy_eligible_for_dynamic_weight": False,
                "realbooks_proxy_rationale": proxy_rationale,
                "currency": "USD",
                "square_footage_role": (
                    "direct_scope_quantity" if price["unit"] == "sqft" else "not_used"
                ),
                "source_role": "static_catalog_prior",
                "source_name": SOURCE_NAME,
                "source_sheet": "Rehab",
                "source_cell": f"A{row_number}:C{row_number}",
                "source_snapshot_sha256": source_sha,
                "active": True,
                "metadata_json": json.dumps(
                    {
                        "source_cost_text": price["source_cost_text"],
                        "labor_material_split_available": False,
                        "labor_share_prior_role": "engineering_assumption",
                        "catalog_base_geography": (
                            "north_port_sarasota_bradenton_florida_policy_anchor"
                        ),
                        "scope_classification_method": (
                            "rule_based_inference_from_category_and_scope_label"
                        ),
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            }
        )

    frame = pd.DataFrame(extracted)
    if frame.empty:
        raise ValueError("no scope rows were extracted")

    # Bathroom 1 and Bathroom 2 intentionally collapse to one reusable scope;
    # quantity records how many bathrooms are planned.
    rows: list[pd.Series] = []
    for _, group in frame.groupby("scope_id", sort=False):
        first = group.iloc[0].copy()
        if len(group) > 1:
            first["source_cell"] = ";".join(group["source_cell"].astype(str))
            metadata = json.loads(str(first["metadata_json"]))
            metadata["source_occurrences"] = int(len(group))
            first["metadata_json"] = json.dumps(
                metadata, sort_keys=True, separators=(",", ":")
            )
        rows.append(first)
    result = pd.DataFrame(rows).reset_index(drop=True)
    if result["scope_id"].duplicated().any():
        raise ValueError("scope_id must be unique after normalization")
    return result


def _csv_text(frame: pd.DataFrame) -> str:
    buffer = io.StringIO()
    frame.to_csv(buffer, index=False, lineterminator="\n")
    return buffer.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", type=Path, default=DEFAULT_WORKBOOK)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    generated = _csv_text(build_catalog(args.workbook))
    if args.check:
        if not args.output.exists():
            raise FileNotFoundError(args.output)
        if args.output.read_text(encoding="utf-8") != generated:
            raise SystemExit(
                f"{args.output} is stale; regenerate from {args.workbook}"
            )
        print(f"{args.output} is current")
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(generated, encoding="utf-8")
    print(f"Wrote {args.output} ({generated.count(chr(10)) - 1} scopes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
