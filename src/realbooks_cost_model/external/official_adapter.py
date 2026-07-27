"""Offline-first contract for official external feature adapters.

Live adapters may retrieve only legally accessible official releases, must
preserve the raw snapshot checksum and terms note, and must normalize records
into the bitemporal research contract. Network failure is a recorded blocked
result, never a fabricated successful pull.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from realbooks_cost_model.external.bitemporal import (
    BitemporalExternalFeature,
    ExternalFeatureStore,
)


class SourcePullResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_id: str
    status: str = Field(pattern=r"^(SUCCESS|BLOCKED|FAILED)$")
    observations: tuple[BitemporalExternalFeature, ...] = ()
    message: str
    raw_snapshot_checksum: str | None = None


class OfficialExternalAdapter(Protocol):
    """Contract implemented by future BLS/Census/HUD/FEMA adapters."""

    source_id: str
    source_homepage: str
    license_or_terms_note: str

    def pull(self) -> SourcePullResult:
        """Return normalized observations or an honest blocked/failed result."""


def load_official_feature_fixture(path: str | Path) -> ExternalFeatureStore:
    """Load a compact, non-sensitive recorded fixture without network access."""

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("external feature fixture must be a JSON array")
    return ExternalFeatureStore(
        observations=tuple(
            BitemporalExternalFeature.model_validate(item) for item in payload
        )
    )
