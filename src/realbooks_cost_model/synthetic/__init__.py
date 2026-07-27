"""Synthetic scenario-prior lane (ADR 0010): labeled, constrained, auditable.

Synthetic rows are scenario priors for coverage and cold-start testing —
never production ground truth, never evaluation data.
"""
from realbooks_cost_model.synthetic.schemas import (
    SyntheticReceiptLineRecord,
    SyntheticTransactionRecord,
    validate_reconciliation,
)
from realbooks_cost_model.synthetic.empirical_generator import (
    EmpiricalGeneratorConfig,
    fidelity_metrics,
    fit_empirical_distribution,
    generate_empirical_synthetic,
    validate_empirical_synthetic,
)
from realbooks_cost_model.synthetic.operational_generator import (
    OperationalSyntheticConfig,
    OperationalSyntheticData,
    generate_operational_synthetic,
    load_external_scenario_priors,
    operational_data_dictionary,
    validate_operational_synthetic,
)

__all__ = [
    "EmpiricalGeneratorConfig",
    "OperationalSyntheticConfig",
    "OperationalSyntheticData",
    "SyntheticReceiptLineRecord",
    "SyntheticTransactionRecord",
    "fidelity_metrics",
    "fit_empirical_distribution",
    "generate_empirical_synthetic",
    "generate_operational_synthetic",
    "load_external_scenario_priors",
    "operational_data_dictionary",
    "validate_empirical_synthetic",
    "validate_operational_synthetic",
    "validate_reconciliation",
]
