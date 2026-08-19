"""Governed serving adapter for the unified pricing-estimator artifact.

This is deliberately UI-neutral.  It validates a calculator request, routes it
to the correct compatibility head, extends a per-unit estimate by quantity,
and returns the support and lineage needed to explain or abstain from a price.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from realbooks_cost_model.training.unified_pricing import (
    MODEL_ARTIFACT_VERSION,
    MONETARY_PARTITIONS,
    PARTITION_TARGET_KINDS,
    UnifiedPricingEstimator,
    UnifiedPricingSafetyError,
)


_CENT = Decimal("0.01")
_NONCURRENCY_INCREMENT = Decimal("0.0001")
_NATIVE_TOTAL_PARTITIONS = frozenset(
    {"historical_transaction_total", "historical_line_item_total"}
)


@dataclass(frozen=True)
class UnifiedPricingRequest:
    """One target- and unit-explicit calculator pricing request."""

    compatibility_partition: str
    target_kind: str
    normalized_unit: str
    quantity: Decimal | int | float | str
    currency: str = "USD"
    canonical_scope_key: str | None = None
    source_scope_key: str | None = None
    scope_namespace: str | None = None
    source_system: str | None = None
    category_normalized: str | None = None
    work_action: str | None = None
    finish_tier: str | None = None
    material_class: str | None = None
    crew_code: str | None = None
    crew_trade: str | None = None


@dataclass(frozen=True)
class UnifiedPricingResponse:
    """A supported estimate or an explicit governed abstention."""

    status: str
    unit_estimate: Decimal | None
    quantity: Decimal | None
    extended_estimate: Decimal | None
    value_unit: str | None
    currency: str | None
    fallback_level: str
    support_count: int
    source_count: int
    evidence_sources_used: tuple[str, ...]
    abstention_reason: str | None
    lineage: Mapping[str, Any]


def _text(value: object) -> str:
    return "" if value is None else str(value).strip()


def _quantity(value: object) -> Decimal | None:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() and parsed > 0 else None


class UnifiedPricingServingAdapter:
    """Serve a verified unified model artifact without silent fallback changes."""

    def __init__(self, artifact: Mapping[str, Any]) -> None:
        if artifact.get("schema_version") != MODEL_ARTIFACT_VERSION:
            raise UnifiedPricingSafetyError(
                f"unsupported model artifact schema: {artifact.get('schema_version')!r}"
            )
        self.artifact = dict(artifact)
        self.estimator = UnifiedPricingEstimator.from_artifact(artifact)

    @classmethod
    def from_artifact_path(cls, path: str | Path) -> "UnifiedPricingServingAdapter":
        artifact_path = Path(path)
        if not artifact_path.is_file():
            raise FileNotFoundError(f"unified pricing model artifact is missing: {artifact_path}")
        payload = json.loads(artifact_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise UnifiedPricingSafetyError("unified pricing model artifact must be an object")
        return cls(payload)

    def _lineage(
        self,
        partition: str,
        *,
        request: UnifiedPricingRequest,
        fallback_level: str,
        evidence_sources_used: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        head = self.artifact.get("heads", {}).get(partition, {})
        source_lineage = head.get("source_lineage")
        if not source_lineage:
            source_lineage = {
                str(source): {"source_artifact_sha256s": list(hashes)}
                for source, hashes in head.get("source_artifact_sha256s", {}).items()
            }
        return {
            "model_version": self.artifact.get("model_version"),
            "model_artifact_schema": self.artifact.get("schema_version"),
            "canonical_evidence_contract_version": self.artifact.get(
                "canonical_evidence_contract_version"
            ),
            "evidence_frame_sha256": self.artifact.get("evidence_frame_sha256"),
            "compatibility_partition": partition,
            "matching_hierarchy": fallback_level,
            "evidence_sources_used": list(evidence_sources_used),
            "weighting_policy_version": self.artifact.get("weighting_policy_version"),
            "head_prediction_features": self.artifact.get(
                "head_prediction_features", {}
            ).get(partition, []),
            "crew_conditioning": {
                "crew_code": _text(request.crew_code) or None,
                "crew_trade": _text(request.crew_trade) or None,
                "requested": bool(
                    _text(request.crew_code) or _text(request.crew_trade)
                ),
                "applied_by_fallback": fallback_level.startswith("crew_"),
            },
            "source_mass": head.get("source_mass", {}),
            "source_lineage": source_lineage,
        }

    def _abstain(
        self,
        request: UnifiedPricingRequest,
        reason: str,
        *,
        quantity: Decimal | None = None,
        fallback_level: str = "abstain",
        support_count: int = 0,
        source_count: int = 0,
    ) -> UnifiedPricingResponse:
        partition = _text(request.compatibility_partition).casefold()
        return UnifiedPricingResponse(
            status="abstained",
            unit_estimate=None,
            quantity=quantity,
            extended_estimate=None,
            value_unit=None,
            currency=None,
            fallback_level=fallback_level,
            support_count=support_count,
            source_count=source_count,
            evidence_sources_used=(),
            abstention_reason=reason,
            lineage=self._lineage(
                partition,
                request=request,
                fallback_level=fallback_level,
            ),
        )

    def estimate(self, request: UnifiedPricingRequest) -> UnifiedPricingResponse:
        """Return a quantity-extended estimate or a reasoned abstention."""

        partition = _text(request.compatibility_partition).casefold()
        target_kind = _text(request.target_kind).casefold()
        unit = _text(request.normalized_unit).casefold()
        quantity = _quantity(request.quantity)
        if quantity is None:
            return self._abstain(request, "invalid_quantity")
        if partition not in PARTITION_TARGET_KINDS:
            return self._abstain(request, "unknown_compatibility_partition", quantity=quantity)
        if target_kind not in PARTITION_TARGET_KINDS[partition]:
            return self._abstain(request, "target_partition_mismatch", quantity=quantity)
        if not unit:
            return self._abstain(request, "missing_normalized_unit", quantity=quantity)
        if partition in MONETARY_PARTITIONS and _text(request.currency).upper() != "USD":
            return self._abstain(request, "unsupported_currency", quantity=quantity)
        if partition == "crew_hourly_rate":
            return self._abstain(
                request,
                "quantity_extension_not_defined_for_crew_hourly_rate",
                quantity=quantity,
            )
        if partition in _NATIVE_TOTAL_PARTITIONS and quantity != Decimal("1"):
            return self._abstain(
                request,
                "native_total_quantity_must_equal_one",
                quantity=quantity,
            )
        if not (
            _text(request.canonical_scope_key)
            or _text(request.source_scope_key)
            or _text(request.category_normalized)
        ):
            return self._abstain(
                request, "missing_controlled_scope_or_category", quantity=quantity
            )
        if _text(request.source_scope_key) and not _text(request.scope_namespace):
            return self._abstain(request, "missing_scope_namespace", quantity=quantity)

        prediction_request = pd.DataFrame(
            [
                {
                    "compatibility_partition": partition,
                    "target_kind": target_kind,
                    "normalized_unit": unit,
                    "canonical_scope_key": request.canonical_scope_key,
                    "source_scope_key": request.source_scope_key,
                    "scope_namespace": request.scope_namespace,
                    "source_system": request.source_system,
                    "category_normalized": request.category_normalized,
                    "work_action": request.work_action,
                    "finish_tier": request.finish_tier,
                    "material_class": request.material_class,
                    "crew_code": request.crew_code,
                    "crew_trade": request.crew_trade,
                }
            ]
        )
        prediction = self.estimator.predict(prediction_request).iloc[0]
        fallback_level = str(prediction["fallback_level"])
        support_count = int(prediction["support_count"])
        source_count = int(prediction["source_count"])
        raw_sources = prediction.get("source_systems", [])
        if not isinstance(raw_sources, (list, tuple, set, frozenset)):
            return self._abstain(
                request,
                "cell_source_lineage_unavailable",
                quantity=quantity,
                fallback_level=fallback_level,
                support_count=support_count,
                source_count=source_count,
            )
        evidence_sources_used = tuple(
            sorted({_text(source) for source in raw_sources if _text(source)})
        )
        if len(evidence_sources_used) != source_count:
            return self._abstain(
                request,
                "cell_source_lineage_mismatch",
                quantity=quantity,
                fallback_level=fallback_level,
                support_count=support_count,
                source_count=source_count,
            )
        reason = _text(prediction["abstention_reason"])
        if pd.isna(prediction["prediction"]):
            return self._abstain(
                request,
                reason or "model_abstained",
                quantity=quantity,
                fallback_level=fallback_level,
                support_count=support_count,
                source_count=source_count,
            )

        raw_unit_estimate = Decimal(str(float(prediction["prediction"])))
        if partition in MONETARY_PARTITIONS:
            unit_estimate = raw_unit_estimate.quantize(_CENT, rounding=ROUND_HALF_UP)
            extended = (raw_unit_estimate * quantity).quantize(
                _CENT, rounding=ROUND_HALF_UP
            )
            currency: str | None = "USD"
            value_unit = f"USD/{unit}"
        else:
            unit_estimate = raw_unit_estimate.quantize(
                _NONCURRENCY_INCREMENT, rounding=ROUND_HALF_UP
            )
            extended = (raw_unit_estimate * quantity).quantize(
                _NONCURRENCY_INCREMENT, rounding=ROUND_HALF_UP
            )
            currency = None
            value_unit = f"hour/{unit}"
        return UnifiedPricingResponse(
            status="estimated",
            unit_estimate=unit_estimate,
            quantity=quantity,
            extended_estimate=extended,
            value_unit=value_unit,
            currency=currency,
            fallback_level=fallback_level,
            support_count=support_count,
            source_count=source_count,
            evidence_sources_used=evidence_sources_used,
            abstention_reason=None,
            lineage=self._lineage(
                partition,
                request=request,
                fallback_level=fallback_level,
                evidence_sources_used=evidence_sources_used,
            ),
        )


__all__ = [
    "UnifiedPricingRequest",
    "UnifiedPricingResponse",
    "UnifiedPricingServingAdapter",
]
