"""Frozen, comparable version contract for property rehabilitation estimates."""

from __future__ import annotations

from pydantic import BaseModel

from realbooks_cost_model.pricing.construction_taxonomy import CONSTRUCTION_TAXONOMY_VERSION
from realbooks_cost_model.pricing.property_estimator import (
    CONTINGENCY_POLICY_VERSION,
    MEDIAN_ARTIFACT_VERSION,
    PROPERTY_APPLICATION_VERSION,
    PROPERTY_CALCULATION_VERSION,
    PROPERTY_PRODUCT_CONTRACT_VERSION,
    PropertyEstimate,
)


class ProductContractVersions(BaseModel):
    """All versions needed to compare estimates without mixing policies."""

    contract_version: str
    calculation_policy_version: str
    taxonomy_version: str
    catalog_version: str
    median_artifact_version: str
    contingency_policy_version: str
    application_version: str


def versions_for_estimate(estimate: PropertyEstimate) -> ProductContractVersions:
    """Read the immutable versions that generated an estimate."""

    return ProductContractVersions(
        contract_version=estimate.product_contract_version,
        calculation_policy_version=estimate.calculation_version,
        taxonomy_version=estimate.taxonomy_version,
        catalog_version=estimate.catalog_version,
        median_artifact_version=estimate.median_artifact_version,
        contingency_policy_version=estimate.contingency_policy.policy_version,
        application_version=estimate.application_version,
    )


def baseline_versions(catalog_version: str) -> ProductContractVersions:
    """Return the accepted Phase-13 baseline for a catalog artifact."""

    return ProductContractVersions(
        contract_version=PROPERTY_PRODUCT_CONTRACT_VERSION,
        calculation_policy_version=PROPERTY_CALCULATION_VERSION,
        taxonomy_version=CONSTRUCTION_TAXONOMY_VERSION,
        catalog_version=catalog_version,
        median_artifact_version=MEDIAN_ARTIFACT_VERSION,
        contingency_policy_version=CONTINGENCY_POLICY_VERSION,
        application_version=PROPERTY_APPLICATION_VERSION,
    )


def version_differences(
    left: ProductContractVersions, right: ProductContractVersions
) -> dict[str, tuple[str, str]]:
    """Return explicit version mismatches before a comparison is interpreted."""

    return {
        name: (str(left_value), str(right_value))
        for name, left_value in left.model_dump().items()
        if str(left_value) != str(getattr(right, name))
    }
