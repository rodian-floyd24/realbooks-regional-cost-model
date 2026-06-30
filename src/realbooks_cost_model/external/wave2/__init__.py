"""Wave 2 external sources: county building permits + debiasing adapter.

County permit valuations are applicant-*declared* (``declared_project_cost``),
systematically biased downward, and recorded as one aggregate value per permit.
They are not admissible as training targets in raw form. The debiasing adapter
calibrates declared valuations against receipt-derived actuals and only then
promotes them to *weak* observations (``weak_observed_project_cost``) flagged
``bias_adjusted=True``. Promotion to model targets still requires the evidence
gates in ``docs/external_data_source_strategy.md``.
"""

from realbooks_cost_model.external.wave2.permit_debiasing import (
    BiasAdjustedPermitObservation,
    PermitDebiasingModel,
    apply_permit_debiasing,
    debias_permit_records,
    fit_permit_debiasing,
)
from realbooks_cost_model.external.wave2.permit_schema import CountyPermitRecord

__all__ = [
    "CountyPermitRecord",
    "PermitDebiasingModel",
    "BiasAdjustedPermitObservation",
    "fit_permit_debiasing",
    "apply_permit_debiasing",
    "debias_permit_records",
]
