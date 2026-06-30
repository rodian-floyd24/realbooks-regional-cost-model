"""Wave 3 external sources: HUD CDBG rehab records + population-bias controls.

HUD CDBG rehab projects are *observed* project costs, but drawn from an
affordable-housing, code-compliance-driven population that does not match the
investor-rehab population the model serves. The catalog therefore downgrades the
source to ``eligible_after_debiasing``. The population-bias control computes
transparent reweighting factors that align the HUD sample toward a target
population and emits bias-controlled observations flagged ``bias_adjusted=True``.
Promotion to model targets still requires the documented evidence gates.
"""

from realbooks_cost_model.external.wave3.hud_cdbg_schema import HudCdbgRehabRecord
from realbooks_cost_model.external.wave3.population_bias import (
    BiasControlledObservation,
    PopulationBiasControl,
    apply_population_bias_control,
    bias_control_hud_records,
    compute_population_weights,
)

__all__ = [
    "HudCdbgRehabRecord",
    "PopulationBiasControl",
    "BiasControlledObservation",
    "compute_population_weights",
    "apply_population_bias_control",
    "bias_control_hud_records",
]
