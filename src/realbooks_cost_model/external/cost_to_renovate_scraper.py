"""Collect public Cost To Renovate project benchmark data into CSV.

The source page is treated as consumer cost-guide benchmark data, not observed
transaction truth. The parser intentionally records only public listing-page
fields and clear provenance flags.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen


DEFAULT_SOURCE_URL = "https://www.costtorenovate.com/projects/"
DEFAULT_OUTPUT_PATH = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "external"
    / "cost_to_renovate_projects.csv"
)

CSV_COLUMNS = [
    "source_name",
    "source_url",
    "collection_date",
    "project_name",
    "project_category",
    "project_subcategory",
    "description",
    "national_average_cost",
    "low_cost",
    "high_cost",
    "unit",
    "cost_basis",
    "state",
    "state_multiplier",
    "state_adjusted_cost",
    "zip_code",
    "geography_precision",
    "cost_role",
    "evidence_type",
    "confidence_level",
    "observed_or_benchmark",
    "eligible_for_training_truth",
    "eligible_for_geo_validation",
    "raw_payload",
]


@dataclass(frozen=True)
class ProjectCard:
    """A project card parsed from the Cost To Renovate listing page."""

    href: str
    category: str
    project_name: str
    average_cost_text: str
    range_text: str
    text_parts: tuple[str, ...]


class CostToRenovateProjectHTMLParser(HTMLParser):
    """Extract rendered project guide cards from Cost To Renovate HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cards: list[ProjectCard] = []
        self._anchor_href: str | None = None
        self._anchor_depth = 0
        self._anchor_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._anchor_href is not None:
            self._anchor_depth += 1
            return

        if tag != "a":
            return

        attr_map = dict(attrs)
        href = attr_map.get("href")
        if href is None or not _is_project_detail_href(href):
            return

        self._anchor_href = href
        self._anchor_depth = 1
        self._anchor_text = []

    def handle_endtag(self, tag: str) -> None:
        if self._anchor_href is None:
            return

        self._anchor_depth -= 1
        if tag == "a" or self._anchor_depth <= 0:
            self._store_current_anchor()
            self._anchor_href = None
            self._anchor_depth = 0
            self._anchor_text = []

    def handle_data(self, data: str) -> None:
        if self._anchor_href is None:
            return

        text = _normalize_text(data)
        if text:
            self._anchor_text.append(text)

    def _store_current_anchor(self) -> None:
        if self._anchor_href is None:
            return

        parts = _coalesce_money_tokens(self._anchor_text)
        if "avg. cost" not in [part.lower() for part in parts]:
            return

        try:
            avg_index = next(
                index for index, part in enumerate(parts) if part.lower() == "avg. cost"
            )
        except StopIteration:
            return

        if avg_index < 2 or avg_index + 1 >= len(parts):
            return

        category = parts[0]
        project_name = parts[1]
        average_cost_text = parts[avg_index - 1]
        range_text = parts[avg_index + 1]

        if not _parse_money(average_cost_text):
            return

        self.cards.append(
            ProjectCard(
                href=self._anchor_href,
                category=category,
                project_name=project_name,
                average_cost_text=average_cost_text,
                range_text=range_text,
                text_parts=tuple(parts),
            )
        )


def fetch_html(url: str = DEFAULT_SOURCE_URL, timeout_seconds: int = 30) -> str:
    """Fetch a public Cost To Renovate page and return its HTML."""
    request = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (compatible; RealBooks research benchmark collector)"
            )
        },
    )
    with urlopen(request, timeout=timeout_seconds) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def parse_project_cards(html: str) -> list[ProjectCard]:
    """Parse project guide cards from static HTML."""
    parser = CostToRenovateProjectHTMLParser()
    parser.feed(html)
    parser.close()

    deduped: dict[str, ProjectCard] = {}
    for card in parser.cards:
        deduped.setdefault(card.href, card)
    return list(deduped.values())


def build_rows(
    cards: Iterable[ProjectCard],
    *,
    source_url: str = DEFAULT_SOURCE_URL,
    collection_date: date | None = None,
    state: str | None = None,
    zip_code: str | None = None,
    limit: int | None = None,
) -> list[dict[str, object]]:
    """Convert parsed cards to CSV-ready rows with benchmark provenance."""
    collected_on = collection_date or date.today()
    normalized_state = _normalize_optional_text(state)
    if normalized_state is not None:
        normalized_state = normalized_state.upper()
    normalized_zip = _normalize_optional_zip(zip_code)
    geography_precision = _geography_precision(normalized_state, normalized_zip)

    rows: list[dict[str, object]] = []
    for card in cards:
        if limit is not None and len(rows) >= limit:
            break

        project_url = urljoin(source_url, card.href)
        category_slug, project_slug = _project_slugs(card.href)
        low_cost, high_cost = _parse_cost_range(card.range_text)
        raw_payload = {
            "project_url": project_url,
            "href": card.href,
            "category_slug": category_slug,
            "project_slug": project_slug,
            "average_cost_text": card.average_cost_text,
            "range_text": card.range_text,
            "visible_text_parts": list(card.text_parts),
        }

        row = {column: "" for column in CSV_COLUMNS}
        row.update(
            {
                "source_name": "Cost To Renovate",
                "source_url": source_url,
                "collection_date": collected_on.isoformat(),
                "project_name": card.project_name,
                "project_category": card.category,
                "national_average_cost": _parse_money(card.average_cost_text),
                "low_cost": low_cost,
                "high_cost": high_cost,
                "cost_basis": "avg. cost",
                "state": normalized_state or "",
                "zip_code": normalized_zip or "",
                "geography_precision": geography_precision,
                "cost_role": "benchmark",
                "evidence_type": "consumer_cost_guide",
                "confidence_level": "low",
                "observed_or_benchmark": "benchmark",
                "eligible_for_training_truth": "false",
                "eligible_for_geo_validation": "false",
                "raw_payload": json.dumps(raw_payload, sort_keys=True),
            }
        )
        rows.append(row)

    return rows


def collect_projects(
    *,
    url: str = DEFAULT_SOURCE_URL,
    collection_date: date | None = None,
    state: str | None = None,
    zip_code: str | None = None,
    limit: int | None = None,
) -> list[dict[str, object]]:
    """Fetch, parse, and normalize Cost To Renovate project benchmark rows."""
    html = fetch_html(url)
    cards = parse_project_cards(html)
    return build_rows(
        cards,
        source_url=url,
        collection_date=collection_date,
        state=state,
        zip_code=zip_code,
        limit=limit,
    )


def write_csv(
    rows: Iterable[dict[str, object]],
    output_path: str | Path = DEFAULT_OUTPUT_PATH,
    *,
    overwrite: bool = False,
) -> Path:
    """Write rows to CSV, creating parent directories as needed."""
    path = Path(output_path)
    if path.exists() and not overwrite:
        raise FileExistsError(f"{path} already exists. Pass --overwrite to replace it.")

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in CSV_COLUMNS})

    return path


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point for collecting Cost To Renovate projects."""
    parser = argparse.ArgumentParser(
        description="Collect Cost To Renovate public project benchmark data to CSV."
    )
    parser.add_argument("--url", default=DEFAULT_SOURCE_URL)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH))
    parser.add_argument("--zip", dest="zip_code", default=None)
    parser.add_argument("--state", default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)

    rows = collect_projects(
        url=args.url,
        state=args.state,
        zip_code=args.zip_code,
        limit=args.limit,
    )
    output_path = write_csv(rows, args.output, overwrite=args.overwrite)
    print(f"Wrote {len(rows)} rows to {output_path}")
    return 0


def _is_project_detail_href(href: str) -> bool:
    path = urlparse(href).path
    parts = [part for part in path.split("/") if part]
    return len(parts) == 3 and parts[0] == "projects"


def _project_slugs(href: str) -> tuple[str, str]:
    parts = [part for part in urlparse(href).path.split("/") if part]
    if len(parts) != 3:
        return "", ""
    return parts[1], parts[2]


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None


def _normalize_optional_zip(value: str | None) -> str | None:
    text = _normalize_optional_text(value)
    if text is None:
        return None
    return text.zfill(5) if text.isdigit() and len(text) < 5 else text


def _geography_precision(state: str | None, zip_code: str | None) -> str:
    if zip_code:
        return "zip_input_only_not_zip_priced"
    if state:
        return "state_input_only_not_state_priced"
    return "national"


def _coalesce_money_tokens(values: Iterable[str]) -> list[str]:
    parts: list[str] = []
    for value in values:
        if value == "$" and parts:
            parts[-1] = f"{parts[-1]}$"
            continue
        if parts and parts[-1].endswith("$"):
            parts[-1] = f"{parts[-1]}{value}"
            continue
        parts.append(value)
    return [part.replace("$$", "$") for part in parts]


def _parse_money(value: str) -> int | float | None:
    text = value.strip().lower().replace(",", "")
    match = re.search(r"\$?\s*([0-9]+(?:\.[0-9]+)?)\s*([kmb])?", text)
    if not match:
        return None

    amount = float(match.group(1))
    suffix = match.group(2)
    if suffix == "k":
        amount *= 1_000
    elif suffix == "m":
        amount *= 1_000_000
    elif suffix == "b":
        amount *= 1_000_000_000

    return int(amount) if amount.is_integer() else amount


def _parse_cost_range(value: str) -> tuple[int | float | None, int | float | None]:
    parts = re.split(r"\s*(?:-|–|—|to)\s*", value, maxsplit=1, flags=re.IGNORECASE)
    if len(parts) == 1:
        amount = _parse_money(parts[0])
        return amount, amount
    return _parse_money(parts[0]), _parse_money(parts[1])


if __name__ == "__main__":
    raise SystemExit(main())
