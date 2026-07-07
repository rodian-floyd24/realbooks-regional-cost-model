"""RealBooks regional rehab-cost model (auditable MVP).

This package estimates regional rehab/renovation costs from historical
transaction data using a transparent, credibility-weighted geographic fallback
hierarchy rather than a black-box model.

Canonical estimation entry point
--------------------------------
The canonical, auditable estimation path is
``realbooks_cost_model.pricing.resolve_price_for_location``. It resolves a single
service-category + ZIP query through the documented fallback order
(ZIP -> nearest credible ZIP -> zone -> county -> CBSA -> state ->
service-category baseline) and returns support counts, a credibility weight, a
confidence label, warnings, and a full ``fallback_trace``.

Other estimators in this package are supporting or legacy components:

- ``models``    : the K5 service-category baseline estimator and the public
                  ``PredictionResult`` schema.
- ``modeling``  : legacy grouped-median prototype kept for older demos/tests.
                  New code should not depend on it.

See ``docs/architecture/estimator_surface.md`` and ADR 0001 for the canonical-vs-legacy map.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

__version__ = "0.1.0"

__all__ = ["__version__", "resolve_price_for_location"]

if TYPE_CHECKING:  # pragma: no cover - typing only
    from realbooks_cost_model.pricing.geographic_pricing_resolution import (
        resolve_price_for_location,
    )


def __getattr__(name: str) -> Any:
    """Lazily expose the canonical entry point without forcing heavy imports.

    Importing the resolver pulls in pandas/sklearn/pydantic, so it is loaded on
    first access rather than at package import time.
    """
    if name == "resolve_price_for_location":
        from realbooks_cost_model.pricing.geographic_pricing_resolution import (
            resolve_price_for_location,
        )

        return resolve_price_for_location
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
