from __future__ import annotations

from typing import Any


def resolve_geographic_price(*args: Any, **kwargs: Any) -> Any:
    """Deprecated compatibility stub for the removed legacy resolver.

    Use `realbooks_cost_model.pricing.geographic_pricing_resolution.resolve_price_for_location`
    with transaction-level inputs. The old support-table resolver was removed
    to keep one canonical, auditable geographic pricing-resolution path.
    """
    raise NotImplementedError(
        "resolve_geographic_price() has been removed. Use "
        "resolve_price_for_location(service_category, zip_code, transactions, geo_reference, ...) instead."
    )
