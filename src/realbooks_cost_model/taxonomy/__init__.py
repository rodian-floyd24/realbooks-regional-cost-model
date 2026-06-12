"""Additive service-subcategory taxonomy layer (non-canonical, diagnostic).

This package refines broad service categories (`repairs_maintenance`,
`contractor_labor`) with controlled subcategory labels and a deterministic,
keyword-based assignment helper that proposes labels for manual review. It
changes no estimator, resolver, zone mapping, or demo behavior.
"""

from realbooks_cost_model.taxonomy.service_taxonomy import (
    CONFIDENCE_HIGH,
    CONFIDENCE_LOW,
    CONFIDENCE_MEDIUM,
    CONFIDENCE_UNASSIGNED,
    SERVICE_SUBCATEGORY_TAXONOMY,
    SubcategoryDefinition,
    SubcategoryProposal,
    get_subcategory_definitions,
    is_valid_subcategory,
    list_supported_parent_categories,
    propose_subcategories_for_frame,
    propose_subcategory,
)

__all__ = [
    "CONFIDENCE_HIGH",
    "CONFIDENCE_LOW",
    "CONFIDENCE_MEDIUM",
    "CONFIDENCE_UNASSIGNED",
    "SERVICE_SUBCATEGORY_TAXONOMY",
    "SubcategoryDefinition",
    "SubcategoryProposal",
    "get_subcategory_definitions",
    "is_valid_subcategory",
    "list_supported_parent_categories",
    "propose_subcategories_for_frame",
    "propose_subcategory",
]
