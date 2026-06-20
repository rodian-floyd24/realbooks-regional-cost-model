#!/usr/bin/env python3
"""Build a controlled rehab-category crosswalk from Cost To Renovate projects."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.taxonomy.rehab_taxonomy import (  # noqa: E402
    CATEGORY_TO_SYSTEM_GROUP,
    CONTROLLED_SUBCATEGORIES,
    DEFAULT_MODEL_TARGET_CATEGORIES,
    SYSTEM_GROUPS,
    TaxonomyMapping,
    map_project_to_category,
    normalize_category_label,
)


DEFAULT_INPUT_PATH = PROJECT_ROOT / "data" / "external" / "cost_to_renovate_projects.csv"
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "data" / "reference" / "rehab_category_crosswalk.csv"
DEFAULT_SUMMARY_PATH = PROJECT_ROOT / "outputs" / "reports" / "rehab_category_crosswalk_summary.md"

CROSSWALK_COLUMNS = [
    "source_name",
    "source_category",
    "source_project_name",
    "source_project_slug",
    "raw_label",
    "normalized_label",
    "system_group",
    "controlled_category",
    "controlled_subcategory",
    "item_label",
    "mapping_confidence",
    "mapping_method",
    "manual_review_required",
    "model_target_level",
    "notes",
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=str(DEFAULT_INPUT_PATH), help="Cost To Renovate project CSV.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH), help="Crosswalk CSV output path.")
    parser.add_argument("--summary", default=str(DEFAULT_SUMMARY_PATH), help="Markdown summary output path.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    input_path = _resolve(args.input)
    output_path = _resolve(args.output)
    summary_path = _resolve(args.summary)

    rows = load_cost_to_renovate_rows(input_path)
    crosswalk = build_crosswalk_rows(rows)
    write_crosswalk(crosswalk, output_path)
    write_summary(crosswalk, summary_path)
    _print_summary(crosswalk, output_path, summary_path)
    return 0


def load_cost_to_renovate_rows(path: str | Path) -> list[dict[str, str]]:
    """Read Cost To Renovate project rows from CSV."""
    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Cost To Renovate CSV not found at {csv_path}. "
            "Run src/realbooks_cost_model/external/cost_to_renovate_scraper.py first."
        )

    with csv_path.open(newline="", encoding="utf-8") as csv_file:
        return list(csv.DictReader(csv_file))


def build_crosswalk_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Apply deterministic taxonomy mappings to Cost To Renovate rows."""
    crosswalk: list[dict[str, str]] = []
    for row in rows:
        source_name = row.get("source_name") or "Cost To Renovate"
        source_category = row.get("project_category") or ""
        project_name = row.get("project_name") or ""
        mapping = map_project_to_category(project_name, source_category)
        project_slug = _project_slug(row)
        notes = _notes(mapping, row)

        crosswalk.append(
            {
                "source_name": source_name,
                "source_category": source_category,
                "source_project_name": project_name,
                "source_project_slug": project_slug,
                "raw_label": project_name,
                "normalized_label": normalize_category_label(project_name),
                "system_group": mapping.system_group,
                "controlled_category": mapping.controlled_category,
                "controlled_subcategory": mapping.controlled_subcategory or "",
                "item_label": mapping.item_label,
                "mapping_confidence": mapping.mapping_confidence,
                "mapping_method": mapping.mapping_method,
                "manual_review_required": str(mapping.manual_review_required).lower(),
                "model_target_level": mapping.model_target_level,
                "notes": notes,
            }
        )
    return crosswalk


def write_crosswalk(rows: list[dict[str, str]], output_path: str | Path) -> Path:
    """Write crosswalk rows to CSV."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CROSSWALK_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in CROSSWALK_COLUMNS})
    return path


def write_summary(rows: list[dict[str, str]], summary_path: str | Path) -> Path:
    """Write a markdown summary of mapping counts and guardrails."""
    path = Path(summary_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_summary_markdown(rows), encoding="utf-8")
    return path


def _summary_markdown(rows: list[dict[str, str]]) -> str:
    confidence_counts = Counter(row["mapping_confidence"] for row in rows)
    system_counts = Counter(row["system_group"] for row in rows)
    category_counts = Counter(row["controlled_category"] for row in rows)
    manual_rows = [row for row in rows if row["manual_review_required"] == "true"]
    automatic_count = len(rows) - len(manual_rows)
    subcategory_count = sum(len(values) for values in CONTROLLED_SUBCATEGORIES.values())

    lines = [
        "# Rehab Category Crosswalk Summary",
        "",
        "The taxonomy is intentionally controlled. Raw source labels are preserved for auditability, "
        "but the model does not create a new target class for every vendor line item, project title, "
        "or scraped cost-guide row. Every item must roll up into a finite set of categories so sparse "
        "data can fall back to stable baselines.",
        "",
        f"- Total rows processed: {len(rows)}",
        f"- Automatically mapped rows: {automatic_count}",
        f"- Rows requiring manual review: {len(manual_rows)}",
        f"- System groups defined: {len(SYSTEM_GROUPS)}",
        f"- Controlled categories defined: {len(CATEGORY_TO_SYSTEM_GROUP)}",
        f"- Controlled subcategories defined: {subcategory_count}",
        f"- Default model-target categories: {len(DEFAULT_MODEL_TARGET_CATEGORIES)}",
        "",
        "## Mapping Confidence",
        "",
    ]
    lines.extend(_counter_lines(confidence_counts))
    lines.extend(["", "## Counts By System Group", ""])
    lines.extend(_counter_lines(system_counts))
    lines.extend(["", "## Counts By Controlled Category", ""])
    lines.extend(_counter_lines(category_counts))
    lines.extend(["", "## Top Manual Review Labels", ""])
    if manual_rows:
        for row in manual_rows[:25]:
            lines.append(
                f"- {row['source_project_name']} -> {row['controlled_category']} "
                f"({row['mapping_method']}, {row['mapping_confidence']})"
            )
    else:
        lines.append("- None")
    lines.append("")
    return "\n".join(lines)


def _counter_lines(counter: Counter[str]) -> list[str]:
    if not counter:
        return ["- None"]
    return [f"- {label}: {count}" for label, count in sorted(counter.items())]


def _notes(mapping: TaxonomyMapping, source_row: dict[str, str]) -> str:
    source_bits = [
        "Cost To Renovate benchmark taxonomy only; not transaction truth.",
        "Do not use for geographic validation.",
    ]
    for field in (
        "observed_or_benchmark",
        "cost_role",
        "geography_precision",
        "eligible_for_training_truth",
        "eligible_for_geo_validation",
    ):
        value = source_row.get(field)
        if value:
            source_bits.append(f"{field}={value}.")
    if mapping.notes:
        source_bits.append(mapping.notes)
    return " ".join(source_bits)


def _project_slug(row: dict[str, str]) -> str:
    payload_text = row.get("raw_payload") or ""
    if payload_text:
        try:
            payload = json.loads(payload_text)
        except json.JSONDecodeError:
            payload = {}
        slug = payload.get("project_slug")
        if slug:
            return str(slug)

    return normalize_category_label(row.get("project_name") or "").replace("_", "-")


def _resolve(path_str: str) -> Path:
    path = Path(path_str)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _print_summary(rows: list[dict[str, str]], output_path: Path, summary_path: Path) -> None:
    manual_count = sum(row["manual_review_required"] == "true" for row in rows)
    automatic_count = len(rows) - manual_count
    print(f"Processed {len(rows)} Cost To Renovate rows")
    print(f"Automatically mapped: {automatic_count}")
    print(f"Manual review required: {manual_count}")
    print(f"Wrote crosswalk: {output_path}")
    print(f"Wrote summary: {summary_path}")


if __name__ == "__main__":
    raise SystemExit(main())
