"""House Remodel Cost live embedded-range and saved-result adapter."""

from __future__ import annotations

import re

from realbooks_cost_model.seed.external_ingestion.base import ExternalSeedAdapter
from realbooks_cost_model.seed.external_ingestion.models import RawEstimate


_LIVE_PROJECTS: dict[str, tuple[str, str, str | None]] = {
    "bath": ("Bathroom remodel — 60 sq ft", "Bathroom", "bathroom"),
    "kitchen": ("Kitchen remodel — 200 sq ft", "Kitchen", "kitchen"),
    "cabinets": ("Kitchen cabinets — 10 by 12 ft", "Kitchen", "kitchen"),
    "paint": ("Interior painting — 1,600 sq ft", "Painting & Walls", None),
    "roofing": ("Roof replacement — 1,600 sq ft", "Exterior", None),
    "siding": ("Siding replacement — 1,900 sq ft", "Exterior", None),
    "flooring": ("Flooring installation", "Flooring", None),
    "gutters": ("Gutter installation — 100 linear ft", "Exterior", None),
    "granite": ("Granite countertop — 60 sq ft", "Kitchen", "kitchen"),
    "quartz": ("Quartz countertop — 60 sq ft", "Kitchen", "kitchen"),
    "corian": ("Corian countertop — 60 sq ft", "Kitchen", "kitchen"),
}


class HouseRemodelCostAdapter(ExternalSeedAdapter):
    """Parse project-cost rows while preserving their native geography."""

    source_site = "House Remodel Cost"
    default_url = "https://www.remodelingcalculator.org/grid/"
    container_class = "project-cost"
    field_classes = {
        "project-name": "raw_scope_label",
        "project-price": "raw_value",
        "price-unit": "raw_unit",
    }
    attribute_fields = {
        "data-location": "geo_key",
        "data-location-type": "geo_granularity",
        "data-project-category": "category_hint",
        "data-scope-resolution": "scope_tier",
        "data-finish": "quality_tier",
        "data-area": "room_or_area",
        "data-cost-component": "cost_component",
    }

    def parse(self, html: str, *, source_url: str) -> list[RawEstimate]:
        """Parse documented project ranges embedded in the live calculator JS."""
        records: list[RawEstimate] = []
        seen: set[str] = set()
        pattern = re.compile(
            r"if\s*\(p\s*==\s*['\"]([^'\"]+)['\"]\)\s*"
            r"\{\s*Spend\s*=\s*['\"]([^'\"]+)['\"]",
            flags=re.IGNORECASE,
        )
        for key, spend in pattern.findall(html):
            if key not in _LIVE_PROJECTS or key in seen:
                continue
            seen.add(key)
            label, category, room = _LIVE_PROJECTS[key]
            records.append(
                RawEstimate(
                    source_url=source_url,
                    raw_scope_label=label,
                    raw_value=spend,
                    raw_unit="per job",
                    geo_key="US",
                    geo_granularity="national",
                    category_hint=category,
                    scope_tier="project",
                    room_or_area=room,
                    source_context="Midpoint of the published live national project range.",
                )
            )
        if not records:
            return super().parse(html, source_url=source_url)
        self.stats.records_parsed += len(records)
        return records
