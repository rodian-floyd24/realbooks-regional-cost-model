"""Governed calculator for the unified, source-aware pricing estimator.

This calculator evaluates each selected all-in and component head against its
versioned, hash-bound promotion record before returning money. It requires the
versioned unified model artifact and the
exact canonical evidence table fingerprinted by that artifact.  Missing,
stale, or unsupported inputs cause an explicit abstention; there is no legacy
or synthetic fallback. A separately governed provisional state benchmark is
shown only as a research comparison and never changes governed arithmetic.

Run only through: ``python scripts/run_unified_pricing_app.py``
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
import csv
import hashlib
import hmac
import io
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import textwrap
from typing import Mapping, Sequence, cast

import pandas as pd
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError
import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.pricing.unified_serving import (  # noqa: E402
    GOVERNED_RECOMMENDATION,
    HEAD_SERVING_POLICY_VERSION,
    INTERNAL_RESEARCH,
    PUBLIC_SOURCE_DISPLAY_NAMES,
    SERVING_RESPONSE_VERSION,
    SERVING_MODES,
    UnifiedPricingRequest,
    UnifiedPricingResponse,
    UnifiedPricingServingAdapter,
    ValidatedPolicyEligibility,
    validate_head_serving_policies,
    validate_release_promotion_summary,
)
from realbooks_cost_model.pricing.component_breakdown import (  # noqa: E402
    COMPONENT_BREAKDOWN_VERSION,
    ComponentBreakdown,
    ReconciledComponent,
    build_component_breakdown,
)
from realbooks_cost_model.pricing.regional_adjustment import (  # noqa: E402
    LEARNED_MARKET_EFFECT_VERSION,
    PROVISIONAL_BENCHMARK_OVERLAY_VERSION,
    LearnedMarketEffect,
    ProvisionalBenchmarkOverlay,
    STATE_MULTIPLIER_VERSION,
    StateMultiplierRecord,
    null_learned_market_effect,
    provisional_benchmark_overlay,
)
from realbooks_cost_model.geo.identity import (  # noqa: E402
    GeographyIdentity,
    ResolutionMethod,
    resolve_zip_identity,
)
from realbooks_cost_model.pricing.presentation_taxonomy import (  # noqa: E402
    CalculatorPresentationTaxonomy,
    load_presentation_taxonomy,
)
from realbooks_cost_model.pricing.release_governance import (  # noqa: E402
    GOVERNANCE_POLICY_RELATIVE_PATH,
    GOVERNANCE_POLICY_SCHEMA_VERSION,
    GOVERNANCE_POLICY_VERSION,
    validate_governance_policy,
)
from realbooks_cost_model.training.unified_pricing import (  # noqa: E402
    MODEL_ARTIFACT_VERSION,
)


MODEL_PATH_ENV = "REALBOOKS_UNIFIED_PRICING_MODEL"
EVIDENCE_PATH_ENV = "REALBOOKS_CANONICAL_PRICING_EVIDENCE"
DISPOSITIONS_PATH_ENV = "REALBOOKS_UNIFIED_PRICING_DISPOSITIONS"
EVALUATION_PATH_ENV = "REALBOOKS_UNIFIED_PRICING_EVALUATION"
RELEASE_PATH_ENV = "REALBOOKS_UNIFIED_PRICING_RELEASE"
RELEASE_SHA256_ENV = "REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256"
STATE_MULTIPLIERS_PATH_ENV = "REALBOOKS_STATE_MULTIPLIERS"
GEOGRAPHY_RELEASE_PATH_ENV = "REALBOOKS_GEOGRAPHY_IDENTITY_RELEASE"
GEOGRAPHY_CONTRACT_PATH_ENV = "REALBOOKS_GEOGRAPHY_IDENTITY_CONTRACT"
GEOGRAPHY_CROSSWALK_PATH_ENV = "REALBOOKS_GEOGRAPHY_IDENTITY_CROSSWALK"
PUBLIC_BUNDLE_PATH_ENV = "REALBOOKS_PUBLIC_PRICING_BUNDLE"
PUBLIC_BUNDLE_MANIFEST_PATH_ENV = "REALBOOKS_PUBLIC_PRICING_BUNDLE_MANIFEST"
PUBLIC_BUNDLE_MANIFEST_SHA256_ENV = (
    "REALBOOKS_PUBLIC_PRICING_BUNDLE_MANIFEST_SHA256"
)
SERVING_ASSET_MODE_ENV = "REALBOOKS_PRICING_ASSET_MODE"
LAUNCHER_PREFLIGHT_ATTESTATION_VERSION = (
    "unified-pricing-launcher-preflight-attestation.v1"
)
LAUNCHER_PREFLIGHT_TOKEN_ENV = "REALBOOKS_PRICING_PREFLIGHT_TOKEN"
LAUNCHER_PREFLIGHT_FD_ENV = "REALBOOKS_PRICING_PREFLIGHT_FD"
PUBLIC_DEPLOYMENT_ASSET_MODE = "public_deployment"
PRIVATE_LOCAL_ASSET_MODE = "private_local"
SERVING_ASSET_MODES = frozenset(
    {PUBLIC_DEPLOYMENT_ASSET_MODE, PRIVATE_LOCAL_ASSET_MODE}
)
DEFAULT_MODEL_PATH = PROJECT_ROOT / "artifacts/unified_pricing_estimator.v1.json"
DEFAULT_EVIDENCE_PATH = (
    PROJECT_ROOT
    / "data/processed/pricing/canonical_pricing_evidence.v1.csv"
)
DEFAULT_DISPOSITIONS_PATH = (
    PROJECT_ROOT / "data/processed/pricing/unified_pricing_dispositions.v1.csv"
)
DEFAULT_EVALUATION_PATH = (
    PROJECT_ROOT / "data/processed/pricing/unified_pricing_evaluation.v1.json"
)
DEFAULT_RELEASE_PATH = (
    PROJECT_ROOT / "data/manifests/unified_pricing_release.v2.json"
)
DEFAULT_STATE_MULTIPLIERS_PATH = (
    PROJECT_ROOT / "data/reference/florida_rebased_state_multipliers.v1.csv"
)
DEFAULT_STATE_MULTIPLIERS_RELEASE_PATH = (
    DEFAULT_STATE_MULTIPLIERS_PATH.relative_to(PROJECT_ROOT).as_posix()
)
CALCULATOR_RELEASE_PATH = Path(__file__).resolve().relative_to(PROJECT_ROOT).as_posix()
DEFAULT_PUBLIC_BUNDLE_PATH = (
    PROJECT_ROOT / "artifacts/public/unified_pricing_calculator_bundle.v2.json"
)
DEFAULT_PUBLIC_BUNDLE_MANIFEST_PATH = (
    PROJECT_ROOT
    / "artifacts/public/unified_pricing_calculator_bundle.v2.manifest.json"
)
DEFAULT_PUBLIC_BUNDLE_CONTRACT_PATH = (
    PROJECT_ROOT
    / "data/contracts/serving/public_pricing_calculator_bundle.v2.json"
)
DEFAULT_GOVERNANCE_POLICY_PATH = PROJECT_ROOT / GOVERNANCE_POLICY_RELATIVE_PATH
DEFAULT_ACCOUNT_PERSONALIZATION_CONTRACT_PATH = (
    PROJECT_ROOT
    / "data/contracts/governance/account_personalization_research.v1.json"
)
DEFAULT_ACCOUNT_PERSONALIZATION_REPORT_PATH = (
    PROJECT_ROOT / "reports/account_personalization_research.v1.json"
)
ACCOUNT_PERSONALIZATION_CONTRACT_VERSION = "account-personalization-governance.v1"
ACCOUNT_PERSONALIZATION_REPORT_VERSION = (
    "account-personalization-research-report.v1"
)
RELEASE_MANIFEST_VERSION = "unified-pricing-release-manifest.v2"
RELEASE_VERSION = "unified-pricing-release.2026-08-19.v2"
GOVERNED_RELEASE_FINGERPRINT_VERSION = "governed-pricing-release-fingerprint.v2"
PUBLIC_BUNDLE_VERSION = "public-pricing-calculator-bundle.v2"
PUBLIC_BUNDLE_MANIFEST_VERSION = "public-pricing-calculator-bundle-manifest.v2"
PUBLIC_BUNDLE_GENERATOR_VERSION = "public-pricing-calculator-bundle-builder.v2"
PUBLIC_BUNDLE_RELEASE_VERSION = (
    "realbooks-public-pricing-calculator.2026-08-19.v2"
)
PUBLIC_BUNDLE_EFFECTIVE_AT = "2026-08-19"
PUBLIC_LOOKUP_DISCLOSURE_POLICY_VERSION = (
    "public-pricing-lookup-disclosure.v1"
)
PUBLIC_LOOKUP_MINIMUM_ROW_COUNT = 3
PUBLIC_LOOKUP_MINIMUM_FAMILY_COUNT = 3
PUBLIC_LOOKUP_PUBLISHED_LEVELS = ("namespace_action_unit",)
PUBLIC_LOOKUP_COMPLEMENTARY_SUPPRESSION_POLICY = (
    "single_non_overlapping_hierarchy_level_only"
)
PUBLIC_CHOICE_DISCLOSURE_POLICY_VERSION = (
    "public-pricing-choice-disclosure.v1"
)
PUBLIC_CHOICE_MINIMUM_ROW_COUNT = 3
PUBLIC_CHOICE_MINIMUM_FAMILY_COUNT = 3
PUBLIC_CHOICE_DESCRIPTION_POLICY = "omit_row_descriptions"
PUBLIC_CHOICE_IDENTIFIER_POLICY = "sha256_of_sanitized_public_projection"
PUBLIC_LOOKUP_VALUE_POLICY_VERSION = "public-pricing-value-coarsening.v1"
PUBLIC_LOOKUP_MONETARY_BUCKET_WIDTH = Decimal("5.00")
PUBLIC_LOOKUP_PRODUCTIVITY_BUCKET_WIDTH = Decimal("0.25")
PUBLICATION_AUTHORIZATION_VERSION = (
    "public-pricing-publication-authorization.v1"
)
PUBLICATION_AUTHORIZATION_SEMANTIC = (
    "independent_versioned_hash_bound_record"
)
CALCULATOR_VERSION = "unified-pricing-calculator.v8"
ALLOWANCE_CALCULATION_VERSION = "unified-pricing-allowance.v6"
CONTINGENCY_RATE = Decimal("0.10")
_CENT = Decimal("0.01")
_RESULT_STATE_KEY = "unified_pricing_current_result_v4"
_PROJECT_RESULT_STATE_KEY = "unified_pricing_project_result_v3"
_PROJECT_BASKET_STATE_KEY = "unified_pricing_project_basket_v1"
PROJECT_CALCULATION_VERSION = "unified-pricing-project-calculation.v3"
CALCULATOR_OUTPUT_VERSION = "unified-pricing-calculator-output.v2"
CALCULATOR_CSV_EXPORT_VERSION = "unified-pricing-calculator-csv.v2"
PROJECT_EXPORT_VERSION = "unified-pricing-project-export.v2"
DEFAULT_PRIORITY_REGISTRY_PATH = (
    PROJECT_ROOT / "data/reference/rehab_priority_scope_registry.v1.csv"
)
DEFAULT_IDENTITY_CROSSWALK_PATH = (
    PROJECT_ROOT / "data/reference/k5_zip_county_cbsa_crosswalk.csv"
)
DEFAULT_PROPERTY_PRICING_CONTRACT_PATH = (
    PROJECT_ROOT / "data/reference/property_pricing_contract.v1.json"
)
PROPERTY_PRICING_CONTRACT_VERSION = "property-pricing-contract-manifest.v1"
IDENTITY_CROSSWALK_VERSION = "prototype_static_subset"
IDENTITY_CROSSWALK_DISPLAY_NAME = "Governed ZIP crosswalk"
IDENTITY_CBSA_DELINEATION_VINTAGE = "OMB-23-01 (2023-07-21)"
IDENTITY_STATE_ALLOCATION_THRESHOLD = 0.01
PROJECT_NOTE_VERSION = "unified-pricing-project-note.v1"
PROJECT_OUTPUT_FINGERPRINT_VERSION = "unified-pricing-project-output-fingerprint.v1"
PREDICTIVE_INTERVAL_UNAVAILABLE = "Predictive interval unavailable"
STATE_NAMES: Mapping[str, str] = {
    "AL": "Alabama",
    "AK": "Alaska",
    "AZ": "Arizona",
    "AR": "Arkansas",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "DE": "Delaware",
    "FL": "Florida",
    "GA": "Georgia",
    "HI": "Hawaii",
    "ID": "Idaho",
    "IL": "Illinois",
    "IN": "Indiana",
    "IA": "Iowa",
    "KS": "Kansas",
    "KY": "Kentucky",
    "LA": "Louisiana",
    "ME": "Maine",
    "MD": "Maryland",
    "MA": "Massachusetts",
    "MI": "Michigan",
    "MN": "Minnesota",
    "MS": "Mississippi",
    "MO": "Missouri",
    "MT": "Montana",
    "NE": "Nebraska",
    "NV": "Nevada",
    "NH": "New Hampshire",
    "NJ": "New Jersey",
    "NM": "New Mexico",
    "NY": "New York",
    "NC": "North Carolina",
    "ND": "North Dakota",
    "OH": "Ohio",
    "OK": "Oklahoma",
    "OR": "Oregon",
    "PA": "Pennsylvania",
    "RI": "Rhode Island",
    "SC": "South Carolina",
    "SD": "South Dakota",
    "TN": "Tennessee",
    "TX": "Texas",
    "UT": "Utah",
    "VT": "Vermont",
    "VA": "Virginia",
    "WA": "Washington",
    "WV": "West Virginia",
    "WI": "Wisconsin",
    "WY": "Wyoming",
}

# Product roles define which head semantics belong in this calculator. They do
# not confer serving eligibility; the head-specific release policy does that.
PRODUCT_HEAD_ROLES = frozenset(
    {"all_in_unit_cost_predictive", "job_scope_planning_prior"}
)
PRESENTATION_TAXONOMY = load_presentation_taxonomy()
HEAD_DISPLAY_LABELS: Mapping[str, str] = dict(
    PRESENTATION_TAXONOMY.head_display_labels
)
CATEGORY_ORDER = PRESENTATION_TAXONOMY.category_labels_in_order
_ACTION_VERBS: Mapping[str, str] = dict(
    PRESENTATION_TAXONOMY.action_display_labels
)


@dataclass(frozen=True)
class HomeownerProject:
    """A small, display-only scope basket organized around homeowner intent."""

    project_id: str
    label: str
    description: str
    scope_ids: tuple[str, ...]


# These baskets only control discovery. They do not change the governed scope,
# unit, action, price, evidence, or calculation attached to any selected row.
HOMEOWNER_PROJECTS: tuple[HomeownerProject, ...] = (
    HomeownerProject(
        "full_kitchen_remodel",
        "Full kitchen remodel",
        "Use the governed all-in kitchen replacement scope; do not add the "
        "component refresh scopes on top of it.",
        ("kitchen__full_replacement",),
    ),
    HomeownerProject(
        "kitchen_refresh",
        "Kitchen refresh",
        "Choose only the upgrades you plan to complete, such as cabinet paint, "
        "one countertop finish, or an appliance package.",
        (
            "kitchen__paint_cabinets",
            "kitchen__countertops_sprayed",
            "kitchen__countertops_laminate",
            "kitchen__countertops_granite",
            "kitchen__appliance_package",
        ),
    ),
    HomeownerProject(
        "full_bathroom_remodel",
        "Full bathroom remodel",
        "Use the governed all-in bathroom replacement scope; do not add the "
        "component refresh scopes on top of it.",
        ("bathroom__full_replacement",),
    ),
    HomeownerProject(
        "bathroom_refresh",
        "Bathroom refresh",
        "Choose the fixtures and finishes you are actually updating.",
        (
            "bathroom__vanity_toilet_mirror_light",
            "bathroom__flooring",
            "bathroom__spray_tub",
        ),
    ),
    HomeownerProject(
        "interior_painting",
        "Interior painting",
        "Choose walls and ceilings, or the broader walls, ceilings, doors, and "
        "trim package—not both.",
        (
            "paint__ceilings_walls",
            "paint__ceilings_walls_doors_trim",
        ),
    ),
    HomeownerProject(
        "flooring",
        "Flooring replacement or refinishing",
        "Select each flooring type used in the home and enter its measured area.",
        (
            "flooring__luxury_vinyl_plank",
            "flooring__laminate",
            "flooring__carpet",
            "flooring__refinish_hardwood",
            "flooring__sheet_vinyl",
        ),
    ),
    HomeownerProject(
        "roofing",
        "Roof replacement",
        "Choose either a tear-off replacement or an overlay for the measured roof "
        "area.",
        ("exterior__roof_tear_off", "exterior__roof_overlay"),
    ),
    HomeownerProject(
        "heating_cooling_water",
        "Heating, cooling, and water heater",
        "Choose the equipment being replaced or serviced; avoid combining an "
        "all-in furnace-and-AC package with its component replacements.",
        (
            "mechanical__furnace_and_ac",
            "mechanical__ac_and_ac_coil",
            "mechanical__furnace",
            "mechanical__service_hvac",
            "mechanical__water_heater",
        ),
    ),
    HomeownerProject(
        "electrical_updates",
        "Electrical updates",
        "Select the service, panel, outlets, switches, or fixtures included in the "
        "project.",
        (
            "electrical__panel",
            "electrical__panel_service_cable",
            "electrical__panel_service_cable_and_mast",
            "electrical__outlets_and_switches",
            "electrical__light_fixtures",
        ),
    ),
    HomeownerProject(
        "plumbing_stack",
        "Plumbing stack replacement",
        "Use this project for a full plumbing stack replacement.",
        ("plumbing__stack_replacement",),
    ),
    HomeownerProject(
        "windows_doors",
        "Windows and doors",
        "Select the openings and related hardware being replaced.",
        (
            "exterior__windows",
            "millwork_and_trim__doors",
            "millwork_and_trim__door_hardware",
            "exterior__door_handles",
        ),
    ),
    HomeownerProject(
        "exterior_curb_appeal",
        "Exterior and curb appeal",
        "Choose the exterior surfaces, drainage, hardscape, or finish work included.",
        (
            "exterior__vinyl_siding",
            "exterior__gutters",
            "exterior__soffits",
            "exterior__deck_replacement",
            "exterior__concrete_driveway",
            "exterior__concrete_porch_patio",
            "exterior__ashphalt_drivway",
            "exterior__light_landscaping",
            "exterior__misc_exterior_paint",
            "exterior__seal_driveway",
            "exterior__powerwash",
            "exterior__light_fixtures",
        ),
    ),
    HomeownerProject(
        "garage_door",
        "Garage door replacement",
        "Choose the door size and add an opener only when it is part of the work.",
        ("garage__1_car_door", "garage__2_car_door", "garage__opener"),
    ),
    HomeownerProject(
        "basement_foundation",
        "Basement and foundation",
        "Select the repair, drainage, or finished-space work being completed.",
        (
            "basement_foundation__crack_injection",
            "basement_foundation__drain_tile_and_sump_pump",
            "basement_foundation__rec_room",
        ),
    ),
    HomeownerProject(
        "cleanout_turnover",
        "Cleanout and move-in preparation",
        "Use this small basket for debris removal and final cleaning.",
        ("miscellaneous__junk_removal_demo", "miscellaneous__cleaning"),
    ),
    HomeownerProject(
        "whole_home_rehab",
        "Whole-home rehab starter",
        "Start with common high-level projects, then select only the work this home "
        "actually needs. Quantities are entered before anything is added.",
        (
            "kitchen__full_replacement",
            "bathroom__full_replacement",
            "paint__ceilings_walls",
            "flooring__luxury_vinyl_plank",
            "exterior__roof_tear_off",
            "exterior__windows",
            "mechanical__furnace_and_ac",
            "mechanical__water_heater",
            "electrical__panel",
            "electrical__outlets_and_switches",
            "miscellaneous__junk_removal_demo",
            "miscellaneous__cleaning",
        ),
    ),
)

_HOMEOWNER_SCOPE_CONFLICT_PAIRS: frozenset[frozenset[str]] = frozenset(
    {
        frozenset(pair)
        for pair in (
            *((
                "kitchen__full_replacement",
                scope_id,
            ) for scope_id in (
                "kitchen__paint_cabinets",
                "kitchen__countertops_sprayed",
                "kitchen__countertops_laminate",
                "kitchen__countertops_granite",
                "kitchen__appliance_package",
            )),
            (
                "kitchen__countertops_sprayed",
                "kitchen__countertops_laminate",
            ),
            ("kitchen__countertops_sprayed", "kitchen__countertops_granite"),
            ("kitchen__countertops_laminate", "kitchen__countertops_granite"),
            *((
                "bathroom__full_replacement",
                scope_id,
            ) for scope_id in (
                "bathroom__vanity_toilet_mirror_light",
                "bathroom__flooring",
                "bathroom__spray_tub",
            )),
            ("paint__ceilings_walls", "paint__ceilings_walls_doors_trim"),
            ("exterior__roof_tear_off", "exterior__roof_overlay"),
            ("mechanical__furnace_and_ac", "mechanical__ac_and_ac_coil"),
            ("mechanical__furnace_and_ac", "mechanical__furnace"),
            ("electrical__panel", "electrical__panel_service_cable"),
            (
                "electrical__panel",
                "electrical__panel_service_cable_and_mast",
            ),
            (
                "electrical__panel_service_cable",
                "electrical__panel_service_cable_and_mast",
            ),
            ("garage__1_car_door", "garage__2_car_door"),
        )
    }
)

_SOURCE_PRIORITY: Mapping[str, int] = {
    "authoritative_costbook_training_truth": 0,
    "static_catalog_prior": 1,
}
REQUIRED_CHOICE_COLUMNS = frozenset(
    {
        "source_system",
        "source_role",
        "target_kind",
        "compatibility_partition",
        "currency",
        "scope_id",
        "scope_namespace",
        "scope_catalog_version",
        "source_scope_key",
        "canonical_scope_key",
        "category_normalized",
        "description_normalized",
        "work_action",
        "normalized_unit",
        "finish_tier",
        "material_class",
        "price_adjustment_status",
    }
)
PUBLIC_CHOICE_COLUMNS = frozenset(
    (REQUIRED_CHOICE_COLUMNS - {"price_adjustment_status"})
    | {
        "controlled_scope_key",
        "controlled_scope_label",
    }
)
PUBLIC_CHOICE_PROJECTION_FIELDS = tuple(
    sorted(
        PUBLIC_CHOICE_COLUMNS
        - {"controlled_scope_key", "controlled_scope_label"}
    )
)
PUBLIC_CHOICE_CATALOG_ALIAS = (
    "public_catalog:"
    + hashlib.sha256(b"public-pricing-choice-catalog.v1").hexdigest()
)
FORBIDDEN_PUBLIC_CHOICE_COLUMNS = frozenset(
    {
        "evidence_record_id",
        "evidence_family_id",
        "source_record_id",
        "source_excel_row",
        "project_id",
        "asset_id",
        "account_id",
        "vendor_id",
        "property_id",
        "notes",
        "address_1",
        "address_2",
        "zip_code",
    }
)
PUBLIC_BUNDLE_LINEAGE_FIELDS = frozenset(
    {
        "choice_count",
        "model_sha256",
        "evaluation_sha256",
        "canonical_evidence_sha256",
        "dispositions_sha256",
        "release_manifest_sha256",
        "governed_release_sha256",
        "geography_release_sha256",
        "geography_contract_sha256",
        "geography_crosswalk_sha256",
        "state_multipliers_sha256",
        "governance_policy_sha256",
        "public_bundle_contract_sha256",
        "source_release_schema_version",
        "source_release_version",
        "model_version",
        "model_schema_version",
        "evaluation_version",
    }
)
_FORBIDDEN_SOURCE_PATTERN = re.compile(r"synthetic", flags=re.IGNORECASE)
PUBLIC_SOURCE_ROLE_DISPLAY_NAMES = frozenset(
    {
        "Costbook benchmark",
        "Planning benchmark",
        "Historical transaction record",
        "System allowance reference",
    }
)
_GEOGRAPHIC_FIELDS = frozenset(
    {
        "country",
        "state",
        "county",
        "zip_code",
        "metro_area",
        "region_id",
        "geography_precision",
    }
)


class CalculatorSetupError(ValueError):
    """Raised when the calculator cannot prove its serving inputs are current."""


def launcher_preflight_attestation_bytes(token: str) -> bytes:
    """Return the versioned bytes passed only by the successful launcher gate."""

    if not re.fullmatch(r"[0-9a-f]{64}", token):
        raise CalculatorSetupError("launcher preflight attestation is malformed")
    return f"{LAUNCHER_PREFLIGHT_ATTESTATION_VERSION}:{token}\n".encode("ascii")


def validate_launcher_preflight_attestation(
    environment: Mapping[str, str] | None = None,
) -> None:
    """Require the inherited one-process proof created after launcher smoke."""

    values = os.environ if environment is None else environment
    token = str(values.get(LAUNCHER_PREFLIGHT_TOKEN_ENV, "")).strip().casefold()
    raw_fd = str(values.get(LAUNCHER_PREFLIGHT_FD_ENV, "")).strip()
    try:
        expected = launcher_preflight_attestation_bytes(token)
        fd = int(raw_fd)
        if fd < 3 or not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError
        position = os.lseek(fd, 0, os.SEEK_CUR)
        os.lseek(fd, 0, os.SEEK_SET)
        actual = os.read(fd, len(expected) + 1)
        os.lseek(fd, position, os.SEEK_SET)
    except (CalculatorSetupError, OSError, TypeError, ValueError) as exc:
        raise CalculatorSetupError(
            "application startup requires the successful fail-closed launcher "
            "preflight attestation"
        ) from exc
    if not hmac.compare_digest(actual, expected):
        raise CalculatorSetupError(
            "application startup requires the successful fail-closed launcher "
            "preflight attestation"
        )


def _validate_public_bundle_privacy(
    value: object,
    *,
    key: str = "root",
    hash_context: bool = False,
) -> None:
    forbidden = {
        "account_id",
        "address_1",
        "address_2",
        "asset_id",
        "evidence_record_id",
        "evidence_table",
        "filename",
        "path",
        "private_artifact_name",
        "project_id",
        "property_id",
        "reviewer_email",
        "reviewer_phone",
        "source_excel_row",
        "source_locator",
        "source_record_id",
        "tenant_id",
        "vendor_id",
    }
    normalized_key = key.casefold()
    if normalized_key in forbidden or normalized_key.endswith("_path"):
        raise CalculatorSetupError(
            f"the public pricing bundle exposes forbidden field {key!r}"
        )
    next_hash = (
        hash_context
        or "sha256" in normalized_key
        or normalized_key.endswith("_hashes")
    )
    if isinstance(value, Mapping):
        for child_key, child in value.items():
            _validate_public_bundle_privacy(
                child, key=str(child_key), hash_context=next_hash
            )
        return
    if isinstance(value, list):
        for child in value:
            _validate_public_bundle_privacy(
                child, key=key, hash_context=next_hash
            )
        return
    if value is None or isinstance(value, (bool, int, float)):
        return
    text = str(value).strip()
    if next_hash and text and not re.fullmatch(r"[0-9a-f]{64}", text):
        raise CalculatorSetupError(
            f"the public pricing bundle has malformed hash in {key!r}"
        )
    path_like = (
        "\\" in text
        or text.startswith(("/", "./", "../", "~/"))
        or bool(re.search(r"(?:^|/)(?:private|users|var|tmp|home)/", text, re.I))
    )
    if "@" in text or path_like:
        raise CalculatorSetupError(
            f"the public pricing bundle exposes path/contact-like value in {key!r}"
        )
    if re.search(r"\.(?:csv|json|xlsx?|parquet|pdf)$", text, flags=re.IGNORECASE):
        raise CalculatorSetupError(
            f"the public pricing bundle exposes artifact-like value in {key!r}"
        )


@dataclass(frozen=True)
class CalculatorPaths:
    model: Path
    evidence: Path
    dispositions: Path
    evaluation: Path
    release: Path
    state_multipliers: Path
    governance_policy: Path = DEFAULT_GOVERNANCE_POLICY_PATH
    geography_contract: Path = DEFAULT_PROPERTY_PRICING_CONTRACT_PATH
    geography_crosswalk: Path = DEFAULT_IDENTITY_CROSSWALK_PATH
    expected_release_sha256: str | None = None


@dataclass(frozen=True)
class CalculatorAssets:
    adapter: UnifiedPricingServingAdapter
    model_payload: Mapping[str, object]
    release_payload: Mapping[str, object] | None
    head_policies: Mapping[str, Mapping[str, object]]
    choices: pd.DataFrame
    paths: CalculatorPaths
    evidence_sha256: str
    dispositions_sha256: str
    evaluation_sha256: str
    model_sha256: str
    release_manifest_sha256: str
    governed_release_sha256: str
    state_multipliers_sha256: str
    governance_policy_sha256: str
    geography_identity_binding: GeographyIdentityBinding
    state_multipliers: Mapping[str, StateMultiplierRecord]
    private_source_bytes: (
        tuple[bytes, bytes, bytes, bytes, bytes, bytes, bytes] | None
    )


@dataclass(frozen=True)
class ComponentAllowanceAmounts:
    """One geography-neutral allocation inside the governed all-in price."""

    name: str
    availability: str
    status: str
    unit_price: Decimal
    extended_price: Decimal
    support_count: int
    family_count: int
    source_count: int
    evidence_sources_used: tuple[str, ...]
    fallback_level: str
    abstention_reason: str | None
    lineage: Mapping[str, object]
    evidence_class: str
    trust_label: str
    production_blockers: tuple[str, ...]


@dataclass(frozen=True)
class PublicCalculatorPaths:
    """Public-safe derived serving assets used by the deployed calculator."""

    bundle: Path
    manifest: Path
    state_multipliers: Path
    governance_policy: Path = DEFAULT_GOVERNANCE_POLICY_PATH
    geography_release: Path = DEFAULT_RELEASE_PATH
    geography_contract: Path = DEFAULT_PROPERTY_PRICING_CONTRACT_PATH
    geography_crosswalk: Path = DEFAULT_IDENTITY_CROSSWALK_PATH
    expected_manifest_sha256: str | None = None


@dataclass(frozen=True)
class AllowanceAmounts:
    """Currency amounts rendered by the simple allowance calculator."""

    unit_price: Decimal
    extended_price: Decimal
    contingency: Decimal
    final_allowance: Decimal
    base_unit_price: Decimal
    base_extended_price: Decimal
    state_code: str
    state_multiplier: Decimal
    state_multiplier_version: str
    state_validation_status: str
    provisional_benchmark_overlay: ProvisionalBenchmarkOverlay
    learned_market_effect: LearnedMarketEffect
    breakdown_availability: str
    component_reconciliation_method: str
    component_state_adjustment_method: str
    labor: ComponentAllowanceAmounts
    material: ComponentAllowanceAmounts
    equipment: ComponentAllowanceAmounts
    other: ComponentAllowanceAmounts
    contingency_rate: Decimal = CONTINGENCY_RATE
    calculation_version: str = ALLOWANCE_CALCULATION_VERSION

    @property
    def components(self) -> tuple[ComponentAllowanceAmounts, ...]:
        """Return allocations in their stable display and export order."""

        return (self.labor, self.material, self.equipment, self.other)

    @property
    def component_unit_total(self) -> Decimal:
        """Return the cent-exact governed component unit total."""

        return sum(
            (component.unit_price for component in self.components), Decimal("0.00")
        ).quantize(_CENT, rounding=ROUND_HALF_UP)

    @property
    def component_extended_total(self) -> Decimal:
        """Return the cent-exact governed component extended total."""

        return sum(
            (component.extended_price for component in self.components),
            Decimal("0.00"),
        ).quantize(_CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class CalculatorGeographyMembership:
    """One public-safe weighted ZIP identity membership."""

    state_code: str
    county_fips: str
    cbsa_code: str | None
    allocation_ratio: Decimal
    allocation_method: str


@dataclass(frozen=True)
class CalculatorGeographyIdentity:
    """Privacy-safe request identity; it never changes the selected price."""

    normalized_zip: str
    resolution_status: str
    resolution_method: str
    resolution_confidence: str
    selected_state_code: str
    eligible_state_codes: tuple[str, ...]
    memberships: tuple[CalculatorGeographyMembership, ...]
    allocation_total: Decimal
    allocation_method: str
    identity_price_factor: Decimal
    crosswalk_source: str | None
    crosswalk_vintage: str | None
    crosswalk_version: str
    crosswalk_sha256: str
    ambiguity_warnings: tuple[str, ...]
    fingerprint: str


@dataclass(frozen=True)
class GeographyIdentityBinding:
    """Exact release-bound bytes used for non-pricing ZIP identity."""

    release_sha256: str
    contract_sha256: str
    contract_version: str
    crosswalk_sha256: str
    crosswalk_version: str
    contract_bytes: bytes
    crosswalk_bytes: bytes
    fingerprint: str


@dataclass(frozen=True)
class ProjectLineOverride:
    """A user-entered amount kept separate from the immutable model amount."""

    amount: Decimal
    reason: str


@dataclass(frozen=True)
class ProjectEstimateLine:
    """One reproducible scope line inside a multi-scope planning estimate."""

    controlled_scope_key: str
    scope_id: str
    scope_name: str
    action: str
    quantity: Decimal
    unit: str
    response: UnifiedPricingResponse
    amounts: AllowanceAmounts | None
    evidence_status: str
    assumptions: tuple[str, ...]
    exclusions: tuple[str, ...]
    warnings: tuple[str, ...]
    warning_codes: tuple[str, ...]
    model_amount: Decimal | None = None
    user_override_amount: Decimal | None = None
    user_override_reason: str | None = None
    override_delta: Decimal | None = None
    effective_amount: Decimal | None = None


@dataclass(frozen=True)
class ProjectEstimate:
    """Cent-exact multi-line total whose allocations stay explanatory."""

    calculation_version: str
    fingerprint: str
    state_code: str
    postal_code: str
    serving_mode: str
    geography_identity: CalculatorGeographyIdentity
    lines: tuple[ProjectEstimateLine, ...]
    scope_subtotal: Decimal | None
    contingency: Decimal | None
    governed_fees_and_adjustments: Decimal
    final_planning_total: Decimal | None
    effective_scope_subtotal: Decimal | None
    effective_contingency: Decimal | None
    effective_project_total: Decimal | None
    output_fingerprint: str


def _project_line_status(response: UnifiedPricingResponse) -> str:
    if response.status != "estimated":
        return "abstained"
    policy = response.policy_eligibility
    if policy is None:
        return "invalid_policy"
    if policy.production_promoted:
        return "recommended_allowance"
    if policy.head_class == "prior_only":
        return "planning_prior"
    if policy.head_class == "diagnostic":
        return "descriptive_benchmark"
    return "candidate_estimate"


def _project_line_warnings(
    response: UnifiedPricingResponse,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return structured, policy-derived warnings for one project line."""

    warnings = [PREDICTIVE_INTERVAL_UNAVAILABLE + "."]
    warning_codes = ["planning_interval_unavailable"]
    policy = response.policy_eligibility
    if policy is not None and policy.head_class == "prior_only":
        warnings.append(
            "Price is a planning prior, not observed outcome truth."
        )
        warning_codes.append("prior_not_observed_outcome_truth")
    if response.status == "abstained":
        warnings.append(
            f"Estimator abstained: "
            f"{response.abstention_reason or 'unsupported request'}."
        )
        warning_codes.append("estimator_abstained")
    return tuple(warnings), tuple(warning_codes)


def resolve_calculator_geography(
    state_code: str,
    postal_code: str,
    *,
    crosswalk: pd.DataFrame | None = None,
    binding: GeographyIdentityBinding | None = None,
) -> CalculatorGeographyIdentity:
    """Resolve ZIP identity and block known state conflicts without pricing it."""

    normalized_state = str(state_code).strip().upper()
    normalized_zip = str(postal_code).strip()
    if normalized_state not in STATE_NAMES:
        raise ValueError("state_code is not governed")
    if not re.fullmatch(r"\d{5}", normalized_zip):
        raise ValueError("postal_code must be a five-digit string")
    if crosswalk is None:
        try:
            governed_binding = binding or _load_default_geography_identity_binding()
            contract = json.loads(governed_binding.contract_bytes.decode("utf-8"))
            frame = pd.read_csv(
                io.BytesIO(governed_binding.crosswalk_bytes), dtype="string"
            )
        except (
            CalculatorSetupError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            pd.errors.ParserError,
            ValueError,
        ) as exc:
            raise ValueError(
                "governed geography identity inputs are unavailable"
            ) from exc
        if not isinstance(contract, Mapping):
            raise ValueError("governed geography identity contract is invalid")
        geography_contract = contract.get("geography", {})
        if not isinstance(geography_contract, Mapping):
            raise ValueError("governed geography identity contract is invalid")
        expected_path = _text(geography_contract.get("zip_crosswalk_path"))
        expected_sha256 = _text(
            geography_contract.get("zip_crosswalk_sha256")
        ).casefold()
        crosswalk_version = _text(
            geography_contract.get("zip_crosswalk_version")
        )
        if expected_path != "data/reference/k5_zip_county_cbsa_crosswalk.csv":
            raise ValueError("governed ZIP crosswalk path binding is invalid")
        if not hmac.compare_digest(
            governed_binding.crosswalk_sha256, expected_sha256
        ):
            raise ValueError("governed ZIP crosswalk hash binding is stale")
        if crosswalk_version != governed_binding.crosswalk_version:
            raise ValueError("governed ZIP crosswalk version is missing")
        crosswalk_sha256 = governed_binding.crosswalk_sha256
    else:
        frame = crosswalk.copy()
        crosswalk_version = "injected_test_crosswalk"
        crosswalk_sha256 = _stable_sha256(
            {
                "columns": [str(column) for column in frame.columns],
                "records": frame.fillna("").astype(str).to_dict(orient="records"),
            }
        )
    matched = frame.loc[
        frame["zip_code"].astype(str).str.zfill(5).eq(normalized_zip)
    ]
    membership_states = tuple(
        sorted(
            {
                str(value).strip().upper()
                for value in matched.get(
                    "state", pd.Series(dtype="string")
                ).dropna()
                if str(value).strip()
            }
        )
    )
    if membership_states and normalized_state not in membership_states:
        raise ValueError(
            "Selected state conflicts with the governed ZIP-state allocations."
        )
    state_code_by_fips = {
        str(row["county_fips"]).strip().zfill(5)[:2]:
        str(row["state"]).strip().upper()
        for _, row in matched.iterrows()
        if str(row.get("county_fips", "")).strip()
        and str(row.get("state", "")).strip()
    }
    selected_state_fips_values = tuple(
        state_fips
        for state_fips, code in sorted(state_code_by_fips.items())
        if code == normalized_state
    )
    selected_state_fips = (
        selected_state_fips_values[0]
        if len(selected_state_fips_values) == 1
        else None
    )
    identity: GeographyIdentity = resolve_zip_identity(
        normalized_zip,
        frame,
        cbsa_delineation_vintage=IDENTITY_CBSA_DELINEATION_VINTAGE,
        selected_state_fips=selected_state_fips,
        minimum_state_allocation=IDENTITY_STATE_ALLOCATION_THRESHOLD,
    )
    if any(
        item.state_fips not in state_code_by_fips for item in identity.memberships
    ):
        raise ValueError("governed ZIP membership lacks a state-code mapping")
    eligible_states = tuple(
        sorted(state_code_by_fips[value] for value in identity.eligible_state_fips)
    )
    status = (
        "weighted_crosswalk"
        if identity.resolution_method == ResolutionMethod.ZIP_WEIGHTED_CROSSWALK
        else "unresolved"
    )
    warnings = tuple(identity.warnings)
    fingerprint = _stable_sha256(
        {
            "identity_contract": "calculator-geography-identity.v2",
            "normalized_zip": normalized_zip,
            "selected_state_code": normalized_state,
            "eligible_state_codes": list(eligible_states),
            "resolution_status": status,
            "resolution_method": identity.resolution_method.value,
            "resolution_confidence": identity.resolution_confidence.value,
            "allocation_total": str(identity.allocation_total),
            "allocation_method": identity.allocation_method,
            "state_allocation_eligibility_threshold": (
                IDENTITY_STATE_ALLOCATION_THRESHOLD
            ),
            "identity_price_factor": str(identity.identity_price_factor),
            "crosswalk_source": identity.crosswalk_source,
            "crosswalk_vintage": identity.crosswalk_vintage,
            "crosswalk_version": crosswalk_version,
            "crosswalk_sha256": crosswalk_sha256,
            "memberships": [
                {
                    "county_fips": item.county_fips,
                    "cbsa_code": item.cbsa_code,
                    "state_fips": item.state_fips,
                    "state_code": state_code_by_fips.get(item.state_fips),
                    "weight": item.weight,
                    "weight_basis": item.weight_basis,
                }
                for item in identity.memberships
            ],
        }
    )
    return CalculatorGeographyIdentity(
        normalized_zip=normalized_zip,
        resolution_status=status,
        resolution_method=identity.resolution_method.value,
        resolution_confidence=identity.resolution_confidence.value,
        selected_state_code=normalized_state,
        eligible_state_codes=eligible_states,
        memberships=tuple(
            CalculatorGeographyMembership(
                state_code=state_code_by_fips.get(item.state_fips, ""),
                county_fips=item.county_fips,
                cbsa_code=item.cbsa_code,
                allocation_ratio=Decimal(str(item.weight)),
                allocation_method=item.weight_basis,
            )
            for item in identity.memberships
        ),
        allocation_total=Decimal(str(identity.allocation_total)),
        allocation_method=(
            identity.allocation_method or "unresolved"
        ),
        identity_price_factor=Decimal(str(identity.identity_price_factor)),
        crosswalk_source=identity.crosswalk_source,
        crosswalk_vintage=identity.crosswalk_vintage,
        crosswalk_version=crosswalk_version,
        crosswalk_sha256=crosswalk_sha256,
        ambiguity_warnings=warnings,
        fingerprint=fingerprint,
    )


def _normalize_project_overrides(
    overrides: Mapping[str, ProjectLineOverride] | None,
) -> dict[str, ProjectLineOverride]:
    normalized: dict[str, ProjectLineOverride] = {}
    for key, override in (overrides or {}).items():
        amount = Decimal(str(override.amount))
        reason = str(override.reason).strip()
        if not amount.is_finite() or amount < 0:
            raise ValueError("project override amounts must be finite and nonnegative")
        if not reason:
            raise ValueError("project override reason is required")
        normalized[str(key)] = ProjectLineOverride(amount=amount, reason=reason)
    return normalized


def _project_output_payload_values(
    *,
    calculation_version: str,
    model_fingerprint: str,
    state_code: str,
    postal_code: str,
    serving_mode: str,
    geography: CalculatorGeographyIdentity,
    lines: Sequence[ProjectEstimateLine],
    scope_subtotal: Decimal | None,
    contingency: Decimal | None,
    governed_fees_and_adjustments: Decimal,
    final_planning_total: Decimal | None,
    effective_scope_subtotal: Decimal | None,
    effective_contingency: Decimal | None,
    effective_project_total: Decimal | None,
) -> dict[str, object]:
    """Return the canonical, privacy-safe calculated response payload."""

    return {
        "fingerprint_contract": PROJECT_OUTPUT_FINGERPRINT_VERSION,
        "project_calculation_version": calculation_version,
        "model_calculation_fingerprint": model_fingerprint,
        "state_code": state_code,
        "postal_code": postal_code,
        "serving_mode": serving_mode,
        "totals": {
            "scope_subtotal": (
                str(scope_subtotal) if scope_subtotal is not None else None
            ),
            "contingency": str(contingency) if contingency is not None else None,
            "governed_fees_and_adjustments": str(
                governed_fees_and_adjustments
            ),
            "final_planning_total": (
                str(final_planning_total)
                if final_planning_total is not None
                else None
            ),
            "effective_scope_subtotal": (
                str(effective_scope_subtotal)
                if effective_scope_subtotal is not None
                else None
            ),
            "effective_contingency": (
                str(effective_contingency)
                if effective_contingency is not None
                else None
            ),
            "effective_project_total": (
                str(effective_project_total)
                if effective_project_total is not None
                else None
            ),
        },
        "geography_identity": {
            "normalized_zip": geography.normalized_zip,
            "resolution_status": geography.resolution_status,
            "resolution_method": geography.resolution_method,
            "resolution_confidence": geography.resolution_confidence,
            "selected_state_code": geography.selected_state_code,
            "eligible_state_codes": list(geography.eligible_state_codes),
            "memberships": [
                {
                    "state_code": item.state_code,
                    "county_fips": item.county_fips,
                    "cbsa_code": item.cbsa_code,
                    "allocation_ratio": str(item.allocation_ratio),
                    "allocation_method": item.allocation_method,
                }
                for item in geography.memberships
            ],
            "allocation_total": str(geography.allocation_total),
            "allocation_method": geography.allocation_method,
            "identity_price_factor": str(geography.identity_price_factor),
            "crosswalk_source": geography.crosswalk_source,
            "crosswalk_vintage": geography.crosswalk_vintage,
            "crosswalk_version": geography.crosswalk_version,
            "crosswalk_sha256": geography.crosswalk_sha256,
            "ambiguity_warnings": list(geography.ambiguity_warnings),
            "fingerprint": geography.fingerprint,
        },
        "lines": [
            {
                "controlled_scope_key": line.controlled_scope_key,
                "scope_id": line.scope_id,
                "scope_name": line.scope_name,
                "action": line.action,
                "quantity": str(line.quantity),
                "unit": line.unit,
                "status": line.response.status,
                "trust_label": line.response.trust_label,
                "serving_response_contract": line.response.contract_version,
                "serving_calculation_fingerprint": (
                    line.response.calculation_fingerprint
                ),
                "evidence_tier": line.evidence_status,
                "fallback_level": line.response.fallback_level,
                "raw_eligible_records": line.response.support_count,
                "independent_evidence_families": line.response.family_count,
                "contributing_source_families": line.response.source_count,
                "contributing_sources": list(
                    line.response.evidence_sources_used
                ),
                "assumptions": list(line.assumptions),
                "exclusions": list(line.exclusions),
                "warnings": list(line.warnings),
                "warning_codes": list(line.warning_codes),
                "model_amount": (
                    str(line.model_amount) if line.model_amount is not None else None
                ),
                "override_amount": (
                    str(line.user_override_amount)
                    if line.user_override_amount is not None
                    else None
                ),
                "override_reason": line.user_override_reason,
                "override_delta": (
                    str(line.override_delta)
                    if line.override_delta is not None
                    else None
                ),
                "effective_amount": (
                    str(line.effective_amount)
                    if line.effective_amount is not None
                    else None
                ),
                "abstention_reason": line.response.abstention_reason,
                "selected_head": _text(
                    line.response.lineage.get("selected_head")
                ),
                "head_class": _text(line.response.lineage.get("head_class")),
                "promotion_decision": _text(
                    line.response.lineage.get("promotion_decision")
                ),
                "evaluation_version": _text(
                    line.response.lineage.get("evaluation_version")
                ),
                "release_version": _text(
                    line.response.lineage.get("release_version")
                ),
                "production_blockers": [
                    _text(value)
                    for value in line.response.lineage.get(
                        "production_blockers", []
                    )
                    if _text(value)
                ],
                "artifact_hashes": dict(
                    _governed_export_artifact_hashes(
                        line.response.lineage
                    )
                ),
                "amounts": (
                    {
                        "calculation_version": line.amounts.calculation_version,
                        "unit_price": str(line.amounts.unit_price),
                        "extended_price": str(line.amounts.extended_price),
                        "contingency": str(line.amounts.contingency),
                        "final_allowance": str(line.amounts.final_allowance),
                        "state_code": line.amounts.state_code,
                        "learned_market_effect": (
                            line.amounts.learned_market_effect.model_dump(mode="json")
                        ),
                        "breakdown_availability": (
                            line.amounts.breakdown_availability
                        ),
                        "component_reconciliation_method": (
                            line.amounts.component_reconciliation_method
                        ),
                        "components": [
                            {
                                "name": component.name,
                                "availability": component.availability,
                                "status": component.status,
                                "unit_price": str(component.unit_price),
                                "extended_price": str(
                                    component.extended_price
                                ),
                                "raw_eligible_records": (
                                    component.support_count
                                ),
                                "independent_evidence_families": (
                                    component.family_count
                                ),
                                "contributing_source_families": (
                                    component.source_count
                                ),
                                "contributing_sources": list(
                                    component.evidence_sources_used
                                ),
                                "fallback_level": component.fallback_level,
                                "abstention_reason": (
                                    component.abstention_reason
                                ),
                                "evidence_class": component.evidence_class,
                                "trust_label": component.trust_label,
                                "production_blockers": list(
                                    component.production_blockers
                                ),
                                "artifact_version": (
                                    _component_artifact_version(component)
                                ),
                            }
                            for component in line.amounts.components
                        ],
                    }
                    if line.amounts is not None
                    else None
                ),
            }
            for line in lines
        ],
    }


def project_calculation_fingerprint(
    assets: CalculatorAssets,
    requests: Sequence[tuple[pd.Series, float]],
    *,
    state_code: str,
    postal_code: str,
    serving_mode: str,
) -> str:
    """Bind governed basket inputs without the display-only state benchmark."""

    return _stable_sha256(
        {
            "fingerprint_contract": "unified-pricing-project-fingerprint.v2",
            "project_calculation_version": PROJECT_CALCULATION_VERSION,
            "calculator_version": CALCULATOR_VERSION,
            "serving_response_version": SERVING_RESPONSE_VERSION,
            "component_breakdown_version": COMPONENT_BREAKDOWN_VERSION,
            "calculator_output_version": CALCULATOR_OUTPUT_VERSION,
            "calculator_csv_export_version": CALCULATOR_CSV_EXPORT_VERSION,
            "project_export_version": PROJECT_EXPORT_VERSION,
            "allowance_version": ALLOWANCE_CALCULATION_VERSION,
            "serving_mode": serving_mode,
            "state_code": state_code,
            "postal_code": str(postal_code),
            "geography_identity_binding": (
                assets.geography_identity_binding.fingerprint
            ),
            "contingency_rate": str(CONTINGENCY_RATE),
            "fees_and_adjustments": "0.00",
            "ordered_basket": [
                {
                    "request_fingerprint": pricing_request_fingerprint(
                        assets,
                        selected,
                        quantity=float(quantity),
                        serving_mode=serving_mode,
                    ),
                    "quantity": str(Decimal(str(quantity)).normalize()),
                }
                for selected, quantity in requests
            ],
        }
    )


def project_output_request_signature(
    assets: CalculatorAssets,
    requests: Sequence[tuple[pd.Series, float]],
    *,
    state_code: str,
    postal_code: str,
    serving_mode: str,
    overrides: Mapping[str, ProjectLineOverride] | None = None,
) -> str:
    """Invalidate the UI for governed inputs or display-benchmark changes."""

    normalized_overrides = _normalize_project_overrides(overrides)
    return _stable_sha256(
        {
            "signature_contract": "unified-pricing-project-ui-state.v1",
            "model_calculation_fingerprint": project_calculation_fingerprint(
                assets,
                requests,
                state_code=state_code,
                postal_code=postal_code,
                serving_mode=serving_mode,
            ),
            "display_only_state_benchmark_signature": (
                state_benchmark_display_signature(
                    assets,
                    state_code=state_code,
                )
            ),
            "overrides": [
                {
                    "controlled_scope_key": key,
                    "amount": str(value.amount),
                    "reason": value.reason,
                }
                for key, value in sorted(normalized_overrides.items())
            ],
        }
    )


def calculate_project_estimate(
    assets: CalculatorAssets,
    requests: Sequence[tuple[pd.Series, float]],
    *,
    state_code: str,
    postal_code: str,
    serving_mode: str = GOVERNED_RECOMMENDATION,
    overrides: Mapping[str, ProjectLineOverride] | None = None,
) -> ProjectEstimate:
    """Calculate validated geography-neutral project lines and overlay metadata."""

    if state_code not in assets.state_multipliers:
        raise ValueError("state_code is not governed by the loaded multiplier table")
    if not requests:
        raise ValueError("a project estimate requires at least one scope line")
    geography = resolve_calculator_geography(
        state_code,
        str(postal_code),
        binding=assets.geography_identity_binding,
    )
    normalized_overrides = _normalize_project_overrides(overrides)
    seen: set[str] = set()
    lines: list[ProjectEstimateLine] = []
    multiplier = assets.state_multipliers[state_code]
    fingerprint = project_calculation_fingerprint(
        assets,
        requests,
        state_code=state_code,
        postal_code=postal_code,
        serving_mode=serving_mode,
    )
    for selected, raw_quantity in requests:
        key = _text(selected.get("controlled_scope_key"))
        if not key or key in seen:
            raise ValueError("project scope selections must be populated and unique")
        seen.add(key)
        quantity = Decimal(str(raw_quantity))
        if not quantity.is_finite() or quantity <= 0:
            raise ValueError("project quantities must be finite and positive")
        response = estimate_choice(
            assets,
            selected,
            quantity=float(quantity),
            serving_mode=serving_mode,
            calculation_fingerprint=fingerprint,
            calculation_fingerprint_contract=(
                "unified-pricing-project-fingerprint.v2"
            ),
        )
        breakdown = estimate_component_breakdown(
            assets,
            selected,
            quantity=float(quantity),
            base_response=response,
            serving_mode=serving_mode,
            calculation_fingerprint=fingerprint,
        )
        amounts = (
            calculate_allowance(response, multiplier, breakdown)
            if response.status == "estimated"
            else None
        )
        status = _project_line_status(response)
        warnings, warning_codes = _project_line_warnings(response)
        override = normalized_overrides.get(key)
        model_amount = amounts.extended_price if amounts is not None else None
        override_amount = override.amount if override is not None else None
        effective_amount = override_amount if override is not None else model_amount
        override_delta = (
            (override_amount - model_amount).quantize(_CENT, rounding=ROUND_HALF_UP)
            if override_amount is not None and model_amount is not None
            else None
        )
        lines.append(
            ProjectEstimateLine(
                controlled_scope_key=key,
                scope_id=_text(selected.get("scope_id")) or _text(selected.get("source_scope_key")),
                scope_name=_text(selected.get("controlled_scope_label")),
                action=_text(selected.get("work_action")),
                quantity=quantity,
                unit=_text(selected.get("normalized_unit")),
                response=response,
                amounts=amounts,
                evidence_status=status,
                assumptions=(
                    "Quantity and controlled unit are user supplied.",
                    "Named allocations are arithmetic explanations and do not "
                    "add to the all-in amount.",
                ),
                exclusions=(
                    "Scope growth and quantity changes after this estimate.",
                    "Permits, taxes, or fees unless explicitly governed as a separate line.",
                ),
                warnings=warnings,
                warning_codes=warning_codes,
                model_amount=model_amount,
                user_override_amount=override_amount,
                user_override_reason=(override.reason if override else None),
                override_delta=override_delta,
                effective_amount=effective_amount,
            )
        )
    unknown_override_keys = set(normalized_overrides) - seen
    if unknown_override_keys:
        raise ValueError("project overrides must reference a selected basket line")
    complete_model = all(line.amounts is not None for line in lines)
    subtotal = (
        sum((line.model_amount for line in lines), Decimal("0.00")).quantize(
            _CENT, rounding=ROUND_HALF_UP
        )
        if complete_model
        else None
    )
    contingency = (
        sum(
            (line.amounts.contingency for line in lines if line.amounts is not None),
            Decimal("0.00"),
        ).quantize(_CENT, rounding=ROUND_HALF_UP)
        if complete_model
        else None
    )
    fees = Decimal("0.00")
    total = (
        (subtotal + contingency + fees).quantize(_CENT, rounding=ROUND_HALF_UP)
        if subtotal is not None and contingency is not None
        else None
    )
    complete_effective = all(line.effective_amount is not None for line in lines)
    effective_subtotal = (
        sum((line.effective_amount for line in lines), Decimal("0.00")).quantize(
            _CENT, rounding=ROUND_HALF_UP
        )
        if complete_effective
        else None
    )
    effective_contingency = (
        sum(
            (
                line.amounts.contingency
                if line.user_override_amount is None and line.amounts is not None
                else (line.effective_amount * CONTINGENCY_RATE).quantize(
                    _CENT, rounding=ROUND_HALF_UP
                )
            )
            for line in lines
        ).quantize(_CENT, rounding=ROUND_HALF_UP)
        if complete_effective
        else None
    )
    effective_total = (
        (effective_subtotal + effective_contingency + fees).quantize(
            _CENT, rounding=ROUND_HALF_UP
        )
        if effective_subtotal is not None and effective_contingency is not None
        else None
    )
    output_fingerprint = _stable_sha256(
        _project_output_payload_values(
            calculation_version=PROJECT_CALCULATION_VERSION,
            model_fingerprint=fingerprint,
            state_code=state_code,
            postal_code=str(postal_code),
            serving_mode=serving_mode,
            geography=geography,
            lines=lines,
            scope_subtotal=subtotal,
            contingency=contingency,
            governed_fees_and_adjustments=fees,
            final_planning_total=total,
            effective_scope_subtotal=effective_subtotal,
            effective_contingency=effective_contingency,
            effective_project_total=effective_total,
        )
    )
    return ProjectEstimate(
        calculation_version=PROJECT_CALCULATION_VERSION,
        fingerprint=fingerprint,
        state_code=state_code,
        postal_code=str(postal_code),
        serving_mode=serving_mode,
        geography_identity=geography,
        lines=tuple(lines),
        scope_subtotal=subtotal,
        contingency=contingency,
        governed_fees_and_adjustments=fees,
        final_planning_total=total,
        effective_scope_subtotal=effective_subtotal,
        effective_contingency=effective_contingency,
        effective_project_total=effective_total,
        output_fingerprint=output_fingerprint,
    )


def project_estimate_records(project: ProjectEstimate) -> list[dict[str, object]]:
    """Return line-level export records with project lineage and reconciled totals."""

    _require_project_output_integrity(project)
    records: list[dict[str, object]] = []
    for line_number, line in enumerate(project.lines, start=1):
        amounts = line.amounts
        component = {item.name: item for item in amounts.components} if amounts else {}
        records.append(
            {
                "project_calculation_version": project.calculation_version,
                "project_export_version": PROJECT_EXPORT_VERSION,
                "project_fingerprint": project.fingerprint,
                "project_output_fingerprint": project.output_fingerprint,
                "line_number": line_number,
                "scope_id": line.scope_id,
                "controlled_scope": line.scope_name,
                "action": line.action,
                "quantity": str(line.quantity),
                "unit": line.unit,
                "all_in_unit_price": f"{amounts.unit_price:.2f}" if amounts else None,
                "line_total": f"{amounts.extended_price:.2f}" if amounts else None,
                "immutable_model_amount": (
                    f"{line.model_amount:.2f}" if line.model_amount is not None else None
                ),
                "user_override_amount": (
                    f"{line.user_override_amount:.2f}"
                    if line.user_override_amount is not None
                    else None
                ),
                "override_delta": (
                    f"{line.override_delta:.2f}"
                    if line.override_delta is not None
                    else None
                ),
                "override_reason": line.user_override_reason,
                "effective_line_amount": (
                    f"{line.effective_amount:.2f}"
                    if line.effective_amount is not None
                    else None
                ),
                "labor_allocation": None,
                "material_allocation": None,
                "equipment_allocation": None,
                "residual_allocation": None,
                "predictive_interval": PREDICTIVE_INTERVAL_UNAVAILABLE,
                "descriptive_range": "Descriptive range unavailable",
                "evidence_tier": line.evidence_status,
                "trust_label": line.response.trust_label,
                "raw_eligible_records": line.response.support_count,
                "independent_evidence_families": line.response.family_count,
                "independent_properties": "unavailable",
                "independent_projects": "unavailable",
                "contributing_source_families": line.response.source_count,
                "contributing_sources": " | ".join(
                    line.response.evidence_sources_used
                ),
                "market_time_coverage": "unavailable",
                "geographic_identity_factor": "1.00",
                "learned_market_effect_status": (
                    amounts.learned_market_effect.status
                    if amounts is not None
                    else "NOT_READY"
                ),
                "learned_market_effect_weight": (
                    f"{amounts.learned_market_effect.learned_weight:.1f}"
                    if amounts is not None
                    else "0.0"
                ),
                "learned_market_effect_labor_factor": "1.00",
                "learned_market_effect_nonlabor_factor": "1.00",
                "learned_market_effect_version": LEARNED_MARKET_EFFECT_VERSION,
                "pricing_method": line.response.fallback_level,
                "abstention_reason": line.response.abstention_reason,
                "selected_head": _text(
                    line.response.lineage.get("selected_head")
                ),
                "head_class": _text(line.response.lineage.get("head_class")),
                "promotion_decision": _text(
                    line.response.lineage.get("promotion_decision")
                ),
                "evaluation_version": _text(
                    line.response.lineage.get("evaluation_version")
                ),
                "release_version": _text(
                    line.response.lineage.get("release_version")
                ),
                "production_blockers": " | ".join(
                    _text(value)
                    for value in line.response.lineage.get(
                        "production_blockers", []
                    )
                    if _text(value)
                ),
                "artifact_hashes": json.dumps(
                    _governed_export_artifact_hashes(
                        line.response.lineage
                    ),
                    sort_keys=True,
                    separators=(",", ":"),
                ),
                "assumptions": " | ".join(line.assumptions),
                "exclusions": " | ".join(line.exclusions),
                "warnings": " | ".join(line.warnings),
                "warning_codes": " | ".join(line.warning_codes),
                "scope_subtotal": (
                    f"{project.scope_subtotal:.2f}"
                    if project.scope_subtotal is not None
                    else None
                ),
                "contingency": (
                    f"{project.contingency:.2f}"
                    if project.contingency is not None
                    else None
                ),
                "governed_fees_and_adjustments": f"{project.governed_fees_and_adjustments:.2f}",
                "total_with_contingency": (
                    f"{project.final_planning_total:.2f}"
                    if project.final_planning_total is not None
                    else None
                ),
                "user_adjusted_scope_subtotal": (
                    f"{project.effective_scope_subtotal:.2f}"
                    if project.effective_scope_subtotal is not None
                    else None
                ),
                "user_adjusted_contingency": (
                    f"{project.effective_contingency:.2f}"
                    if project.effective_contingency is not None
                    else None
                ),
                "user_adjusted_project_total": (
                    f"{project.effective_project_total:.2f}"
                    if project.effective_project_total is not None
                    else None
                ),
                "state": project.state_code,
                "zip_code": project.postal_code,
                "geography_identity_status": (
                    project.geography_identity.resolution_status
                ),
                "geography_identity_method": (
                    project.geography_identity.resolution_method
                ),
                "geography_identity_confidence": (
                    project.geography_identity.resolution_confidence
                ),
                "geography_identity_allocations": json.dumps(
                    [
                        {
                            "state_code": item.state_code,
                            "county_fips": item.county_fips,
                            "cbsa_code": item.cbsa_code,
                            "allocation_ratio": str(item.allocation_ratio),
                            "allocation_method": item.allocation_method,
                        }
                        for item in project.geography_identity.memberships
                    ],
                    sort_keys=True,
                    separators=(",", ":"),
                ),
                "geography_identity_vintage": (
                    project.geography_identity.crosswalk_vintage
                ),
                "geography_identity_version": (
                    project.geography_identity.crosswalk_version
                ),
                "geography_identity_sha256": (
                    project.geography_identity.crosswalk_sha256
                ),
                "geography_warnings": " | ".join(
                    project.geography_identity.ambiguity_warnings
                ),
            }
        )
        record = records[-1]
        for name in ("labor", "material", "equipment", "other"):
            item = component.get(name)
            output_name = "residual" if name == "other" else name
            if item is None:
                record[f"{output_name}_availability"] = "unavailable"
                record[f"{output_name}_trust_label"] = "Unavailable"
                record[f"{output_name}_raw_eligible_records"] = 0
                record[f"{output_name}_independent_evidence_families"] = 0
                record[f"{output_name}_contributing_source_families"] = 0
                record[f"{output_name}_contributing_sources"] = ""
                record[f"{output_name}_production_blockers"] = ""
                continue
            allocation_key = f"{output_name}_allocation"
            record[allocation_key] = (
                f"{item.extended_price:.2f}"
                if item.availability != "unavailable"
                else None
            )
            record[f"{output_name}_availability"] = item.availability
            record[f"{output_name}_trust_label"] = item.trust_label
            record[f"{output_name}_raw_eligible_records"] = item.support_count
            record[f"{output_name}_independent_evidence_families"] = (
                item.family_count
            )
            record[f"{output_name}_contributing_source_families"] = (
                item.source_count
            )
            record[f"{output_name}_contributing_sources"] = " | ".join(
                item.evidence_sources_used
            )
            record[f"{output_name}_production_blockers"] = " | ".join(
                item.production_blockers
            )
    return records


def _project_csv_bytes(project: ProjectEstimate) -> bytes:
    records = project_estimate_records(project)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(records[0]))
    writer.writeheader()
    writer.writerows(records)
    return buffer.getvalue().encode("utf-8")


def project_response_bytes(project: ProjectEstimate) -> bytes:
    """Serialize the exact calculated response used by notes and exports."""

    payload = _project_output_payload_values(
        calculation_version=project.calculation_version,
        model_fingerprint=project.fingerprint,
        state_code=project.state_code,
        postal_code=project.postal_code,
        serving_mode=project.serving_mode,
        geography=project.geography_identity,
        lines=project.lines,
        scope_subtotal=project.scope_subtotal,
        contingency=project.contingency,
        governed_fees_and_adjustments=project.governed_fees_and_adjustments,
        final_planning_total=project.final_planning_total,
        effective_scope_subtotal=project.effective_scope_subtotal,
        effective_contingency=project.effective_contingency,
        effective_project_total=project.effective_project_total,
    )
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")


def _require_project_output_integrity(project: ProjectEstimate) -> None:
    """Reject any mutated view that no longer matches calculated response bytes."""

    response_sha256 = sha256_bytes(project_response_bytes(project))
    if not hmac.compare_digest(response_sha256, project.output_fingerprint):
        raise ValueError(
            "project output no longer matches its immutable response fingerprint"
        )


def project_note_payload(project: ProjectEstimate) -> dict[str, object]:
    """Build an immutable plain-language note from exact response bytes."""

    response_sha256 = sha256_bytes(project_response_bytes(project))
    if not hmac.compare_digest(response_sha256, project.output_fingerprint):
        raise ValueError("project note response bytes do not match output fingerprint")
    line_sentences: list[str] = []
    for line in project.lines:
        sentence = (
            f"{line.scope_name}: {line.quantity} {_human(line.unit)}; "
            f"status {line.response.trust_label}."
        )
        if line.model_amount is not None:
            sentence += f" Immutable model amount ${line.model_amount:.2f}."
        else:
            sentence += " No model amount was returned."
        if line.user_override_amount is not None:
            delta = (
                f"{line.override_delta:+.2f}"
                if line.override_delta is not None
                else "unavailable"
            )
            sentence += (
                f" User override ${line.user_override_amount:.2f}; delta ${delta}; "
                f"reason: {line.user_override_reason}."
            )
        if line.amounts is not None:
            component_notes = []
            for component in line.amounts.components:
                label = (
                    "Derived residual / unallocated"
                    if component.name == "other"
                    else _human(component.name)
                )
                amount = (
                    f"${component.extended_price:.2f}"
                    if component.availability != "unavailable"
                    else "Unavailable"
                )
                component_notes.append(
                    f"{label} {amount} ({component.trust_label})"
                )
            sentence += " Component allocation: " + "; ".join(component_notes) + "."
            sentence += (
                " Learned market effect is NOT_READY with weight 0.0 and "
                "labor/nonlabor factors 1.0."
            )
        blockers = [
            _human(value)
            for value in line.response.lineage.get("production_blockers", [])
            if _text(value)
        ]
        sentence += (
            " Serving lineage: head "
            + (_text(line.response.lineage.get("selected_head")) or "unavailable")
            + "; evaluation "
            + (_text(line.response.lineage.get("evaluation_version")) or "unavailable")
            + "; blockers "
            + (", ".join(blockers) if blockers else "none")
            + "."
        )
        line_sentences.append(sentence)
    if project.final_planning_total is None:
        total_sentence = (
            "The estimator abstained for at least one line; no recommended monetary "
            "project total is present."
        )
    else:
        total_sentence = (
            f"Immutable model subtotal ${project.scope_subtotal:.2f}; contingency "
            f"${project.contingency:.2f}; model project total "
            f"${project.final_planning_total:.2f}."
        )
    if project.effective_project_total is not None and any(
        line.user_override_amount is not None for line in project.lines
    ):
        total_sentence += (
            f" User-adjusted project total ${project.effective_project_total:.2f}; "
            "this is user-entered planning evidence, not a model recommendation."
        )
    geography_sentence = (
        f"Geography identity: ZIP {project.postal_code}, state {project.state_code}, "
        f"status {project.geography_identity.resolution_status}, method "
        f"{project.geography_identity.resolution_method}, confidence "
        f"{project.geography_identity.resolution_confidence}, allocation method "
        f"{project.geography_identity.allocation_method}, vintage "
        f"{project.geography_identity.crosswalk_vintage or 'unresolved'}, version "
        f"{project.geography_identity.crosswalk_version}. Identity does not change "
        "price."
    )
    plain_language_note = " ".join(
        [
            f"Project {project.fingerprint[:16]} calculation "
            f"{project.output_fingerprint[:16]}.",
            *line_sentences,
            total_sentence,
            PREDICTIVE_INTERVAL_UNAVAILABLE + ".",
            geography_sentence,
            "Assumptions and exclusions are recorded per line in the attached export.",
            f"Full fingerprint {project.output_fingerprint}.",
        ]
    )
    return {
        "note_version": PROJECT_NOTE_VERSION,
        "project_id": f"project-{project.fingerprint[:20]}",
        "calculation_id": f"calculation-{project.output_fingerprint[:20]}",
        "model_calculation_fingerprint": project.fingerprint,
        "response_sha256": response_sha256,
        "output_fingerprint": project.output_fingerprint,
        "serving_mode": project.serving_mode,
        "state": project.state_code,
        "zip_code": project.postal_code,
        "geography_identity_status": project.geography_identity.resolution_status,
        "geography_identity_method": project.geography_identity.resolution_method,
        "geography_identity_confidence": (
            project.geography_identity.resolution_confidence
        ),
        "geography_identity_allocations": [
            {
                "state_code": item.state_code,
                "county_fips": item.county_fips,
                "cbsa_code": item.cbsa_code,
                "allocation_ratio": str(item.allocation_ratio),
                "allocation_method": item.allocation_method,
            }
            for item in project.geography_identity.memberships
        ],
        "geographic_identity_factor": "1.00",
        "learned_market_effect_status": "NOT_READY",
        "learned_market_effect_weight": "0.0",
        "geography_identity_vintage": project.geography_identity.crosswalk_vintage,
        "geography_identity_version": project.geography_identity.crosswalk_version,
        "geography_identity_sha256": project.geography_identity.crosswalk_sha256,
        "predictive_interval": PREDICTIVE_INTERVAL_UNAVAILABLE,
        "lines": project_estimate_records(project),
        "plain_language_note": plain_language_note,
    }


def _project_note_bytes(project: ProjectEstimate) -> bytes:
    return (project_note_payload(project)["plain_language_note"] + "\n").encode(
        "utf-8"
    )


def configured_paths(environ: Mapping[str, str] | None = None) -> CalculatorPaths:
    """Resolve explicit environment overrides or the documented local defaults."""

    values = os.environ if environ is None else environ
    model = Path(values.get(MODEL_PATH_ENV, str(DEFAULT_MODEL_PATH))).expanduser()
    evidence = Path(
        values.get(EVIDENCE_PATH_ENV, str(DEFAULT_EVIDENCE_PATH))
    ).expanduser()
    dispositions = Path(
        values.get(DISPOSITIONS_PATH_ENV, str(DEFAULT_DISPOSITIONS_PATH))
    ).expanduser()
    evaluation = Path(
        values.get(EVALUATION_PATH_ENV, str(DEFAULT_EVALUATION_PATH))
    ).expanduser()
    release_override = values.get(RELEASE_PATH_ENV)
    release = Path(release_override or str(DEFAULT_RELEASE_PATH)).expanduser()
    state_multipliers = Path(
        values.get(
            STATE_MULTIPLIERS_PATH_ENV,
            str(DEFAULT_STATE_MULTIPLIERS_PATH),
        )
    ).expanduser()
    expected_release_sha256 = values.get(RELEASE_SHA256_ENV)
    return CalculatorPaths(
        model=model,
        evidence=evidence,
        dispositions=dispositions,
        evaluation=evaluation,
        release=release,
        state_multipliers=state_multipliers,
        governance_policy=DEFAULT_GOVERNANCE_POLICY_PATH,
        geography_contract=Path(
            values.get(
                GEOGRAPHY_CONTRACT_PATH_ENV,
                str(DEFAULT_PROPERTY_PRICING_CONTRACT_PATH),
            )
        ).expanduser(),
        geography_crosswalk=Path(
            values.get(
                GEOGRAPHY_CROSSWALK_PATH_ENV,
                str(DEFAULT_IDENTITY_CROSSWALK_PATH),
            )
        ).expanduser(),
        expected_release_sha256=expected_release_sha256,
    )


def configured_public_paths(
    environ: Mapping[str, str] | None = None,
) -> PublicCalculatorPaths:
    """Resolve the public bundle, its manifest, and the state benchmark."""

    values = os.environ if environ is None else environ
    return PublicCalculatorPaths(
        bundle=Path(
            values.get(PUBLIC_BUNDLE_PATH_ENV, str(DEFAULT_PUBLIC_BUNDLE_PATH))
        ).expanduser(),
        manifest=Path(
            values.get(
                PUBLIC_BUNDLE_MANIFEST_PATH_ENV,
                str(DEFAULT_PUBLIC_BUNDLE_MANIFEST_PATH),
            )
        ).expanduser(),
        state_multipliers=Path(
            values.get(
                STATE_MULTIPLIERS_PATH_ENV,
                str(DEFAULT_STATE_MULTIPLIERS_PATH),
            )
        ).expanduser(),
        governance_policy=DEFAULT_GOVERNANCE_POLICY_PATH,
        geography_release=Path(
            values.get(GEOGRAPHY_RELEASE_PATH_ENV, str(DEFAULT_RELEASE_PATH))
        ).expanduser(),
        geography_contract=Path(
            values.get(
                GEOGRAPHY_CONTRACT_PATH_ENV,
                str(DEFAULT_PROPERTY_PRICING_CONTRACT_PATH),
            )
        ).expanduser(),
        geography_crosswalk=Path(
            values.get(
                GEOGRAPHY_CROSSWALK_PATH_ENV,
                str(DEFAULT_IDENTITY_CROSSWALK_PATH),
            )
        ).expanduser(),
        expected_manifest_sha256=values.get(
            PUBLIC_BUNDLE_MANIFEST_SHA256_ENV
        ),
    )


def configured_serving_asset_mode(
    environ: Mapping[str, str] | None = None,
) -> str:
    """Return the explicit serving boundary, defaulting deployments to public."""

    values = os.environ if environ is None else environ
    mode = _text(
        values.get(SERVING_ASSET_MODE_ENV, PUBLIC_DEPLOYMENT_ASSET_MODE)
    ).casefold()
    if mode not in SERVING_ASSET_MODES:
        raise CalculatorSetupError(
            f"{SERVING_ASSET_MODE_ENV} must be one of {sorted(SERVING_ASSET_MODES)}"
        )
    return mode


def sha256_file(path: Path) -> str:
    """Return the SHA-256 digest without loading a private table into logs."""

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(payload: bytes) -> str:
    """Return the SHA-256 digest of the exact bytes supplied to a parser."""

    return hashlib.sha256(payload).hexdigest()


def governed_release_projection(payload: Mapping[str, object]) -> dict[str, object]:
    """Return the canonical, path-free release facts that govern result bytes.

    The exact source manifest remains independently pinned at both serving
    boundaries.  This projection removes repository/deployment locations and
    the display-only state benchmark while retaining code and artifact hashes.
    Unknown top-level fields cannot silently create a second release identity.
    """

    try:
        normalized = json.loads(
            json.dumps(payload, allow_nan=False, separators=(",", ":"))
        )
    except (TypeError, ValueError) as exc:
        raise CalculatorSetupError("the release manifest is not canonical JSON") from exc
    if not isinstance(normalized, dict):
        raise CalculatorSetupError("the release manifest must be a JSON object")

    governed_top_level_fields = (
        "architecture",
        "artifacts",
        "effective_at",
        "effective_at_semantic",
        "evaluation_version",
        "generator_version",
        "governance_policy",
        "head_serving_policies",
        "input_fingerprint",
        "limitations",
        "model",
        "population",
        "release_version",
        "schema_version",
        "source_governance",
    )
    normalized = {
        field: normalized[field]
        for field in governed_top_level_fields
        if field in normalized
    }

    inputs = normalized.get("input_fingerprint")
    if isinstance(inputs, list):
        normalized["input_fingerprint"] = sorted(
            [
                {
                    "sha256": item.get("sha256"),
                    "version": item.get("version"),
                }
            for item in inputs
            if not (
                isinstance(item, dict)
                and _text(item.get("path"))
                == DEFAULT_STATE_MULTIPLIERS_RELEASE_PATH
            )
            if isinstance(item, dict)
            ],
            key=lambda item: (
                _text(item.get("sha256")),
                _text(item.get("version")),
            ),
        )

    def remove_path_fields(value: object) -> object:
        if isinstance(value, dict):
            return {
                key: remove_path_fields(child)
                for key, child in value.items()
                if "path" not in key.casefold()
                and key
                not in {
                    "streamlit_deployment_entrypoint",
                    "streamlit_entrypoint",
                }
            }
        if isinstance(value, list):
            return [remove_path_fields(child) for child in value]
        return value

    normalized = remove_path_fields(normalized)
    assert isinstance(normalized, dict)
    architecture = normalized.get("architecture")
    if isinstance(architecture, dict):
        display_only_keys = {
            "provisional_benchmark_overlay_version",
            "state_adjustment_accuracy_claim",
            "state_adjustment_applied_after_model_lookup",
            "state_adjustment_validation_status",
            "state_adjustment_version",
            "streamlit_default_state_multipliers_path",
            "streamlit_state_multipliers_path_environment_variable",
            "streamlit_release_hash_binding",
        }
        for key in display_only_keys:
            architecture.pop(key, None)

    return normalized


def governed_release_fingerprint(payload: Mapping[str, object]) -> str:
    """Hash the single canonical, path-free governed-release projection."""

    normalized = governed_release_projection(payload)

    serialized = json.dumps(
        {
            "fingerprint_version": GOVERNED_RELEASE_FINGERPRINT_VERSION,
            "release": normalized,
        },
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return sha256_bytes(serialized)


def _read_artifact_bytes(path: Path, *, label: str) -> bytes:
    """Read one governed artifact once so validation and parsing share bytes."""

    try:
        return path.read_bytes()
    except OSError as exc:
        raise CalculatorSetupError(f"{label} is unreadable: {exc}") from exc


def _read_public_artifact_bytes(path: Path, *, label: str) -> bytes:
    """Read a public-lane input without disclosing its filesystem location."""

    try:
        return path.read_bytes()
    except OSError as exc:
        raise CalculatorSetupError(
            f"required public deployment input is unreadable: {label}"
        ) from exc


def _json_object_from_bytes(
    payload: bytes,
    *,
    label: str,
) -> Mapping[str, object]:
    """Decode one JSON object from already hash-bound bytes."""

    try:
        decoded = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CalculatorSetupError(f"{label} is unreadable: {exc}") from exc
    if not isinstance(decoded, Mapping):
        raise CalculatorSetupError(f"{label} root must be an object")
    return decoded


def _geography_identity_binding_from_bytes(
    *,
    release_bytes: bytes,
    contract_bytes: bytes,
    crosswalk_bytes: bytes,
) -> GeographyIdentityBinding:
    """Validate one exact identity contract/crosswalk pair against a release."""

    try:
        release = json.loads(release_bytes.decode("utf-8"))
        contract = json.loads(contract_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CalculatorSetupError(
            "governed geography identity inputs are unreadable"
        ) from exc
    if not isinstance(release, Mapping) or not isinstance(contract, Mapping):
        raise CalculatorSetupError("governed geography identity inputs are invalid")
    architecture = release.get("architecture")
    geography = contract.get("geography")
    if not isinstance(architecture, Mapping) or not isinstance(geography, Mapping):
        raise CalculatorSetupError("governed geography identity inputs are invalid")
    # Loading still verifies the exact container bytes independently.  ZIP
    # identity binds only the governed release view so a display benchmark
    # refresh cannot change request or output fingerprints.
    release_sha256 = governed_release_fingerprint(release)
    contract_sha256 = sha256_bytes(contract_bytes)
    crosswalk_sha256 = sha256_bytes(crosswalk_bytes)
    contract_version = _text(contract.get("schema_version"))
    crosswalk_version = _text(geography.get("zip_crosswalk_version"))
    required_release_binding = {
        "geography_identity_contract_path": (
            "data/reference/property_pricing_contract.v1.json"
        ),
        "geography_identity_contract_sha256": contract_sha256,
        "geography_identity_contract_version": PROPERTY_PRICING_CONTRACT_VERSION,
        "geography_identity_crosswalk_path": (
            "data/reference/k5_zip_county_cbsa_crosswalk.csv"
        ),
        "geography_identity_crosswalk_sha256": crosswalk_sha256,
        "geography_identity_crosswalk_version": IDENTITY_CROSSWALK_VERSION,
        "geography_identity_has_price_effect": False,
    }
    if any(
        architecture.get(field) != expected
        for field, expected in required_release_binding.items()
    ):
        raise CalculatorSetupError(
            "governed geography identity release binding is stale"
        )
    if (
        contract_version != PROPERTY_PRICING_CONTRACT_VERSION
        or _text(geography.get("zip_crosswalk_path"))
        != "data/reference/k5_zip_county_cbsa_crosswalk.csv"
        or _text(geography.get("zip_crosswalk_sha256")).casefold()
        != crosswalk_sha256
        or crosswalk_version != IDENTITY_CROSSWALK_VERSION
    ):
        raise CalculatorSetupError(
            "governed geography identity contract binding is stale"
        )
    try:
        frame = pd.read_csv(io.BytesIO(crosswalk_bytes), dtype="string")
    except (OSError, UnicodeDecodeError, pd.errors.ParserError, ValueError) as exc:
        raise CalculatorSetupError(
            "governed geography identity crosswalk is unreadable"
        ) from exc
    required_columns = {"zip_code", "state", "county_fips", "cbsa_code"}
    if not required_columns.issubset(frame.columns):
        raise CalculatorSetupError(
            "governed geography identity crosswalk is invalid"
        )
    fingerprint = _stable_sha256(
        {
            "binding_contract": "calculator-geography-release-binding.v1",
            "release_sha256": release_sha256,
            "contract_sha256": contract_sha256,
            "contract_version": contract_version,
            "crosswalk_sha256": crosswalk_sha256,
            "crosswalk_version": crosswalk_version,
        }
    )
    return GeographyIdentityBinding(
        release_sha256=release_sha256,
        contract_sha256=contract_sha256,
        contract_version=contract_version,
        crosswalk_sha256=crosswalk_sha256,
        crosswalk_version=crosswalk_version,
        contract_bytes=contract_bytes,
        crosswalk_bytes=crosswalk_bytes,
        fingerprint=fingerprint,
    )


def _load_default_geography_identity_binding() -> GeographyIdentityBinding:
    """Load default identity inputs with path-free fail-closed errors."""

    try:
        release_bytes = DEFAULT_RELEASE_PATH.read_bytes()
        contract_bytes = DEFAULT_PROPERTY_PRICING_CONTRACT_PATH.read_bytes()
        crosswalk_bytes = DEFAULT_IDENTITY_CROSSWALK_PATH.read_bytes()
    except OSError as exc:
        raise CalculatorSetupError(
            "governed geography identity inputs are unavailable"
        ) from exc
    return _geography_identity_binding_from_bytes(
        release_bytes=release_bytes,
        contract_bytes=contract_bytes,
        crosswalk_bytes=crosswalk_bytes,
    )


def _state_multipliers_from_bytes(
    payload: bytes,
) -> dict[str, StateMultiplierRecord]:
    """Parse the governed state table from the exact hash-validated bytes."""

    try:
        text = payload.decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(text, newline="")))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise CalculatorSetupError(
            f"governed state multiplier table is unreadable: {exc}"
        ) from exc
    records: dict[str, StateMultiplierRecord] = {}
    try:
        for row in rows:
            record = StateMultiplierRecord.model_validate(row)
            if record.state in records:
                raise ValueError(f"duplicate state multiplier: {record.state}")
            records[record.state] = record
    except ValueError as exc:
        raise CalculatorSetupError(
            f"governed state multiplier table is unreadable: {exc}"
        ) from exc
    if not records:
        raise CalculatorSetupError(
            "governed state multiplier table is unreadable: table cannot be empty"
        )
    return records


def _text(value: object) -> str:
    if value is None or value is pd.NA:
        return ""
    try:
        if bool(pd.isna(value)):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _governed_export_artifact_hashes(
    lineage: Mapping[str, object],
) -> dict[str, object]:
    """Return arithmetic/evidence bindings without UI-only benchmark assets."""

    raw = lineage.get("artifact_hashes", {})
    if not isinstance(raw, Mapping):
        return {}
    excluded = {"release_manifest", "state_adjustment", "state_multipliers"}
    return {
        str(key): value
        for key, value in raw.items()
        if str(key) not in excluded
    }


def _validate_model_payload(payload: Mapping[str, object]) -> None:
    if payload.get("schema_version") != MODEL_ARTIFACT_VERSION:
        raise CalculatorSetupError(
            "the model is not a supported governed unified-pricing artifact"
        )
    heads = payload.get("heads")
    if not isinstance(heads, Mapping):
        raise CalculatorSetupError("the unified model artifact has no governed heads")
    if not heads:
        raise CalculatorSetupError("the unified model artifact has no estimator heads")
    prediction_features = {
        _text(value) for value in payload.get("prediction_features", [])  # type: ignore[arg-type]
    }
    forbidden_geo = sorted(prediction_features.intersection(_GEOGRAPHIC_FIELDS))
    if forbidden_geo:
        raise CalculatorSetupError(
            "the model artifact contains unapproved geographic prediction features: "
            + ", ".join(forbidden_geo)
        )
    for partition, raw_head in heads.items():
        if not isinstance(raw_head, Mapping):
            raise CalculatorSetupError(f"model head {partition!r} is malformed")
        source_mass = raw_head.get("source_mass", {})
        if not isinstance(source_mass, Mapping):
            raise CalculatorSetupError(f"model head {partition!r} has invalid lineage")
        forbidden = sorted(
            _text(source)
            for source in source_mass
            if _FORBIDDEN_SOURCE_PATTERN.search(_text(source))
        )
        if forbidden:
            raise CalculatorSetupError(
                "synthetic evidence is forbidden from calculator model heads: "
                + ", ".join(forbidden)
            )


def _validate_release_payload(
    payload: Mapping[str, object],
    *,
    model_sha256: str,
    evidence_sha256: str,
    dispositions_sha256: str,
    evaluation_sha256: str,
    state_multipliers_sha256: str,
    governance_policy_sha256: str,
) -> dict[str, Mapping[str, object]]:
    """Bind both local serving artifacts to the tracked release decision."""

    if payload.get("schema_version") != RELEASE_MANIFEST_VERSION:
        raise CalculatorSetupError(
            "the unified pricing release manifest has an unsupported schema"
        )
    if payload.get("release_version") != RELEASE_VERSION:
        raise CalculatorSetupError("the unified pricing release version is unsupported")
    evaluation_version = _text(payload.get("evaluation_version"))
    if not evaluation_version:
        raise CalculatorSetupError("the unified pricing release lacks evaluation version")
    architecture = payload.get("architecture")
    if not isinstance(architecture, Mapping):
        raise CalculatorSetupError("the unified pricing release lacks architecture")
    required_architecture = {
        "application_count": 1,
        "estimator_artifact_count": 1,
        "cross_partition_pooling": False,
        "geography_is_prediction_feature": False,
        "raw_source_metadata_unconstrained_prediction_allowed": False,
        "accuracy_claim": False,
        "production_database_writes_authorized": False,
        "streamlit_calculator_version": CALCULATOR_VERSION,
        "streamlit_allowance_calculation_version": ALLOWANCE_CALCULATION_VERSION,
        "streamlit_project_calculation_version": PROJECT_CALCULATION_VERSION,
        "streamlit_project_note_version": PROJECT_NOTE_VERSION,
        "streamlit_project_output_fingerprint_version": (
            PROJECT_OUTPUT_FINGERPRINT_VERSION
        ),
        "streamlit_default_workflow": "Project",
        "streamlit_available_workflows": ["Project", "Quick estimator"],
        "streamlit_multi_scope_project_enabled": True,
        "streamlit_contingency_rate": str(CONTINGENCY_RATE),
        "streamlit_stale_result_blocking": True,
        "lookup_cell_source_lineage_required": True,
        "streamlit_default_serving_mode": GOVERNED_RECOMMENDATION,
        "streamlit_available_serving_modes": [
            GOVERNED_RECOMMENDATION,
            INTERNAL_RESEARCH,
        ],
        "head_serving_policy_version": HEAD_SERVING_POLICY_VERSION,
        "release_governance_policy_version": GOVERNANCE_POLICY_VERSION,
        "streamlit_asset_mode_environment_variable": SERVING_ASSET_MODE_ENV,
        "streamlit_default_asset_mode": PUBLIC_DEPLOYMENT_ASSET_MODE,
        "streamlit_private_local_mode_requires_explicit_selection": True,
        "streamlit_deployment_entrypoint": "scripts/run_unified_pricing_app.py",
        "streamlit_direct_launch_supported": False,
        "streamlit_launcher_preflight_attestation_version": (
            LAUNCHER_PREFLIGHT_ATTESTATION_VERSION
        ),
        "streamlit_default_evaluation_path": (
            "data/processed/pricing/unified_pricing_evaluation.v1.json"
        ),
        "streamlit_evaluation_path_environment_variable": EVALUATION_PATH_ENV,
        "public_lookup_disclosure_policy_version": (
            PUBLIC_LOOKUP_DISCLOSURE_POLICY_VERSION
        ),
        "public_lookup_minimum_row_count": PUBLIC_LOOKUP_MINIMUM_ROW_COUNT,
        "public_lookup_minimum_family_count": (
            PUBLIC_LOOKUP_MINIMUM_FAMILY_COUNT
        ),
        "public_lookup_singleton_cells_allowed": False,
        "public_lookup_published_levels": list(PUBLIC_LOOKUP_PUBLISHED_LEVELS),
        "public_lookup_complementary_suppression_policy": (
            PUBLIC_LOOKUP_COMPLEMENTARY_SUPPRESSION_POLICY
        ),
        "public_choice_disclosure_policy_version": (
            PUBLIC_CHOICE_DISCLOSURE_POLICY_VERSION
        ),
        "public_choice_minimum_row_count": PUBLIC_CHOICE_MINIMUM_ROW_COUNT,
        "public_choice_minimum_family_count": PUBLIC_CHOICE_MINIMUM_FAMILY_COUNT,
        "public_choice_singleton_projections_allowed": False,
        "public_choice_description_policy": PUBLIC_CHOICE_DESCRIPTION_POLICY,
        "public_choice_identifier_policy": PUBLIC_CHOICE_IDENTIFIER_POLICY,
        "public_lookup_value_policy_version": PUBLIC_LOOKUP_VALUE_POLICY_VERSION,
        "public_lookup_monetary_bucket_width": str(
            PUBLIC_LOOKUP_MONETARY_BUCKET_WIDTH
        ),
        "public_lookup_productivity_bucket_width": str(
            PUBLIC_LOOKUP_PRODUCTIVITY_BUCKET_WIDTH
        ),
        "public_lookup_private_target_value_reproduction_allowed": False,
        "streamlit_product_head_roles": sorted(PRODUCT_HEAD_ROLES),
        "streamlit_release_hash_binding": (
            "full manifest and state-adjustment hashes validate loading only; "
            "governed response and export lineage uses the display-filtered "
            "governed release fingerprint"
        ),
        "streamlit_governed_release_fingerprint_version": (
            GOVERNED_RELEASE_FINGERPRINT_VERSION
        ),
        "component_breakdown_is_non_additive": True,
        "component_breakdown_reconciles_to_all_in_base": True,
        "geography_market_contract_path": (
            "data/contracts/governance/geography_market_challenger.v1.json"
        ),
        "geography_market_contract_version": "geography-market-governance.v1",
        "geography_market_evaluation_path": (
            "reports/geography_market_challenger.v1.json"
        ),
        "geography_market_evaluation_version": (
            "geography-market-challenger-report.v1"
        ),
        "geography_identity_layer_version": "calculator-geography-identity.v2",
        "provisional_benchmark_overlay_version": (
            PROVISIONAL_BENCHMARK_OVERLAY_VERSION
        ),
        "learned_market_effect_version": LEARNED_MARKET_EFFECT_VERSION,
        "learned_market_effect_status": "NOT_READY",
        "learned_market_effect_weight": 0.0,
        "learned_market_effect_production_promoted": False,
        "account_personalization_contract_path": (
            "data/contracts/governance/account_personalization_research.v1.json"
        ),
        "account_personalization_contract_sha256": sha256_file(
            DEFAULT_ACCOUNT_PERSONALIZATION_CONTRACT_PATH
        ),
        "account_personalization_contract_version": (
            ACCOUNT_PERSONALIZATION_CONTRACT_VERSION
        ),
        "account_personalization_report_path": (
            "reports/account_personalization_research.v1.json"
        ),
        "account_personalization_report_sha256": sha256_file(
            DEFAULT_ACCOUNT_PERSONALIZATION_REPORT_PATH
        ),
        "account_personalization_report_version": (
            ACCOUNT_PERSONALIZATION_REPORT_VERSION
        ),
        "account_personalization_status": "NOT_READY",
        "account_personalization_enabled_by_default": False,
        "account_personalization_production_enabled": False,
        "account_personalization_current_eligible_outcomes": 0,
        "account_personalization_applied_factor": 1.0,
        "account_personalization_preserves_baseline_bytes": True,
    }
    for field, expected in required_architecture.items():
        if architecture.get(field) != expected:
            raise CalculatorSetupError(
                f"the unified pricing release has an invalid {field} control"
            )
    governance_policy = payload.get("governance_policy")
    if governance_policy != {
        "path": GOVERNANCE_POLICY_RELATIVE_PATH,
        "schema_version": GOVERNANCE_POLICY_SCHEMA_VERSION,
        "version": GOVERNANCE_POLICY_VERSION,
        "sha256": governance_policy_sha256,
        "authority": (
            "procedural_rules_only_current_release_facts_remain_in_this_manifest"
        ),
    }:
        raise CalculatorSetupError(
            "the unified pricing release has stale governance-policy lineage"
        )
    if payload.get("generator_version") != "unified-pricing-release-builder.v2":
        raise CalculatorSetupError("the unified pricing release generator is unsupported")
    artifacts = payload.get("artifacts")
    if not isinstance(artifacts, Mapping):
        raise CalculatorSetupError("the unified pricing release lacks artifact lineage")
    expected = {
        "model": model_sha256,
        "evaluation": evaluation_sha256,
        "canonical_evidence": evidence_sha256,
        "dispositions": dispositions_sha256,
    }
    for name, actual_hash in expected.items():
        record = artifacts.get(name)
        if not isinstance(record, Mapping):
            raise CalculatorSetupError(
                f"the unified pricing release lacks the {name} artifact record"
            )
        pinned_hash = _text(record.get("sha256")).casefold()
        if not re.fullmatch(r"[0-9a-f]{64}", pinned_hash):
            raise CalculatorSetupError(
                f"the unified pricing release has an invalid {name} SHA-256"
            )
        if pinned_hash != actual_hash:
            raise CalculatorSetupError(
                f"the local {name} artifact does not match the tracked release"
            )
    state_adjustment = payload.get("state_adjustment")
    if not isinstance(state_adjustment, Mapping):
        raise CalculatorSetupError(
            "the unified pricing release lacks governed state-adjustment lineage"
        )
    required_state_controls = {
        "path": DEFAULT_STATE_MULTIPLIERS_RELEASE_PATH,
        "version": STATE_MULTIPLIER_VERSION,
        "sha256": state_multipliers_sha256,
        "row_count": 50,
        "baseline_state": "FL",
        "baseline_multiplier": "1.00000000",
        "geography_level": "state",
        "validation_status": "provisional_benchmark_adjustment",
        "cost_role": "benchmark_prior",
        "eligible_for_training_truth": False,
        "applied_after_model_lookup": False,
        "model_prediction_feature": False,
    }
    for field, expected_value in required_state_controls.items():
        if state_adjustment.get(field) != expected_value:
            raise CalculatorSetupError(
                f"the unified pricing release has an invalid state-adjustment {field}"
            )
    input_fingerprint = payload.get("input_fingerprint")
    if not isinstance(input_fingerprint, list):
        raise CalculatorSetupError(
            "the unified pricing release lacks tracked input fingerprints"
        )
    required_input_fingerprints = {
        CALCULATOR_RELEASE_PATH: {
            "sha256": sha256_file(Path(__file__).resolve()),
            "version": CALCULATOR_VERSION,
        },
        DEFAULT_STATE_MULTIPLIERS_RELEASE_PATH: {
            "sha256": state_multipliers_sha256,
            "version": STATE_MULTIPLIER_VERSION,
        },
    }
    for required_path, expected_record in required_input_fingerprints.items():
        matching_inputs = [
            item
            for item in input_fingerprint
            if isinstance(item, Mapping)
            and _text(item.get("path")) == required_path
        ]
        if len(matching_inputs) != 1:
            raise CalculatorSetupError(
                "the unified pricing release must contain exactly one tracked input "
                f"fingerprint for {required_path}"
            )
        record = matching_inputs[0]
        for field, expected_value in expected_record.items():
            if record.get(field) != expected_value:
                raise CalculatorSetupError(
                    "the unified pricing release has an invalid tracked input "
                    f"{field} for {required_path}"
                )
    raw_policies = payload.get("head_serving_policies")
    if not isinstance(raw_policies, Mapping):
        raise CalculatorSetupError(
            "the unified pricing release lacks head-specific serving policy"
        )
    policies = {
        _text(partition).casefold(): dict(policy)
        for partition, policy in raw_policies.items()
        if isinstance(policy, Mapping)
    }
    if len(policies) != len(raw_policies):
        raise CalculatorSetupError("the unified pricing release has malformed head policy")
    try:
        validate_head_serving_policies(policies)
        validate_release_promotion_summary(architecture, policies)
    except ValueError as exc:
        raise CalculatorSetupError(f"invalid head serving policy: {exc}") from exc
    current_hashes = {
        "model": model_sha256,
        "evaluation": evaluation_sha256,
        "canonical_evidence": evidence_sha256,
        "dispositions": dispositions_sha256,
        "state_adjustment": state_multipliers_sha256,
    }
    release_model = payload.get("model")
    head_results = (
        release_model.get("head_results")
        if isinstance(release_model, Mapping)
        else None
    )
    if not isinstance(head_results, Mapping):
        raise CalculatorSetupError("the unified pricing release lacks head results")
    for partition, policy in policies.items():
        if policy.get("release_version") != RELEASE_VERSION:
            raise CalculatorSetupError(
                f"head policy {partition!r} is stale for the trusted release"
            )
        if policy.get("evaluation_version") != evaluation_version:
            raise CalculatorSetupError(
                f"head policy {partition!r} is stale for the trusted evaluation"
            )
        head_result = head_results.get(partition)
        evaluated_decision = (
            head_result.get("promotion_decision")
            if isinstance(head_result, Mapping)
            else None
        )
        if not isinstance(evaluated_decision, Mapping):
            raise CalculatorSetupError(
                f"head policy {partition!r} lacks matching evaluation decision"
            )
        expected_decision = {
            "classification": policy.get("classification"),
            "decision": policy.get("evaluation_decision"),
            "reason_codes": policy.get("decision_reason_codes"),
        }
        if any(
            evaluated_decision.get(field) != expected
            for field, expected in expected_decision.items()
        ):
            raise CalculatorSetupError(
                f"head policy {partition!r} conflicts with its evaluation decision"
            )
        bindings = policy.get("artifact_hash_bindings")
        assert isinstance(bindings, Mapping)
        for name, current_hash in current_hashes.items():
            binding = bindings.get(name)
            assert isinstance(binding, Mapping)
            requirement = _text(binding.get("requirement"))
            bound_hash = _text(binding.get("sha256")).casefold()
            if requirement == "required" and bound_hash != current_hash:
                raise CalculatorSetupError(
                    f"head policy {partition!r} has stale {name} hash evidence"
                )
            if requirement == "optional" and bound_hash and bound_hash != current_hash:
                raise CalculatorSetupError(
                    f"head policy {partition!r} has inconsistent optional {name} hash"
                )
    return policies


def _source_display_name(value: object) -> str:
    text = _text(value).casefold()
    approved_display_names = {
        display.casefold(): display
        for display in PUBLIC_SOURCE_DISPLAY_NAMES.values()
    }
    return PUBLIC_SOURCE_DISPLAY_NAMES.get(
        text, approved_display_names.get(text, _human(text))
    )


def _controlled_scope_label(row: pd.Series) -> str:
    """Render one complete priced scope variant behind a single selector."""

    name = _text(row.get("description_normalized")) or _human(row.get("scope_id"))
    action = _human(row.get("work_action"))
    tier = _text(row.get("finish_tier"))
    material = _text(row.get("material_class"))
    qualifiers = [action]
    if tier and tier.casefold() not in {"unknown", "unspecified"}:
        qualifiers.append(_human(tier))
    if material and material.casefold() not in {"unknown", "unspecified"}:
        qualifiers.append(_human(material))
    target = HEAD_DISPLAY_LABELS.get(
        _text(row.get("compatibility_partition")),
        _human(row.get("compatibility_partition")),
    )
    source = _source_display_name(row.get("source_system"))
    return f"{name} — {' · '.join(qualifiers)} · {target} [{source}]"


def _controlled_scope_key(row: pd.Series) -> str:
    """Return a stable identity for every non-unit model input in a choice."""

    fields = (
        "compatibility_partition",
        "target_kind",
        "currency",
        "scope_id",
        "scope_namespace",
        "scope_catalog_version",
        "source_scope_key",
        "canonical_scope_key",
        "source_system",
        "source_role",
        "category_normalized",
        "description_normalized",
        "work_action",
        "finish_tier",
        "material_class",
    )
    payload = {field: _text(row.get(field)) for field in fields}
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _public_choice_projection_sha256(row: pd.Series) -> str:
    """Bind a public choice identifier only to its sanitized public fields."""

    projection: dict[str, object] = {}
    for field in PUBLIC_CHOICE_PROJECTION_FIELDS:
        value = row.get(field)
        try:
            missing = value is None or bool(pd.isna(value))
        except (TypeError, ValueError):
            missing = value is None
        if missing:
            projection[field] = None
        elif hasattr(value, "item"):
            projection[field] = value.item()
        else:
            projection[field] = value
    serialized = json.dumps(
        projection,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def build_governed_choices(
    evidence: pd.DataFrame,
    model_payload: Mapping[str, object],
    *,
    admitted_evidence_ids: frozenset[str],
    head_policies: Mapping[str, Mapping[str, object]],
    include_support_lineage: bool = False,
) -> pd.DataFrame:
    """Build requests from the exact precomputed estimator dispositions.

    ``include_support_lineage`` is reserved for the in-memory public-bundle
    disclosure check.  Those identifiers are consumed before serialization and
    remain forbidden in every public choice record.
    """

    required_lineage = {"evidence_record_id"}
    if include_support_lineage:
        required_lineage.add("evidence_family_id")
    missing = (REQUIRED_CHOICE_COLUMNS | required_lineage).difference(evidence.columns)
    if missing:
        raise CalculatorSetupError(
            f"canonical evidence is missing calculator fields: {sorted(missing)}"
        )
    evidence_ids = evidence["evidence_record_id"].astype("string")
    if evidence_ids.isna().any() or evidence_ids.duplicated().any():
        raise CalculatorSetupError(
            "canonical evidence identifiers are missing or duplicated"
        )
    governed = evidence.loc[evidence_ids.isin(admitted_evidence_ids)].copy()
    if len(governed) != len(admitted_evidence_ids):
        raise CalculatorSetupError(
            "admitted dispositions do not resolve one-to-one to canonical evidence"
        )

    heads = model_payload.get("heads", {})
    assert isinstance(heads, Mapping)
    allowed_partitions = {
        partition
        for partition, policy in head_policies.items()
        if partition in heads and _text(policy.get("head_role")) in PRODUCT_HEAD_ROLES
    }
    partition = governed["compatibility_partition"].astype("string").str.casefold()
    target_kind = governed["target_kind"].astype("string").str.casefold()
    unit = governed["normalized_unit"].astype("string").str.strip()
    action = governed["work_action"].astype("string").str.strip()
    source_scope = governed["source_scope_key"].astype("string").str.strip()
    canonical_scope = governed["canonical_scope_key"].astype("string").str.strip()
    source_identity = (
        governed["source_system"].fillna("").astype(str)
        + " "
        + governed["source_role"].fillna("").astype(str)
    )
    mask = (
        partition.isin(allowed_partitions)
        & target_kind.eq("unit_cost")
        & unit.notna()
        & unit.ne("")
        & action.notna()
        & action.ne("")
        & (source_scope.notna() | canonical_scope.notna())
        & (source_scope.ne("") | canonical_scope.ne(""))
        & ~source_identity.str.contains(_FORBIDDEN_SOURCE_PATTERN, na=False)
    )
    selected_columns = set(REQUIRED_CHOICE_COLUMNS)
    if include_support_lineage:
        selected_columns.update({"evidence_record_id", "evidence_family_id"})
    choices = governed.loc[mask, sorted(selected_columns)].copy()

    # A prior is shown only if the exact table records an approved adjustment.
    prior = choices["source_role"].astype("string").str.casefold().eq(
        "static_catalog_prior"
    )
    adjustment = (
        choices["price_adjustment_status"].astype("string").str.casefold()
    )
    approved_adjustment = adjustment.isin(
        {
            "approved",
            "applied_and_approved",
            "cpi_adjusted_approved",
            "current_no_adjustment_required",
        }
    )
    choices = choices.loc[~prior | approved_adjustment].copy()
    if choices.empty:
        raise CalculatorSetupError(
            "the governed model and canonical table share no product-head choices"
        )

    choices["controlled_scope_key"] = choices.apply(_controlled_scope_key, axis=1)
    choices["controlled_scope_label"] = choices.apply(
        _controlled_scope_label, axis=1
    )
    feature_columns = [
        *(
            ["evidence_record_id", "evidence_family_id"]
            if include_support_lineage
            else []
        ),
        "compatibility_partition",
        "target_kind",
        "currency",
        "scope_id",
        "scope_namespace",
        "scope_catalog_version",
        "source_scope_key",
        "canonical_scope_key",
        "source_system",
        "source_role",
        "category_normalized",
        "description_normalized",
        "work_action",
        "normalized_unit",
        "finish_tier",
        "material_class",
        "controlled_scope_key",
        "controlled_scope_label",
    ]
    choices = choices.loc[:, feature_columns].drop_duplicates()
    return choices.sort_values(
        [
            "compatibility_partition",
            "controlled_scope_label",
            "controlled_scope_key",
            "work_action",
            "normalized_unit",
            "finish_tier",
            "material_class",
        ],
        kind="mergesort",
        na_position="last",
    ).reset_index(drop=True)


def _load_calculator_assets_from_bytes(
    *,
    model_path: str,
    evidence_path: str,
    dispositions_path: str,
    evaluation_path: str,
    release_path: str,
    state_multipliers_path: str,
    geography_contract_path: str,
    geography_crosswalk_path: str,
    model_sha256: str,
    evidence_sha256: str,
    dispositions_sha256: str,
    evaluation_sha256: str,
    state_multipliers_sha256: str,
    governance_policy_sha256: str,
    geography_contract_sha256: str,
    geography_crosswalk_sha256: str,
    release_manifest_sha256: str,
    expected_admitted_count: int,
    head_policies_json: str,
    _model_bytes: bytes,
    _evidence_bytes: bytes,
    _dispositions_bytes: bytes,
    _evaluation_bytes: bytes,
    _release_bytes: bytes,
    _state_multipliers_bytes: bytes,
    _governance_policy_bytes: bytes,
    _geography_contract_bytes: bytes,
    _geography_crosswalk_bytes: bytes,
) -> CalculatorAssets:
    """Load expensive table state once for an exact content-hash tuple."""

    resolved = CalculatorPaths(
        model=Path(model_path),
        evidence=Path(evidence_path),
        dispositions=Path(dispositions_path),
        evaluation=Path(evaluation_path),
        release=Path(release_path),
        state_multipliers=Path(state_multipliers_path),
        governance_policy=DEFAULT_GOVERNANCE_POLICY_PATH,
        geography_contract=Path(geography_contract_path),
        geography_crosswalk=Path(geography_crosswalk_path),
        expected_release_sha256=release_manifest_sha256,
    )
    exact_artifacts = (
        ("model", _model_bytes, model_sha256),
        ("evidence", _evidence_bytes, evidence_sha256),
        ("dispositions", _dispositions_bytes, dispositions_sha256),
        ("evaluation", _evaluation_bytes, evaluation_sha256),
        ("release", _release_bytes, release_manifest_sha256),
        ("state multipliers", _state_multipliers_bytes, state_multipliers_sha256),
        ("governance policy", _governance_policy_bytes, governance_policy_sha256),
        (
            "geography identity contract",
            _geography_contract_bytes,
            geography_contract_sha256,
        ),
        (
            "geography identity crosswalk",
            _geography_crosswalk_bytes,
            geography_crosswalk_sha256,
        ),
    )
    for label, artifact_bytes, expected_sha256 in exact_artifacts:
        if sha256_bytes(artifact_bytes) != expected_sha256:
            raise CalculatorSetupError(
                f"the exact {label} bytes do not match their governed SHA-256"
            )
    payload = _json_object_from_bytes(
        _model_bytes,
        label="unified model artifact",
    )
    release_payload = _json_object_from_bytes(
        _release_bytes,
        label="unified pricing release manifest",
    )
    evaluation_payload = _json_object_from_bytes(
        _evaluation_bytes,
        label="unified pricing evaluation artifact",
    )
    governance_policy = _json_object_from_bytes(
        _governance_policy_bytes,
        label="unified pricing governance policy",
    )
    geography_identity_binding = _geography_identity_binding_from_bytes(
        release_bytes=_release_bytes,
        contract_bytes=_geography_contract_bytes,
        crosswalk_bytes=_geography_crosswalk_bytes,
    )
    try:
        validate_governance_policy(governance_policy)
    except ValueError as exc:
        raise CalculatorSetupError(f"invalid governance policy: {exc}") from exc
    _validate_model_payload(payload)
    if evaluation_payload.get("evidence_frame_sha256") != evidence_sha256:
        raise CalculatorSetupError(
            "evaluation fingerprint does not match canonical evidence"
        )
    if evaluation_payload.get("model_version") != payload.get("model_version"):
        raise CalculatorSetupError(
            "evaluation model version does not match the governed model"
        )
    if evaluation_payload.get("training_governance_controls") != payload.get(
        "training_governance_controls"
    ):
        raise CalculatorSetupError(
            "evaluation training controls do not match the governed model"
        )
    if evaluation_payload.get("head_evaluation_report_version") != (
        release_payload.get("evaluation_version")
    ):
        raise CalculatorSetupError(
            "evaluation report version does not match the tracked release"
        )
    try:
        raw_head_policies = json.loads(head_policies_json)
    except json.JSONDecodeError as exc:  # pragma: no cover - caller serializes this
        raise CalculatorSetupError("cached head serving policy is unreadable") from exc
    if not isinstance(raw_head_policies, Mapping):
        raise CalculatorSetupError("cached head serving policy is malformed")
    head_policies = {
        _text(partition).casefold(): dict(policy)
        for partition, policy in raw_head_policies.items()
        if isinstance(policy, Mapping)
    }

    evidence_lineage = payload.get("evidence_table")
    if not isinstance(evidence_lineage, Mapping):
        raise CalculatorSetupError(
            "model artifact is missing canonical evidence-table lineage"
        )
    expected_hash = _text(evidence_lineage.get("sha256")).casefold()
    if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
        raise CalculatorSetupError("model evidence-table SHA-256 is missing or invalid")
    model_evidence_hash = _text(payload.get("evidence_frame_sha256")).casefold()
    if model_evidence_hash != expected_hash:
        raise CalculatorSetupError(
            "model fingerprint and evidence-table lineage hash disagree"
        )
    if evidence_sha256 != expected_hash:
        raise CalculatorSetupError(
            "canonical pricing evidence hash does not match the governed model"
        )

    try:
        evidence = pd.read_csv(
            io.BytesIO(_evidence_bytes),
            dtype="string",
            usecols=sorted(REQUIRED_CHOICE_COLUMNS | {"evidence_record_id"}),
        )
        dispositions = pd.read_csv(
            io.BytesIO(_dispositions_bytes),
            dtype="string",
            usecols=["evidence_record_id", "governed_disposition"],
        )
    except (OSError, ValueError) as exc:
        raise CalculatorSetupError(f"canonical evidence table is unreadable: {exc}") from exc
    expected_rows = evidence_lineage.get("row_count")
    if isinstance(expected_rows, bool) or not isinstance(expected_rows, int):
        raise CalculatorSetupError("model evidence-table row count is missing or invalid")
    if len(evidence) != expected_rows:
        raise CalculatorSetupError(
            "canonical pricing evidence row count does not match the governed model"
        )

    disposition_ids = dispositions["evidence_record_id"].astype("string")
    evidence_ids = evidence["evidence_record_id"].astype("string")
    if (
        disposition_ids.isna().any()
        or disposition_ids.duplicated().any()
        or set(disposition_ids) != set(evidence_ids)
    ):
        raise CalculatorSetupError(
            "the disposition table does not cover canonical evidence exactly once"
        )
    admitted_mask = dispositions["governed_disposition"].eq("admitted")
    allowed_dispositions = {"admitted", "excluded"}
    if not set(dispositions["governed_disposition"].dropna()).issubset(
        allowed_dispositions
    ):
        raise CalculatorSetupError("the disposition table contains an unknown status")
    admitted_evidence_ids = frozenset(disposition_ids.loc[admitted_mask].tolist())
    if len(admitted_evidence_ids) != expected_admitted_count:
        raise CalculatorSetupError(
            "the disposition admission count does not match the tracked release"
        )
    choices = build_governed_choices(
        evidence,
        payload,
        admitted_evidence_ids=admitted_evidence_ids,
        head_policies=head_policies,
    )
    try:
        adapter = UnifiedPricingServingAdapter(
            payload,
            head_policies=head_policies,
        )
    except ValueError as exc:
        raise CalculatorSetupError(f"unified serving adapter rejected the model: {exc}") from exc
    state_multipliers = _state_multipliers_from_bytes(_state_multipliers_bytes)
    if set(state_multipliers) != set(STATE_NAMES):
        raise CalculatorSetupError(
            "governed state multiplier table must contain exactly the 50 states"
        )
    return CalculatorAssets(
        adapter=adapter,
        model_payload=payload,
        release_payload=release_payload,
        head_policies=head_policies,
        choices=choices,
        paths=resolved,
        evidence_sha256=evidence_sha256,
        dispositions_sha256=dispositions_sha256,
        evaluation_sha256=evaluation_sha256,
        model_sha256=model_sha256,
        release_manifest_sha256=release_manifest_sha256,
        governed_release_sha256=governed_release_fingerprint(release_payload),
        state_multipliers_sha256=state_multipliers_sha256,
        governance_policy_sha256=governance_policy_sha256,
        geography_identity_binding=geography_identity_binding,
        state_multipliers=state_multipliers,
        private_source_bytes=(
            _model_bytes,
            _evidence_bytes,
            _dispositions_bytes,
            _evaluation_bytes,
            _release_bytes,
            _state_multipliers_bytes,
            _governance_policy_bytes,
        ),
    )


@st.cache_resource(
    show_spinner="Loading the governed pricing release…",
    max_entries=8,
)
def _load_calculator_assets_cached(**kwargs: object) -> CalculatorAssets:
    """Cache a validated view; publication rebuilds a fresh view from bytes."""

    return _load_calculator_assets_from_bytes(**kwargs)  # type: ignore[arg-type]


def revalidate_calculator_assets_for_publication(
    assets: CalculatorAssets,
) -> CalculatorAssets:
    """Rebuild publication inputs from immutable, previously validated bytes.

    The regular serving view deliberately contains convenient mutable pandas
    and JSON objects.  A public-bundle caller must not be able to mutate those
    views after validation while retaining their original governed hashes.
    This boundary therefore ignores every parsed view supplied by the caller,
    recomputes the hashes of the retained source bytes, validates the release
    controls again, and derives a fresh asset view without touching disk or the
    mutable Streamlit resource cache.
    """

    source_bytes = assets.private_source_bytes
    if (
        not isinstance(source_bytes, tuple)
        or len(source_bytes) != 7
        or any(not isinstance(value, bytes) for value in source_bytes)
    ):
        raise CalculatorSetupError(
            "public bundle construction requires retained private source bytes"
        )
    (
        model_bytes,
        evidence_bytes,
        dispositions_bytes,
        evaluation_bytes,
        release_bytes,
        state_multipliers_bytes,
        governance_policy_bytes,
    ) = source_bytes
    model_sha256 = sha256_bytes(model_bytes)
    evidence_sha256 = sha256_bytes(evidence_bytes)
    dispositions_sha256 = sha256_bytes(dispositions_bytes)
    evaluation_sha256 = sha256_bytes(evaluation_bytes)
    release_manifest_sha256 = sha256_bytes(release_bytes)
    state_multipliers_sha256 = sha256_bytes(state_multipliers_bytes)
    governance_policy_sha256 = sha256_bytes(governance_policy_bytes)
    release_payload = _json_object_from_bytes(
        release_bytes,
        label="retained unified pricing release manifest",
    )
    head_policies = _validate_release_payload(
        release_payload,
        model_sha256=model_sha256,
        evidence_sha256=evidence_sha256,
        dispositions_sha256=dispositions_sha256,
        evaluation_sha256=evaluation_sha256,
        state_multipliers_sha256=state_multipliers_sha256,
        governance_policy_sha256=governance_policy_sha256,
    )
    population = release_payload.get("population")
    expected_admitted_count = (
        population.get("estimator_eligible_count")
        if isinstance(population, Mapping)
        else None
    )
    if isinstance(expected_admitted_count, bool) or not isinstance(
        expected_admitted_count, int
    ):
        raise CalculatorSetupError(
            "the retained release lacks an estimator admission count"
        )
    return _load_calculator_assets_from_bytes(
        model_path=str(assets.paths.model),
        evidence_path=str(assets.paths.evidence),
        dispositions_path=str(assets.paths.dispositions),
        evaluation_path=str(assets.paths.evaluation),
        release_path=str(assets.paths.release),
        state_multipliers_path=str(assets.paths.state_multipliers),
        geography_contract_path=str(assets.paths.geography_contract),
        geography_crosswalk_path=str(assets.paths.geography_crosswalk),
        model_sha256=model_sha256,
        evidence_sha256=evidence_sha256,
        dispositions_sha256=dispositions_sha256,
        evaluation_sha256=evaluation_sha256,
        state_multipliers_sha256=state_multipliers_sha256,
        governance_policy_sha256=governance_policy_sha256,
        geography_contract_sha256=(
            assets.geography_identity_binding.contract_sha256
        ),
        geography_crosswalk_sha256=(
            assets.geography_identity_binding.crosswalk_sha256
        ),
        release_manifest_sha256=release_manifest_sha256,
        expected_admitted_count=expected_admitted_count,
        head_policies_json=json.dumps(
            head_policies,
            sort_keys=True,
            separators=(",", ":"),
        ),
        _model_bytes=model_bytes,
        _evidence_bytes=evidence_bytes,
        _dispositions_bytes=dispositions_bytes,
        _evaluation_bytes=evaluation_bytes,
        _release_bytes=release_bytes,
        _state_multipliers_bytes=state_multipliers_bytes,
        _governance_policy_bytes=governance_policy_bytes,
        _geography_contract_bytes=(
            assets.geography_identity_binding.contract_bytes
        ),
        _geography_crosswalk_bytes=(
            assets.geography_identity_binding.crosswalk_bytes
        ),
    )


def load_calculator_assets(paths: CalculatorPaths | None = None) -> CalculatorAssets:
    """Load hash-pinned serving assets, caching expensive canonical-table parsing."""

    resolved = paths or configured_paths()
    missing = [
        ("governed unified model artifact", resolved.model),
        ("canonical pricing evidence table", resolved.evidence),
        ("unified pricing disposition table", resolved.dispositions),
        ("unified pricing evaluation artifact", resolved.evaluation),
        ("tracked unified pricing release manifest", resolved.release),
        ("governed state multiplier table", resolved.state_multipliers),
        ("unified pricing governance policy", resolved.governance_policy),
    ]
    for label, path in missing:
        if not path.is_file():
            raise CalculatorSetupError(f"{label} is missing: {path}")

    model_bytes = _read_artifact_bytes(
        resolved.model,
        label="governed unified model artifact",
    )
    evidence_bytes = _read_artifact_bytes(
        resolved.evidence,
        label="canonical pricing evidence table",
    )
    dispositions_bytes = _read_artifact_bytes(
        resolved.dispositions,
        label="unified pricing disposition table",
    )
    evaluation_bytes = _read_artifact_bytes(
        resolved.evaluation,
        label="unified pricing evaluation artifact",
    )
    release_bytes = _read_artifact_bytes(
        resolved.release,
        label="tracked unified pricing release manifest",
    )
    state_multipliers_bytes = _read_artifact_bytes(
        resolved.state_multipliers,
        label="governed state multiplier table",
    )
    governance_policy_bytes = _read_artifact_bytes(
        resolved.governance_policy,
        label="unified pricing governance policy",
    )
    geography_contract_bytes = _read_public_artifact_bytes(
        resolved.geography_contract,
        label="governed geography identity contract",
    )
    geography_crosswalk_bytes = _read_public_artifact_bytes(
        resolved.geography_crosswalk,
        label="governed geography identity crosswalk",
    )
    model_sha256 = sha256_bytes(model_bytes)
    evidence_sha256 = sha256_bytes(evidence_bytes)
    dispositions_sha256 = sha256_bytes(dispositions_bytes)
    evaluation_sha256 = sha256_bytes(evaluation_bytes)
    release_manifest_sha256 = sha256_bytes(release_bytes)
    state_multipliers_sha256 = sha256_bytes(state_multipliers_bytes)
    governance_policy_sha256 = sha256_bytes(governance_policy_bytes)
    geography_contract_sha256 = sha256_bytes(geography_contract_bytes)
    geography_crosswalk_sha256 = sha256_bytes(geography_crosswalk_bytes)
    expected_release_hash = _text(resolved.expected_release_sha256).casefold()
    uses_default_release = resolved.release.resolve() == DEFAULT_RELEASE_PATH.resolve()
    if not uses_default_release and not expected_release_hash:
        raise CalculatorSetupError(
            "an overridden release manifest requires an independent expected SHA-256 "
            f"in {RELEASE_SHA256_ENV}"
        )
    if expected_release_hash:
        if not re.fullmatch(r"[0-9a-f]{64}", expected_release_hash):
            raise CalculatorSetupError("the expected release-manifest SHA-256 is invalid")
        if release_manifest_sha256 != expected_release_hash:
            raise CalculatorSetupError(
                "the release manifest does not match its deployment trust anchor"
            )
    release_payload = _json_object_from_bytes(
        release_bytes,
        label="unified pricing release manifest",
    )
    head_policies = _validate_release_payload(
        release_payload,
        model_sha256=model_sha256,
        evidence_sha256=evidence_sha256,
        dispositions_sha256=dispositions_sha256,
        evaluation_sha256=evaluation_sha256,
        state_multipliers_sha256=state_multipliers_sha256,
        governance_policy_sha256=governance_policy_sha256,
    )
    population = release_payload.get("population")
    expected_admitted_count = (
        population.get("estimator_eligible_count")
        if isinstance(population, Mapping)
        else None
    )
    if isinstance(expected_admitted_count, bool) or not isinstance(
        expected_admitted_count, int
    ):
        raise CalculatorSetupError(
            "the unified pricing release lacks an estimator admission count"
        )
    return _load_calculator_assets_cached(
        model_path=str(resolved.model.resolve()),
        evidence_path=str(resolved.evidence.resolve()),
        dispositions_path=str(resolved.dispositions.resolve()),
        evaluation_path=str(resolved.evaluation.resolve()),
        release_path=str(resolved.release.resolve()),
        state_multipliers_path=str(resolved.state_multipliers.resolve()),
        geography_contract_path=str(resolved.geography_contract.resolve()),
        geography_crosswalk_path=str(resolved.geography_crosswalk.resolve()),
        model_sha256=model_sha256,
        evidence_sha256=evidence_sha256,
        dispositions_sha256=dispositions_sha256,
        evaluation_sha256=evaluation_sha256,
        state_multipliers_sha256=state_multipliers_sha256,
        governance_policy_sha256=governance_policy_sha256,
        geography_contract_sha256=geography_contract_sha256,
        geography_crosswalk_sha256=geography_crosswalk_sha256,
        release_manifest_sha256=release_manifest_sha256,
        expected_admitted_count=expected_admitted_count,
        head_policies_json=json.dumps(
            head_policies,
            sort_keys=True,
            separators=(",", ":"),
        ),
        _model_bytes=model_bytes,
        _evidence_bytes=evidence_bytes,
        _dispositions_bytes=dispositions_bytes,
        _evaluation_bytes=evaluation_bytes,
        _release_bytes=release_bytes,
        _state_multipliers_bytes=state_multipliers_bytes,
        _governance_policy_bytes=governance_policy_bytes,
        _geography_contract_bytes=geography_contract_bytes,
        _geography_crosswalk_bytes=geography_crosswalk_bytes,
    )


def _publication_authorization_identity(
    publication: object,
    *,
    label: str,
) -> tuple[str, str, str]:
    """Return a validated public authorization identity without reviewer PII."""

    if not isinstance(publication, Mapping):
        raise CalculatorSetupError(f"{label} lacks publication authorization")
    if publication.get("authorization") != PUBLICATION_AUTHORIZATION_SEMANTIC:
        raise CalculatorSetupError(
            f"{label} lacks an independent publication authorization"
        )
    if (
        publication.get("authorization_schema_version")
        != PUBLICATION_AUTHORIZATION_VERSION
    ):
        raise CalculatorSetupError(
            f"{label} has an unsupported publication authorization"
        )
    authorization_id = _text(publication.get("authorization_id"))
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{2,127}", authorization_id):
        raise CalculatorSetupError(f"{label} has an invalid authorization id")
    authorization_sha256 = _text(
        publication.get("authorization_record_sha256")
    ).casefold()
    if not re.fullmatch(r"[0-9a-f]{64}", authorization_sha256):
        raise CalculatorSetupError(
            f"{label} lacks a hash-bound authorization record"
        )
    reviewed_at = _text(publication.get("authorization_recorded_at"))
    try:
        timestamp = datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CalculatorSetupError(
            f"{label} has an invalid authorization timestamp"
        ) from exc
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise CalculatorSetupError(
            f"{label} authorization timestamp must be timezone-aware"
        )
    if publication.get("public_distribution_authorized") is not True:
        raise CalculatorSetupError(
            f"{label} lacks publication authorization"
        )
    return authorization_id, authorization_sha256, reviewed_at


def _require_exact_public_fields(
    value: Mapping[str, object],
    expected: set[str],
    *,
    label: str,
) -> None:
    """Reject both missing and undeclared fields in a public artifact object."""

    if set(value) != expected:
        raise CalculatorSetupError(f"{label} has undeclared or missing fields")


def _validate_public_bundle_contract(
    payload: Mapping[str, object],
    contract_bytes: bytes,
) -> None:
    """Enforce the complete closed public-bundle schema before retaining data."""

    try:
        schema = json.loads(contract_bytes.decode("utf-8"))
        Draft202012Validator.check_schema(schema)
    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
        SchemaError,
        TypeError,
        ValueError,
    ) as exc:
        raise CalculatorSetupError(
            "the closed public pricing bundle contract is unavailable"
        ) from exc
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    error = next(validator.iter_errors(payload), None)
    if error is not None:
        location = ".".join(str(part) for part in error.absolute_path) or "root"
        raise CalculatorSetupError(
            "the public pricing bundle violates its closed schema at "
            f"{location}"
        )


def _validate_public_bundle_manifest(
    payload: Mapping[str, object],
    *,
    bundle_sha256: str,
    bundle_file_size: int,
    state_multipliers_sha256: str,
    governance_policy_sha256: str,
    public_bundle_contract_sha256: str,
    geography_release_sha256: str,
    geography_contract_sha256: str,
    geography_crosswalk_sha256: str,
) -> tuple[str, str, str, dict[str, object]]:
    """Validate the public bundle against its compact deployment manifest."""

    if payload.get("schema_version") != PUBLIC_BUNDLE_MANIFEST_VERSION:
        raise CalculatorSetupError("the public bundle manifest is unsupported")
    _require_exact_public_fields(
        payload,
        {
            "schema_version",
            "generator_version",
            "effective_at",
            "publication",
            "bundle",
            "state_adjustment",
            "excluded_private_artifacts",
        },
        label="the public bundle manifest",
    )
    if (
        payload.get("generator_version") != PUBLIC_BUNDLE_GENERATOR_VERSION
        or payload.get("effective_at") != PUBLIC_BUNDLE_EFFECTIVE_AT
    ):
        raise CalculatorSetupError(
            "the public bundle manifest has invalid generator lineage"
        )
    publication = payload.get("publication")
    if not isinstance(publication, Mapping):
        raise CalculatorSetupError(
            "the public bundle manifest lacks publication authorization"
        )
    _require_exact_public_fields(
        publication,
        {
            "authorization",
            "authorization_schema_version",
            "authorization_id",
            "authorization_record_sha256",
            "authorization_recorded_at",
            "public_distribution_authorized",
        },
        label="the public bundle manifest publication record",
    )
    authorization_identity = _publication_authorization_identity(
        publication,
        label="the public bundle manifest",
    )
    bundle = payload.get("bundle")
    if not isinstance(bundle, Mapping):
        raise CalculatorSetupError("the public bundle manifest lacks bundle lineage")
    _require_exact_public_fields(
        bundle,
        {
            "public_artifact_id",
            "sha256",
            "file_size",
            "schema_version",
            "bundle_version",
            "calculator_version",
            "serving_response_version",
            "head_serving_policy_version",
            "allowance_calculation_version",
            "project_calculation_version",
            "component_breakdown_version",
            "calculator_output_version",
            "calculator_csv_export_version",
            "project_export_version",
            "choice_count",
            "model_version",
            "source_model_sha256",
            "source_evaluation_sha256",
            "source_release_manifest_sha256",
            "governed_release_sha256",
            "geography_release_sha256",
            "geography_contract_sha256",
            "geography_crosswalk_sha256",
            "fit_support_policy_version",
            "training_governance_policy_version",
            "governance_policy_sha256",
            "public_bundle_contract_sha256",
            "disclosure_policy_version",
            "value_policy_version",
            "contains_public_derived_values",
            "contains_private_row_records",
        },
        label="the public bundle manifest bundle record",
    )
    required_bundle = {
        "public_artifact_id": "unified_pricing_calculator_bundle_v2",
        "sha256": bundle_sha256,
        "file_size": bundle_file_size,
        "schema_version": PUBLIC_BUNDLE_VERSION,
        "bundle_version": PUBLIC_BUNDLE_RELEASE_VERSION,
        "calculator_version": CALCULATOR_VERSION,
        "serving_response_version": SERVING_RESPONSE_VERSION,
        "head_serving_policy_version": HEAD_SERVING_POLICY_VERSION,
        "allowance_calculation_version": ALLOWANCE_CALCULATION_VERSION,
        "project_calculation_version": PROJECT_CALCULATION_VERSION,
        "component_breakdown_version": COMPONENT_BREAKDOWN_VERSION,
        "calculator_output_version": CALCULATOR_OUTPUT_VERSION,
        "calculator_csv_export_version": CALCULATOR_CSV_EXPORT_VERSION,
        "project_export_version": PROJECT_EXPORT_VERSION,
        "contains_public_derived_values": True,
        "contains_private_row_records": False,
        "governance_policy_sha256": governance_policy_sha256,
        "public_bundle_contract_sha256": public_bundle_contract_sha256,
        "geography_release_sha256": geography_release_sha256,
        "geography_contract_sha256": geography_contract_sha256,
        "geography_crosswalk_sha256": geography_crosswalk_sha256,
        "disclosure_policy_version": PUBLIC_LOOKUP_DISCLOSURE_POLICY_VERSION,
        "value_policy_version": PUBLIC_LOOKUP_VALUE_POLICY_VERSION,
        "fit_support_policy_version": "unified-pricing-fit-support.v1",
        "training_governance_policy_version": GOVERNANCE_POLICY_VERSION,
    }
    for field, expected in required_bundle.items():
        if bundle.get(field) != expected:
            raise CalculatorSetupError(
                f"the public bundle manifest has an invalid {field} control"
            )
    state = payload.get("state_adjustment")
    if not isinstance(state, Mapping):
        raise CalculatorSetupError(
            "the public bundle manifest lacks state-adjustment lineage"
        )
    _require_exact_public_fields(
        state,
        {
            "version",
            "public_artifact_id",
            "sha256",
            "row_count",
            "baseline_state",
            "baseline_multiplier",
            "validation_status",
            "cost_role",
            "applied_after_model_lookup",
            "model_prediction_feature",
        },
        label="the public bundle manifest state record",
    )
    required_state = {
        "version": STATE_MULTIPLIER_VERSION,
        "public_artifact_id": "florida_rebased_state_multipliers_v1",
        "sha256": state_multipliers_sha256,
        "row_count": 50,
        "baseline_state": "FL",
        "baseline_multiplier": "1.00000000",
        "validation_status": "provisional_benchmark_adjustment",
        "cost_role": "benchmark_prior",
        "applied_after_model_lookup": False,
        "model_prediction_feature": False,
    }
    for field, expected in required_state.items():
        if state.get(field) != expected:
            raise CalculatorSetupError(
                f"the public bundle manifest has an invalid state {field} control"
            )
    excluded = payload.get("excluded_private_artifacts")
    required_exclusions = {
        "canonical_row_evidence",
        "row_disposition_ledger",
        "production_identifiers",
        "addresses_and_property_identity",
        "vendor_identity",
        "credentials",
    }
    if (
        not isinstance(excluded, list)
        or len(excluded) != len(required_exclusions)
        or {_text(value) for value in excluded} != required_exclusions
    ):
        raise CalculatorSetupError(
            "the public bundle manifest does not prove private row artifacts are excluded"
        )
    return (*authorization_identity, dict(bundle))


def _validate_public_coarsened_values(model_payload: Mapping[str, object]) -> None:
    """Fail closed unless every public lookup value is on a governed bucket point."""

    allowed_offsets = {
        Decimal("0.5"),
        Decimal("0.25"),
        Decimal("0.75"),
        Decimal("0.125"),
        Decimal("0.375"),
        Decimal("0.625"),
        Decimal("0.875"),
    }
    heads = model_payload.get("heads")
    if not isinstance(heads, Mapping):
        raise CalculatorSetupError("the public model lacks governed heads")
    for partition, raw_head in heads.items():
        if not isinstance(raw_head, Mapping):
            raise CalculatorSetupError("the public model has a malformed head")
        width = (
            PUBLIC_LOOKUP_PRODUCTIVITY_BUCKET_WIDTH
            if str(partition) == "crew_manhours_per_unit"
            else PUBLIC_LOOKUP_MONETARY_BUCKET_WIDTH
        )
        levels = raw_head.get("lookup_levels")
        if not isinstance(levels, list):
            raise CalculatorSetupError("the public model has malformed lookup levels")
        for level in levels:
            cells = level.get("cells") if isinstance(level, Mapping) else None
            if not isinstance(cells, list):
                raise CalculatorSetupError("the public model has malformed lookup cells")
            for cell in cells:
                value = cell.get("weighted_median") if isinstance(cell, Mapping) else None
                if isinstance(value, bool):
                    raise CalculatorSetupError(
                        "the public model contains an uncoarsened lookup value"
                    )
                try:
                    numeric = Decimal(str(value))
                except (ArithmeticError, ValueError) as exc:
                    raise CalculatorSetupError(
                        "the public model contains an uncoarsened lookup value"
                    ) from exc
                if not numeric.is_finite() or numeric < 0:
                    raise CalculatorSetupError(
                        "the public model contains an uncoarsened lookup value"
                    )
                bucket_start = (
                    numeric / width
                ).to_integral_value(rounding=ROUND_FLOOR) * width
                if (numeric - bucket_start) / width not in allowed_offsets:
                    raise CalculatorSetupError(
                        "the public model contains an uncoarsened lookup value"
                    )


@st.cache_resource(
    show_spinner="Loading the public governed pricing bundle…",
    max_entries=8,
)
def _load_public_calculator_assets_cached(
    *,
    bundle_path: str,
    manifest_path: str,
    state_multipliers_path: str,
    geography_release_path: str,
    geography_contract_path: str,
    geography_crosswalk_path: str,
    bundle_sha256: str,
    manifest_sha256: str,
    state_multipliers_sha256: str,
    bundle_contract_sha256: str,
    governance_policy_sha256: str,
    geography_release_sha256: str,
    geography_contract_sha256: str,
    geography_crosswalk_sha256: str,
    manifest_bundle_controls_json: str,
    expected_authorization_id: str,
    expected_authorization_record_sha256: str,
    expected_authorization_recorded_at: str,
    expected_effective_at: str,
    _bundle_bytes: bytes,
    _manifest_bytes: bytes,
    _state_multipliers_bytes: bytes,
    _bundle_contract_bytes: bytes,
    _governance_policy_bytes: bytes,
    _geography_release_bytes: bytes,
    _geography_contract_bytes: bytes,
    _geography_crosswalk_bytes: bytes,
) -> CalculatorAssets:
    """Load only public derived lookup values and controlled serving choices."""

    exact_artifacts = (
        ("public pricing bundle", _bundle_bytes, bundle_sha256),
        ("public bundle manifest", _manifest_bytes, manifest_sha256),
        (
            "governed state multiplier table",
            _state_multipliers_bytes,
            state_multipliers_sha256,
        ),
        ("public bundle contract", _bundle_contract_bytes, bundle_contract_sha256),
        ("governance policy", _governance_policy_bytes, governance_policy_sha256),
        (
            "geography identity release",
            _geography_release_bytes,
            geography_release_sha256,
        ),
        (
            "geography identity contract",
            _geography_contract_bytes,
            geography_contract_sha256,
        ),
        (
            "geography identity crosswalk",
            _geography_crosswalk_bytes,
            geography_crosswalk_sha256,
        ),
    )
    for label, artifact_bytes, expected_sha256 in exact_artifacts:
        if sha256_bytes(artifact_bytes) != expected_sha256:
            raise CalculatorSetupError(
                f"the exact {label} bytes do not match their governed SHA-256"
            )
    payload = _json_object_from_bytes(
        _bundle_bytes,
        label="public pricing bundle",
    )
    if payload.get("schema_version") != PUBLIC_BUNDLE_VERSION:
        raise CalculatorSetupError("the public pricing bundle is unsupported")
    _validate_public_bundle_contract(payload, _bundle_contract_bytes)
    governance_policy = _json_object_from_bytes(
        _governance_policy_bytes,
        label="unified pricing governance policy",
    )
    geography_identity_binding = _geography_identity_binding_from_bytes(
        release_bytes=_geography_release_bytes,
        contract_bytes=_geography_contract_bytes,
        crosswalk_bytes=_geography_crosswalk_bytes,
    )
    try:
        validate_governance_policy(governance_policy)
    except ValueError as exc:
        raise CalculatorSetupError(f"invalid governance policy: {exc}") from exc
    try:
        expected_bundle_controls = json.loads(manifest_bundle_controls_json)
    except json.JSONDecodeError as exc:  # internal cache argument; defensive
        raise CalculatorSetupError(
            "the public bundle manifest controls are unreadable"
        ) from exc
    if not isinstance(expected_bundle_controls, Mapping):
        raise CalculatorSetupError(
            "the public bundle manifest controls are malformed"
        )
    calculator_contract = payload.get("calculator_contract")
    required_contract = {
        "calculator_version": CALCULATOR_VERSION,
        "serving_response_version": SERVING_RESPONSE_VERSION,
        "head_serving_policy_version": HEAD_SERVING_POLICY_VERSION,
        "allowance_calculation_version": ALLOWANCE_CALCULATION_VERSION,
        "project_calculation_version": PROJECT_CALCULATION_VERSION,
        "component_breakdown_version": COMPONENT_BREAKDOWN_VERSION,
        "calculator_output_version": CALCULATOR_OUTPUT_VERSION,
        "calculator_csv_export_version": CALCULATOR_CSV_EXPORT_VERSION,
        "project_export_version": PROJECT_EXPORT_VERSION,
    }
    if not isinstance(calculator_contract, Mapping) or any(
        calculator_contract.get(field) != expected
        for field, expected in required_contract.items()
    ):
        raise CalculatorSetupError(
            "the public pricing bundle calculator contract is unsupported"
        )
    (
        bundle_authorization_id,
        bundle_authorization_sha256,
        bundle_authorization_recorded_at,
    ) = _publication_authorization_identity(
        payload.get("publication"),
        label="the public pricing bundle",
    )
    if (
        bundle_authorization_id != expected_authorization_id
        or bundle_authorization_sha256
        != expected_authorization_record_sha256
        or bundle_authorization_recorded_at
        != expected_authorization_recorded_at
    ):
        raise CalculatorSetupError(
            "the public bundle authorization does not match its trusted manifest"
        )
    if payload.get("effective_at") != expected_effective_at:
        raise CalculatorSetupError(
            "the public bundle effective date contradicts its trusted manifest"
        )
    expected_disclosure_policy = {
        "schema_version": "public-pricing-lookup-disclosure-policy.v1",
        "policy_version": PUBLIC_LOOKUP_DISCLOSURE_POLICY_VERSION,
        "minimum_row_count": PUBLIC_LOOKUP_MINIMUM_ROW_COUNT,
        "minimum_family_count": PUBLIC_LOOKUP_MINIMUM_FAMILY_COUNT,
        "singleton_cells_allowed": False,
        "suppression_method": "omit_cell_before_bundle_serialization",
        "published_lookup_levels": list(PUBLIC_LOOKUP_PUBLISHED_LEVELS),
        "complementary_suppression_policy": (
            PUBLIC_LOOKUP_COMPLEMENTARY_SUPPRESSION_POLICY
        ),
        "aggregate_head_support_counts": "redacted_to_zero",
        "choice_policy_version": PUBLIC_CHOICE_DISCLOSURE_POLICY_VERSION,
        "choice_minimum_row_count": PUBLIC_CHOICE_MINIMUM_ROW_COUNT,
        "choice_minimum_family_count": PUBLIC_CHOICE_MINIMUM_FAMILY_COUNT,
        "singleton_choice_projections_allowed": False,
        "choice_suppression_method": "omit_projection_before_bundle_serialization",
        "choice_description_policy": PUBLIC_CHOICE_DESCRIPTION_POLICY,
        "choice_identifier_policy": PUBLIC_CHOICE_IDENTIFIER_POLICY,
        "choice_projection_fields": list(PUBLIC_CHOICE_PROJECTION_FIELDS),
        "choices_without_disclosed_fallback": "omit",
        "value_policy_version": PUBLIC_LOOKUP_VALUE_POLICY_VERSION,
        "monetary_bucket_width": str(PUBLIC_LOOKUP_MONETARY_BUCKET_WIDTH),
        "labor_productivity_bucket_width": str(
            PUBLIC_LOOKUP_PRODUCTIVITY_BUCKET_WIDTH
        ),
        "candidate_offsets": [
            "0.5",
            "0.25",
            "0.75",
            "0.125",
            "0.375",
            "0.625",
            "0.875",
        ],
        "collision_policy": "omit_cell_if_all_bucket_candidates_collide",
        "private_target_value_reproduction_allowed": False,
    }
    if payload.get("disclosure_policy") != expected_disclosure_policy:
        raise CalculatorSetupError(
            "the public bundle disclosure policy is missing or unsupported"
        )
    model_payload = payload.get("model")
    if not isinstance(model_payload, Mapping):
        raise CalculatorSetupError("the public pricing bundle lacks a governed model")
    _validate_model_payload(model_payload)
    _validate_public_coarsened_values(model_payload)
    expected_level_columns = [
        "governed_namespace_key",
        "work_action",
        "normalized_unit",
    ]
    for partition, raw_head in model_payload["heads"].items():
        levels = raw_head.get("lookup_levels") if isinstance(raw_head, Mapping) else None
        if not isinstance(levels, list) or [
            level.get("name") for level in levels if isinstance(level, Mapping)
        ] != list(PUBLIC_LOOKUP_PUBLISHED_LEVELS):
            raise CalculatorSetupError(
                f"public model head {partition!r} violates complementary suppression"
            )
        if any(
            not isinstance(level, Mapping)
            or level.get("columns") != expected_level_columns
            for level in levels
        ):
            raise CalculatorSetupError(
                f"public model head {partition!r} has an unsupported public lookup grain"
            )
    lineage = payload.get("lineage")
    raw_choices = payload.get("choices")
    cross_bound_controls = {
        "bundle_version": payload.get("bundle_version"),
        "choice_count": len(raw_choices) if isinstance(raw_choices, list) else None,
        "model_version": model_payload.get("model_version"),
        "source_model_sha256": (
            lineage.get("model_sha256") if isinstance(lineage, Mapping) else None
        ),
        "source_evaluation_sha256": (
            lineage.get("evaluation_sha256")
            if isinstance(lineage, Mapping)
            else None
        ),
        "source_release_manifest_sha256": (
            lineage.get("release_manifest_sha256")
            if isinstance(lineage, Mapping)
            else None
        ),
        "governed_release_sha256": (
            lineage.get("governed_release_sha256")
            if isinstance(lineage, Mapping)
            else None
        ),
        "geography_release_sha256": (
            lineage.get("geography_release_sha256")
            if isinstance(lineage, Mapping)
            else None
        ),
        "geography_contract_sha256": (
            lineage.get("geography_contract_sha256")
            if isinstance(lineage, Mapping)
            else None
        ),
        "geography_crosswalk_sha256": (
            lineage.get("geography_crosswalk_sha256")
            if isinstance(lineage, Mapping)
            else None
        ),
        "governance_policy_sha256": (
            lineage.get("governance_policy_sha256")
            if isinstance(lineage, Mapping)
            else None
        ),
        "public_bundle_contract_sha256": (
            lineage.get("public_bundle_contract_sha256")
            if isinstance(lineage, Mapping)
            else None
        ),
        "disclosure_policy_version": expected_disclosure_policy[
            "policy_version"
        ],
        "value_policy_version": expected_disclosure_policy[
            "value_policy_version"
        ],
        "fit_support_policy_version": (
            model_payload.get("fit_support_policy", {}).get("version")
            if isinstance(model_payload.get("fit_support_policy"), Mapping)
            else None
        ),
        "training_governance_policy_version": (
            model_payload.get("training_governance_controls", {}).get(
                "governance_policy_version"
            )
            if isinstance(
                model_payload.get("training_governance_controls"), Mapping
            )
            else None
        ),
    }
    for field, expected in cross_bound_controls.items():
        if expected_bundle_controls.get(field) != expected:
            raise CalculatorSetupError(
                f"the public bundle manifest has a contradictory {field} control"
            )
    raw_head_policies = payload.get("head_serving_policies")
    if not isinstance(raw_head_policies, Mapping):
        raise CalculatorSetupError(
            "the public pricing bundle lacks head-specific serving policy"
        )
    head_policies = {
        _text(partition).casefold(): dict(policy)
        for partition, policy in raw_head_policies.items()
        if isinstance(policy, Mapping)
    }
    if len(head_policies) != len(raw_head_policies):
        raise CalculatorSetupError("the public pricing bundle has malformed head policy")
    try:
        validate_head_serving_policies(head_policies)
        validate_release_promotion_summary(
            {
                "production_promotion_summary": payload.get(
                    "production_promotion_summary"
                )
            },
            head_policies,
        )
    except ValueError as exc:
        raise CalculatorSetupError(f"invalid public head serving policy: {exc}") from exc
    if not isinstance(raw_choices, list) or not raw_choices:
        raise CalculatorSetupError("the public pricing bundle has no serving choices")
    if any(not isinstance(row, Mapping) for row in raw_choices):
        raise CalculatorSetupError("the public pricing bundle has a malformed choice")
    choices = pd.DataFrame(raw_choices)
    missing = PUBLIC_CHOICE_COLUMNS.difference(choices.columns)
    if missing:
        raise CalculatorSetupError(
            f"the public pricing bundle is missing choice fields: {sorted(missing)}"
        )
    forbidden = FORBIDDEN_PUBLIC_CHOICE_COLUMNS.intersection(choices.columns)
    if forbidden:
        raise CalculatorSetupError(
            f"the public pricing bundle exposes forbidden row fields: {sorted(forbidden)}"
        )
    choices = choices.loc[:, sorted(PUBLIC_CHOICE_COLUMNS)].copy()
    if choices.duplicated().any():
        raise CalculatorSetupError("the public pricing bundle contains duplicate choices")
    product_partitions = {
        partition
        for partition, policy in head_policies.items()
        if _text(policy.get("head_role")) in PRODUCT_HEAD_ROLES
    }
    unsupported_partitions = sorted(
        set(choices["compatibility_partition"]) - product_partitions
    )
    if unsupported_partitions:
        raise CalculatorSetupError(
            "the public pricing bundle contains a non-product pricing head: "
            + ", ".join(unsupported_partitions)
        )
    source_identity = (
        choices["source_system"].fillna("").astype(str)
        + " "
        + choices["source_role"].fillna("").astype(str)
    )
    if source_identity.str.contains(_FORBIDDEN_SOURCE_PATTERN, na=False).any():
        raise CalculatorSetupError("synthetic choices are forbidden from the public bundle")
    unapproved_source_names = sorted(
        set(choices["source_system"].dropna().astype(str)).difference(
            PUBLIC_SOURCE_DISPLAY_NAMES.values()
        )
    )
    if unapproved_source_names:
        raise CalculatorSetupError(
            "the public pricing bundle exposes a non-allowlisted source name"
        )
    unapproved_source_roles = sorted(
        set(choices["source_role"].dropna().astype(str)).difference(
            PUBLIC_SOURCE_ROLE_DISPLAY_NAMES
        )
    )
    if unapproved_source_roles:
        raise CalculatorSetupError(
            "the public pricing bundle exposes a non-allowlisted source role"
        )
    if not choices["canonical_scope_key"].fillna("").astype(str).str.fullmatch(
        r"public_scope:[0-9a-f]{64}"
    ).all():
        raise CalculatorSetupError(
            "the public pricing bundle contains a non-public scope key"
        )
    if not choices["scope_namespace"].fillna("").astype(str).str.fullmatch(
        r"public_namespace:[0-9a-f]{64}"
    ).all():
        raise CalculatorSetupError(
            "the public pricing bundle contains a non-public namespace key"
        )
    if not choices["scope_id"].equals(choices["canonical_scope_key"]):
        raise CalculatorSetupError(
            "the public pricing bundle choice scope identity is not sanitized"
        )
    if not choices["scope_catalog_version"].eq(
        PUBLIC_CHOICE_CATALOG_ALIAS
    ).all():
        raise CalculatorSetupError(
            "the public pricing bundle choice catalog identity is unsupported"
        )
    if choices["description_normalized"].notna().any():
        raise CalculatorSetupError(
            "the public pricing bundle exposes row-derived choice descriptions"
        )
    expected_choice_keys = choices.apply(
        _public_choice_projection_sha256,
        axis=1,
    )
    if not choices["controlled_scope_key"].astype(str).eq(
        expected_choice_keys
    ).all():
        raise CalculatorSetupError(
            "the public pricing bundle choice identifier is not bound to its "
            "sanitized public projection"
        )
    if choices["source_scope_key"].notna().any():
        raise CalculatorSetupError(
            "the public pricing bundle exposes internal source scope keys"
        )
    _validate_public_bundle_privacy(
        {
            "model": model_payload,
            "head_serving_policies": head_policies,
            "lineage": payload.get("lineage"),
            "choices": raw_choices,
        }
    )
    if not isinstance(lineage, Mapping):
        raise CalculatorSetupError("the public pricing bundle lacks source lineage")
    private_lineage_fields = set(lineage).difference(PUBLIC_BUNDLE_LINEAGE_FIELDS)
    if private_lineage_fields:
        raise CalculatorSetupError(
            "the public pricing bundle exposes non-allowlisted lineage fields: "
            + ", ".join(sorted(str(field) for field in private_lineage_fields))
        )
    expected_choice_count = lineage.get("choice_count")
    if isinstance(expected_choice_count, bool) or not isinstance(
        expected_choice_count, int
    ) or expected_choice_count != len(choices):
        raise CalculatorSetupError("the public pricing bundle choice count is invalid")
    governed_release_sha256 = _text(
        lineage.get("governed_release_sha256")
    ).casefold()
    required_geography_lineage = {
        "geography_release_sha256": geography_release_sha256,
        "geography_contract_sha256": geography_contract_sha256,
        "geography_crosswalk_sha256": geography_crosswalk_sha256,
    }
    for field, expected_hash in required_geography_lineage.items():
        if _text(lineage.get(field)).casefold() != expected_hash:
            raise CalculatorSetupError(
                f"the public pricing bundle has stale {field} lineage"
            )
    if _text(lineage.get("release_manifest_sha256")).casefold() != (
        geography_release_sha256
    ):
        raise CalculatorSetupError(
            "the public geography release is not the authorized source release"
        )
    if geography_identity_binding.release_sha256 != governed_release_sha256:
        raise CalculatorSetupError(
            "the public geography release has a contradictory governed identity"
        )
    if (
        geography_identity_binding.contract_sha256 != geography_contract_sha256
        or geography_identity_binding.crosswalk_sha256
        != geography_crosswalk_sha256
    ):
        raise CalculatorSetupError(
            "the public geography identity inputs contradict their authorized lineage"
        )
    current_policy_hashes = {
        "model": _text(lineage.get("model_sha256")).casefold(),
        "evaluation": _text(lineage.get("evaluation_sha256")).casefold(),
        "canonical_evidence": _text(
            lineage.get("canonical_evidence_sha256")
        ).casefold(),
        "dispositions": _text(lineage.get("dispositions_sha256")).casefold(),
        "state_adjustment": state_multipliers_sha256,
    }
    trusted_release_version = _text(lineage.get("source_release_version"))
    trusted_evaluation_version = _text(lineage.get("evaluation_version"))
    for partition, policy in head_policies.items():
        if policy.get("release_version") != trusted_release_version:
            raise CalculatorSetupError(
                f"public head policy {partition!r} is stale for the trusted release"
            )
        if policy.get("evaluation_version") != trusted_evaluation_version:
            raise CalculatorSetupError(
                f"public head policy {partition!r} is stale for the trusted evaluation"
            )
        bindings = policy.get("artifact_hash_bindings")
        assert isinstance(bindings, Mapping)
        for name, current_hash in current_policy_hashes.items():
            binding = bindings.get(name)
            assert isinstance(binding, Mapping)
            requirement = _text(binding.get("requirement"))
            bound_hash = _text(binding.get("sha256")).casefold()
            if requirement == "required" and bound_hash != current_hash:
                raise CalculatorSetupError(
                    f"public head policy {partition!r} has stale {name} hash evidence"
                )
            if requirement == "optional" and bound_hash and bound_hash != current_hash:
                raise CalculatorSetupError(
                    f"public head policy {partition!r} has inconsistent optional "
                    f"{name} hash"
                )
    disclosure_adapter = UnifiedPricingServingAdapter(
        model_payload,
        head_policies=head_policies,
        serving_mode=INTERNAL_RESEARCH,
    )
    for _, choice in choices.iterrows():
        disclosed = disclosure_adapter.estimate(
            request_from_choice(choice, quantity=1.0),
            serving_mode=INTERNAL_RESEARCH,
        )
        if disclosed.status != "estimated":
            raise CalculatorSetupError(
                "the public pricing bundle contains a choice without a "
                "disclosure-safe lookup fallback"
            )
    state_multipliers = _state_multipliers_from_bytes(_state_multipliers_bytes)
    if set(state_multipliers) != set(STATE_NAMES):
        raise CalculatorSetupError(
            "governed state multiplier table must contain exactly the 50 states"
        )
    return CalculatorAssets(
        adapter=UnifiedPricingServingAdapter(
            model_payload,
            head_policies=head_policies,
        ),
        model_payload=model_payload,
        release_payload=None,
        head_policies=head_policies,
        choices=choices,
        paths=CalculatorPaths(
            model=Path(bundle_path),
            evidence=Path(bundle_path),
            dispositions=Path(bundle_path),
            evaluation=Path(bundle_path),
            release=Path(manifest_path),
            state_multipliers=Path(state_multipliers_path),
            governance_policy=DEFAULT_GOVERNANCE_POLICY_PATH,
            geography_contract=Path(geography_contract_path),
            geography_crosswalk=Path(geography_crosswalk_path),
            expected_release_sha256=manifest_sha256,
        ),
        evidence_sha256=_text(lineage.get("canonical_evidence_sha256")),
        dispositions_sha256=_text(lineage.get("dispositions_sha256")),
        evaluation_sha256=_text(lineage.get("evaluation_sha256")),
        model_sha256=_text(lineage.get("model_sha256")),
        release_manifest_sha256=_text(lineage.get("release_manifest_sha256")),
        governed_release_sha256=governed_release_sha256,
        state_multipliers_sha256=state_multipliers_sha256,
        governance_policy_sha256=governance_policy_sha256,
        geography_identity_binding=geography_identity_binding,
        state_multipliers=state_multipliers,
        private_source_bytes=None,
    )


def load_public_calculator_assets(
    paths: PublicCalculatorPaths | None = None,
) -> CalculatorAssets:
    """Load the public-safe deployment bundle with a manifest trust anchor."""

    resolved = paths or configured_public_paths()
    for label, path in (
        ("public pricing bundle", resolved.bundle),
        ("public pricing bundle manifest", resolved.manifest),
        ("governed state multiplier table", resolved.state_multipliers),
        ("unified pricing governance policy", resolved.governance_policy),
        ("governed geography identity release", resolved.geography_release),
        ("governed geography identity contract", resolved.geography_contract),
        ("governed geography identity crosswalk", resolved.geography_crosswalk),
    ):
        if not path.is_file():
            raise CalculatorSetupError(
                f"required public deployment input is missing: {label}"
            )
    bundle_bytes = _read_public_artifact_bytes(
        resolved.bundle,
        label="public pricing bundle",
    )
    manifest_bytes = _read_public_artifact_bytes(
        resolved.manifest,
        label="public pricing bundle manifest",
    )
    state_multipliers_bytes = _read_public_artifact_bytes(
        resolved.state_multipliers,
        label="governed state multiplier table",
    )
    governance_policy_bytes = _read_public_artifact_bytes(
        resolved.governance_policy,
        label="unified pricing governance policy",
    )
    geography_release_bytes = _read_public_artifact_bytes(
        resolved.geography_release,
        label="governed geography identity release",
    )
    geography_contract_bytes = _read_public_artifact_bytes(
        resolved.geography_contract,
        label="governed geography identity contract",
    )
    geography_crosswalk_bytes = _read_public_artifact_bytes(
        resolved.geography_crosswalk,
        label="governed geography identity crosswalk",
    )
    if not DEFAULT_PUBLIC_BUNDLE_CONTRACT_PATH.is_file():
        raise CalculatorSetupError(
            "the closed public pricing bundle contract is unavailable"
        )
    bundle_contract_bytes = _read_public_artifact_bytes(
        DEFAULT_PUBLIC_BUNDLE_CONTRACT_PATH,
        label="closed public pricing bundle contract",
    )
    bundle_sha256 = sha256_bytes(bundle_bytes)
    bundle_file_size = len(bundle_bytes)
    manifest_sha256 = sha256_bytes(manifest_bytes)
    state_multipliers_sha256 = sha256_bytes(state_multipliers_bytes)
    bundle_contract_sha256 = sha256_bytes(bundle_contract_bytes)
    governance_policy_sha256 = sha256_bytes(governance_policy_bytes)
    geography_release_sha256 = sha256_bytes(geography_release_bytes)
    geography_contract_sha256 = sha256_bytes(geography_contract_bytes)
    geography_crosswalk_sha256 = sha256_bytes(geography_crosswalk_bytes)
    expected_manifest_hash = _text(resolved.expected_manifest_sha256).casefold()
    if not expected_manifest_hash:
        raise CalculatorSetupError(
            "every public bundle manifest requires an independent expected "
            f"SHA-256 in {PUBLIC_BUNDLE_MANIFEST_SHA256_ENV}"
        )
    if not re.fullmatch(r"[0-9a-f]{64}", expected_manifest_hash):
        raise CalculatorSetupError("the expected public manifest SHA-256 is invalid")
    if manifest_sha256 != expected_manifest_hash:
        raise CalculatorSetupError(
            "the public bundle manifest does not match its deployment trust anchor"
        )
    manifest_payload = _json_object_from_bytes(
        manifest_bytes,
        label="public bundle manifest",
    )
    (
        authorization_id,
        authorization_sha256,
        authorization_recorded_at,
        manifest_bundle_controls,
    ) = _validate_public_bundle_manifest(
        manifest_payload,
        bundle_sha256=bundle_sha256,
        bundle_file_size=bundle_file_size,
        state_multipliers_sha256=state_multipliers_sha256,
        governance_policy_sha256=governance_policy_sha256,
        public_bundle_contract_sha256=bundle_contract_sha256,
        geography_release_sha256=geography_release_sha256,
        geography_contract_sha256=geography_contract_sha256,
        geography_crosswalk_sha256=geography_crosswalk_sha256,
    )
    return _load_public_calculator_assets_cached(
        bundle_path=str(resolved.bundle.resolve()),
        manifest_path=str(resolved.manifest.resolve()),
        state_multipliers_path=str(resolved.state_multipliers.resolve()),
        geography_release_path=str(resolved.geography_release.resolve()),
        geography_contract_path=str(resolved.geography_contract.resolve()),
        geography_crosswalk_path=str(resolved.geography_crosswalk.resolve()),
        bundle_sha256=bundle_sha256,
        manifest_sha256=manifest_sha256,
        state_multipliers_sha256=state_multipliers_sha256,
        bundle_contract_sha256=bundle_contract_sha256,
        governance_policy_sha256=governance_policy_sha256,
        geography_release_sha256=geography_release_sha256,
        geography_contract_sha256=geography_contract_sha256,
        geography_crosswalk_sha256=geography_crosswalk_sha256,
        manifest_bundle_controls_json=json.dumps(
            manifest_bundle_controls,
            sort_keys=True,
            separators=(",", ":"),
        ),
        expected_authorization_id=authorization_id,
        expected_authorization_record_sha256=authorization_sha256,
        expected_authorization_recorded_at=authorization_recorded_at,
        expected_effective_at=_text(manifest_payload.get("effective_at")),
        _bundle_bytes=bundle_bytes,
        _manifest_bytes=manifest_bytes,
        _state_multipliers_bytes=state_multipliers_bytes,
        _bundle_contract_bytes=bundle_contract_bytes,
        _governance_policy_bytes=governance_policy_bytes,
        _geography_release_bytes=geography_release_bytes,
        _geography_contract_bytes=geography_contract_bytes,
        _geography_crosswalk_bytes=geography_crosswalk_bytes,
    )


def load_serving_assets() -> CalculatorAssets:
    """Load exactly one explicit asset lane without public/private fallback."""

    mode = configured_serving_asset_mode()
    private_names = (
        MODEL_PATH_ENV,
        EVIDENCE_PATH_ENV,
        DISPOSITIONS_PATH_ENV,
        EVALUATION_PATH_ENV,
        RELEASE_PATH_ENV,
        RELEASE_SHA256_ENV,
    )
    public_names = (
        PUBLIC_BUNDLE_PATH_ENV,
        PUBLIC_BUNDLE_MANIFEST_PATH_ENV,
        PUBLIC_BUNDLE_MANIFEST_SHA256_ENV,
    )
    if mode == PUBLIC_DEPLOYMENT_ASSET_MODE:
        conflicting = sorted(name for name in private_names if os.environ.get(name))
        if conflicting:
            raise CalculatorSetupError(
                "public deployment mode rejects private serving overrides"
            )
        return load_public_calculator_assets(configured_public_paths())
    conflicting = sorted(name for name in public_names if os.environ.get(name))
    if conflicting:
        raise CalculatorSetupError(
            "private local mode rejects public serving overrides"
        )
    return load_calculator_assets(configured_paths())


def _optional(value: object) -> str | None:
    text = _text(value)
    return text or None


def request_from_choice(row: pd.Series, *, quantity: float) -> UnifiedPricingRequest:
    """Create one transport-neutral request without geographic fields."""

    if not math.isfinite(quantity) or quantity <= 0:
        raise ValueError("quantity must be a finite positive number")
    return UnifiedPricingRequest(
        compatibility_partition=_text(row["compatibility_partition"]),
        target_kind=_text(row["target_kind"]),
        normalized_unit=_text(row["normalized_unit"]),
        quantity=float(quantity),
        currency=_text(row["currency"]) or "USD",
        canonical_scope_key=_optional(row.get("canonical_scope_key")),
        source_scope_key=_optional(row.get("source_scope_key")),
        scope_namespace=_optional(row.get("scope_namespace")),
        source_system=_optional(row.get("source_system")),
        category_normalized=_optional(row.get("category_normalized")),
        work_action=_optional(row.get("work_action")),
        finish_tier=_optional(row.get("finish_tier")),
        material_class=_optional(row.get("material_class")),
    )


def estimate_choice(
    assets: CalculatorAssets,
    row: pd.Series,
    *,
    quantity: float,
    serving_mode: str = GOVERNED_RECOMMENDATION,
    calculation_fingerprint: str | None = None,
    calculation_fingerprint_contract: str | None = None,
) -> UnifiedPricingResponse:
    """Estimate one governed choice; adapter abstentions pass through unchanged."""

    fingerprint = calculation_fingerprint or pricing_request_fingerprint(
        assets,
        row,
        quantity=quantity,
        serving_mode=serving_mode,
    )
    if not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
        raise ValueError("calculation fingerprint must be a lowercase SHA-256")
    response = assets.adapter.estimate(
        request_from_choice(row, quantity=quantity),
        serving_mode=serving_mode,
    )
    lineage = dict(response.lineage)
    lineage["calculation_fingerprint_contract"] = (
        calculation_fingerprint_contract
        or "unified-pricing-calculation-fingerprint.v2"
        if calculation_fingerprint is not None
        else "unified-pricing-request-fingerprint.v2"
    )
    artifact_hashes = dict(lineage.get("artifact_hashes", {}))
    artifact_hashes.pop("release_manifest", None)
    artifact_hashes["governed_release"] = assets.governed_release_sha256
    lineage["artifact_hashes"] = artifact_hashes
    architecture = (
        assets.release_payload.get("architecture", {})
        if isinstance(assets.release_payload, Mapping)
        else {}
    )
    if isinstance(architecture, Mapping):
        lineage["geography_market_governance"] = {
            field: architecture.get(field)
            for field in (
                "geography_market_contract_version",
                "geography_market_contract_sha256",
                "geography_market_evaluation_version",
                "geography_market_evaluation_sha256",
                "geography_identity_layer_version",
                "provisional_benchmark_overlay_version",
                "learned_market_effect_version",
                "learned_market_effect_status",
                "learned_market_effect_weight",
                "learned_market_effect_production_promoted",
            )
            if field in architecture
        }
    policy = response.policy_eligibility
    if policy is None:
        raise CalculatorSetupError("serving response lacks typed policy eligibility")
    policy = replace(
        policy,
        # This compatibility field binds the canonical governed release view,
        # never the display-bearing container digest.
        release_manifest_sha256=assets.governed_release_sha256,
    )
    return replace(
        response,
        lineage=lineage,
        policy_eligibility=policy,
        calculation_fingerprint=fingerprint,
    )


_COMPONENT_TARGETS: Mapping[str, tuple[str, str]] = {
    "labor": ("labor_unit_cost", "labor_unit_cost"),
    "material": ("material_unit_cost", "material_unit_cost"),
    "equipment": ("equipment_unit_cost", "equipment_unit_cost"),
}


def estimate_component_breakdown(
    assets: CalculatorAssets,
    row: pd.Series,
    *,
    quantity: float,
    base_response: UnifiedPricingResponse | None = None,
    serving_mode: str | None = None,
    calculation_fingerprint: str | None = None,
) -> ComponentBreakdown | None:
    """Estimate policy-eligible components and reconcile them to the all-in base.

    Component heads receive the exact selected-scope request features with only
    the target partition and kind changed. In governed mode an unpromoted head
    abstains before prediction and cannot participate in the arithmetic. In
    research mode a rejected prediction remains a candidate allocation.
    """

    mode = (
        serving_mode
        if serving_mode is not None
        else (
            base_response.serving_mode
            if base_response is not None
            else GOVERNED_RECOMMENDATION
        )
    )
    fingerprint = calculation_fingerprint or (
        base_response.calculation_fingerprint if base_response is not None else None
    )
    base = base_response or estimate_choice(
        assets,
        row,
        quantity=quantity,
        serving_mode=mode,
        calculation_fingerprint=fingerprint,
    )
    if base.serving_mode != mode:
        raise ValueError("base response serving mode does not match component request")
    if fingerprint and base.calculation_fingerprint != fingerprint:
        raise ValueError("base response calculation fingerprint is stale")
    if base.status != "estimated":
        return None
    request = request_from_choice(row, quantity=quantity)
    responses = {
        name: _bind_pricing_response(
            assets.adapter.estimate(
                replace(
                    request,
                    compatibility_partition=partition,
                    target_kind=target_kind,
                ),
                serving_mode=mode,
            ),
            assets=assets,
            calculation_fingerprint=base.calculation_fingerprint,
            calculation_fingerprint_contract=_text(
                base.lineage.get("calculation_fingerprint_contract")
            ),
        )
        for name, (partition, target_kind) in _COMPONENT_TARGETS.items()
    }
    return build_component_breakdown(
        base,
        labor=responses["labor"],
        material=responses["material"],
        equipment=responses["equipment"],
    )


def _bind_pricing_response(
    response: UnifiedPricingResponse,
    *,
    assets: CalculatorAssets,
    calculation_fingerprint: str,
    calculation_fingerprint_contract: str,
) -> UnifiedPricingResponse:
    """Bind a raw adapter response to trusted release and calculation identity."""

    if not re.fullmatch(r"[0-9a-f]{64}", calculation_fingerprint):
        raise ValueError("calculation fingerprint must be a lowercase SHA-256")
    policy = response.policy_eligibility
    if policy is None:
        raise CalculatorSetupError("serving response lacks typed policy eligibility")
    lineage = dict(response.lineage)
    lineage["calculation_fingerprint_contract"] = calculation_fingerprint_contract
    artifact_hashes = dict(lineage.get("artifact_hashes", {}))
    artifact_hashes.pop("release_manifest", None)
    artifact_hashes["governed_release"] = assets.governed_release_sha256
    lineage["artifact_hashes"] = artifact_hashes
    return replace(
        response,
        lineage=lineage,
        policy_eligibility=replace(
            policy,
            release_manifest_sha256=assets.governed_release_sha256,
        ),
        calculation_fingerprint=calculation_fingerprint,
    )


def _human(value: object) -> str:
    text = _text(value).replace("_", " ").strip()
    return text.title() if text else "Unspecified"


def _sentence(value: object) -> str:
    """Return compact sentence case while preserving common trade acronyms."""

    text = re.sub(r"\s+", " ", _text(value)).strip(" .,-")
    if not text:
        return "Other work"
    text = text[:1].upper() + text[1:].lower()
    replacements = {
        r"\bhvac\b": "HVAC",
        r"\bgfci\b": "GFCI",
        r"\bpvc\b": "PVC",
        r"\bromex\b": "Romex",
    }
    for pattern, replacement in replacements.items():
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text


def _presentation_category(
    row: pd.Series,
    taxonomy: CalculatorPresentationTaxonomy = PRESENTATION_TAXONOMY,
) -> str:
    """Resolve display category from validated configuration only."""

    return taxonomy.category_label_for_scope(row.get("scope_id"))


_LEADING_ACTION = re.compile(
    r"^(?:install(?:ation of)?|replace|remove|demolition of|demolish|clean|"
    r"repair|refinish|maintain|upgrade|add for)\s+",
    flags=re.IGNORECASE,
)
_LEADING_SPECIFICATION = re.compile(
    r"^[\s(]*[#\d][#\d,\s./'\"“”’\-xX]*[)\s]*"
)


def _work_subject(row: pd.Series) -> str:
    """Collapse dimensions and action prefixes into a human work concept."""

    subject = (
        _text(row.get("category_normalized"))
        or _text(row.get("description_normalized"))
        or _text(row.get("scope_id"))
    )
    previous = None
    while subject and subject != previous:
        previous = subject
        subject = _LEADING_ACTION.sub("", subject).strip()
        subject = _LEADING_SPECIFICATION.sub("", subject).strip()
    subject = re.sub(
        r"^(?:volt|amp|gallon|sf|square foot|foot|feet|inch|inches|yard|yards|"
        r"wide|high|thick)\s+",
        "",
        subject,
        flags=re.IGNORECASE,
    )
    subject = re.sub(r",?\s+per square foot$", "", subject, flags=re.IGNORECASE)
    subject = re.sub(r"^complete house\s+", "", subject, flags=re.IGNORECASE)
    scope_id = _text(row.get("scope_id")).casefold()
    if scope_id == "electrical" and "wiring" in subject.casefold():
        subject = re.sub(r"^electrical\s+", "", subject, flags=re.IGNORECASE)
        subject = f"electrical {subject}"
    if not subject or subject.casefold() in {"typical", "unspecified"}:
        subject = _human(row.get("scope_id"))
    return re.sub(r"\s+", " ", subject).strip(" .,-")


def _base_work_label(
    row: pd.Series,
    taxonomy: CalculatorPresentationTaxonomy = PRESENTATION_TAXONOMY,
) -> str:
    subject = _work_subject(row)
    action_key = _text(row.get("work_action")).casefold()
    if action_key == "cleaning":
        subject = re.sub(r"\s+cleaning$", "", subject, flags=re.IGNORECASE)
    elif action_key == "removal_or_demolition":
        subject = re.sub(r"^demolition\s+", "", subject, flags=re.IGNORECASE)
    action = taxonomy.action_display_labels.get(
        action_key,
        _human(row.get("work_action")),
    )
    return _sentence(f"{action} {subject}" if action else subject)


def _variant_label(
    row: pd.Series,
    taxonomy: CalculatorPresentationTaxonomy = PRESENTATION_TAXONOMY,
) -> str:
    """Describe only the technical detail needed to choose one priced variant."""

    candidates: list[str] = []
    subject = _work_subject(row).casefold()
    presentation = taxonomy.variant_presentation
    for rule in sorted(presentation.fields, key=lambda item: item.order):
        value = _text(row.get(rule.field_id))
        normalized = value.casefold()
        if (
            not value
            or normalized in rule.suppressed_values
            or (rule.compare_to_work_subject and normalized == subject)
        ):
            continue
        display_value = (
            value
            if rule.field_id in {"description_normalized", "category_normalized"}
            else _human(value)
        )
        if rule.include_field_label:
            display_value = f"{rule.label}: {display_value}"
        if display_value.casefold() not in {
            item.casefold() for item in candidates
        }:
            candidates.append(display_value)
    if not candidates:
        return presentation.default_label
    label = presentation.separator.join(
        _sentence(value) for value in candidates[: presentation.maximum_items]
    )
    limit = presentation.maximum_label_length
    return label if len(label) <= limit else label[: limit - 3].rstrip() + "…"


def build_presentation_choices(
    choices: pd.DataFrame,
    *,
    taxonomy: CalculatorPresentationTaxonomy = PRESENTATION_TAXONOMY,
) -> pd.DataFrame:
    """Create searchable work groups without changing governed request rows."""

    if choices.empty:
        raise CalculatorSetupError("the calculator has no product-head choices")
    presented = choices.copy()
    if presented.empty:
        raise CalculatorSetupError("the calculator has no compatible product head")
    presented["presentation_category"] = presented.apply(
        lambda row: _presentation_category(row, taxonomy), axis=1
    )
    presented["base_work_label"] = presented.apply(
        lambda row: _base_work_label(row, taxonomy), axis=1
    )
    unit_counts = presented.groupby(
        ["presentation_category", "base_work_label"], dropna=False
    )["normalized_unit"].transform("nunique")
    presented["work_label"] = presented["base_work_label"]
    multiple_units = unit_counts.gt(1)
    presented.loc[multiple_units, "work_label"] = (
        presented.loc[multiple_units, "base_work_label"]
        + " — per "
        + presented.loc[multiple_units, "normalized_unit"].map(_human)
    )
    presented["work_key"] = presented.apply(
        lambda row: hashlib.sha256(
            json.dumps(
                {
                    "category": row["presentation_category"],
                    "work": row["base_work_label"],
                    "unit": _text(row["normalized_unit"]),
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest(),
        axis=1,
    )
    presented["variant_label"] = presented.apply(
        lambda row: _variant_label(row, taxonomy), axis=1
    )
    presented["source_priority"] = presented["source_role"].map(
        lambda value: _SOURCE_PRIORITY.get(_text(value).casefold(), 99)
    )
    presented = presented.sort_values(
        [
            "source_priority",
            "presentation_category",
            "work_label",
            "variant_label",
            "controlled_scope_key",
        ],
        kind="mergesort",
    )
    # Equivalent visible variants resolve deterministically to the strongest
    # governed role; source names never become user-facing selector labels.
    presented = presented.drop_duplicates(
        ["work_key", "variant_label"], keep="first"
    )
    return presented.sort_values(
        ["presentation_category", "work_label", "variant_label"],
        kind="mergesort",
    ).reset_index(drop=True)


def common_presentation_choices(choices: pd.DataFrame) -> pd.DataFrame:
    """Return the governed priority-scope subset used by the simple UI.

    The complete presentation table remains available behind the explicit
    full-catalog control.  Synthetic and development fixtures without any
    registered priority scope retain their complete table so the UI never
    becomes empty merely because a fixture is intentionally small.
    """

    if choices.empty:
        raise CalculatorSetupError("the calculator has no presentation choices")
    required = {"scope_id", "work_key"}
    if not required.issubset(choices.columns):
        raise CalculatorSetupError(
            "presentation choices lack governed priority-scope identity"
        )
    registry = _priority_scope_registry()
    priority = set(registry["scope_id"])
    common = choices.loc[
        choices["scope_id"].astype("string").isin(priority)
    ].copy()
    if common.empty:
        return choices.copy()
    display_columns = {
        "base_work_label",
        "controlled_scope_key",
        "normalized_unit",
        "variant_label",
        "work_label",
    }
    if not display_columns.issubset(common.columns):
        return common.reset_index(drop=True)

    metadata = registry.set_index("scope_id")
    labels = metadata["display_label"].to_dict()
    ranks = metadata["rank"].to_dict()
    common["work_label"] = common["scope_id"].map(labels)
    common["base_work_label"] = common["work_label"]
    common["_priority_rank"] = common["scope_id"].map(ranks)
    common["work_key"] = common.apply(
        lambda row: hashlib.sha256(
            json.dumps(
                {
                    "presentation_view": "priority_scope",
                    "scope_id": _text(row["scope_id"]),
                    "unit": _text(row["normalized_unit"]),
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest(),
        axis=1,
    )
    return common.sort_values(
        ["_priority_rank", "work_label", "variant_label", "controlled_scope_key"],
        kind="mergesort",
    ).drop(columns="_priority_rank").reset_index(drop=True)


def available_homeowner_projects(
    choices: pd.DataFrame,
) -> tuple[HomeownerProject, ...]:
    """Return only homeowner projects backed by a currently served scope."""

    if choices.empty or "scope_id" not in choices.columns:
        raise CalculatorSetupError(
            "presentation choices lack homeowner-project scope identity"
        )
    available_scope_ids = {
        _text(value) for value in choices["scope_id"] if _text(value)
    }
    projects = tuple(
        project
        for project in HOMEOWNER_PROJECTS
        if available_scope_ids.intersection(project.scope_ids)
    )
    if projects:
        return projects

    # Small development fixtures can intentionally omit the governed homeowner
    # registry. Keep their UI testable without changing the production baskets.
    fallback = common_presentation_choices(choices)
    fallback_ids = tuple(
        dict.fromkeys(_text(value) for value in fallback["scope_id"] if _text(value))
    )
    return (
        HomeownerProject(
            "available_fixture_work",
            "Available project work",
            "This serving fixture does not contain the governed homeowner basket "
            "registry; choose from its available project scopes.",
            fallback_ids,
        ),
    )


def homeowner_project_choices(
    choices: pd.DataFrame,
    project: HomeownerProject,
) -> pd.DataFrame:
    """Return a project-sized choice table in the project's intentional order."""

    required = {"scope_id", "controlled_scope_key", "work_key", "work_label"}
    if not required.issubset(choices.columns):
        raise CalculatorSetupError(
            "presentation choices lack homeowner-project selection fields"
        )
    order = {scope_id: index for index, scope_id in enumerate(project.scope_ids)}
    selected = choices.loc[
        choices["scope_id"].astype("string").isin(project.scope_ids)
    ].copy()
    selected["homeowner_project_order"] = selected["scope_id"].map(order)
    return selected.sort_values(
        [
            "homeowner_project_order",
            "work_label",
            "variant_label",
            "controlled_scope_key",
        ],
        kind="mergesort",
    ).reset_index(drop=True)


def _scope_id_label(scope_id: str) -> str:
    names = _homeowner_scope_names()
    return names.get(scope_id, _human(scope_id.split("__", 1)[-1]))


def project_basket_addition_error(
    basket: Sequence[Mapping[str, object]],
    additions: Sequence[Mapping[str, object]],
    by_key: Mapping[str, pd.Series],
) -> str | None:
    """Explain duplicate or likely double-counted lines before mutating a basket."""

    existing_keys = {
        _text(item.get("controlled_scope_key")) for item in basket
    }
    addition_keys = [
        _text(item.get("controlled_scope_key")) for item in additions
    ]
    if any(not key or key not in by_key for key in addition_keys):
        return "One or more selected scopes are no longer available. Reselect the work."
    if len(set(addition_keys)) != len(addition_keys):
        return "The same project scope and detail was selected more than once."
    if existing_keys.intersection(addition_keys):
        return "That project scope and detail is already in the basket."

    all_scope_ids = [
        _text(by_key[key].get("scope_id"))
        for key in (
            *(
                _text(item.get("controlled_scope_key"))
                for item in basket
                if _text(item.get("controlled_scope_key")) in by_key
            ),
            *addition_keys,
        )
    ]
    for index, left in enumerate(all_scope_ids):
        for right in all_scope_ids[index + 1 :]:
            if frozenset({left, right}) in _HOMEOWNER_SCOPE_CONFLICT_PAIRS:
                return (
                    f"{_scope_id_label(left)} and {_scope_id_label(right)} are "
                    "overlapping alternatives and could double-count the project. "
                    "Choose one."
                )
    return None


def _money(value: float | None, currency: str | None) -> str:
    if value is None or not math.isfinite(float(value)):
        return "Unavailable"
    prefix = "$" if currency == "USD" else f"{currency or ''} "
    return f"{prefix}{float(value):,.2f}"


def _priced_unit_label(value_unit: str | None) -> str:
    """Render ``USD/linear_foot`` as the user-facing unit ``Linear Foot``."""

    text = _text(value_unit)
    unit = text.split("/", 1)[1] if "/" in text else text
    return _human(unit)


def calculate_allowance(
    response: UnifiedPricingResponse,
    state_multiplier: StateMultiplierRecord,
    breakdown: ComponentBreakdown | None = None,
) -> AllowanceAmounts:
    """Keep governed arithmetic neutral and attach one research-only overlay."""

    if (
        response.status != "estimated"
        or response.unit_estimate is None
        or response.extended_estimate is None
        or response.currency != "USD"
    ):
        raise ValueError("allowance amounts require an estimated USD response")
    policy = response.policy_eligibility
    if policy is None:
        raise ValueError("allowance response lacks typed policy eligibility")
    if policy.serving_mode != response.serving_mode:
        raise ValueError("allowance response serving mode conflicts with policy")
    if response.serving_mode == GOVERNED_RECOMMENDATION and not policy.governed_eligible:
        raise ValueError("unpromoted response cannot produce a governed allowance")
    if response.serving_mode == INTERNAL_RESEARCH and not (
        policy.production_promoted or policy.research_only
    ):
        raise ValueError("response is not eligible for internal research output")
    if not re.fullmatch(r"[0-9a-f]{64}", response.calculation_fingerprint):
        raise ValueError("allowance response lacks a calculation fingerprint")
    if response.lineage.get("calculation_fingerprint_contract") not in {
        "unified-pricing-calculation-fingerprint.v2",
        "unified-pricing-project-fingerprint.v2",
    }:
        raise ValueError(
            "allowance response lacks a complete calculation fingerprint"
        )
    if not re.fullmatch(r"[0-9a-f]{64}", policy.release_manifest_sha256 or ""):
        raise ValueError("allowance response lacks a release-manifest binding")
    base_unit_price = Decimal(str(response.unit_estimate)).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    base_extended_price = Decimal(str(response.extended_estimate)).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    reconciled = breakdown or build_component_breakdown(response)
    if (
        reconciled.all_in_unit_estimate != base_unit_price
        or reconciled.all_in_extended_estimate != base_extended_price
        or reconciled.quantity != Decimal(str(response.quantity))
    ):
        raise ValueError("component breakdown does not match the all-in response")
    context_checks = (
        (reconciled.serving_mode, response.serving_mode, "serving mode"),
        (reconciled.release_version, policy.release_version, "release version"),
        (
            reconciled.release_manifest_sha256,
            policy.release_manifest_sha256,
            "release manifest",
        ),
        (
            reconciled.head_policy_version,
            policy.head_policy_version,
            "policy version",
        ),
        (
            reconciled.evaluation_version,
            policy.evaluation_version,
            "evaluation version",
        ),
        (reconciled.all_in_head, policy.selected_head, "all-in head"),
        (
            reconciled.calculation_fingerprint,
            response.calculation_fingerprint,
            "calculation fingerprint",
        ),
        (
            reconciled.base_policy_fingerprint,
            policy.policy_fingerprint,
            "base policy fingerprint",
        ),
    )
    for actual, expected, label in context_checks:
        if actual != expected:
            raise ValueError(f"component breakdown {label} does not match response")
    if response.serving_mode == GOVERNED_RECOMMENDATION:
        for component in reconciled.components[:3]:
            component_policy = component.policy_eligibility
            if component.extended_estimate and (
                component_policy is None or not component_policy.governed_eligible
            ):
                raise ValueError(
                    "policy-ineligible component cannot contribute to governed allowance"
                )
    multiplier = Decimal(str(state_multiplier.multiplier))
    unit_price = base_unit_price
    extended_price = base_extended_price
    reconciled_components = reconciled.components
    component_unit_prices = tuple(
        Decimal(str(component.unit_estimate)).quantize(
            _CENT, rounding=ROUND_HALF_UP
        )
        for component in reconciled_components
    )
    component_extended_prices = tuple(
        Decimal(str(component.extended_estimate)).quantize(
            _CENT, rounding=ROUND_HALF_UP
        )
        for component in reconciled_components
    )
    if sum(component_unit_prices, Decimal("0.00")) != unit_price:
        raise ValueError("component unit allocations do not reconcile to base price")
    if sum(component_extended_prices, Decimal("0.00")) != extended_price:
        raise ValueError(
            "component extended allocations do not reconcile to base price"
        )
    adjusted_components = tuple(
        ComponentAllowanceAmounts(
            name=component.name,
            availability=component.availability,
            status=component.status,
            unit_price=component_unit_prices[index],
            extended_price=component_extended_prices[index],
            support_count=component.support_count,
            family_count=component.family_count,
            source_count=component.source_count,
            evidence_sources_used=component.evidence_sources_used,
            fallback_level=component.fallback_level,
            abstention_reason=component.abstention_reason,
            lineage=component.lineage,
            evidence_class=component.evidence_class,
            trust_label=component.trust_label,
            production_blockers=component.production_blockers,
        )
        for index, component in enumerate(reconciled_components)
    )
    contingency = (extended_price * CONTINGENCY_RATE).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    return AllowanceAmounts(
        unit_price=unit_price,
        extended_price=extended_price,
        contingency=contingency,
        final_allowance=(extended_price + contingency).quantize(
            _CENT, rounding=ROUND_HALF_UP
        ),
        base_unit_price=base_unit_price,
        base_extended_price=base_extended_price,
        state_code=state_multiplier.state,
        state_multiplier=multiplier,
        state_multiplier_version=state_multiplier.version,
        state_validation_status=state_multiplier.validation_status,
        provisional_benchmark_overlay=provisional_benchmark_overlay(
            state_multiplier
        ),
        learned_market_effect=null_learned_market_effect(),
        breakdown_availability=reconciled.availability,
        component_reconciliation_method=reconciled.reconciliation_method,
        component_state_adjustment_method="provisional_benchmark_not_applied",
        labor=adjusted_components[0],
        material=adjusted_components[1],
        equipment=adjusted_components[2],
        other=adjusted_components[3],
    )


def _stable_sha256(payload: Mapping[str, object]) -> str:
    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _policy_registry_identity(assets: CalculatorAssets) -> Mapping[str, object]:
    return {
        partition: {
            "schema_version": policy.get("schema_version"),
            "classification": policy.get("classification"),
            "evaluation_decision": policy.get("evaluation_decision"),
            "evaluation_version": policy.get("evaluation_version"),
            "release_version": policy.get("release_version"),
            "artifact_hash_bindings": policy.get("artifact_hash_bindings"),
            "production_promotion": policy.get("production_promotion"),
        }
        for partition, policy in sorted(assets.head_policies.items())
    }


def pricing_request_fingerprint(
    assets: CalculatorAssets,
    row: pd.Series,
    *,
    quantity: float,
    serving_mode: str,
) -> str:
    """Bind a pricing response to every model input and trusted policy artifact."""

    request = request_from_choice(row, quantity=quantity)
    request_fields = {
        field: getattr(request, field)
        for field in UnifiedPricingRequest.__dataclass_fields__
    }
    return _stable_sha256(
        {
            "fingerprint_contract": "unified-pricing-request-fingerprint.v2",
            "calculator_version": CALCULATOR_VERSION,
            "serving_response_version": SERVING_RESPONSE_VERSION,
            "component_breakdown_version": COMPONENT_BREAKDOWN_VERSION,
            "calculator_output_version": CALCULATOR_OUTPUT_VERSION,
            "calculator_csv_export_version": CALCULATOR_CSV_EXPORT_VERSION,
            "project_calculation_version": PROJECT_CALCULATION_VERSION,
            "project_export_version": PROJECT_EXPORT_VERSION,
            "allowance_calculation_version": ALLOWANCE_CALCULATION_VERSION,
            "serving_mode": serving_mode,
            "request": request_fields,
            "controlled_scope_key": _text(row.get("controlled_scope_key")),
            "asset_hashes": {
                "model": assets.model_sha256,
                "canonical_evidence": assets.evidence_sha256,
                "dispositions": assets.dispositions_sha256,
                "governance_policy": assets.governance_policy_sha256,
                "geography_identity_binding": (
                    assets.geography_identity_binding.fingerprint
                ),
            },
            "head_policies": _policy_registry_identity(assets),
        }
    )


def calculation_signature(
    assets: CalculatorAssets,
    row: pd.Series,
    *,
    quantity: float,
    postal_code: str = "",
    serving_mode: str = GOVERNED_RECOMMENDATION,
) -> str:
    """Bind a governed result without display-only benchmark bytes."""

    payload: Mapping[str, object] = {
        "fingerprint_contract": "unified-pricing-calculation-fingerprint.v2",
        "pricing_request_fingerprint": pricing_request_fingerprint(
            assets,
            row,
            quantity=quantity,
            serving_mode=serving_mode,
        ),
        "postal_code": str(postal_code),
        "geography_identity_binding": (
            assets.geography_identity_binding.fingerprint
        ),
        "serving_mode": serving_mode,
        "calculator_version": CALCULATOR_VERSION,
        "allowance_calculation_version": ALLOWANCE_CALCULATION_VERSION,
        "contingency_rate": str(CONTINGENCY_RATE),
    }
    return _stable_sha256(payload)


def state_benchmark_display_signature(
    assets: CalculatorAssets,
    *,
    state_code: str,
) -> str:
    """Fingerprint the unapplied state benchmark for UI staleness only."""

    try:
        benchmark = assets.state_multipliers[state_code]
    except KeyError as exc:
        raise ValueError("state_code is not present in the display benchmark") from exc
    return _stable_sha256(
        {
            "signature_contract": "state-benchmark-display-signature.v1",
            "state_multipliers_sha256": assets.state_multipliers_sha256,
            "state_benchmark": benchmark.model_dump(mode="json"),
        }
    )


def _primary_hierarchy_level(
    model_payload: Mapping[str, object], partition: str
) -> str:
    heads = model_payload.get("heads", {})
    head = heads.get(partition, {}) if isinstance(heads, Mapping) else {}
    levels = head.get("lookup_levels", []) if isinstance(head, Mapping) else []
    if not isinstance(levels, list) or not levels:
        return ""
    first = levels[0]
    return _text(first.get("name")) if isinstance(first, Mapping) else ""


def _fallback_display(
    assets: CalculatorAssets, response: UnifiedPricingResponse
) -> str:
    partition = _text(response.lineage.get("compatibility_partition"))
    primary = _primary_hierarchy_level(assets.model_payload, partition)
    if primary and response.fallback_level == primary:
        return "None"
    return f"Applied — {_human(response.fallback_level)}"


def _component_money(
    component: ComponentAllowanceAmounts,
    *,
    extended: bool,
) -> str:
    """Distinguish unavailable component evidence from a supported zero."""

    if component.availability == "unavailable":
        return "Unavailable"
    value = component.extended_price if extended else component.unit_price
    return _money(float(value), "USD")


def _component_artifact_version(component: ComponentAllowanceAmounts) -> str:
    version = _text(component.lineage.get("model_version"))
    if version:
        return version
    base_lineage = component.lineage.get("all_in_base_lineage", {})
    return (
        _text(base_lineage.get("model_version"))
        if isinstance(base_lineage, Mapping)
        else ""
    )


def _component_record_fields(
    component: ComponentAllowanceAmounts,
    *,
    serving_mode: str,
) -> dict[str, str]:
    prefix = component.name
    available = component.availability != "unavailable"
    return {
        f"{prefix}_availability": component.availability,
        f"{prefix}_unit_price": f"{component.unit_price:.2f}" if available else "",
        f"{prefix}_cost": (
            f"{component.extended_price:.2f}" if available else ""
        ),
        f"{prefix}_support_count": str(component.support_count),
        f"{prefix}_family_count": str(component.family_count),
        f"{prefix}_source_count": str(component.source_count),
        f"{prefix}_evidence_sources_used": "; ".join(
            _source_display_name(source)
            for source in component.evidence_sources_used
        ),
        f"{prefix}_matching_hierarchy": component.fallback_level,
        f"{prefix}_artifact_version": _component_artifact_version(component),
        f"{prefix}_abstention_reason": component.abstention_reason or "",
        f"{prefix}_evidence_class": component.evidence_class,
        f"{prefix}_trust_label": (
            "Candidate allocation"
            if serving_mode == INTERNAL_RESEARCH
            and component.availability not in {"unavailable", "derived"}
            and component.trust_label != "Recommended allowance"
            else component.trust_label
        ),
        f"{prefix}_production_blockers": "; ".join(
            _text(blocker)
            for blocker in component.production_blockers
            if _text(blocker)
        ),
    }


def _result_record(
    *,
    work_label: str,
    variant_label: str,
    quantity: float,
    unit: str,
    state_code: str,
    postal_code: str,
    amounts: AllowanceAmounts,
    response: UnifiedPricingResponse,
    geography: CalculatorGeographyIdentity | None = None,
) -> dict[str, str]:
    """Return one policy-labeled result plus its non-additive allocations."""

    resolved_geography = geography or resolve_calculator_geography(
        state_code, postal_code
    )

    record = {
        "record_contract_version": CALCULATOR_OUTPUT_VERSION,
        "csv_contract_version": CALCULATOR_CSV_EXPORT_VERSION,
        "serving_response_contract_version": response.contract_version,
        "allowance_calculation_version": amounts.calculation_version,
        "calculation_fingerprint": response.calculation_fingerprint,
        "scope": work_label,
        "variant": "" if variant_label == "Standard" else variant_label,
        "quantity": str(Decimal(str(quantity)).normalize()),
        "unit": _human(unit),
        "state": state_code,
        "zip": postal_code,
        "unit_price": f"{amounts.unit_price:.2f}",
        "extended_cost": f"{amounts.extended_price:.2f}",
        "contingency": f"{amounts.contingency:.2f}",
        "total_with_contingency": f"{amounts.final_allowance:.2f}",
        "currency": "USD",
        "serving_mode": response.serving_mode,
        "trust_label": response.trust_label,
        "selected_head": _text(response.lineage.get("selected_head")),
        "head_class": _text(response.lineage.get("head_class")),
        "promotion_decision": _text(response.lineage.get("promotion_decision")),
        "decision_reason_codes": "; ".join(
            _text(code)
            for code in response.lineage.get("decision_reason_codes", [])
            if _text(code)
        ),
        "evaluation_version": _text(response.lineage.get("evaluation_version")),
        "production_blockers": "; ".join(
            _text(blocker)
            for blocker in response.lineage.get("production_blockers", [])
            if _text(blocker)
        ),
        "artifact_hashes": json.dumps(
            _governed_export_artifact_hashes(response.lineage),
            sort_keys=True,
            separators=(",", ":"),
        ),
        "component_breakdown_availability": amounts.breakdown_availability,
        "component_reconciliation_method": (
            amounts.component_reconciliation_method
        ),
        "predictive_interval": PREDICTIVE_INTERVAL_UNAVAILABLE,
        "descriptive_range": "Descriptive range unavailable",
        "raw_eligible_records": str(response.support_count),
        "contributing_source_families": str(response.source_count),
        "independent_evidence_families": str(response.family_count),
        "independent_properties": "unavailable",
        "independent_projects": "unavailable",
        "market_time_coverage": "unavailable",
        "geographic_identity_status": resolved_geography.resolution_status,
        "geographic_identity_method": resolved_geography.resolution_method,
        "geographic_identity_confidence": resolved_geography.resolution_confidence,
        "geographic_identity_allocations": json.dumps(
            [
                {
                    "state_code": item.state_code,
                    "county_fips": item.county_fips,
                    "cbsa_code": item.cbsa_code,
                    "allocation_ratio": str(item.allocation_ratio),
                    "allocation_method": item.allocation_method,
                }
                for item in resolved_geography.memberships
            ],
            sort_keys=True,
            separators=(",", ":"),
        ),
        "geographic_identity_allocation_total": str(
            resolved_geography.allocation_total
        ),
        "geographic_identity_vintage": (
            resolved_geography.crosswalk_vintage or "unresolved"
        ),
        "geographic_identity_version": resolved_geography.crosswalk_version,
        "geographic_identity_factor": "1.00",
        "learned_market_effect_status": amounts.learned_market_effect.status,
        "learned_market_effect_weight": (
            f"{amounts.learned_market_effect.learned_weight:.1f}"
        ),
        "learned_market_effect_labor_factor": "1.00",
        "learned_market_effect_nonlabor_factor": "1.00",
        "learned_market_effect_version": amounts.learned_market_effect.version,
        "evidence_sources_used": "; ".join(
            _source_display_name(source)
            for source in response.evidence_sources_used
        ),
        "matching_hierarchy": response.fallback_level,
        "artifact_version": _text(response.lineage.get("model_version")),
    }
    for component in amounts.components:
        record.update(
            _component_record_fields(component, serving_mode=response.serving_mode)
        )
    return record


def _result_csv_bytes(record: Mapping[str, str]) -> bytes:
    """Generate a one-row CSV in memory after a fresh calculation."""

    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(record))
    writer.writeheader()
    writer.writerow(record)
    return buffer.getvalue().encode("utf-8")


def _pdf_escape(value: object) -> str:
    text = str(value).encode("ascii", errors="replace").decode("ascii")
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _plain_lines_pdf_bytes(lines: Sequence[str]) -> bytes:
    """Generate a wrapped, paginated deterministic PDF from allowlisted lines."""

    wrapped: list[str] = []
    for raw_line in lines:
        line = str(raw_line)
        if not line:
            wrapped.append("")
            continue
        wrapped.extend(
            textwrap.wrap(
                line,
                width=92,
                break_long_words=True,
                break_on_hyphens=True,
                replace_whitespace=False,
                drop_whitespace=True,
            )
            or [""]
        )
    lines_per_page = 52
    pages = [
        wrapped[index : index + lines_per_page]
        for index in range(0, len(wrapped), lines_per_page)
    ] or [[]]
    page_object_ids = [3 + (index * 2) for index in range(len(pages))]
    font_object_id = 3 + (len(pages) * 2)
    kid_refs = " ".join(f"{object_id} 0 R" for object_id in page_object_ids)
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        (
            f"<< /Type /Pages /Kids [{kid_refs}] /Count {len(pages)} >>"
        ).encode("ascii"),
    ]
    for page_index, page_lines in enumerate(pages):
        page_object_id = page_object_ids[page_index]
        content_object_id = page_object_id + 1
        content = "BT\n/F1 9 Tf\n42 758 Td\n12 TL\n"
        content += "\n".join(
            f"({_pdf_escape(line)}) Tj\nT*" for line in page_lines
        )
        content += "\nET\n"
        stream = content.encode("ascii")
        objects.extend(
            [
                (
                    f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    f"/Resources << /Font << /F1 {font_object_id} 0 R >> >> "
                    f"/Contents {content_object_id} 0 R >>"
                ).encode("ascii"),
                (
                    b"<< /Length "
                    + str(len(stream)).encode("ascii")
                    + b" >>\nstream\n"
                    + stream
                    + b"endstream"
                ),
            ]
        )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    payload = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(payload))
        payload.extend(f"{index} 0 obj\n".encode("ascii"))
        payload.extend(obj)
        payload.extend(b"\nendobj\n")
    xref_offset = len(payload)
    payload.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    payload.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        payload.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    payload.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(payload)


def _result_pdf_bytes(record: Mapping[str, str]) -> bytes:
    """Generate a compact, explicit one-page PDF entirely in memory."""

    lines = [
        "RealBooks Rehab Pricing Result",
        "",
        f"Scope: {record['scope']}",
        f"Variant: {record['variant'] or 'Standard'}",
        f"Quantity: {record['quantity']} {record['unit']}",
        f"Location: {record['state']} {record['zip']}",
        f"Unit price: ${record['unit_price']}",
        f"Extended cost: ${record['extended_cost']}",
        "Cost allocation (already included in extended cost):",
        (
            f"  Labor: ${record['labor_cost']}"
            if record["labor_cost"]
            else "  Labor: Unavailable"
        ),
        (
            f"  Material: ${record['material_cost']}"
            if record["material_cost"]
            else "  Material: Unavailable"
        ),
        (
            f"  Equipment: ${record['equipment_cost']}"
            if record["equipment_cost"]
            else "  Equipment: Unavailable"
        ),
        f"  Other/unallocated: ${record['other_cost']}",
        f"Contingency: ${record['contingency']}",
        f"{record['trust_label']}: ${record['total_with_contingency']}",
        "",
        record["predictive_interval"],
        record["descriptive_range"],
        f"Raw eligible records: {record['raw_eligible_records']}",
        (
            "Contributing source families: "
            f"{record['contributing_source_families']}"
        ),
        (
            "Independent evidence families / properties / projects: "
            f"{record['independent_evidence_families']} / "
            f"{record['independent_properties']} / "
            f"{record['independent_projects']}"
        ),
        f"Market / time coverage: {record['market_time_coverage']}",
        "Geographic identity factor: 1.00 (no price effect)",
        (
            "Learned market effect: "
            f"{record['learned_market_effect_status']} | weight "
            f"{record['learned_market_effect_weight']} | labor/nonlabor 1.00/1.00"
        ),
        f"Evidence used: {record['evidence_sources_used']}",
        f"Matching hierarchy: {record['matching_hierarchy']}",
        (
            f"Labor support: {record['labor_support_count']} "
            f"({record['labor_evidence_sources_used'] or 'unavailable'})"
        ),
        (
            f"Material support: {record['material_support_count']} "
            f"({record['material_evidence_sources_used'] or 'unavailable'})"
        ),
        (
            f"Equipment support: {record['equipment_support_count']} "
            f"({record['equipment_evidence_sources_used'] or 'unavailable'})"
        ),
        f"Component reconciliation: {record['component_reconciliation_method']}",
        f"Artifact version: {record['artifact_version']}",
        f"Selected head: {record['selected_head']}",
        f"Head class: {record['head_class']}",
        f"Promotion decision: {record['promotion_decision']}",
        f"Evaluation version: {record['evaluation_version']}",
        f"Production blockers: {record['production_blockers'] or 'None'}",
    ]
    return _plain_lines_pdf_bytes(lines)


def _project_pdf_bytes(project: ProjectEstimate) -> bytes:
    """Generate a deterministic project PDF from the same reconciled records."""

    note = project_note_payload(project)
    lines = [
        "RealBooks Rehab Project Estimate",
        f"Project ID: {note['project_id']}",
        f"Calculation ID: {note['calculation_id']}",
        f"Location: {project.state_code} {project.postal_code}",
        (
            "Geographic identity: factor 1.00; method "
            f"{project.geography_identity.resolution_method}; vintage "
            f"{project.geography_identity.crosswalk_vintage or 'unresolved'}"
        ),
        f"Mode: {project.serving_mode}",
        PREDICTIVE_INTERVAL_UNAVAILABLE,
        "",
    ]
    for record in note["lines"]:
        amount = record["immutable_model_amount"] or "Unavailable"
        override = record["user_override_amount"] or "None"
        lines.append(
            f"{record['line_number']}. {record['controlled_scope']} | model "
            f"{amount} | override {override} | {record['trust_label']}"
        )
        lines.append(
            f"  Head/evaluation: {record['selected_head']} / "
            f"{record['evaluation_version']}"
        )
        lines.append(
            "  Production blockers: "
            + str(record["production_blockers"] or "None")
        )
        lines.append(
            "  Learned market effect: "
            f"{record['learned_market_effect_status']} weight "
            f"{record['learned_market_effect_weight']}"
        )
        for component_name, label in (
            ("labor", "Labor"),
            ("material", "Material"),
            ("equipment", "Equipment"),
            ("residual", "Derived residual / unallocated"),
        ):
            allocation = record[f"{component_name}_allocation"]
            lines.append(
                f"  {label}: {allocation or 'Unavailable'} | "
                f"{record[f'{component_name}_availability']} | "
                f"{record[f'{component_name}_trust_label']}"
            )
    lines.extend(
        [
            "",
            "Model subtotal: "
            + str(
                project.scope_subtotal
                if project.scope_subtotal is not None
                else "Unavailable"
            ),
            "Model contingency: "
            + str(
                project.contingency
                if project.contingency is not None
                else "Unavailable"
            ),
            "Model total: "
            + str(
                project.final_planning_total
                if project.final_planning_total is not None
                else "Unavailable"
            ),
            "User-adjusted total: "
            + str(
                project.effective_project_total
                if project.effective_project_total is not None
                else "Unavailable"
            ),
            f"Fingerprint: {project.output_fingerprint}",
        ]
    )
    return _plain_lines_pdf_bytes(lines)


def _render_result(
    assets: CalculatorAssets,
    response: UnifiedPricingResponse,
    amounts: AllowanceAmounts | None,
    *,
    selected: pd.Series,
    work_label: str,
    variant_label: str,
    quantity: float,
    postal_code: str,
    geography: CalculatorGeographyIdentity,
) -> None:
    """Render either a governed abstention or the simple allowance result."""

    if response.status != "estimated" or amounts is None:
        st.warning(
            "Estimator abstained: "
            + (
                _human(response.abstention_reason)
                if response.abstention_reason
                else "Unsupported request"
            )
        )
        st.markdown(
            f"**Selected head:** {_text(response.lineage.get('selected_head')) or 'Unavailable'}"
        )
        st.markdown(
            f"**Head class:** {_human(response.lineage.get('head_class'))}"
        )
        st.markdown(
            "**Evaluation decision:** "
            + _human(response.lineage.get("evaluation_decision"))
        )
        reason_codes = response.lineage.get("decision_reason_codes", [])
        st.markdown(
            "**Reason codes:** "
            + (
                ", ".join(_human(code) for code in reason_codes)
                if isinstance(reason_codes, list) and reason_codes
                else _human(response.abstention_reason)
            )
        )
        st.markdown(
            "**Release / evaluation:** "
            + _text(response.lineage.get("release_version"))
            + " / "
            + _text(response.lineage.get("evaluation_version"))
        )
        st.caption(f"Response contract: {response.contract_version}")
        blockers = response.lineage.get("production_blockers", [])
        if isinstance(blockers, list) and blockers:
            st.markdown(
                "**Production blockers:** "
                + ", ".join(_human(blocker) for blocker in blockers)
            )
        return

    unit_label = _priced_unit_label(response.value_unit)
    st.markdown("### Pricing result")
    st.metric(response.trust_label, _money(float(amounts.final_allowance), "USD"))
    itemized = pd.DataFrame(
        [
            {
                "Scope": work_label,
                "Quantity": f"{quantity:g}",
                "Unit": unit_label,
                "Unit price": _money(float(amounts.unit_price), "USD"),
                "Extended cost": _money(float(amounts.extended_price), "USD"),
                "Contingency": _money(float(amounts.contingency), "USD"),
            }
        ]
    )
    st.table(itemized)

    st.markdown("#### Cost breakdown")
    component_rows = []
    for component in amounts.components:
        availability = (
            "Derived residual"
            if component.availability == "derived"
            else _human(component.availability)
        )
        component_rows.append(
            {
                "Component": (
                    "Derived residual / unallocated"
                    if component.name == "other"
                    else _human(component.name)
                ),
                "Availability": availability,
                "Unit allocation": _component_money(component, extended=False),
                "Extended allocation": _component_money(component, extended=True),
                "Evidence count": (
                    f"{component.support_count:,}"
                    if component.availability != "derived"
                    else "Derived"
                ),
                "Independent families": (
                    f"{component.family_count:,}"
                    if component.availability != "derived"
                    else "Derived"
                ),
                "Evidence class": (
                    _human(component.evidence_class)
                ),
                "Trust label": (
                    "Candidate allocation"
                    if response.serving_mode == INTERNAL_RESEARCH
                    and component.availability not in {"unavailable", "derived"}
                    and component.trust_label != "Recommended allowance"
                    else component.trust_label
                ),
                "Production blockers": ", ".join(
                    _human(blocker)
                    for blocker in component.production_blockers
                ),
            }
        )
    st.table(pd.DataFrame(component_rows))
    st.caption(
        "Labor, material, equipment, and unallocated residual are arithmetic "
        "allocations. Reconciliation does not validate component accuracy."
    )
    st.info(PREDICTIVE_INTERVAL_UNAVAILABLE)
    st.caption(
        "Descriptive range unavailable: no compatible source-specific low/high "
        "range is present for this exact scope, unit, market, and time basis."
    )

    source_names = [
        _source_display_name(source) for source in response.evidence_sources_used
    ]
    state_name = STATE_NAMES[amounts.state_code]
    st.caption(
        f"Includes a {amounts.contingency_rate:.0%} contingency. A provisional "
        f"{state_name} benchmark overlay ({amounts.state_multiplier:.4f}×) is "
        "shown separately and is not applied. It is a research comparison, not "
        "learned market truth; geographic "
        "identity has factor 1.00 and the learned market effect is NOT_READY with "
        "weight 0.0."
    )

    with st.expander("How this price was determined"):
        st.markdown(
            "**Evidence actually used:** "
            + (", ".join(source_names) if source_names else "Unavailable")
        )
        st.markdown(f"**Matching hierarchy:** {_human(response.fallback_level)}")
        st.markdown(f"**Raw eligible records:** {response.support_count:,}")
        st.markdown(
            f"**Contributing source families:** {response.source_count:,}"
        )
        st.markdown(
            "**Independent evidence families:** "
            f"{response.family_count:,}"
        )
        st.markdown("**Independent properties / projects:** Unavailable")
        st.markdown("**Market / time coverage:** Unavailable")
        st.markdown(
            "**Artifact version:** " + _text(response.lineage.get("model_version"))
        )
        st.markdown(
            "**Selected head / class:** "
            + _text(response.lineage.get("selected_head"))
            + " / "
            + _human(response.lineage.get("head_class"))
        )
        st.markdown(
            "**Promotion decision:** "
            + _human(response.lineage.get("promotion_decision"))
        )
        st.markdown(
            "**Evaluation version:** "
            + _text(response.lineage.get("evaluation_version"))
        )
        blockers = response.lineage.get("production_blockers", [])
        st.markdown(
            "**Production blockers:** "
            + (
                ", ".join(_human(blocker) for blocker in blockers)
                if isinstance(blockers, list) and blockers
                else "None"
            )
        )
        st.markdown(f"**Fallback:** {_fallback_display(assets, response)}")
        st.markdown(
            "**Component reconciliation:** "
            + _human(amounts.component_reconciliation_method)
        )
        for component in amounts.components:
            label = (
                "Derived residual / unallocated"
                if component.name == "other"
                else _human(component.name)
            )
            if component.availability == "unavailable":
                detail = "Unavailable"
                if component.abstention_reason:
                    detail += f" — {_human(component.abstention_reason)}"
            elif component.availability == "derived":
                detail = "Derived residual of the all-in base"
            else:
                sources = ", ".join(
                    _source_display_name(source)
                    for source in component.evidence_sources_used
                ) or "Lineage unavailable"
                detail = (
                    f"{component.support_count:,} raw record(s) · "
                    f"{component.family_count:,} independent family/families · "
                    f"{sources} · "
                    f"{_human(component.fallback_level)}"
                )
            artifact_version = _component_artifact_version(component)
            if artifact_version:
                detail += f" · {artifact_version}"
            st.markdown(f"**{label}:** {detail}")
        prior_only = set(response.evidence_sources_used) == {"faster_freedom"}
        if prior_only:
            st.warning(
                "Prior fallback: this price uses the CPI-adjusted Faster Freedom "
                "planning prior, not an observed contractor outcome."
            )
        else:
            st.caption(
                "No source is listed unless its evidence contributed to this exact lookup cell."
            )
        st.markdown(
            f"**Provisional benchmark overlay:** {state_name} ({amounts.state_code}) × "
            f"{amounts.state_multiplier:.4f}"
        )
        st.caption(
            "This undated state benchmark is not applied to the base-price lookup or "
            "any recommendation. It is a research comparison, not observed outcome "
            "truth or a learned factor, and cannot promote. ZIP identity creates no "
            "multiplier."
        )
        st.markdown(
            "**Learned market effect:** NOT_READY · weight 0.0 · labor 1.00 · "
            "nonlabor 1.00"
        )
        source_lineage = response.lineage.get("source_lineage", {})
        if isinstance(source_lineage, Mapping):
            for source in response.evidence_sources_used:
                record = source_lineage.get(source, {})
                hashes = (
                    record.get("source_artifact_sha256s", [])
                    if isinstance(record, Mapping)
                    else []
                )
                short_hashes = [f"{_text(value)[:12]}…" for value in hashes]
                if short_hashes:
                    st.caption(
                        f"{_source_display_name(source)} lineage: "
                        + ", ".join(short_hashes)
                    )
        st.caption(
            f"Model {assets.model_sha256[:12]}… · Evidence "
            f"{assets.evidence_sha256[:12]}… · Release "
            f"{assets.release_manifest_sha256[:12]}… · State table "
            f"{assets.state_multipliers_sha256[:12]}…"
        )

    record = _result_record(
        work_label=work_label,
        variant_label=variant_label,
        quantity=quantity,
        unit=_text(selected.get("normalized_unit")),
        state_code=amounts.state_code,
        postal_code=postal_code,
        amounts=amounts,
        response=response,
        geography=geography,
    )
    export_columns = st.columns(2)
    export_columns[0].download_button(
        "Download CSV",
        data=_result_csv_bytes(record),
        file_name="realbooks_rehab_allowance.csv",
        mime="text/csv",
        use_container_width=True,
    )
    export_columns[1].download_button(
        "Download PDF",
        data=_result_pdf_bytes(record),
        file_name="realbooks_rehab_allowance.pdf",
        mime="application/pdf",
        use_container_width=True,
    )


def _show_setup_abstention(error: CalculatorSetupError) -> None:
    st.error("Estimator abstained: governed serving inputs are not ready.")
    st.write(str(error))
    st.caption(
        "This calculator never falls back to the legacy estimator, stale catalog "
        "prices, synthetic data, or an unverified evidence table."
    )
    with st.expander("Expected deployment artifacts"):
        st.code(
            f"{SERVING_ASSET_MODE_ENV}=public_deployment\n"
            f"{PUBLIC_BUNDLE_PATH_ENV}=<authorized-bundle>\n"
            f"{PUBLIC_BUNDLE_MANIFEST_PATH_ENV}=<authorized-manifest>\n"
            f"{PUBLIC_BUNDLE_MANIFEST_SHA256_ENV}=<deployment-trust-anchor>\n"
            f"{STATE_MULTIPLIERS_PATH_ENV}=<governed-state-table>\n\n"
            "Run the documented deployment preflight before application startup."
        )


def _priority_scope_registry() -> pd.DataFrame:
    """Load plain priority-scope presentation metadata from governed config."""

    columns = ["scope_id", "display_label", "rank"]
    if not DEFAULT_PRIORITY_REGISTRY_PATH.is_file():
        return pd.DataFrame(columns=columns)
    try:
        registry = pd.read_csv(
            DEFAULT_PRIORITY_REGISTRY_PATH,
            dtype=str,
            usecols=[
                "scope_id",
                "scope_name",
                "category",
                "rank",
                "priority_tier",
            ],
        )
    except (OSError, ValueError):
        return pd.DataFrame(columns=columns)
    registry = registry.loc[registry["priority_tier"].eq("priority")].copy()
    registry["scope_id"] = registry["scope_id"].fillna("").str.strip()
    registry["scope_name"] = registry["scope_name"].fillna("").str.strip()
    registry["category"] = registry["category"].fillna("").str.strip()
    registry["rank"] = pd.to_numeric(registry["rank"], errors="coerce")
    if (
        registry.empty
        or registry["scope_id"].eq("").any()
        or registry["scope_name"].eq("").any()
        or registry["rank"].isna().any()
        or registry["scope_id"].duplicated().any()
    ):
        return pd.DataFrame(columns=columns)
    registry["display_label"] = registry.apply(
        lambda row: (
            f"Full {row['category']} Replacement"
            if row["scope_name"].casefold() == "full replacement"
            and row["category"]
            else row["scope_name"]
        ),
        axis=1,
    )
    return registry.loc[:, columns].sort_values(
        ["rank", "scope_id"], kind="mergesort"
    )


def _priority_scope_ids() -> set[str]:
    """Load governed emphasis IDs without affecting serving eligibility."""

    return set(_priority_scope_registry()["scope_id"])


def _homeowner_scope_names() -> dict[str, str]:
    """Load concise homeowner labels from the governed rehab scope registry."""

    if not DEFAULT_PRIORITY_REGISTRY_PATH.is_file():
        return {}
    try:
        registry = pd.read_csv(
            DEFAULT_PRIORITY_REGISTRY_PATH,
            dtype=str,
            usecols=["scope_id", "scope_name", "category"],
        )
    except (OSError, ValueError):
        return {}
    registry = registry.fillna("")
    names = {
        _text(row["scope_id"]): (
            f"Full {_text(row['category'])} Replacement"
            if _text(row["scope_name"]).casefold() == "full replacement"
            and _text(row["category"])
            else _text(row["scope_name"])
        )
        for _, row in registry.iterrows()
        if _text(row["scope_id"]) and _text(row["scope_name"])
    }
    # Correct legacy display typos without altering governed scope identity.
    names["exterior__ashphalt_drivway"] = "Asphalt Driveway"
    return names


def _remove_project_basket_item(controlled_scope_key: str) -> None:
    """Remove one line before rerender and clear its dynamic widget state."""

    basket = st.session_state.get(_PROJECT_BASKET_STATE_KEY, [])
    if isinstance(basket, list):
        st.session_state[_PROJECT_BASKET_STATE_KEY] = [
            item
            for item in basket
            if isinstance(item, Mapping)
            and _text(item.get("controlled_scope_key")) != controlled_scope_key
        ]
    st.session_state.pop(_PROJECT_RESULT_STATE_KEY, None)
    for prefix in (
        "project_basket_quantity_",
        "project_basket_unit_",
        "project_override_enabled_",
        "project_override_amount_",
        "project_override_reason_",
        "project_remove_",
    ):
        st.session_state.pop(prefix + controlled_scope_key, None)


def _validated_stored_project(value: object) -> ProjectEstimate | None:
    """Accept a prior Streamlit-run project by structure and response integrity.

    Streamlit re-executes this entrypoint on every interaction.  A frozen
    dataclass saved in session state therefore belongs to the previous run's
    class identity even though its values remain valid.  Runtime ``isinstance``
    checks would incorrectly discard it, so the restore boundary validates the
    complete response fingerprint instead.
    """

    required_fields = (
        "calculation_version",
        "fingerprint",
        "state_code",
        "postal_code",
        "serving_mode",
        "geography_identity",
        "lines",
        "scope_subtotal",
        "contingency",
        "governed_fees_and_adjustments",
        "final_planning_total",
        "effective_scope_subtotal",
        "effective_contingency",
        "effective_project_total",
        "output_fingerprint",
    )
    if any(not hasattr(value, field) for field in required_fields):
        return None
    project = cast(ProjectEstimate, value)
    try:
        _require_project_output_integrity(project)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    return project


def _render_project_mode(
    assets: CalculatorAssets,
    *,
    serving_mode: str,
) -> None:
    """Render the default configuration-driven, multi-line project workflow."""

    choices = build_presentation_choices(assets.choices)
    priority_ids = _priority_scope_ids()
    homeowner_names = _homeowner_scope_names()
    homeowner_display_choices = choices.copy()
    mapped_names = homeowner_display_choices["scope_id"].map(homeowner_names)
    named = mapped_names.notna() & mapped_names.astype("string").ne("")
    homeowner_display_choices.loc[named, "work_label"] = mapped_names.loc[named]
    if "base_work_label" in homeowner_display_choices.columns:
        homeowner_display_choices.loc[named, "base_work_label"] = mapped_names.loc[
            named
        ]
    by_key = {
        _text(row["controlled_scope_key"]): row
        for _, row in homeowner_display_choices.iterrows()
    }
    stored_basket = st.session_state.get(_PROJECT_BASKET_STATE_KEY, [])
    if not isinstance(stored_basket, list):
        stored_basket = []
    basket = [
        dict(item)
        for item in stored_basket
        if isinstance(item, Mapping)
        and _text(item.get("controlled_scope_key")) in by_key
    ]
    st.session_state[_PROJECT_BASKET_STATE_KEY] = basket

    st.subheader("1. Project location")
    state_column, zip_column = st.columns(2)
    state_codes = sorted(assets.state_multipliers, key=lambda code: STATE_NAMES[code])
    state_code = state_column.selectbox(
        "Project state",
        state_codes,
        index=state_codes.index("FL"),
        format_func=lambda code: f"{STATE_NAMES[code]} ({code})",
    )
    postal_code = zip_column.text_input(
        "Project ZIP code", max_chars=5, placeholder="e.g. 33101"
    ).strip()
    st.caption(
        "ZIP stays text, including leading zeros. A known ZIP/state conflict blocks "
        "calculation; identity itself never changes price."
    )

    st.subheader("2. Choose a homeowner project")
    homeowner_projects = available_homeowner_projects(choices)
    project_lookup = {
        project.project_id: project for project in homeowner_projects
    }
    project_id = st.selectbox(
        "What project are you planning?",
        list(project_lookup),
        format_func=lambda value: project_lookup[value].label,
        help=(
            "Projects are small discovery baskets. They never change a scope's "
            "governed price, action, or unit."
        ),
    )
    selected_project = project_lookup[project_id]
    project_choices = homeowner_project_choices(choices, selected_project)
    st.caption(selected_project.description)

    scope_table = project_choices.loc[
        :, ["scope_id", "work_label"]
    ].drop_duplicates("scope_id", keep="first")
    scope_ids = scope_table["scope_id"].astype(str).tolist()
    presentation_scope_labels = dict(
        zip(scope_ids, scope_table["work_label"].astype(str), strict=True)
    )
    scope_labels = {
        scope_id: homeowner_names.get(
            scope_id, presentation_scope_labels[scope_id]
        )
        for scope_id in scope_ids
    }
    selected_scope_ids = st.multiselect(
        "Work to include",
        scope_ids,
        default=[],
        format_func=lambda value: scope_labels[value],
        placeholder="Select all that apply",
        help=(
            "Nothing is preselected. Choose only work that is part of this property "
            "project; overlap checks run before it reaches the basket."
        ),
        key=f"project_scope_basket_{project_id}",
    )
    if not selected_scope_ids:
        st.info("Select one or more scopes from this project basket.")

    additions: list[dict[str, object]] = []
    for selected_scope_id in selected_scope_ids:
        scoped = project_choices.loc[
            project_choices["scope_id"].eq(selected_scope_id)
        ].copy()
        work_table = scoped.loc[:, ["work_key", "work_label"]].drop_duplicates()
        work_labels = dict(
            zip(work_table["work_key"], work_table["work_label"], strict=True)
        )
        if len(work_table) == 1:
            selected_work_key = _text(work_table.iloc[0]["work_key"])
        else:
            selected_work_key = st.selectbox(
                f"Work option — {scope_labels[selected_scope_id]}",
                work_table["work_key"].tolist(),
                format_func=lambda value, labels=work_labels: labels[value],
                key=f"project_work_option_{project_id}_{selected_scope_id}",
            )
        filtered = scoped.loc[scoped["work_key"].eq(selected_work_key)].copy()
        variants = filtered.loc[
            :, ["controlled_scope_key", "variant_label"]
        ].drop_duplicates()
        variant_labels = dict(
            zip(
                variants["controlled_scope_key"],
                variants["variant_label"],
                strict=True,
            )
        )
        if len(variants) == 1:
            variant_key = _text(variants.iloc[0]["controlled_scope_key"])
        else:
            variant_key = st.selectbox(
                f"Scope detail — {scope_labels[selected_scope_id]}",
                variants["controlled_scope_key"].tolist(),
                format_func=lambda value, labels=variant_labels: labels[value],
                help=(
                    "Choose a size, material, finish, or other detail only when "
                    "the governed price differs."
                ),
                key=f"project_scope_detail_{project_id}_{selected_scope_id}",
            )
        selected_for_add = filtered.loc[
            filtered["controlled_scope_key"].eq(variant_key)
        ].iloc[0]
        add_quantity_column, add_unit_column = st.columns(2)
        add_quantity = add_quantity_column.number_input(
            f"Quantity — {scope_labels[selected_scope_id]}",
            min_value=0.01,
            value=1.0,
            step=1.0,
            key=(
                "project_add_quantity_"
                + hashlib.sha256(variant_key.encode("utf-8")).hexdigest()[:16]
            ),
        )
        add_unit_column.text_input(
            f"Unit — {scope_labels[selected_scope_id]}",
            value=_human(selected_for_add["normalized_unit"]),
            disabled=True,
            key=(
                "project_add_unit_"
                + hashlib.sha256(variant_key.encode("utf-8")).hexdigest()[:16]
            ),
        )
        additions.append(
            {
                "controlled_scope_key": variant_key,
                "quantity": float(add_quantity),
            }
        )

    if st.button(
        "Add selected work",
        type="secondary",
        use_container_width=True,
        disabled=not additions,
    ):
        error = project_basket_addition_error(basket, additions, by_key)
        if error:
            st.error(error)
        else:
            basket.extend(additions)
            st.session_state[_PROJECT_BASKET_STATE_KEY] = basket
            st.session_state.pop(_PROJECT_RESULT_STATE_KEY, None)
            st.success(f"Added {len(additions)} scope(s) to the project basket.")

    with st.expander("Advanced: add a technical costbook scope"):
        st.caption(
            "Use this only when the homeowner project baskets do not describe the "
            "work. Technical component scopes may overlap project-level scopes."
        )
        show_full_catalog = st.checkbox(
            "Enable full technical catalog",
            value=False,
            key="project_full_scope_catalog",
        )
        if show_full_catalog:
            full_work_count = choices["work_key"].nunique()
            st.warning(
                f"Advanced catalog enabled: {full_work_count:,} technical scopes. "
                "Confirm the unit and avoid duplicating work already in the basket."
            )
            categories_present = set(choices["presentation_category"])
            categories = [
                name for name in CATEGORY_ORDER if name in categories_present
            ]
            category = st.selectbox(
                "Technical category",
                categories,
                help=(
                    "Category labels come from the governed presentation "
                    "configuration."
                ),
            )
            search = st.text_input(
                "Search technical scopes",
                placeholder="Try wiring, shingles, cabinets…",
            ).strip()
            work_table = choices.loc[
                choices["presentation_category"].eq(category),
                ["work_key", "work_label"],
            ].drop_duplicates()
            if search:
                terms = [term.casefold() for term in search.split() if term]
                for term in terms:
                    work_table = work_table.loc[
                        work_table["work_label"]
                        .astype(str)
                        .str.casefold()
                        .str.contains(re.escape(term), regex=True)
                    ]
            if work_table.empty:
                st.info("No matching technical scope was found. Try a broader search.")
            else:
                work_table = work_table.sort_values("work_label", kind="mergesort")
                technical_work_labels = dict(
                    zip(
                        work_table["work_key"],
                        work_table["work_label"],
                        strict=True,
                    )
                )
                technical_work_key = st.selectbox(
                    "Technical scope",
                    work_table["work_key"].tolist(),
                    format_func=lambda value: technical_work_labels[value],
                )
                filtered = choices.loc[
                    choices["work_key"].eq(technical_work_key)
                ].copy()
                variants = filtered.loc[
                    :, ["controlled_scope_key", "variant_label"]
                ].drop_duplicates()
                variant_labels = dict(
                    zip(
                        variants["controlled_scope_key"],
                        variants["variant_label"],
                        strict=True,
                    )
                )
                if len(variants) == 1:
                    technical_variant_key = _text(
                        variants.iloc[0]["controlled_scope_key"]
                    )
                else:
                    technical_variant_key = st.selectbox(
                        "Technical scope detail",
                        variants["controlled_scope_key"].tolist(),
                        format_func=lambda value: variant_labels[value],
                    )
                technical_row = filtered.loc[
                    filtered["controlled_scope_key"].eq(technical_variant_key)
                ].iloc[0]
                technical_quantity_column, technical_unit_column = st.columns(2)
                technical_quantity = technical_quantity_column.number_input(
                    "Technical scope quantity",
                    min_value=0.01,
                    value=1.0,
                    step=1.0,
                )
                technical_unit_column.text_input(
                    "Technical controlled unit",
                    value=_human(technical_row["normalized_unit"]),
                    disabled=True,
                )
                st.caption(
                    "Controlled action: "
                    + _human(technical_row.get("work_action"))
                    + (
                        " · Priority scope"
                        if _text(technical_row.get("scope_id")) in priority_ids
                        else ""
                    )
                )
                if st.button(
                    "Add technical scope",
                    type="secondary",
                    use_container_width=True,
                ):
                    technical_addition = [
                        {
                            "controlled_scope_key": technical_variant_key,
                            "quantity": float(technical_quantity),
                        }
                    ]
                    error = project_basket_addition_error(
                        basket, technical_addition, by_key
                    )
                    if error:
                        st.error(error)
                    else:
                        basket.extend(technical_addition)
                        st.session_state[_PROJECT_BASKET_STATE_KEY] = basket
                        st.session_state.pop(_PROJECT_RESULT_STATE_KEY, None)
                        st.success("Added the technical scope to the project basket.")

    st.subheader("3. Project basket")
    if not basket:
        st.info("Add at least one project scope to calculate a project.")
        st.session_state.pop(_PROJECT_RESULT_STATE_KEY, None)
        return

    requests: list[tuple[pd.Series, float]] = []
    overrides: dict[str, ProjectLineOverride] = {}
    updated_basket: list[dict[str, object]] = []
    for line_number, item in enumerate(basket, start=1):
        key = _text(item["controlled_scope_key"])
        row = by_key[key]
        st.markdown(
            f"**{line_number}. {_text(row['work_label'])}** — "
            f"{_text(row['variant_label'])}"
        )
        quantity_column, unit_column, remove_column = st.columns([2, 1, 1])
        quantity = quantity_column.number_input(
            f"Quantity for line {line_number}",
            min_value=0.01,
            value=float(item.get("quantity", 1.0)),
            step=1.0,
            key=f"project_basket_quantity_{key}",
        )
        unit_column.text_input(
            f"Unit for line {line_number}",
            value=_human(row["normalized_unit"]),
            disabled=True,
            key=f"project_basket_unit_{key}",
        )
        remove_column.button(
            f"Remove line {line_number}",
            key=f"project_remove_{key}",
            on_click=_remove_project_basket_item,
            args=(key,),
        )
        override_enabled = st.checkbox(
            f"Add user override for line {line_number}",
            value=bool(item.get("override_enabled", False)),
            key=f"project_override_enabled_{key}",
            help=(
                "The immutable model amount remains visible; the override and "
                "delta stay separate."
            ),
        )
        updated: dict[str, object] = {
            "controlled_scope_key": key,
            "quantity": float(quantity),
            "override_enabled": override_enabled,
        }
        if override_enabled:
            override_column, reason_column = st.columns(2)
            override_amount = override_column.number_input(
                f"User override amount for line {line_number}",
                min_value=0.0,
                value=float(item.get("override_amount", 0.0)),
                step=10.0,
                key=f"project_override_amount_{key}",
            )
            override_reason = reason_column.text_input(
                f"Override reason for line {line_number}",
                value=_text(item.get("override_reason")),
                key=f"project_override_reason_{key}",
            ).strip()
            updated.update(
                {
                    "override_amount": float(override_amount),
                    "override_reason": override_reason,
                }
            )
            overrides[key] = ProjectLineOverride(
                amount=Decimal(str(override_amount)),
                reason=override_reason,
            )
        updated_basket.append(updated)
        requests.append((row, float(quantity)))
    basket = updated_basket
    st.session_state[_PROJECT_BASKET_STATE_KEY] = basket

    try:
        signature = project_output_request_signature(
            assets,
            requests,
            state_code=state_code,
            postal_code=postal_code,
            serving_mode=serving_mode,
            overrides=overrides,
        )
    except ValueError as exc:
        st.session_state.pop(_PROJECT_RESULT_STATE_KEY, None)
        st.error("Project input error: " + str(exc))
        return
    calculate = st.button("Calculate project estimate", type="primary", use_container_width=True)
    stored = st.session_state.get(_PROJECT_RESULT_STATE_KEY)
    if calculate:
        try:
            project = calculate_project_estimate(
                assets,
                requests,
                state_code=state_code,
                postal_code=postal_code,
                serving_mode=serving_mode,
                overrides=overrides,
            )
        except ValueError as exc:
            st.session_state.pop(_PROJECT_RESULT_STATE_KEY, None)
            st.error("Project calculation blocked: " + str(exc))
            return
        stored = {"signature": signature, "project": project}
        st.session_state[_PROJECT_RESULT_STATE_KEY] = stored
    elif isinstance(stored, Mapping) and stored.get("signature") != signature:
        st.session_state.pop(_PROJECT_RESULT_STATE_KEY, None)
        st.warning("Inputs changed. The previous project result is stale and has been hidden.")
        return
    if not isinstance(stored, Mapping):
        return
    project = _validated_stored_project(stored.get("project"))
    if project is None:
        st.session_state.pop(_PROJECT_RESULT_STATE_KEY, None)
        st.error(
            "Stored project result is invalid and has been hidden. "
            "Calculate the project again."
        )
        return
    st.subheader("4. Review calculated project")
    if project.final_planning_total is None:
        st.warning(
            "Estimator abstained for one or more lines. No recommended monetary "
            "project total is available."
        )
    else:
        line_labels = {line.response.trust_label for line in project.lines}
        total_label = (
            next(iter(line_labels))
            if len(line_labels) == 1
            else "Candidate estimate"
        )
        st.metric(total_label, _money(float(project.final_planning_total), "USD"))
    if any(line.user_override_amount is not None for line in project.lines):
        st.metric(
            "User-adjusted planning total",
            _money(
                float(project.effective_project_total)
                if project.effective_project_total is not None
                else None,
                "USD",
            ),
        )
    display = pd.DataFrame(project_estimate_records(project))
    st.dataframe(
        display.loc[:, [
            "controlled_scope", "action", "quantity", "unit", "trust_label",
            "immutable_model_amount", "user_override_amount", "override_delta",
            "effective_line_amount",
        ]],
        use_container_width=True,
        hide_index=True,
    )
    with st.expander("Evidence, ranges, and policy details"):
        st.info(PREDICTIVE_INTERVAL_UNAVAILABLE)
        st.caption(
            "Descriptive range unavailable unless a compatible source-specific "
            "low/high pair exists for the exact scope, unit, market, and time basis."
        )
        st.dataframe(
            display.loc[:, [
                "controlled_scope", "evidence_tier", "raw_eligible_records",
                "independent_evidence_families", "independent_properties",
                "independent_projects", "contributing_source_families",
                "contributing_sources", "market_time_coverage", "pricing_method",
                "selected_head", "head_class", "evaluation_version",
                "production_blockers", "abstention_reason",
            ]],
            use_container_width=True,
            hide_index=True,
        )
    with st.expander("Candidate allocations and assumptions"):
        st.dataframe(
            display.loc[:, [
                "controlled_scope", "labor_allocation", "labor_availability",
                "labor_trust_label", "material_allocation",
                "material_availability", "material_trust_label",
                "equipment_allocation", "equipment_availability",
                "equipment_trust_label", "residual_allocation",
                "residual_availability", "residual_trust_label",
                "assumptions", "exclusions", "warnings",
            ]],
            use_container_width=True,
            hide_index=True,
        )
    st.caption(
        "Named components are Candidate allocations in research mode. Derived residual / "
        "unallocated is arithmetic only; reconciliation is not accuracy evidence."
    )
    identity = project.geography_identity
    st.caption(
        f"Geography identity: {identity.resolution_status}; method "
        f"{identity.resolution_method}; confidence {identity.resolution_confidence}; "
        f"allocation {identity.allocation_method} totaling "
        f"{identity.allocation_total:.4f}; vintage "
        f"{identity.crosswalk_vintage or 'unresolved'}; version "
        f"{identity.crosswalk_version}. Identity factor is 1.00 and does not change price."
    )
    project_overlay = provisional_benchmark_overlay(
        assets.state_multipliers[project.state_code]
    )
    st.caption(
        f"Provisional benchmark overlay: {project.state_code} × "
        f"{project_overlay.factor:.4f}; unapplied research comparison only, "
        "not reviewed outcome truth or a learned recommendation. Learned market effect: "
        "NOT_READY; weight 0.0; labor/nonlabor factors 1.00/1.00; not "
        "production promoted."
    )
    st.info(
        "Account spending personalization is NOT_READY and disabled by default. "
        "Current qualifying same-account reviewed final-paid support is 0, so "
        "the applied factor remains 1.0 and no account candidate is loaded. "
        "The governed and market-adjusted baseline response, fingerprint, "
        "totals, note, CSV, and PDF remain unchanged. Manual overrides are "
        "preference evidence only."
    )
    if identity.memberships:
        st.caption(
            "Weighted identity memberships: "
            + "; ".join(
                f"{item.state_code or 'unknown'} county {item.county_fips}, "
                f"CBSA {item.cbsa_code or 'none'} at {item.allocation_ratio:.4f}"
                for item in identity.memberships
            )
        )
    for warning in identity.ambiguity_warnings:
        st.warning("Geography warning: " + warning)
    note = project_note_payload(project)
    with st.expander("Immutable project note"):
        st.code(note["plain_language_note"], language=None)
    export_columns = st.columns(3)
    export_columns[0].download_button(
        "Download project CSV",
        data=_project_csv_bytes(project),
        file_name="realbooks_rehab_project_estimate.csv",
        mime="text/csv",
        use_container_width=True,
    )
    export_columns[1].download_button(
        "Download project PDF",
        data=_project_pdf_bytes(project),
        file_name="realbooks_rehab_project_estimate.pdf",
        mime="application/pdf",
        use_container_width=True,
    )
    export_columns[2].download_button(
        "Download project note",
        data=_project_note_bytes(project),
        file_name="realbooks_rehab_project_note.txt",
        mime="text/plain",
        use_container_width=True,
    )
    with st.expander("Record downstream outcomes"):
        st.caption(
            "Use the reviewed gold-set intake template to retain quote, accepted bid, "
            "approved contract, original-scope final paid, and scope-growth stages separately."
        )
        template_path = PROJECT_ROOT / "data/templates/reviewed_rehab_gold_set_intake.v1.csv"
        if template_path.is_file():
            st.download_button(
                "Download reviewed outcome intake template",
                data=template_path.read_bytes(),
                file_name=template_path.name,
                mime="text/csv",
            )


def main() -> None:
    validate_launcher_preflight_attestation()
    st.set_page_config(
        page_title="RealBooks rehab allowance",
        page_icon="↗",
        layout="wide",
    )
    st.markdown(
        """
        <style>
        .block-container {max-width: 1120px; padding-top: 2rem;}
        div[data-testid="stMetric"] {background: #f4f7fb; padding: 1rem; border-radius: .7rem;}
        div[data-testid="stDataFrame"], div[data-testid="stTable"] {width: 100%;}
        div[data-testid="stHorizontalBlock"] {flex-wrap: wrap;}
        @media (max-width: 700px) {
          .block-container {padding: 1rem .75rem;}
          div[data-testid="column"] {min-width: 100% !important; flex: 1 1 100% !important;}
          [data-baseweb="select"] [data-baseweb="tag"] {
            height: auto !important;
            max-width: 100% !important;
            align-items: flex-start !important;
          }
          [data-baseweb="select"] [data-baseweb="tag"] > span[title] {
            max-width: none !important;
            white-space: normal !important;
            overflow: visible !important;
            text-overflow: clip !important;
            overflow-wrap: anywhere !important;
          }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.title("Rehab allowance calculator")
    st.caption("Choose the work, enter the quantity and location, then calculate.")

    try:
        assets = load_serving_assets()
    except CalculatorSetupError as exc:
        _show_setup_abstention(exc)
        return

    try:
        choices = build_presentation_choices(assets.choices)
    except CalculatorSetupError as exc:
        _show_setup_abstention(exc)
        return

    pricing_mode_label = st.radio(
        "Pricing trust mode",
        ("Governed recommendation", "Internal research"),
        horizontal=True,
        help=(
            "Governed recommendation fails closed unless the selected head has a "
            "reviewer-approved, versioned, hash-bound production decision."
        ),
    )
    serving_mode = (
        GOVERNED_RECOMMENDATION
        if pricing_mode_label == "Governed recommendation"
        else INTERNAL_RESEARCH
    )
    if serving_mode == INTERNAL_RESEARCH:
        st.warning(
            "Internal research mode may show candidate estimates and planning priors. "
            "They are not production recommendations."
        )
    mode = st.radio(
        "Workflow",
        ("Project", "Quick estimator"),
        horizontal=True,
        help=(
            "Project is the default multi-scope workflow. Quick estimator uses the "
            "same governed adapter for one scope."
        ),
    )
    if mode == "Project":
        _render_project_mode(assets, serving_mode=serving_mode)
        return

    st.header("Quick estimator")
    common_choices = common_presentation_choices(choices)
    show_full_catalog = st.checkbox(
        "Browse full scope catalog",
        value=False,
        help=(
            "The default list shows the governed priority rehab scopes. Turn this "
            "on only when the estimate needs a less common scope or technical detail."
        ),
        key="quick_full_scope_catalog",
    )
    selection_choices = choices if show_full_catalog else common_choices
    common_work_count = common_choices["work_key"].nunique()
    full_work_count = choices["work_key"].nunique()
    if full_work_count > common_work_count:
        st.caption(
            f"Showing {common_work_count:,} common project scopes. The full catalog "
            f"contains {full_work_count:,} scopes."
        )
    st.subheader("1. Choose a category")
    categories_present = set(selection_choices["presentation_category"])
    categories = [name for name in CATEGORY_ORDER if name in categories_present]
    category = st.selectbox("Category", categories, label_visibility="collapsed")

    st.subheader("2. Choose the work")
    search = st.text_input(
        "Search project scopes",
        placeholder="Try wiring, shingles, cabinets…",
    ).strip()
    work_table = selection_choices.loc[
        selection_choices["presentation_category"].eq(category),
        ["work_key", "work_label"],
    ].drop_duplicates()
    if search:
        terms = [term.casefold() for term in search.split() if term]
        label_text = work_table["work_label"].astype(str).str.casefold()
        for term in terms:
            work_table = work_table.loc[label_text.loc[work_table.index].str.contains(
                re.escape(term), regex=True
            )]
    if work_table.empty:
        st.info("No matching work was found. Try a broader search.")
        st.session_state.pop(_RESULT_STATE_KEY, None)
        return
    work_table = work_table.sort_values("work_label", kind="mergesort")
    work_labels = dict(
        zip(work_table["work_key"], work_table["work_label"], strict=True)
    )
    work_key = st.selectbox(
        "Work",
        work_table["work_key"].tolist(),
        format_func=lambda key: work_labels[key],
        label_visibility="collapsed",
    )
    selected_work_label = work_labels[work_key]
    filtered = selection_choices.loc[
        selection_choices["work_key"].eq(work_key)
    ].copy()
    variant_table = filtered.loc[
        :, ["controlled_scope_key", "variant_label"]
    ].drop_duplicates()
    if len(variant_table) > 1:
        variant_labels = dict(
            zip(
                variant_table["controlled_scope_key"],
                variant_table["variant_label"],
                strict=True,
            )
        )
        variant_key = st.selectbox(
            "Scope detail",
            variant_table["controlled_scope_key"].tolist(),
            format_func=lambda key: variant_labels[key],
            help="Choose a size, material, finish, or other detail only when pricing differs.",
        )
        filtered = filtered.loc[
            filtered["controlled_scope_key"].eq(variant_key)
        ].copy()
    selected_variant_label = _text(filtered.iloc[0]["variant_label"])

    st.subheader("3. Enter quantity and calculate")
    quantity_column, unit_column = st.columns(2)
    quantity = quantity_column.number_input(
        "Quantity",
        min_value=0.01,
        value=1.0,
        step=1.0,
    )
    unit_values = filtered["normalized_unit"].dropna().unique().tolist()
    if len(unit_values) != 1:
        st.warning(
            "This work does not resolve to one approved unit. Choose a more specific variant."
        )
        st.session_state.pop(_RESULT_STATE_KEY, None)
        return
    unit = _text(unit_values[0])
    unit_column.text_input("Unit", value=_human(unit), disabled=True)

    state_codes = sorted(
        assets.state_multipliers,
        key=lambda code: STATE_NAMES[code],
    )
    state_column, zip_column = st.columns(2)
    state_code = state_column.selectbox(
        "State",
        state_codes,
        index=state_codes.index("FL"),
        format_func=lambda code: f"{STATE_NAMES[code]} ({code})",
    )
    postal_code = zip_column.text_input(
        "ZIP code",
        max_chars=5,
        placeholder="e.g. 33101",
    ).strip()
    selected_state_multiplier = assets.state_multipliers[state_code]

    if len(filtered) != 1:
        st.warning(
            "This scope and variant do not resolve to exactly one governed price."
        )
        st.session_state.pop(_RESULT_STATE_KEY, None)
        return

    selected = filtered.iloc[0]
    governed_signature = calculation_signature(
        assets,
        selected,
        quantity=float(quantity),
        postal_code=postal_code,
        serving_mode=serving_mode,
    )
    display_signature = state_benchmark_display_signature(
        assets,
        state_code=state_code,
    )
    ui_signature = _stable_sha256(
        {
            "signature_contract": "unified-pricing-quick-ui-state.v1",
            "governed_calculation_fingerprint": governed_signature,
            "display_only_state_benchmark_signature": display_signature,
        }
    )
    calculate = st.button(
        "Calculate estimate", type="primary", use_container_width=True
    )
    stored = st.session_state.get(_RESULT_STATE_KEY)
    if stored is not None and not isinstance(stored, Mapping):
        st.session_state.pop(_RESULT_STATE_KEY, None)
        stored = None

    if calculate:
        try:
            geography = resolve_calculator_geography(
                state_code,
                postal_code,
                binding=assets.geography_identity_binding,
            )
        except ValueError as exc:
            st.session_state.pop(_RESULT_STATE_KEY, None)
            st.error("Calculation blocked: " + str(exc))
            return
        response = estimate_choice(
            assets,
            selected,
            quantity=float(quantity),
            serving_mode=serving_mode,
            calculation_fingerprint=governed_signature,
        )
        breakdown = estimate_component_breakdown(
            assets,
            selected,
            quantity=float(quantity),
            base_response=response,
            serving_mode=serving_mode,
            calculation_fingerprint=governed_signature,
        )
        amounts = (
            calculate_allowance(
                response,
                selected_state_multiplier,
                breakdown,
            )
            if response.status == "estimated"
            else None
        )
        stored = {
            "signature": ui_signature,
            "response": response,
            "amounts": amounts,
            "geography": geography,
        }
        st.session_state[_RESULT_STATE_KEY] = stored
    elif isinstance(stored, Mapping) and stored.get("signature") != ui_signature:
        st.session_state.pop(_RESULT_STATE_KEY, None)
        st.warning(
            "Inputs changed. The previous result is stale and has been hidden. "
            "Select Calculate estimate to refresh it."
        )
        return

    if not isinstance(stored, Mapping):
        st.caption(
            "Changing category, work, variant, quantity, state, or ZIP hides the previous result."
        )
        return

    geography = stored.get("geography")
    try:
        current_geography = resolve_calculator_geography(
            state_code, postal_code, binding=assets.geography_identity_binding
        )
    except ValueError:
        st.session_state.pop(_RESULT_STATE_KEY, None)
        st.error(
            "Stored result identity is no longer valid and has been hidden. "
            "Calculate the estimate again."
        )
        return
    if getattr(geography, "fingerprint", None) != current_geography.fingerprint:
        st.session_state.pop(_RESULT_STATE_KEY, None)
        st.error(
            "Stored result geography no longer matches the governed identity "
            "binding and has been hidden. Calculate the estimate again."
        )
        return
    st.caption(
        f"Geography identity: {geography.resolution_status}; method "
        f"{geography.resolution_method}; confidence {geography.resolution_confidence}; "
        f"allocation {geography.allocation_method} totaling "
        f"{geography.allocation_total:.4f}; vintage "
        f"{geography.crosswalk_vintage or 'unresolved'}; version "
        f"{geography.crosswalk_version}. Identity factor is 1.00 and does not change price."
    )
    if geography.memberships:
        st.caption(
            "Weighted identity memberships: "
            + "; ".join(
                f"{item.state_code or 'unknown'} county {item.county_fips}, "
                f"CBSA {item.cbsa_code or 'none'} at {item.allocation_ratio:.4f}"
                for item in geography.memberships
            )
        )
    for warning in geography.ambiguity_warnings:
        st.warning("Geography warning: " + warning)

    _render_result(
        assets,
        stored["response"],
        stored.get("amounts"),
        selected=selected,
        work_label=selected_work_label,
        variant_label=selected_variant_label,
        quantity=float(quantity),
        postal_code=postal_code,
        geography=geography,
    )


if __name__ == "__main__":
    main()
