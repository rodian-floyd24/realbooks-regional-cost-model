"""Population-bias controls for HUD CDBG rehab records (Wave 3).

The HUD CDBG sample over-represents code-compliance / affordable-housing
projects relative to the investor-rehab population the model serves. Rather than
discard the data (it is real observed cost) or use it naively (it would bias
targets), we compute transparent **post-stratification reweighting** factors:

    weight(stratum) = target_share(stratum) / sample_share(stratum)

Each bias-controlled observation carries that weight (for weighted training/
evaluation) and is flagged ``bias_adjusted=True`` so the guardrails admit it.
``bias_adjusted`` asserts only that reweighting was applied, not that the result
is unbiased. Strata present in the sample but absent from the target population
are down-weighted to zero (excluded), and the exclusion is recorded explicitly —
never silent.

Reweighting reduces, but does not eliminate, population bias; promotion to model
targets still requires the documented evidence gates.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

_SHARE_SUM_TOLERANCE = 1e-6
_UNKNOWN_STRATUM = "__unknown__"


@dataclass(frozen=True)
class PopulationBiasControl:
    """Fitted post-stratification weights aligning a sample to a target."""

    weights: Mapping[str, float]
    sample_shares: Mapping[str, float]
    target_shares: Mapping[str, float]
    excluded_strata: tuple[str, ...]
    method: str = "post_stratification_reweighting"

    def weight_for(self, stratum: str | None) -> float:
        key = _UNKNOWN_STRATUM if stratum is None else str(stratum)
        # Unknown / unrepresented strata are excluded (weight 0), conservatively.
        return self.weights.get(key, 0.0)


@dataclass
class BiasControlledObservation:
    """A HUD observation reweighted toward the target population."""

    project_cost: float
    population_weight: float
    stratum: str | None
    project_id: str | None = None
    source_id: str = "hud_cdbg_rehab"
    cost_role: str = "observed_project_cost"
    bias_adjusted: bool = True
    method: str = "post_stratification_reweighting"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_cost": self.project_cost,
            "population_weight": self.population_weight,
            "stratum": self.stratum,
            "project_id": self.project_id,
            "source_id": self.source_id,
            "cost_role": self.cost_role,
            "bias_adjusted": self.bias_adjusted,
            "method": self.method,
            "warnings": list(self.warnings),
        }


def compute_population_weights(
    sample_strata_counts: Mapping[str, int],
    target_strata_shares: Mapping[str, float],
) -> PopulationBiasControl:
    """Compute post-stratification reweighting factors.

    ``sample_strata_counts`` maps stratum -> count in the HUD sample.
    ``target_strata_shares`` maps stratum -> desired population share (must sum
    to ~1). Strata in the sample but not in the target are excluded (weight 0).
    """
    total = sum(sample_strata_counts.values())
    if total <= 0:
        raise ValueError("sample_strata_counts must contain at least one record.")
    if any(count < 0 for count in sample_strata_counts.values()):
        raise ValueError("sample_strata_counts cannot be negative.")
    if any(share < 0 for share in target_strata_shares.values()):
        raise ValueError("target_strata_shares cannot be negative.")
    share_sum = sum(target_strata_shares.values())
    if abs(share_sum - 1.0) > _SHARE_SUM_TOLERANCE:
        raise ValueError(
            f"target_strata_shares must sum to 1.0 (got {share_sum:.6f})."
        )

    sample_shares = {
        stratum: count / total for stratum, count in sample_strata_counts.items()
    }
    weights: dict[str, float] = {}
    excluded: list[str] = []
    for stratum, sample_share in sample_shares.items():
        target_share = target_strata_shares.get(stratum)
        if not target_share or sample_share == 0:
            weights[stratum] = 0.0
            excluded.append(stratum)
        else:
            weights[stratum] = target_share / sample_share

    return PopulationBiasControl(
        weights=weights,
        sample_shares=sample_shares,
        target_shares=dict(target_strata_shares),
        excluded_strata=tuple(excluded),
    )


def apply_population_bias_control(
    record: Mapping[str, Any],
    control: PopulationBiasControl,
) -> BiasControlledObservation:
    """Apply fitted weights to one HUD record (mapping or schema dump)."""
    cost = record.get("project_cost")
    if cost is None:
        raise ValueError("project_cost is required.")
    stratum_raw = record.get("population_stratum")
    stratum = None if stratum_raw is None else str(stratum_raw)
    weight = control.weight_for(stratum)

    warnings: list[str] = []
    if weight == 0.0:
        warnings.append(
            f"Stratum {stratum!r} is unrepresented in the target population; "
            "down-weighted to zero (excluded)."
        )

    return BiasControlledObservation(
        project_cost=float(cost),
        population_weight=weight,
        stratum=stratum,
        project_id=record.get("project_id"),
        source_id=record.get("source_id", "hud_cdbg_rehab"),
        warnings=warnings,
    )


def bias_control_hud_records(
    records: Iterable[Mapping[str, Any]],
    control: PopulationBiasControl,
) -> list[BiasControlledObservation]:
    """Apply fitted weights to many HUD records."""
    return [apply_population_bias_control(record, control) for record in records]
