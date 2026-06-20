"""One-shot orchestration for explicitly enabled external-seed sources."""

from __future__ import annotations

import logging
from pathlib import Path

from realbooks_cost_model.seed.external_ingestion.base import ExternalSeedAdapter
from realbooks_cost_model.seed.external_ingestion.http import FetchSkipped
from realbooks_cost_model.seed.external_ingestion.cost_to_renovate import CostToRenovateAdapter
from realbooks_cost_model.seed.external_ingestion.house_remodel_cost import HouseRemodelCostAdapter
from realbooks_cost_model.seed.external_ingestion.models import ExternalSeedRecord
from realbooks_cost_model.seed.external_ingestion.property_blueprint import PropertyBlueprintAdapter
from realbooks_cost_model.seed.external_ingestion.storage import upsert_records


ADAPTERS: dict[str, type[ExternalSeedAdapter]] = {
    "property-blueprint": PropertyBlueprintAdapter,
    "house-remodel-cost": HouseRemodelCostAdapter,
    "cost-to-renovate": CostToRenovateAdapter,
}


def run_enabled_sources(
    enabled_sources: list[str],
    *,
    output_path: str | Path = "data/processed/external_seed_costs.csv",
    cache_dir: str | Path = ".cache/external_seed",
    source_urls: dict[str, str] | None = None,
    target_state: str | None = None,
) -> tuple[list[ExternalSeedRecord], int, int]:
    """Run only named sources and persist one idempotent combined output."""
    unknown = sorted(set(enabled_sources) - ADAPTERS.keys())
    if unknown:
        raise ValueError(f"unknown external seed sources: {', '.join(unknown)}")
    records: list[ExternalSeedRecord] = []
    for source in enabled_sources:
        adapter = ADAPTERS[source](cache_dir=cache_dir, target_state=target_state)
        try:
            records.extend(adapter.ingest((source_urls or {}).get(source)))
        except FetchSkipped as exc:
            logging.getLogger(__name__).warning(
                "external seed source skipped: source=%s reason=%s", source, exc
            )
    inserted, updated = upsert_records(output_path, records)
    logging.getLogger(__name__).info(
        "external seed ingestion complete: sources=%d records=%d inserted=%d updated=%d",
        len(enabled_sources),
        len(records),
        inserted,
        updated,
    )
    return records, inserted, updated
