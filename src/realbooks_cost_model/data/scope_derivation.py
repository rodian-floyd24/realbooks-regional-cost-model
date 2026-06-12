"""Ingestion-only, low-confidence job-scope label derivation.

Privacy contract (reconciles derivation with the repo privacy rule):

- Raw free text (descriptions, notes) may be *read* here to emit non-private
  categorical/numeric scope labels. The raw text itself is **never** stored in
  the output, never exported, and never leaves the ingestion step.
- Every derived value is marked low-confidence (``derivation_confidence="low"``)
  so downstream consumers can distinguish derived labels from operator-entered
  scope fields.
- **Vendor-name-based inference is intentionally not implemented.** It risks
  encoding vendor identity into model features (a privacy/fairness concern)
  and requires explicit team sign-off first — see ADR 0004.

On the current K5 2023 data this layer is effectively inert: the cleaned
dataset redacts ``notes`` before export, so there is no description text to
derive from. The layer exists as forward-looking infrastructure validated on
fixtures, exactly as documented in ADR 0004.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, fields

import pandas as pd

DERIVATION_CONFIDENCE_LOW = "low"

_SQFT_PATTERN = re.compile(r"(\d{1,6}(?:\.\d+)?)\s*(?:sq\.?\s*ft|sqft|square\s+feet)", re.IGNORECASE)
_LINEAR_FT_PATTERN = re.compile(r"(\d{1,6}(?:\.\d+)?)\s*(?:lin\.?\s*ft|linear\s+feet|lf)\b", re.IGNORECASE)
_HOURS_PATTERN = re.compile(r"(\d{1,4}(?:\.\d+)?)\s*(?:hours?|hrs?)\b", re.IGNORECASE)
_UNITS_PATTERN = re.compile(r"(?:x\s*(\d{1,4})\b|(\d{1,4})\s*units?\b)", re.IGNORECASE)

_URGENCY_KEYWORDS = {
    "emergency": ("emergency", "emergencies", "after-hours", "after hours callout"),
    "urgent": ("urgent", "asap", "same day", "same-day", "rush"),
}
_REPAIR_OR_REPLACE_KEYWORDS = {
    "replace": ("replace", "replacement", "swap out", "new install of"),
    "install": ("install", "installation", "installed"),
    "repair": ("repair", "fix", "patch", "mend"),
}


@dataclass(frozen=True)
class DerivedScopeLabels:
    """Non-private scope labels derived from one description string.

    Field names match the optional job-scope schema fields
    (``docs/methodology/job_scope_fields.md``). ``None`` means
    "could not derive" — never a guess.
    """

    scope_unit: str | None = None
    scope_quantity: float | None = None
    urgency: str | None = None
    repair_or_replace: str | None = None
    derivation_confidence: str = DERIVATION_CONFIDENCE_LOW
    derived_fields: tuple[str, ...] = field(default=())

    def as_dict(self) -> dict[str, object]:
        return {f.name: getattr(self, f.name) for f in fields(self)}


def derive_scope_labels(description: object) -> DerivedScopeLabels:
    """Derive low-confidence scope labels from a free-text description.

    The input text is read transiently and is not included in the result.
    Returns an all-``None`` result (no crash) for missing/blank/redacted text.
    """
    if description is None or (not isinstance(description, str) and pd.isna(description)):
        return DerivedScopeLabels()
    text = str(description).strip()
    if not text or text.upper().startswith("[REDACTED"):
        return DerivedScopeLabels()
    lowered = text.lower()

    scope_unit: str | None = None
    scope_quantity: float | None = None
    for pattern, unit in (
        (_SQFT_PATTERN, "sqft"),
        (_LINEAR_FT_PATTERN, "linear_ft"),
        (_HOURS_PATTERN, "hour"),
    ):
        match = pattern.search(lowered)
        if match:
            scope_unit = unit
            scope_quantity = float(match.group(1))
            break
    if scope_unit is None:
        match = _UNITS_PATTERN.search(lowered)
        if match:
            scope_unit = "unit"
            scope_quantity = float(match.group(1) or match.group(2))

    urgency = next(
        (label for label, keywords in _URGENCY_KEYWORDS.items() if any(k in lowered for k in keywords)),
        None,
    )
    repair_or_replace = next(
        (label for label, keywords in _REPAIR_OR_REPLACE_KEYWORDS.items() if any(k in lowered for k in keywords)),
        None,
    )

    derived = tuple(
        name
        for name, value in (
            ("scope_unit", scope_unit),
            ("scope_quantity", scope_quantity),
            ("urgency", urgency),
            ("repair_or_replace", repair_or_replace),
        )
        if value is not None
    )
    return DerivedScopeLabels(
        scope_unit=scope_unit,
        scope_quantity=scope_quantity,
        urgency=urgency,
        repair_or_replace=repair_or_replace,
        derived_fields=derived,
    )


def derive_scope_columns(
    df: pd.DataFrame,
    text_column: str,
    *,
    overwrite: bool = False,
) -> pd.DataFrame:
    """Opt-in ingestion helper: derive scope columns from a text column.

    Existing operator-entered scope values win unless ``overwrite=True``.
    The text column is left untouched in the returned frame; callers that
    redact it afterwards (as the K5 pipeline does) keep the privacy contract.
    Adds ``scope_derivation_confidence`` only for rows where anything derived.
    """
    if text_column not in df.columns:
        return df.copy()
    out = df.copy()
    labels = out[text_column].map(derive_scope_labels)
    confidence: list[str | None] = []
    for column in ("scope_unit", "scope_quantity", "urgency", "repair_or_replace"):
        derived_values = labels.map(lambda lab, c=column: getattr(lab, c))
        if column in out.columns and not overwrite:
            existing = out[column]
            out[column] = existing.where(existing.notna(), derived_values)
        else:
            out[column] = derived_values
    for lab in labels:
        confidence.append(DERIVATION_CONFIDENCE_LOW if lab.derived_fields else None)
    out["scope_derivation_confidence"] = confidence
    return out


def derive_scope_labels_from_vendor(vendor_name: object) -> DerivedScopeLabels:
    """Vendor-name-based inference is gated pending explicit team sign-off.

    See ADR 0004: inferring scope/type from vendor names risks encoding vendor
    identity into features (privacy/fairness). Do not enable silently.
    """
    raise NotImplementedError(
        "Vendor-name-based scope inference requires explicit team sign-off "
        "(privacy/fairness review). See docs/adr/0004-job-scope-residualization.md."
    )
