"""Source-role classification, geo-precision audit, and eligibility filters.

This module is the **boundary guard** for external-seed priors. It exists so
that — *before* any consumer is wired into the resolver — the rules are
enforced in code:

  * Cost To Renovate workbook/listing values are state-multiplier-derived
    (``state_adjusted``) or ``national``; a ZIP that is only a lookup input is
    ``state_adjusted_from_zip_input`` — never ``zip_observed``/``zip_validated``.
  * PropertyBlueprint is a **national scope-structure prior**
    (``cost_role = scope_structure_prior``), not a geographic observation.
  * No external-seed prior may enter geographic-coefficient fitting, ZIP-level
    validation, or transaction-truth training.
  * Derived ZIP expansion must not inflate the effective geographic sample.

Today there is **no** consumer of these rows in ``pricing``/``evaluation``/
``data``/``models`` (verified). These helpers are the gate any future consumer
must route through, plus the validation that fails loudly on fake ZIP precision.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable, Mapping

# -- geography precision vocabulary (provenance classification) ---------------
PRECISION_NATIONAL = "national"
PRECISION_STATE_ADJUSTED = "state_adjusted"
PRECISION_STATE_ADJUSTED_FROM_ZIP = "state_adjusted_from_zip_input"
PRECISION_CITY = "city"
PRECISION_METRO = "metro"
PRECISION_REGIONAL = "regional"
PRECISION_ZIP_OBSERVED = "zip_observed"  # only real observations may earn this
PRECISION_UNKNOWN = "unknown"

#: Precisions that carry NO independent sub-state geographic signal.
GEO_FLAT_PRECISIONS = frozenset(
    {
        PRECISION_NATIONAL,
        PRECISION_STATE_ADJUSTED,
        PRECISION_STATE_ADJUSTED_FROM_ZIP,
        PRECISION_REGIONAL,
        PRECISION_UNKNOWN,
    }
)

# -- cost roles ---------------------------------------------------------------
COST_ROLE_SCOPE_STRUCTURE_PRIOR = "scope_structure_prior"  # PropertyBlueprint
COST_ROLE_BENCHMARK_PRIOR = "benchmark_prior"             # CtR / House Remodel Cost

PROPERTY_BLUEPRINT_SITE = "Property Blueprint"

#: Phrases in ``source_context`` that mark a value as state-multiplier-derived.
_STATE_DERIVED_MARKERS = (
    "state factor",
    "state multiplier",
    "state-adjusted",
    "state adjusted",
    "regional multiplier",
    "multiplied by source state",
)


def _get(row: Any, key: str, default: Any = "") -> Any:
    if isinstance(row, Mapping):
        return row.get(key, default)
    return getattr(row, key, default)


def classify_geography_precision(row: Any) -> str:
    """Classify a row's true geographic precision from its provenance.

    Crucially, a ``zip`` granularity whose value is state-multiplier-derived is
    reclassified to ``state_adjusted_from_zip_input`` — the ZIP was only a
    lookup key, not an observation. External-seed priors can therefore never be
    silently treated as ZIP observations.
    """
    granularity = str(_get(row, "geo_granularity", "")).strip().lower()
    context = str(_get(row, "source_context", "") or "").lower()
    state_derived = any(marker in context for marker in _STATE_DERIVED_MARKERS)

    if granularity == "national":
        return PRECISION_NATIONAL
    if granularity == "state":
        return PRECISION_STATE_ADJUSTED
    if granularity in {"city"}:
        return PRECISION_CITY
    if granularity in {"metro"}:
        return PRECISION_METRO
    if granularity in {"regional", "region"}:
        return PRECISION_REGIONAL
    if granularity in {"zip", "zip_code", "zipcode"}:
        # A ZIP-keyed external-seed row is only a real observation if the value
        # was NOT derived from a state/regional multiplier.
        if state_derived:
            return PRECISION_STATE_ADJUSTED_FROM_ZIP
        return PRECISION_ZIP_OBSERVED
    return PRECISION_UNKNOWN


def is_external_seed_prior(row: Any) -> bool:
    """True for any external-seed prior row (never an observed transaction)."""
    return str(_get(row, "evidence_role", "")) == "external_seed_prior" or bool(
        _get(row, "source_site", "")
    )


def is_fake_zip_precision(row: Any) -> bool:
    """True if a row claims ZIP granularity but carries no real ZIP signal.

    This catches the dangerous case: ``geo_granularity == 'zip'`` on a value
    that is actually state-multiplier-derived (a repeated, state-flat number).
    """
    granularity = str(_get(row, "geo_granularity", "")).strip().lower()
    if granularity not in {"zip", "zip_code", "zipcode"}:
        return False
    return classify_geography_precision(row) == PRECISION_STATE_ADJUSTED_FROM_ZIP


def detect_fake_zip_precision(rows: Iterable[Any]) -> list[Any]:
    """Return every row that claims ZIP precision it has not earned."""
    return [row for row in rows if is_fake_zip_precision(row)]


def assert_no_fake_zip_precision(rows: Iterable[Any]) -> None:
    """Raise if any row asserts fake ZIP precision. Validation guardrail."""
    offenders = detect_fake_zip_precision(rows)
    if offenders:
        labels = [str(_get(r, "raw_scope_label", "?")) for r in offenders[:5]]
        raise ValueError(
            f"Fake ZIP precision detected on {len(offenders)} external-seed row(s): "
            f"{labels}. State-multiplier-derived values must be classified "
            f"'{PRECISION_STATE_ADJUSTED_FROM_ZIP}', never a ZIP observation."
        )


def audit_geography_precision(rows: Iterable[Any]) -> Counter:
    """Count rows by classified geographic precision (for the audit report)."""
    return Counter(classify_geography_precision(row) for row in rows)


def geo_coefficient_eligible(rows: Iterable[Any]) -> list[Any]:
    """Rows admissible for geographic-coefficient fitting / geo validation.

    External-seed priors are **never** eligible: they are national/state-flat
    priors, not location-bearing observations, and must not dilute or estimate
    geographic coefficients. Only genuine ``zip_observed`` non-prior rows pass.
    """
    eligible: list[Any] = []
    for row in rows:
        if is_external_seed_prior(row):
            continue
        if str(_get(row, "eligible_for_geo_support", "")).lower() in {"false", "0"}:
            continue
        if classify_geography_precision(row) != PRECISION_ZIP_OBSERVED:
            continue
        eligible.append(row)
    return eligible


def transaction_truth_eligible(rows: Iterable[Any]) -> list[Any]:
    """Rows admissible as transaction-truth training targets.

    No external-seed prior qualifies — neither benchmark nor scope-structure
    priors are observed receipt/invoice truth.
    """
    return [
        row
        for row in rows
        if not is_external_seed_prior(row)
        and str(_get(row, "eligible_for_training_truth", "")).lower() not in {"false", "0"}
    ]


def independent_geo_observation_count(rows: Iterable[Any]) -> int:
    """Count distinct *independent* geographic observations.

    Derived-ZIP expansion (``state_adjusted_from_zip_input``) and all flat
    precisions are excluded, so repeated state-flat values can never inflate the
    effective geographic sample size.
    """
    keys = {
        str(_get(row, "geo_key", ""))
        for row in rows
        if classify_geography_precision(row) == PRECISION_ZIP_OBSERVED
        and not is_external_seed_prior(row)
    }
    keys.discard("")
    return len(keys)


# -- PropertyBlueprint scope-prior projection --------------------------------
#: Extra role columns added when emitting the dedicated PB scope-prior file.
SCOPE_PRIOR_ROLE_COLUMNS: dict[str, str] = {
    "geography_precision": PRECISION_NATIONAL,
    "cost_role": COST_ROLE_SCOPE_STRUCTURE_PRIOR,
    "is_transaction_truth": "False",
    "is_geographic_validation_evidence": "False",
    "eligible_for_geo_coefficient_fitting": "False",
}


def scope_prior_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """Project one PropertyBlueprint CSV row into the scope-prior schema.

    Preserves every original field (scope decomposition via ``scope_tier`` /
    ``raw_scope_label``, line-item identity, ``quality_tier``, national
    benchmark ``value``, full provenance) and stamps the explicit role columns.
    """
    projected = dict(row)
    projected.update(SCOPE_PRIOR_ROLE_COLUMNS)
    return projected
