#!/usr/bin/env python3
"""Ingest and reconcile the supplied combined renovation-reference workbook.

New House Remodel numeric ranges are materialized as benchmark-only data. The
Property Blueprint calculator structure and source-comparison sheet become
governance references. Cost To Renovate sheets and the older multiplier CSV are
validated against the existing governed priors instead of being duplicated.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = Path("data/raw/renovation_cost_sources_combined.xlsx")
DEFAULT_LEGACY_STATE_CSV = Path(
    "data/private/source_documents/cost_to_renovate_state_multiplier_priors.original.csv"
)
HOUSE_REMODEL_OUTPUT = Path("data/external/house_remodel_cost_benchmarks.csv")
PROPERTY_BLUEPRINT_OUTPUT = Path("data/reference/property_blueprint_calculator_schema.csv")
SOURCE_COMPARISON_OUTPUT = Path("data/reference/external_cost_source_comparison.csv")
RECONCILIATION_OUTPUT = Path("data/reference/renovation_cost_sources_reconciliation.json")
NATIONAL_PRIORS = Path("data/reference/cost_to_renovate_national_project_priors.csv")
STATE_PRIORS = Path("data/reference/cost_to_renovate_state_multiplier_priors.csv")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--legacy-state-csv", type=Path, default=DEFAULT_LEGACY_STATE_CSV)
    return parser


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else PROJECT_ROOT / path


def _taxonomy_category(project_name: str) -> str:
    text = project_name.lower()
    keyword_map = (
        (("kitchen", "scullery"), "kitchen"),
        (("bathroom",), "bathroom"),
        (("basement",), "basement"),
        (("floor",), "flooring"),
        (("paint", "repaint"), "painting_walls"),
        (("sink", "plumb"), "plumbing"),
        (("deck",), "outdoor_living"),
        (("garage", "mudroom", "townhouse", "whole house"), "remodeling"),
    )
    for keywords, category in keyword_map:
        if any(keyword in text for keyword in keywords):
            return category
    return "remodeling_reference"


def build_house_remodel_benchmarks(workbook: Path) -> pd.DataFrame:
    source = pd.read_excel(workbook, sheet_name="House Remodel Benchmarks", header=3)
    low = pd.to_numeric(source["Low ($)"], errors="coerce")
    high = pd.to_numeric(source["High ($)"], errors="coerce")
    midpoint = ((low + high) / 2.0).where(low.notna() & high.notna(), low.fillna(high))
    scope = source["Geographic Scope"].fillna("").astype(str)
    return pd.DataFrame(
        {
            "source_name": "House Remodel Cost",
            "source_url": source["Source URL"],
            "project_name": source["Project"].astype(str).str.strip(),
            "taxonomy_category": source["Project"].astype(str).map(_taxonomy_category),
            "scope_tier": source["Scope / Tier"],
            "reported_low_price": low,
            "reported_midpoint_price": midpoint,
            "reported_high_price": high,
            "unit": source["Unit"],
            "geographic_scope": scope,
            "geography_precision": scope.str.lower().map(
                lambda value: "multi_state" if "state" in value else "national"
            ),
            "evidence_type": source["Evidence Type"],
            "notes": source["Notes"],
            "cost_role": "benchmark_prior",
            "eligible_for_training_truth": False,
        }
    )


def build_property_blueprint_schema(workbook: Path) -> pd.DataFrame:
    source = pd.read_excel(workbook, sheet_name="Property Blueprint Schema", header=3)
    source = source.rename(
        columns={
            "Step": "step",
            "Input Dimension": "input_dimension",
            "Published Description": "published_description",
            "Model Interpretation": "model_interpretation",
            "Geographic Signal": "geographic_signal",
            "Source URL": "source_url",
        }
    )
    source["source_name"] = "Property Blueprint Co."
    source["cost_role"] = "scope_structure_prior"
    source["eligible_for_training_truth"] = False
    return source[
        [
            "source_name",
            "source_url",
            "step",
            "input_dimension",
            "published_description",
            "model_interpretation",
            "geographic_signal",
            "cost_role",
            "eligible_for_training_truth",
        ]
    ]


def build_source_comparison(workbook: Path) -> pd.DataFrame:
    source = pd.read_excel(workbook, sheet_name="Source Comparison", header=2)
    source = source.rename(
        columns={
            "Source": "source_name",
            "Public numeric data": "public_numeric_data",
            "Geographic resolution": "geographic_resolution",
            "Project resolution": "project_resolution",
            "Reproducibility": "reproducibility",
            "Recommended model role": "recommended_model_role",
            "Key limitation": "key_limitation",
            "Source URL": "source_url",
        }
    )
    source = source[
        source["source_name"].isin(
            ["Cost To Renovate", "Property Blueprint Co.", "House Remodel Cost"]
        )
    ].copy()
    source["cost_role"] = "source_governance_reference"
    source["eligible_for_training_truth"] = False
    return source[
        [
            "source_name",
            "source_url",
            "public_numeric_data",
            "geographic_resolution",
            "project_resolution",
            "reproducibility",
            "recommended_model_role",
            "key_limitation",
            "cost_role",
            "eligible_for_training_truth",
        ]
    ]


def _national_values_from_workbook(workbook: Path) -> dict[tuple[str, str], float]:
    source = pd.read_excel(workbook, sheet_name="CTR National Projects", header=2)
    return {
        (str(row["Category"]).strip(), str(row["Renovation Name"]).strip()): float(row["National Average ($)"])
        for _, row in source.iterrows()
    }


def _national_values_from_reference(path: Path) -> dict[tuple[str, str], float]:
    source = pd.read_csv(path)
    return {
        (str(row["project_category"]).strip(), str(row["project_name"]).strip()): float(row["national_average_cost"])
        for _, row in source.iterrows()
    }


def _state_values_from_workbook(workbook: Path) -> dict[str, float]:
    source = pd.read_excel(workbook, sheet_name="CTR State Multipliers", header=3)
    return {
        str(row["State"]).strip(): float(str(row["Multiplier"]).lower().replace("x", "").strip())
        for _, row in source.iterrows()
    }


def _state_values_from_reference(path: Path) -> dict[str, float]:
    source = pd.read_csv(path)
    return {str(row["state"]).strip(): float(row["state_multiplier"]) for _, row in source.iterrows()}


def _state_values_from_legacy(path: Path) -> dict[str, float]:
    source = pd.read_csv(path)
    return {str(row["state"]).strip(): float(row["multiplier"]) for _, row in source.iterrows()}


def _assert_same(label: str, left: dict, right: dict) -> None:
    if left != right:
        left_only = sorted(set(left) - set(right))
        right_only = sorted(set(right) - set(left))
        differences = {
            str(key): [left[key], right[key]]
            for key in set(left).intersection(right)
            if left[key] != right[key]
        }
        raise ValueError(
            f"{label} mismatch: left_only={left_only[:5]}, right_only={right_only[:5]}, "
            f"differences={dict(list(differences.items())[:5])}"
        )


def run(workbook: Path, legacy_state_csv: Path) -> dict:
    workbook = _resolve(workbook)
    legacy_state_csv = _resolve(legacy_state_csv)
    if not workbook.exists():
        raise FileNotFoundError(workbook)
    if not legacy_state_csv.exists():
        raise FileNotFoundError(legacy_state_csv)

    house = build_house_remodel_benchmarks(workbook)
    property_schema = build_property_blueprint_schema(workbook)
    comparison = build_source_comparison(workbook)

    national_workbook = _national_values_from_workbook(workbook)
    national_reference = _national_values_from_reference(_resolve(NATIONAL_PRIORS))
    state_workbook = _state_values_from_workbook(workbook)
    state_reference = _state_values_from_reference(_resolve(STATE_PRIORS))
    legacy_state = _state_values_from_legacy(legacy_state_csv)
    _assert_same("combined workbook vs governed national priors", national_workbook, national_reference)
    _assert_same("combined workbook vs governed state priors", state_workbook, state_reference)
    _assert_same("legacy CSV vs governed state priors", legacy_state, state_reference)

    outputs = {
        _resolve(HOUSE_REMODEL_OUTPUT): house,
        _resolve(PROPERTY_BLUEPRINT_OUTPUT): property_schema,
        _resolve(SOURCE_COMPARISON_OUTPUT): comparison,
    }
    for path, frame in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, index=False)

    summary = {
        "source_file": workbook.name,
        "source_sha256": hashlib.sha256(workbook.read_bytes()).hexdigest(),
        "house_remodel_benchmark_rows": int(len(house)),
        "property_blueprint_schema_rows": int(len(property_schema)),
        "source_comparison_rows": int(len(comparison)),
        "cost_to_renovate_national_rows_reconciled": len(national_workbook),
        "cost_to_renovate_state_rows_reconciled": len(state_workbook),
        "legacy_state_csv_rows_reconciled": len(legacy_state),
        "national_values_match_governed_reference": True,
        "state_values_match_governed_reference": True,
        "legacy_state_values_match_governed_reference": True,
        "duplicate_cost_to_renovate_rows_added": False,
        "all_numeric_outputs_eligible_for_training_truth": False,
    }
    reconciliation_path = _resolve(RECONCILIATION_OUTPUT)
    reconciliation_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    print(json.dumps(run(args.input, args.legacy_state_csv), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
