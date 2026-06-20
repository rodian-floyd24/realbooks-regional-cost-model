"""Property Blueprint live calculator-model and saved-result adapter."""

from __future__ import annotations

import math
import re

from realbooks_cost_model.seed.external_ingestion.base import ExternalSeedAdapter
from realbooks_cost_model.seed.external_ingestion.models import RawEstimate


class PropertyBlueprintAdapter(ExternalSeedAdapter):
    """Parse scope-resolved Property Blueprint calculator result cards."""

    source_site = "Property Blueprint"
    default_url = "https://propertyblueprintco.com/pages/renovation-cost-calculator"
    container_class = "estimate-result"
    field_classes = {
        "scope-label": "raw_scope_label",
        "estimate-value": "raw_value",
        "estimate-unit": "raw_unit",
    }
    attribute_fields = {
        "data-geo-key": "geo_key",
        "data-geo-granularity": "geo_granularity",
        "data-category": "category_hint",
        "data-scope-tier": "scope_tier",
        "data-quality": "quality_tier",
        "data-room": "room_or_area",
        "data-component": "cost_component",
    }

    def parse(self, html: str, *, source_url: str) -> list[RawEstimate]:
        """Parse US calculator bases, scope multipliers, and line-item shares."""
        country_table = _object_block(html, "const C =")
        us = _object_block(country_table, "us:") if country_table else ""
        cal_table = _object_block(html, "const CAL =")
        us_cal = _object_block(cal_table, "us:") if cal_table else ""
        if not us or not us_cal:
            return super().parse(html, source_url=source_url)

        calibrations = {
            room: float(match.group(1)) if (match := re.search(rf"\b{room}:([\d.]+)", us_cal)) else 1.0
            for room in ("kitchen", "bathroom", "laundry")
        }
        records: list[RawEstimate] = []
        quality_by_scope = {"refresh": "basic", "mid": "mid-range", "high": "premium"}
        for room in ("kitchen", "bathroom", "laundry"):
            room_data = _object_block(us, f"{room}:")
            base_match = re.search(r"\bbase:([\d.]+)", room_data)
            scopes = _object_block(room_data, "scope:")
            cats = _array_block(room_data, "cats:")
            if base_match is None or not scopes:
                self.stats.drop(f"missing_{room}_calculator_data")
                continue
            base = float(base_match.group(1)) * calibrations[room]
            shares = [
                (_unescape(match.group(1)), float(match.group(2)))
                for match in re.finditer(r"\{n:'((?:\\.|[^'])+)',p:([\d.]+)\}", cats)
            ]
            for scope_key, scope_label, scope_multiplier in _scope_options(scopes):
                quality = quality_by_scope.get(scope_key, "unknown")
                total = _js_round(base * scope_multiplier, 500)
                records.append(
                    RawEstimate(
                        source_url=source_url,
                        raw_scope_label=f"{room.title()} — {scope_label}",
                        raw_value=str(total),
                        raw_unit="per job",
                        geo_key="US",
                        geo_granularity="national",
                        category_hint=room,
                        scope_tier="project",
                        quality_tier=quality,
                        room_or_area=room,
                        source_context=(
                            "Live US calculator model; source calibration and scope multiplier; "
                            "default 1.0 size/layout/site/context; self-managed midpoint."
                        ),
                    )
                )
                for item_label, share in shares:
                    records.append(
                        RawEstimate(
                            source_url=source_url,
                            raw_scope_label=item_label,
                            taxonomy_label=_taxonomy_label_for_item(item_label, room),
                            raw_value=str(_js_round(total * share, 100)),
                            raw_unit="per job",
                            geo_key="US",
                            geo_granularity="national",
                            category_hint=None,
                            scope_tier="line_item",
                            quality_tier=quality,
                            room_or_area=room,
                            source_context=(
                                "Live US calculator project midpoint multiplied by the "
                                f"source category share {share:g}; default 1.0 "
                                "size/layout/site/context."
                            ),
                        )
                    )
        if not records:
            return super().parse(html, source_url=source_url)
        self.stats.records_parsed += len(records)
        return records


def _object_block(text: str, marker: str) -> str:
    start = text.find(marker)
    if start < 0:
        return ""
    brace = text.find("{", start + len(marker))
    if brace < 0:
        return ""
    depth = 0
    quote: str | None = None
    escaped = False
    for index in range(brace, len(text)):
        char = text[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in {"'", '"'}:
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[brace + 1 : index]
    return ""


def _array_block(text: str, marker: str) -> str:
    start = text.find(marker)
    if start < 0:
        return ""
    left = text.find("[", start + len(marker))
    if left < 0:
        return ""
    depth = 0
    for index in range(left, len(text)):
        if text[index] == "[":
            depth += 1
        elif text[index] == "]":
            depth -= 1
            if depth == 0:
                return text[left + 1 : index]
    return ""


def _scope_options(scopes: str) -> list[tuple[str, str, float]]:
    return [
        (match.group(1), _unescape(match.group(2)), float(match.group(3)))
        for match in re.finditer(
            r"(\w+):\{l:'((?:\\.|[^'])+)'.*?\bm:([\d.]+)", scopes, flags=re.DOTALL
        )
    ]


def _unescape(value: str) -> str:
    return value.replace("\\'", "'")


def _js_round(value: float, increment: int) -> int:
    return int(math.floor(value / increment + 0.5) * increment)


def _taxonomy_label_for_item(item_label: str, room: str) -> str:
    """Supply crosswalk context without changing the verbatim source label."""
    normalized = item_label.lower()
    if "electrical" in normalized:
        return "electrical wiring"
    if "plumbing" in normalized:
        return "plumbing pipe repair"
    if "appliance" in normalized:
        return "dishwasher appliance installation"
    if "ventilation" in normalized:
        return "hvac ventilation"
    if "faucet" in normalized or "tapware" in normalized or "trough" in normalized:
        return f"{room} sink faucet fixture"
    if "shower" in normalized:
        return "shower installation"
    if "vanity" in normalized or "basin" in normalized:
        return "bathroom vanity sink"
    if "tiling" in normalized and room == "bathroom":
        return "bathroom shower tile surround"
    return item_label
