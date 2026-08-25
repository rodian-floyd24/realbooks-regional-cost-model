"""Frozen, comparable version contract for property rehabilitation estimates."""

from __future__ import annotations

from pydantic import BaseModel

from realbooks_cost_model.pricing.construction_taxonomy import CONSTRUCTION_TAXONOMY_VERSION
from realbooks_cost_model.pricing.property_estimator import (
    CONTINGENCY_POLICY_VERSION,
    FINISH_ADJUSTMENT_POLICY_VERSION,
    MEDIAN_ARTIFACT_VERSION,
    PROPERTY_APPLICATION_VERSION,
    PROPERTY_CALCULATION_VERSION,
    PROPERTY_ESTIMATE_SCHEMA_VERSION,
    PROPERTY_PRICING_POLICY_VERSION,
    PROPERTY_PRODUCT_CONTRACT_VERSION,
    PropertyEstimate,
)
from realbooks_cost_model.pricing.market_benchmarks import MARKET_BENCHMARK_VERSION
from realbooks_cost_model.pricing.regional_adjustment import GEOGRAPHIC_PRECEDENCE_VERSION


class ProductContractVersions(BaseModel):
    """All versions needed to compare estimates without mixing policies."""

    contract_version: str
    schema_version: str = "legacy-schema.unrecorded"
    calculation_policy_version: str
    pricing_policy_version: str = "legacy-pricing-policy.unrecorded"
    finish_adjustment_policy_version: str = "legacy-finish-policy.unrecorded"
    geographic_policy_version: str = "legacy-geography-policy.unrecorded"
    geographic_adjustment_version: str = "legacy-geography-adjustment.unrecorded"
    market_benchmark_version: str = "legacy-market-benchmark.unrecorded"
    taxonomy_version: str
    catalog_version: str
    median_artifact_version: str
    contingency_policy_version: str
    application_version: str


def versions_for_estimate(estimate: PropertyEstimate) -> ProductContractVersions:
    """Read the immutable versions that generated an estimate."""

    return ProductContractVersions(
        contract_version=estimate.product_contract_version,
        schema_version=estimate.schema_version,
        calculation_policy_version=estimate.calculation_version,
        pricing_policy_version=estimate.pricing_policy_version,
        finish_adjustment_policy_version=estimate.finish_adjustment_policy_version,
        geographic_policy_version=estimate.geographic_policy_version,
        geographic_adjustment_version=estimate.geographic_adjustment.version,
        market_benchmark_version=estimate.market_benchmark_version,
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
        schema_version=PROPERTY_ESTIMATE_SCHEMA_VERSION,
        calculation_policy_version=PROPERTY_CALCULATION_VERSION,
        pricing_policy_version=PROPERTY_PRICING_POLICY_VERSION,
        finish_adjustment_policy_version=FINISH_ADJUSTMENT_POLICY_VERSION,
        geographic_policy_version=GEOGRAPHIC_PRECEDENCE_VERSION,
        geographic_adjustment_version="baseline-geography.unresolved",
        market_benchmark_version=MARKET_BENCHMARK_VERSION,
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
        name: (str(left_value), str(getattr(right, name)))
        for name, left_value in left.model_dump().items()
        if str(left_value) != str(getattr(right, name))
    }
