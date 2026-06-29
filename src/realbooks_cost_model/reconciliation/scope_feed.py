"""Surface reconciled line-item scope to the scope residualizer.

ADR 0004's scope residualizer reduces to the service-category median on cleaned K5
because that data carries no numeric scope fields — an honest no-op. The
reconciliation/promotion layer recovers per-line ``quantity`` from receipts; this
maps it to the ``scope_quantity`` proxy the residualizer consumes
(``evaluation.scope_residualization.NUMERIC_SCOPE_PROXY_COLUMNS``), so the scope
baseline becomes scope-adjusted exactly when reconciled scope data is present and
stays a no-op when it is not. This is the wire that lets reconciliation feed the
scope-primary model the ADR prioritizes.
"""
from __future__ import annotations

import pandas as pd

SCOPE_QUANTITY_COLUMN = "scope_quantity"


def to_scope_frame(canonical: pd.DataFrame, *, quantity_column: str = "quantity") -> pd.DataFrame:
    """Add a numeric ``scope_quantity`` proxy from the reconciled line-item quantity.

    Where the reconciled rows carry no quantity (today's triage), the proxy is
    all-null and the residualizer's no-op guarantee holds.
    """
    out = canonical.copy()
    if quantity_column in out.columns:
        out[SCOPE_QUANTITY_COLUMN] = pd.to_numeric(out[quantity_column], errors="coerce")
    else:
        out[SCOPE_QUANTITY_COLUMN] = pd.Series([pd.NA] * len(out), dtype="Float64")
    return out
