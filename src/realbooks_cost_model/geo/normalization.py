"""Canonical normalization for diagnostic geographic identities.

Geography is not a production pricing feature.  These helpers exist so the
research and validation layers do not mistake formatting aliases for distinct
markets.  ZIP codes remain strings and provenance columns remain untouched.
"""

from __future__ import annotations

import re
from typing import Any

import pandas as pd


_FL_SUFFIX = re.compile(r"\s*,?\s+FL(?:ORIDA)?\s*$", flags=re.IGNORECASE)
_SPACE = re.compile(r"\s+")


def normalize_geo_name(value: Any) -> str | None:
    """Return a whitespace-normalized geographic label or ``None``."""

    if value is None or pd.isna(value):
        return None
    text = _SPACE.sub(" ", str(value).strip())
    if not text or text.lower() in {"nan", "none", "null", "unknown"}:
        return None
    return text


def normalize_florida_metro(value: Any) -> str | None:
    """Collapse equivalent Florida metro labels to one stable identity.

    The source exports contain both ``"Punta Gorda"`` and
    ``"Punta Gorda, FL"``.  Treating those strings as separate held-out metros
    creates a source-cohort split, not a geographic split.
    """

    text = normalize_geo_name(value)
    if text is None:
        return None
    return _SPACE.sub(" ", _FL_SUFFIX.sub("", text).strip()) or None


def normalize_state(value: Any) -> str | None:
    """Return an uppercase two-letter state value when one is present."""

    text = normalize_geo_name(value)
    if text is None:
        return None
    upper = text.upper()
    if upper == "FLORIDA":
        return "FL"
    return upper
