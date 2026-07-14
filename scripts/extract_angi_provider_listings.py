#!/usr/bin/env python3
"""Extract the 50 Angi listing instances from the supplied research PDF.

The PDF's provider table extends beyond the visible page crop. This extractor
uses the table's vector row/column geometry instead of OCR, preserves repeated
city-search appearances, validates every row through ``ProviderListingInstance``,
and writes private diagnostic-only outputs. Provider rows never become pricing
observations or coefficients.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.geo.entity_resolution import build_canonical_provider_entities  # noqa: E402
from realbooks_cost_model.geo.provider_schema import ProviderListingInstance  # noqa: E402
from realbooks_cost_model.pricing.provider_geo_support import (  # noqa: E402
    FORBIDDEN_PRICING_COLUMNS,
    build_provider_geo_support_features,
)


DEFAULT_INPUT = Path(
    "data/private/source_documents/"
    "Angi Service Provider Listings in Sarasota–Bradenton–Venice.pdf"
)
DEFAULT_OUTPUT_DIR = Path("data/private/provider_listings")
EXPECTED_LISTING_COUNT = 50
TABLE_PAGES = range(3, 11)
TABLE_COLUMN_COUNT = 13


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    return parser


def extract_table_cells(pdf_path: Path) -> list[dict[str, Any]]:
    """Return page-tagged 13-cell listing rows from the vector table grid."""
    try:
        import pdfplumber
    except ImportError as exc:  # pragma: no cover - environment-specific help
        raise RuntimeError(
            "pdfplumber is required for this one-time private PDF extraction. "
            "Install it with `python -m pip install pdfplumber`."
        ) from exc

    records: list[dict[str, Any]] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page_number in TABLE_PAGES:
            page = pdf.pages[page_number - 1]
            words = page.extract_words(x_tolerance=1, y_tolerance=2, keep_blank_chars=False)
            groups = _horizontal_groups(page)
            tops = sorted(groups)
            for top, bottom in zip(tops, tops[1:]):
                segments = sorted(groups[top], key=lambda item: item["x0"])
                boundaries = [segments[0]["x0"], *[segment["x1"] for segment in segments]]
                if not _has_outer_vertical_edges(page, top, bottom, boundaries):
                    continue
                cells = [
                    _cell_text(words, left, right, top, bottom)
                    for left, right in zip(boundaries, boundaries[1:])
                ]
                if cells[0].lower().startswith("search") or cells[1].lower().startswith("business"):
                    continue
                if any(cells):
                    records.append({"page": page_number, "cells": cells})

    if len(records) != EXPECTED_LISTING_COUNT:
        raise ValueError(
            f"Expected {EXPECTED_LISTING_COUNT} listing rows, extracted {len(records)}; "
            "the PDF table geometry may have changed."
        )
    if any(len(record["cells"]) != TABLE_COLUMN_COUNT for record in records):
        raise ValueError("At least one extracted provider row does not have 13 cells.")
    return records


def normalize_listing_rows(records: list[dict[str, Any]]) -> pd.DataFrame:
    """Normalize extracted cells to the governed provider-listing schema."""
    rows: list[dict[str, Any]] = []
    for index, record in enumerate(records, start=1):
        cells = record["cells"]
        address = _optional(cells[3])
        if address and "exact street nr" in address.lower():
            address = None
        latitude, longitude = _coordinates(cells[12])
        rating, review_count = _rating_and_reviews(cells[7])
        website = _optional(cells[6])
        if website and "." not in website:
            website = None

        location_notes = _optional(cells[11])
        notes_text = location_notes or ""
        flags: list[str] = []
        lowered_notes = notes_text.lower()
        if "principal address" in lowered_notes and "differ" in lowered_notes:
            flags.extend(["address_conflict", "registry_conflict"])
        if "suite mismatch" in lowered_notes:
            flags.append("suite_conflict")
        if "out-of- metro" in lowered_notes or "out of metro" in lowered_notes:
            flags.append("out_of_metro_hq")

        payload = {
            "listing_id": f"angi_pdf_{index:03d}",
            "source_platform": "Angi research PDF",
            "source_category": _source_category(cells[2]),
            "search_area": _optional(cells[0]),
            "search_area_state": "FL",
            "business_display_name": cells[1].strip(),
            "service_categories": _service_categories(cells[2]),
            "public_contact_address_raw": address,
            "public_contact_city": _address_city(address),
            "public_contact_state": "FL" if address or _optional(cells[4]) else None,
            "public_contact_zip": _optional(cells[4]),
            "phone": _optional(cells[5]),
            "website": website,
            "rating": rating,
            "review_count": review_count,
            "price_indicators": _list_value(cells[8]),
            "primary_service_area_raw": _optional(cells[9]),
            "hours_raw": _optional(cells[10]),
            "license_raw": location_notes,
            "latitude": latitude,
            "longitude": longitude,
            "coordinate_precision": "zip_centroid" if latitude is not None else "unknown",
            "location_role": "unknown",
            "location_confidence": "unknown",
            "flags": flags,
            "source_notes": (
                f"Supplied Angi listing research PDF page {record['page']}; "
                "provider/search geography is diagnostic only and is not observed job geography. "
                f"{notes_text}"
            ).strip(),
        }
        rows.append(ProviderListingInstance(**payload).model_dump())
    frame = pd.DataFrame(rows).astype(object)
    return frame.where(pd.notna(frame), None)


def run(pdf_path: Path, output_dir: Path) -> dict[str, Any]:
    pdf_path = pdf_path if pdf_path.is_absolute() else PROJECT_ROOT / pdf_path
    output_dir = output_dir if output_dir.is_absolute() else PROJECT_ROOT / output_dir
    if not pdf_path.exists():
        raise FileNotFoundError(pdf_path)

    listings = normalize_listing_rows(extract_table_cells(pdf_path))
    entities = build_canonical_provider_entities(listings)
    support = build_provider_geo_support_features(entities, listings)
    forbidden = sorted(FORBIDDEN_PRICING_COLUMNS.intersection(support.columns))
    if forbidden:
        raise AssertionError(f"Provider support output contains pricing columns: {forbidden}")
    if not support["support_signal_only"].all():
        raise AssertionError("Provider support output contains a non-diagnostic row.")

    output_dir.mkdir(parents=True, exist_ok=True)
    _csv_ready(listings).to_csv(output_dir / "angi_listing_instances.csv", index=False)
    _csv_ready(entities).to_csv(output_dir / "angi_canonical_provider_entities.csv", index=False)
    _csv_ready(support).to_csv(output_dir / "angi_provider_geo_support.csv", index=False)

    flag_counts = Counter(
        flag
        for flags in listings["flags"]
        for flag in (flags if isinstance(flags, list) else _list_value(flags))
    )
    summary = {
        "source_file": pdf_path.name,
        "source_sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
        "listing_instance_count": int(len(listings)),
        "canonical_provider_count": int(len(entities)),
        "support_row_count": int(len(support)),
        "search_areas": sorted(listings["search_area"].dropna().unique().tolist()),
        "flag_counts": dict(sorted(flag_counts.items())),
        "pricing_columns_emitted": forbidden,
        "pricing_role": "provider_diagnostic_only",
        "support_signal_only": True,
    }
    (output_dir / "angi_provider_ingestion_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def _horizontal_groups(page: Any) -> dict[float, list[dict[str, Any]]]:
    groups: dict[float, list[dict[str, Any]]] = {}
    for line in page.lines:
        if abs(line["top"] - line["bottom"]) < 0.5:
            groups.setdefault(round(line["top"], 1), []).append(line)
    return {key: value for key, value in groups.items() if len(value) == TABLE_COLUMN_COUNT}


def _has_outer_vertical_edges(
    page: Any,
    top: float,
    bottom: float,
    boundaries: list[float],
) -> bool:
    edge_count = 0
    for boundary in (boundaries[0], boundaries[-1]):
        if any(
            abs(line["x0"] - line["x1"]) < 0.5
            and abs(line["x0"] - boundary) < 1.0
            and line["top"] <= top + 1.0
            and line["bottom"] >= bottom - 1.0
            for line in page.lines
        ):
            edge_count += 1
    return edge_count == 2


def _cell_text(
    words: list[dict[str, Any]],
    left: float,
    right: float,
    top: float,
    bottom: float,
) -> str:
    selected = [
        word
        for word in words
        if left <= (word["x0"] + word["x1"]) / 2 < right
        and top + 1 < (word["top"] + word["bottom"]) / 2 < bottom - 1
    ]
    lines: dict[float, list[dict[str, Any]]] = {}
    for word in selected:
        lines.setdefault(round(word["top"], 1), []).append(word)
    return " ".join(
        " ".join(word["text"] for word in sorted(line, key=lambda item: item["x0"]))
        for _, line in sorted(lines.items())
    ).strip()


def _optional(value: Any) -> str | None:
    text = str(value or "").strip()
    return None if not text or text.upper() == "NR" else text


def _list_value(value: Any) -> list[str]:
    return [part.strip() for part in re.split(r"[;|]", str(value or "")) if _optional(part)]


def _service_categories(value: str) -> list[str]:
    categories = _list_value(value)
    return categories or ["unknown"]


def _source_category(value: str) -> str:
    return (_service_categories(value)[0] or "unknown").lower()


def _address_city(address: str | None) -> str | None:
    if not address or "," not in address:
        return None
    return address.rsplit(",", 1)[-1].strip() or None


def _coordinates(value: Any) -> tuple[float | None, float | None]:
    text = _optional(value)
    if text is None:
        return None, None
    match = re.search(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)", text)
    return (float(match.group(1)), float(match.group(2))) if match else (None, None)


def _rating_and_reviews(value: Any) -> tuple[float | None, int | None]:
    text = str(value or "").strip()
    if "/" not in text:
        return None, None
    rating_text, review_text = (part.strip() for part in text.split("/", 1))
    rating = float(rating_text) if re.fullmatch(r"\d+(?:\.\d+)?", rating_text) else None
    review_numbers = [int(number.replace(",", "")) for number in re.findall(r"\d[\d,]*", review_text)]
    return rating, max(review_numbers) if review_numbers else None


def _csv_ready(frame: pd.DataFrame) -> pd.DataFrame:
    output = frame.copy()
    for column in output.columns:
        if output[column].map(lambda value: isinstance(value, list)).any():
            output[column] = output[column].map(
                lambda value: ";".join(str(item) for item in value) if isinstance(value, list) else value
            )
    return output


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    summary = run(args.input, args.output_dir)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
