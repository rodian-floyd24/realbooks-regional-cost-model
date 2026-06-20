"""Shared fetch -> parse -> normalize -> validate adapter contract."""

from __future__ import annotations

import json
import logging
import re
from abc import ABC
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

from pydantic import ValidationError

from realbooks_cost_model.seed.external_ingestion import http
from realbooks_cost_model.seed.external_ingestion.models import (
    ExternalSeedRecord,
    RawEstimate,
    stable_record_hash,
)


LOGGER = logging.getLogger(__name__)


@dataclass
class SiteStats:
    """Structured per-site ingestion counters."""

    pages_fetched: int = 0
    pages_from_cache: int = 0
    records_parsed: int = 0
    records_dropped: int = 0
    dropped_reasons: dict[str, int] = field(default_factory=dict)

    def drop(self, reason: str) -> None:
        self.records_dropped += 1
        self.dropped_reasons[reason] = self.dropped_reasons.get(reason, 0) + 1


class ClassRecordParser(HTMLParser):
    """Extract repeated record containers and isolated child text fields."""

    def __init__(
        self,
        *,
        container_class: str,
        field_classes: dict[str, str],
        attribute_fields: dict[str, str],
    ) -> None:
        super().__init__(convert_charrefs=True)
        self.container_class = container_class
        self.field_classes = field_classes
        self.attribute_fields = attribute_fields
        self.records: list[dict[str, str]] = []
        self._depth = 0
        self._current: dict[str, str] | None = None
        self._field_stack: list[str | None] = []
        self._chunks: dict[str, list[str]] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {key: value or "" for key, value in attrs}
        classes = set(attr_map.get("class", "").split())
        if self._current is None and self.container_class in classes:
            self._current = {
                target: attr_map[source]
                for source, target in self.attribute_fields.items()
                if attr_map.get(source)
            }
            self._chunks = {}
            self._depth = 1
            self._field_stack = [None]
            return
        if self._current is None:
            return
        self._depth += 1
        field_name = next(
            (target for css_class, target in self.field_classes.items() if css_class in classes),
            None,
        )
        self._field_stack.append(field_name)

    def handle_data(self, data: str) -> None:
        if self._current is None or not self._field_stack:
            return
        field_name = self._field_stack[-1]
        text = " ".join(data.split())
        if field_name and text:
            self._chunks.setdefault(field_name, []).append(text)

    def handle_endtag(self, tag: str) -> None:
        if self._current is None:
            return
        if self._field_stack:
            self._field_stack.pop()
        self._depth -= 1
        if self._depth > 0:
            return
        for key, chunks in self._chunks.items():
            self._current[key] = " ".join(chunks)
        self.records.append(self._current)
        self._current = None
        self._chunks = {}
        self._field_stack = []


class ExternalSeedAdapter(ABC):
    """Base class implementing the shared external-seed lifecycle."""

    source_site: str
    default_url: str
    container_class: str
    field_classes: dict[str, str]
    attribute_fields: dict[str, str]

    def __init__(
        self,
        *,
        cache_dir: str | Path = ".cache/external_seed",
        target_state: str | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.target_state = target_state.strip().upper() if target_state else None
        self.stats = SiteStats()

    def fetch(self, url: str | None = None) -> tuple[str, datetime, str]:
        """Fetch one page after checking robots and applying its crawl delay."""
        target = url or self.default_url
        allowed, crawl_delay = http.robots_policy(
            target, cache_dir=self.cache_dir / self.slug, rate_key=self.slug
        )
        if not allowed:
            raise http.FetchSkipped(f"robots.txt disallows {target}")
        result = http.fetch_text(
            target,
            cache_dir=self.cache_dir / self.slug,
            rate_key=self.slug,
            min_interval_seconds=crawl_delay,
        )
        self.stats.pages_fetched += 0 if result.from_cache else 1
        self.stats.pages_from_cache += 1 if result.from_cache else 0
        return result.text, result.retrieved_at, target

    @property
    def slug(self) -> str:
        return re.sub(r"[^a-z0-9]+", "_", self.source_site.lower()).strip("_")

    def parse(self, html: str, *, source_url: str) -> list[RawEstimate]:
        """Parse site-specific record containers, dropping malformed rows."""
        parser = ClassRecordParser(
            container_class=self.container_class,
            field_classes=self.field_classes,
            attribute_fields=self.attribute_fields,
        )
        parser.feed(html)
        parser.close()
        estimates: list[RawEstimate] = []
        for index, fields in enumerate(parser.records):
            fields["source_url"] = source_url
            try:
                estimates.append(RawEstimate.model_validate(fields))
            except ValidationError as exc:
                self.stats.drop("parse_validation")
                LOGGER.warning(
                    json.dumps(
                        {
                            "event": "external_seed_parse_failure",
                            "site": self.source_site,
                            "record_index": index,
                            "reason": "parse_validation",
                            "errors": exc.errors(include_url=False),
                        },
                        default=str,
                        sort_keys=True,
                    )
                )
        self.stats.records_parsed += len(estimates)
        return estimates

    def normalize(self, raw: RawEstimate, *, retrieved_at: datetime) -> ExternalSeedRecord:
        """Map units, scope, geography, and taxonomy into the shared schema."""
        # Deferred so fetch/parse-only diagnostics do not import pandas through
        # the broader taxonomy package.
        from realbooks_cost_model.taxonomy.rehab_taxonomy import map_project_to_category

        # Remove an explicit finish qualifier before taxonomy mapping.  The raw
        # label remains unchanged for lineage; this prevents terms such as
        # "mid-range" from falsely matching the appliance keyword "range".
        taxonomy_label = raw.taxonomy_label or _taxonomy_label(
            raw.raw_scope_label, raw.quality_tier
        )
        mapping = map_project_to_category(taxonomy_label, raw.category_hint)
        geo_granularity = _normalize_geo_granularity(raw.geo_granularity)
        geo_key = str(raw.geo_key).strip()
        scope_tier = _normalize_scope_tier(raw.scope_tier)
        unit = _normalize_unit(raw.raw_unit, raw.raw_value)
        value = _parse_money(raw.raw_value)
        quality = _normalize_quality(raw.quality_tier)
        room = _normalize_optional_label(raw.room_or_area)
        component = _normalize_component(raw.cost_component)
        taxonomy_node = mapping.controlled_subcategory or mapping.controlled_category
        identity = {
            "source_site": self.source_site,
            "source_url": raw.source_url,
            "geo_key": geo_key,
            "geo_granularity": geo_granularity,
            "raw_scope_label": raw.raw_scope_label,
            "quality_tier": quality,
            "room_or_area": room,
            "cost_component": component,
        }
        return ExternalSeedRecord(
            source_site=self.source_site,
            source_url=raw.source_url,
            retrieved_at=retrieved_at,
            geo_key=geo_key,
            geo_granularity=geo_granularity,
            taxonomy_node=taxonomy_node,
            taxonomy_category=mapping.controlled_category,
            scope_tier=scope_tier,
            value=value,
            unit=unit,
            raw_scope_label=raw.raw_scope_label,
            record_hash=stable_record_hash(identity),
            source_context=raw.source_context,
            quality_tier=quality,
            room_or_area=room,
            cost_component=component,
            low_scope_resolution=scope_tier == "regional_headline",
            mapping_confidence=mapping.mapping_confidence,
            mapping_method=mapping.mapping_method,
            manual_review_required=mapping.manual_review_required,
        )

    def validate(
        self, raw_records: list[RawEstimate], *, retrieved_at: datetime
    ) -> list[ExternalSeedRecord]:
        """Normalize records independently so one bad field cannot end a run."""
        valid: list[ExternalSeedRecord] = []
        for raw in raw_records:
            try:
                valid.append(self.normalize(raw, retrieved_at=retrieved_at))
            except (ValueError, ValidationError) as exc:
                self.stats.drop(type(exc).__name__)
                LOGGER.warning(
                    json.dumps(
                        {
                            "event": "external_seed_normalize_failure",
                            "site": self.source_site,
                            "raw_scope_label": raw.raw_scope_label,
                            "reason": str(exc),
                        },
                        default=str,
                        sort_keys=True,
                    )
                )
        return valid

    def ingest(self, url: str | None = None) -> list[ExternalSeedRecord]:
        """Run the complete fetch -> parse -> normalize -> validate lifecycle."""
        html, retrieved_at, source_url = self.fetch(url)
        records = self.validate(
            self.parse(html, source_url=source_url), retrieved_at=retrieved_at
        )
        LOGGER.info(
            json.dumps(
                {"event": "external_seed_site_summary", "site": self.source_site, **self.stats.__dict__},
                sort_keys=True,
            )
        )
        return records


def _parse_money(value: str) -> float:
    if re.match(r"^\s*-", value.replace("$", "")):
        raise ValueError("negative cost is invalid")
    matches = re.findall(r"\d[\d,]*(?:\.\d+)?", value)
    if not matches:
        raise ValueError(f"no numeric cost in {value!r}")
    numbers = [float(match.replace(",", "")) for match in matches]
    return sum(numbers) / len(numbers) if len(numbers) == 2 and "-" in value else numbers[0]


def _normalize_unit(raw_unit: str | None, raw_value: str) -> str:
    text = f"{raw_unit or ''} {raw_value}".lower().replace("square feet", "sqft").replace("sq ft", "sqft")
    if "sqft" in text or "/sf" in text:
        return "sqft"
    if "linear" in text or "lin ft" in text:
        return "linear_ft"
    if "hour" in text or "/hr" in text:
        return "hour"
    if "fixture" in text or "each" in text:
        return "each"
    if "room" in text:
        return "room"
    if "day" in text:
        return "day"
    if "unit" in text:
        return "unit"
    return "job"


def _normalize_geo_granularity(value: str) -> str:
    text = value.strip().lower().replace("zip_code", "zip")
    aliases = {"region": "regional", "country": "national"}
    text = aliases.get(text, text)
    if text not in {"zip", "city", "metro", "state", "regional", "national"}:
        raise ValueError(f"unsupported geo_granularity {value!r}")
    return text


def _normalize_scope_tier(value: str) -> str:
    text = value.strip().lower()
    aliases = {
        "line-item": "line_item",
        "aggregate": "regional_headline",
        "headline": "regional_headline",
    }
    text = aliases.get(text, text)
    if text not in {"line_item", "project", "regional_headline"}:
        raise ValueError(f"unsupported scope_tier {value!r}")
    return text


def _normalize_quality(value: str | None) -> str:
    text = (value or "unknown").strip().lower()
    if any(token in text for token in ("budget", "basic", "economy", "low")):
        return "basic"
    if any(token in text for token in ("mid", "standard", "moderate")):
        return "standard"
    if any(token in text for token in ("high", "premium", "luxury", "upscale")):
        return "premium"
    return "unknown"


def _normalize_component(value: str) -> str:
    text = value.strip().lower()
    return text if text in {"total", "labor", "material"} else "total"


def _normalize_optional_label(value: str | None) -> str | None:
    if value is None:
        return None
    text = " ".join(value.strip().lower().split())
    return text or None


def _taxonomy_label(raw_scope_label: str, quality_tier: str | None) -> str:
    label = raw_scope_label
    candidates = [quality_tier] if quality_tier else []
    candidates.extend(
        ["mid-range", "mid range", "budget", "basic", "standard", "premium", "high-end", "high end", "luxury"]
    )
    for candidate in candidates:
        if candidate:
            label = re.sub(re.escape(candidate), "", label, flags=re.IGNORECASE)
    return re.sub(r"\s*[—–-]\s*$", "", label).strip()
