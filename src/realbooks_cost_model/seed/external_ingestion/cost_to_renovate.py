"""Cost To Renovate live Next.js payload and saved-result adapter."""

from __future__ import annotations

import json
import re
from urllib.parse import urljoin

from realbooks_cost_model.seed.external_ingestion.base import ExternalSeedAdapter
from realbooks_cost_model.seed.external_ingestion.models import RawEstimate


class CostToRenovateAdapter(ExternalSeedAdapter):
    """Parse project cards without asserting ZIP signal absent in the page."""

    source_site = "Cost To Renovate"
    default_url = "https://www.costtorenovate.com/cost-by-zip/"
    container_class = "project-card"
    field_classes = {
        "project-title": "raw_scope_label",
        "average-cost": "raw_value",
        "cost-unit": "raw_unit",
    }
    attribute_fields = {
        "data-geo": "geo_key",
        "data-geo-level": "geo_granularity",
        "data-category": "category_hint",
        "data-scope-tier": "scope_tier",
        "data-quality-tier": "quality_tier",
        "data-room-area": "room_or_area",
        "data-component": "cost_component",
    }

    def parse(self, html: str, *, source_url: str) -> list[RawEstimate]:
        """Parse the server-rendered project list and state multiplier table."""
        payload = _next_payload(html)
        match = re.search(
            r'"projects":(\[.*?\]),"regionalMultipliers":(\{.*?\})',
            payload,
            flags=re.DOTALL,
        )
        if match is None:
            return super().parse(html, source_url=source_url)
        try:
            projects = json.loads(match.group(1))
            multipliers = json.loads(match.group(2))
        except json.JSONDecodeError:
            return super().parse(html, source_url=source_url)

        state = self.target_state
        multiplier = float(multipliers.get(state, 1.0)) if state else 1.0
        geo_key = state or "US"
        geo_granularity = "state" if state else "national"
        records: list[RawEstimate] = []
        for project in projects:
            title = str(project.get("title") or "").strip()
            category = str(project.get("category") or "").strip()
            slug = str(project.get("slug") or "").strip()
            average = project.get("nationalAverage")
            if not title or not category or not slug or not isinstance(average, (int, float)):
                self.stats.drop("missing_live_project_field")
                continue
            records.append(
                RawEstimate(
                    source_url=urljoin(source_url, f"/projects/{category}/{slug}/"),
                    raw_scope_label=title,
                    raw_value=str(round(float(average) * multiplier, 2)),
                    raw_unit="per job",
                    geo_key=geo_key,
                    geo_granularity=geo_granularity,
                    category_hint=category.replace("-", " "),
                    scope_tier="project",
                    room_or_area=_room_tag(category),
                    source_context=(
                        f"Live nationalAverage multiplied by source state factor "
                        f"{multiplier:g} for {state}."
                        if state
                        else "Live nationalAverage; no geographic multiplier applied."
                    ),
                )
            )
        self.stats.records_parsed += len(records)
        return records


def _next_payload(html: str) -> str:
    chunks: list[str] = []
    for raw in re.findall(
        r"self\.__next_f\.push\((\[.*?\])\)</script>", html, flags=re.DOTALL
    ):
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if len(value) > 1 and isinstance(value[1], str):
            chunks.append(value[1])
    return "".join(chunks)


def _room_tag(category: str) -> str | None:
    normalized = category.replace("-", "_")
    if normalized in {"kitchen", "bathroom", "basement", "outdoor_living"}:
        return normalized.replace("_living", "")
    return None
