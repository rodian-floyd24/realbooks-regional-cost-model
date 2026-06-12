"""Provider adapter contract.

Every adapter is a real, working client for a documented public endpoint —
optional at runtime. ``is_configured()`` is ``True`` for keyless free
providers and checks required environment variables for paid ones.
``enrich()`` never raises on timeout/error/empty match: it returns a partial
``ProviderResult`` with warnings so the MVP path keeps working untouched.
"""

from __future__ import annotations

import math
import os
from abc import ABC, abstractmethod

from realbooks_cost_model.geo.schemas import LocationQuery, ProviderResult


class GeoProvider(ABC):
    """Base class for optional location/context enrichment providers."""

    name: str = "base"
    #: Environment variables required before the provider may be used.
    required_env_vars: tuple[str, ...] = ()

    def is_configured(self) -> bool:
        return all(os.environ.get(var) for var in self.required_env_vars)

    @abstractmethod
    def enrich(self, query: LocationQuery) -> ProviderResult:
        """Normalize one location query into internal schema blocks."""

    # -- shared helpers -----------------------------------------------------
    def unavailable(self, reason: str) -> ProviderResult:
        return ProviderResult(provider=self.name, ok=False, warnings=[f"{self.name}: {reason}"])

    def not_configured(self) -> ProviderResult:
        missing = [var for var in self.required_env_vars if not os.environ.get(var)]
        return self.unavailable(
            f"not configured (missing env: {', '.join(missing) or 'unknown'}); skipped"
        )


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in statute miles."""
    radius_miles = 3958.7613
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius_miles * math.asin(math.sqrt(a))
