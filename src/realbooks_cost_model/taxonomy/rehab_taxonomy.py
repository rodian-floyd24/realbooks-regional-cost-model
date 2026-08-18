"""Controlled rehab taxonomy and Cost To Renovate mapping rules.

The taxonomy is intentionally controlled. Raw source labels are preserved for
auditability, but the model does not create a new target class for every vendor
line item, project title, or scraped cost-guide row. Every item must roll up
into a finite set of categories so sparse data can fall back to stable
baselines.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import re
from typing import Mapping


CONFIDENCE_HIGH = "high"
CONFIDENCE_MEDIUM = "medium"
CONFIDENCE_LOW = "low"
CONFIDENCE_MANUAL_REVIEW = "manual_review"

METHOD_EXACT = "exact"
METHOD_KEYWORD_RULE = "keyword_rule"
METHOD_CATEGORY_RULE = "category_rule"
METHOD_MANUAL = "manual"
METHOD_FALLBACK = "fallback"

MODEL_TARGET_CATEGORY = "category"
MODEL_TARGET_SUBCATEGORY = "subcategory"
MODEL_TARGET_ITEM_LABEL = "item_label"
MODEL_TARGET_NONE = "not_model_eligible"


@dataclass(frozen=True)
class ModelTargetConfig:
    """Support thresholds for promoting taxonomy levels into model targets."""

    category_min_support: int = 20
    subcategory_min_support: int = 10
    item_label_min_support: int = 30
    promoted_item_labels: frozenset[str] = frozenset()


DEFAULT_MODEL_TARGET_CONFIG = ModelTargetConfig()


@dataclass(frozen=True)
class TaxonomyMapping:
    """One raw/source label mapped into the controlled rehab hierarchy."""

    raw_label: str
    normalized_label: str
    system_group: str
    controlled_category: str
    controlled_subcategory: str | None
    item_label: str
    mapping_confidence: str
    mapping_method: str
    manual_review_required: bool
    model_target_level: str
    notes: str = ""


SYSTEM_GROUPS: Mapping[str, str] = {
    "structure_exterior_envelope": "Structure / exterior envelope",
    "interior_finishes": "Interior finishes",
    "kitchen_bath_rooms": "Kitchen / bath / rooms",
    "mechanical_electrical_plumbing": "Mechanical, electrical, plumbing",
    "site_exterior_improvements": "Site / exterior improvements",
    "labor_services_equipment": "Labor / services / equipment",
    "materials_supplies": "Materials / supplies",
    "cleaning_turnover_maintenance": "Cleaning / turnover / maintenance",
    "soft_costs_other": "Soft costs / other",
}

_CATEGORY_GROUP_PAIRS: tuple[tuple[str, str], ...] = (
    ("roofing", "structure_exterior_envelope"),
    ("siding_exterior", "structure_exterior_envelope"),
    ("windows_doors", "structure_exterior_envelope"),
    ("foundation_structural", "structure_exterior_envelope"),
    ("framing_carpentry", "structure_exterior_envelope"),
    ("gutters_drainage", "structure_exterior_envelope"),
    ("drywall_plaster", "interior_finishes"),
    ("painting", "interior_finishes"),
    ("flooring", "interior_finishes"),
    ("trim_doors_finish_carpentry", "interior_finishes"),
    ("cabinets_countertops", "interior_finishes"),
    ("stairs_railings", "interior_finishes"),
    ("kitchen", "kitchen_bath_rooms"),
    ("bathroom", "kitchen_bath_rooms"),
    ("bedroom_living_area", "kitchen_bath_rooms"),
    ("laundry_utility_room", "kitchen_bath_rooms"),
    ("basement_attic_conversion", "kitchen_bath_rooms"),
    ("plumbing", "mechanical_electrical_plumbing"),
    ("electrical", "mechanical_electrical_plumbing"),
    ("hvac", "mechanical_electrical_plumbing"),
    ("water_heater", "mechanical_electrical_plumbing"),
    ("septic_sewer", "mechanical_electrical_plumbing"),
    ("appliances_fixtures", "mechanical_electrical_plumbing"),
    ("landscaping_grading", "site_exterior_improvements"),
    ("driveway_concrete_pavers", "site_exterior_improvements"),
    ("fencing_deck_patio", "site_exterior_improvements"),
    ("pool_spa", "site_exterior_improvements"),
    ("outdoor_living", "site_exterior_improvements"),
    ("garage_carport", "site_exterior_improvements"),
    ("general_contractor_labor", "labor_services_equipment"),
    ("trade_labor", "labor_services_equipment"),
    ("handyman_repairs", "labor_services_equipment"),
    ("demolition_disposal", "labor_services_equipment"),
    ("equipment_rental", "labor_services_equipment"),
    ("permits_inspection", "labor_services_equipment"),
    ("building_materials", "materials_supplies"),
    ("finish_materials", "materials_supplies"),
    ("hardware_fasteners", "materials_supplies"),
    ("tools_consumables", "materials_supplies"),
    ("cleaning_turnover", "cleaning_turnover_maintenance"),
    ("pest_control", "cleaning_turnover_maintenance"),
    ("maintenance_repair", "cleaning_turnover_maintenance"),
    ("safety_security", "cleaning_turnover_maintenance"),
    ("smart_home_low_voltage", "cleaning_turnover_maintenance"),
    ("design_engineering", "soft_costs_other"),
    ("insurance_warranty", "soft_costs_other"),
    ("office_admin_non_rehab", "soft_costs_other"),
    ("meals_travel_non_rehab", "soft_costs_other"),
    ("other_review", "soft_costs_other"),
)

CATEGORY_TO_SYSTEM_GROUP: Mapping[str, str] = dict(_CATEGORY_GROUP_PAIRS)
ALLOWED_CATEGORIES = frozenset(CATEGORY_TO_SYSTEM_GROUP)

CONTROLLED_SUBCATEGORIES: Mapping[str, tuple[str, ...]] = {
    "roofing": ("roof_repair", "roof_replacement", "roof_coating", "roof_flashing", "roof_ventilation"),
    "plumbing": (
        "fixture_install_repair",
        "pipe_repair_replace",
        "drain_cleaning",
        "water_supply",
        "shutoff_valves",
    ),
    "electrical": (
        "panel_breaker",
        "wiring_outlets_switches",
        "lighting",
        "low_voltage",
        "smoke_co_detector",
        "electrical_troubleshooting",
    ),
    "hvac": ("hvac_repair", "hvac_replacement", "ductwork", "thermostat_controls", "ventilation"),
    "flooring": ("tile", "vinyl_lvp", "laminate", "hardwood", "carpet", "floor_prep_repair"),
    "painting": ("interior_painting", "exterior_painting", "patch_prime_paint", "staining_finishing"),
    "drywall_plaster": ("drywall_repair", "drywall_install", "texture", "plaster_repair"),
    "kitchen": (
        "kitchen_remodel",
        "cabinets",
        "countertops",
        "sink_faucet_disposal",
        "backsplash",
        "kitchen_appliances",
    ),
    "bathroom": ("bathroom_remodel", "toilet", "vanity_sink", "shower_tub", "tile_surround", "bath_fixtures"),
    "windows_doors": (
        "interior_doors",
        "exterior_doors",
        "sliding_glass_door",
        "window_repair",
        "window_replacement",
        "locks_hardware",
    ),
    "demolition_disposal": ("demolition_labor", "dumpster_disposal", "hauling", "debris_cleanup"),
    "equipment_rental": ("tool_rental", "machinery_rental", "ladder_scaffold", "specialty_equipment"),
    "tools_consumables": (
        "sanding_supplies",
        "blades_bits",
        "caulk_adhesive",
        "tape_plastic",
        "cleaning_supplies",
        "fasteners",
    ),
    "maintenance_repair": ("general_repair", "punch_list", "minor_handyman", "emergency_repair", "failed_service_call"),
    "septic_sewer": ("sewer_line", "septic_service"),
}

SUBCATEGORY_TO_CATEGORY: Mapping[str, str] = {
    subcategory: category
    for category, subcategories in CONTROLLED_SUBCATEGORIES.items()
    for subcategory in subcategories
}

NON_REHAB_CATEGORIES = frozenset(
    {
        "office_admin_non_rehab",
        "meals_travel_non_rehab",
        "insurance_warranty",
        "other_review",
    }
)

DEFAULT_MODEL_TARGET_CATEGORIES = frozenset(
    {
        "roofing",
        "siding_exterior",
        "windows_doors",
        "foundation_structural",
        "drywall_plaster",
        "painting",
        "flooring",
        "cabinets_countertops",
        "kitchen",
        "bathroom",
        "basement_attic_conversion",
        "plumbing",
        "electrical",
        "hvac",
        "water_heater",
        "septic_sewer",
        "appliances_fixtures",
        "landscaping_grading",
        "driveway_concrete_pavers",
        "fencing_deck_patio",
        "pool_spa",
        "outdoor_living",
        "garage_carport",
        "demolition_disposal",
        "maintenance_repair",
    }
)

AMBIGUOUS_REVIEW_TERMS = frozenset(
    {
        "adu",
        "addition",
        "custom",
        "full home",
        "guest house",
        "in law",
        "major renovation",
        "remodel",
        "renovation",
        "suite",
        "whole house",
    }
)

_EXACT_RULES: Mapping[tuple[str, str], tuple[str, str | None]] = {
    ("kitchen", "full_kitchen_remodel"): ("kitchen", "kitchen_remodel"),
    ("bathroom", "full_bathroom_remodel"): ("bathroom", "bathroom_remodel"),
    ("exterior", "roof_replacement_asphalt_shingles"): ("roofing", "roof_replacement"),
    ("painting_and_walls", "interior_painting"): ("painting", "interior_painting"),
    ("flooring", "hardwood_floor_installation"): ("flooring", "hardwood"),
}

_CATEGORY_FALLBACKS: Mapping[str, tuple[str, str | None, str]] = {
    "kitchen": ("kitchen", "kitchen_remodel", CONFIDENCE_MEDIUM),
    "bathroom": ("bathroom", "bathroom_remodel", CONFIDENCE_MEDIUM),
    "basement": ("basement_attic_conversion", None, CONFIDENCE_MEDIUM),
    "flooring": ("flooring", None, CONFIDENCE_MEDIUM),
    "hvac_and_energy": ("hvac", None, CONFIDENCE_LOW),
    "plumbing": ("plumbing", None, CONFIDENCE_MEDIUM),
    "electrical": ("electrical", None, CONFIDENCE_MEDIUM),
    "painting_and_walls": ("painting", None, CONFIDENCE_MEDIUM),
    "outdoor_living": ("outdoor_living", None, CONFIDENCE_LOW),
    "smart_home_and_tech": ("smart_home_low_voltage", None, CONFIDENCE_MEDIUM),
}

_KEYWORD_RULES: tuple[tuple[tuple[str, ...], str, str | None, str], ...] = (
    (("meal", "coffee", "travel", "hotel", "airfare"), "meals_travel_non_rehab", None, CONFIDENCE_HIGH),
    (("office", "admin", "subscription", "software"), "office_admin_non_rehab", None, CONFIDENCE_HIGH),
    (("permit", "inspection"), "permits_inspection", None, CONFIDENCE_HIGH),
    (("dumpster",), "demolition_disposal", "dumpster_disposal", CONFIDENCE_HIGH),
    (("haul", "debris", "junk removal", "cleanout"), "demolition_disposal", "hauling", CONFIDENCE_HIGH),
    (("demolition", "demo", "tear out", "tear-out"), "demolition_disposal", "demolition_labor", CONFIDENCE_HIGH),
    (("roof coating",), "roofing", "roof_coating", CONFIDENCE_HIGH),
    (("flashing",), "roofing", "roof_flashing", CONFIDENCE_HIGH),
    (("roof vent", "ridge vent"), "roofing", "roof_ventilation", CONFIDENCE_HIGH),
    (("roof repair", "leak repair", "shingle repair"), "roofing", "roof_repair", CONFIDENCE_HIGH),
    (("roof", "shingle"), "roofing", "roof_replacement", CONFIDENCE_MEDIUM),
    (("gutter", "downspout", "drainage"), "gutters_drainage", None, CONFIDENCE_HIGH),
    (("siding", "stucco", "soffit", "fascia", "exterior trim"), "siding_exterior", None, CONFIDENCE_MEDIUM),
    (("window repair",), "windows_doors", "window_repair", CONFIDENCE_HIGH),
    (("window",), "windows_doors", "window_replacement", CONFIDENCE_MEDIUM),
    (("sliding glass", "patio door"), "windows_doors", "sliding_glass_door", CONFIDENCE_HIGH),
    (("shower door",), "bathroom", "shower_tub", CONFIDENCE_HIGH),
    (("garage door",), "garage_carport", None, CONFIDENCE_HIGH),
    (("shutter",), "windows_doors", "exterior_doors", CONFIDENCE_MEDIUM),
    (("lock", "door hardware"), "windows_doors", "locks_hardware", CONFIDENCE_HIGH),
    (("interior door",), "windows_doors", "interior_doors", CONFIDENCE_HIGH),
    (("door",), "windows_doors", "exterior_doors", CONFIDENCE_LOW),
    (("foundation", "structural", "load bearing", "load-bearing"), "foundation_structural", None, CONFIDENCE_HIGH),
    (("framing", "carpentry", "beam"), "framing_carpentry", None, CONFIDENCE_MEDIUM),
    (("drywall repair", "sheetrock repair", "wall patch"), "drywall_plaster", "drywall_repair", CONFIDENCE_HIGH),
    (("drywall", "sheetrock"), "drywall_plaster", "drywall_install", CONFIDENCE_MEDIUM),
    (("texture",), "drywall_plaster", "texture", CONFIDENCE_HIGH),
    (("plaster",), "drywall_plaster", "plaster_repair", CONFIDENCE_HIGH),
    (("exterior painting", "paint exterior"), "painting", "exterior_painting", CONFIDENCE_HIGH),
    (("interior painting", "paint interior"), "painting", "interior_painting", CONFIDENCE_HIGH),
    (("stain", "refinish"), "painting", "staining_finishing", CONFIDENCE_MEDIUM),
    (("paint", "wallpaper", "accent wall"), "painting", "patch_prime_paint", CONFIDENCE_MEDIUM),
    (("baseboard", "trim", "crown molding", "finish carpentry"), "trim_doors_finish_carpentry", None, CONFIDENCE_MEDIUM),
    (("stair", "staircase", "railing"), "stairs_railings", None, CONFIDENCE_HIGH),
    (("cabinet",), "cabinets_countertops", None, CONFIDENCE_HIGH),
    (("countertop", "quartz", "granite"), "cabinets_countertops", None, CONFIDENCE_HIGH),
    (("backsplash",), "kitchen", "backsplash", CONFIDENCE_HIGH),
    (("disposal", "kitchen sink", "kitchen faucet"), "kitchen", "sink_faucet_disposal", CONFIDENCE_HIGH),
    (("dishwasher", "range", "oven", "cooktop", "microwave", "refrigerator"), "appliances_fixtures", None, CONFIDENCE_MEDIUM),
    (("toilet",), "bathroom", "toilet", CONFIDENCE_HIGH),
    (("vanity", "bath sink"), "bathroom", "vanity_sink", CONFIDENCE_HIGH),
    (("shower", "bathtub", "tub"), "bathroom", "shower_tub", CONFIDENCE_HIGH),
    (("bath fixture", "bathroom fixture"), "bathroom", "bath_fixtures", CONFIDENCE_HIGH),
    (("laundry", "utility room"), "laundry_utility_room", None, CONFIDENCE_HIGH),
    (("basement", "attic"), "basement_attic_conversion", None, CONFIDENCE_MEDIUM),
    (("tile",), "flooring", "tile", CONFIDENCE_MEDIUM),
    (("vinyl plank", "lvp"), "flooring", "vinyl_lvp", CONFIDENCE_HIGH),
    (("laminate",), "flooring", "laminate", CONFIDENCE_HIGH),
    (("hardwood", "wood floor"), "flooring", "hardwood", CONFIDENCE_HIGH),
    (("carpet",), "flooring", "carpet", CONFIDENCE_HIGH),
    (("subfloor", "floor prep"), "flooring", "floor_prep_repair", CONFIDENCE_HIGH),
    (("water heater",), "water_heater", None, CONFIDENCE_HIGH),
    (("septic",), "septic_sewer", "septic_service", CONFIDENCE_HIGH),
    (("sewer",), "septic_sewer", "sewer_line", CONFIDENCE_HIGH),
    (("drain",), "plumbing", "drain_cleaning", CONFIDENCE_MEDIUM),
    (("pipe", "repiping", "water line"), "plumbing", "pipe_repair_replace", CONFIDENCE_HIGH),
    (("valve", "shutoff", "shut off"), "plumbing", "shutoff_valves", CONFIDENCE_HIGH),
    (("faucet", "sink", "fixture"), "plumbing", "fixture_install_repair", CONFIDENCE_MEDIUM),
    (("panel", "breaker"), "electrical", "panel_breaker", CONFIDENCE_HIGH),
    (("outlet", "switch", "wiring", "rewire", "gfci"), "electrical", "wiring_outlets_switches", CONFIDENCE_HIGH),
    (("smoke detector", "carbon monoxide", "co detector"), "electrical", "smoke_co_detector", CONFIDENCE_HIGH),
    (("light", "lighting", "ceiling fan"), "electrical", "lighting", CONFIDENCE_MEDIUM),
    (("low voltage",), "electrical", "low_voltage", CONFIDENCE_HIGH),
    (("electrical troubleshooting",), "electrical", "electrical_troubleshooting", CONFIDENCE_HIGH),
    (("duct",), "hvac", "ductwork", CONFIDENCE_HIGH),
    (("thermostat",), "hvac", "thermostat_controls", CONFIDENCE_HIGH),
    (("ventilation", "exhaust fan"), "hvac", "ventilation", CONFIDENCE_HIGH),
    (("hvac repair", "ac repair", "a/c repair", "furnace repair"), "hvac", "hvac_repair", CONFIDENCE_HIGH),
    (("hvac", "air conditioner", "a/c", "furnace", "heat pump"), "hvac", "hvac_replacement", CONFIDENCE_MEDIUM),
    (("landscap", "tree", "sod", "irrigation", "sprinkler", "grading", "mulch", "turf"), "landscaping_grading", None, CONFIDENCE_MEDIUM),
    (("driveway", "concrete", "paver", "sidewalk"), "driveway_concrete_pavers", None, CONFIDENCE_MEDIUM),
    (("fence", "deck", "patio", "pergola"), "fencing_deck_patio", None, CONFIDENCE_MEDIUM),
    (("pool", "spa", "hot tub"), "pool_spa", None, CONFIDENCE_HIGH),
    (("outdoor kitchen", "fire pit", "shed", "gazebo"), "outdoor_living", None, CONFIDENCE_MEDIUM),
    (("garage", "carport"), "garage_carport", None, CONFIDENCE_MEDIUM),
    (("pest", "termite", "rodent"), "pest_control", None, CONFIDENCE_HIGH),
    (("cleaning", "turnover", "make ready", "make-ready", "pressure washing"), "cleaning_turnover", None, CONFIDENCE_MEDIUM),
    (("security", "alarm", "camera", "smoke"), "safety_security", None, CONFIDENCE_MEDIUM),
    (("smart", "automation", "audio", "shade", "low voltage"), "smart_home_low_voltage", None, CONFIDENCE_MEDIUM),
    (("generator",), "electrical", "electrical_troubleshooting", CONFIDENCE_MEDIUM),
    (("architect", "engineer", "design"), "design_engineering", None, CONFIDENCE_HIGH),
    (("warranty", "insurance"), "insurance_warranty", None, CONFIDENCE_HIGH),
)


def normalize_category_label(raw_label: str) -> str:
    """Normalize free-form category or item text into stable snake_case."""
    text = (raw_label or "").strip().lower()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text


def is_allowed_category(category: str) -> bool:
    """Return True when the category is in the finite controlled taxonomy."""
    return normalize_category_label(category) in ALLOWED_CATEGORIES


def rollup_category(category_or_subcategory: str) -> str:
    """Roll a category or subcategory up to its stable system group."""
    label = normalize_category_label(category_or_subcategory)
    if label in SYSTEM_GROUPS:
        return label
    if label in CATEGORY_TO_SYSTEM_GROUP:
        return CATEGORY_TO_SYSTEM_GROUP[label]
    parent = SUBCATEGORY_TO_CATEGORY.get(label)
    if parent is not None:
        return CATEGORY_TO_SYSTEM_GROUP[parent]
    return CATEGORY_TO_SYSTEM_GROUP["other_review"]


def category_depth(label: str) -> int:
    """Return hierarchy depth: system group=1, category=2, subcategory=3."""
    normalized = normalize_category_label(label)
    if normalized in SYSTEM_GROUPS:
        return 1
    if normalized in CATEGORY_TO_SYSTEM_GROUP:
        return 2
    if normalized in SUBCATEGORY_TO_CATEGORY:
        return 3
    return 0


def is_training_eligible_category(category: str) -> bool:
    """True for categories that may enter cost-model training by default."""
    normalized = normalize_category_label(category)
    return normalized in DEFAULT_MODEL_TARGET_CATEGORIES and normalized not in NON_REHAB_CATEGORIES


def requires_manual_review(raw_label: str) -> bool:
    """Return True when a raw label maps ambiguously or into review buckets."""
    mapping = map_project_to_category(raw_label, None)
    return mapping.manual_review_required


def choose_model_target(
    mapping: TaxonomyMapping,
    *,
    category_support: int,
    subcategory_support: int = 0,
    item_label_support: int = 0,
    config: ModelTargetConfig = DEFAULT_MODEL_TARGET_CONFIG,
) -> str | None:
    """Choose the model target label after support-count guardrails.

    Sparse subcategories fall back to the parent category. Item labels are never
    returned unless explicitly whitelisted and sufficiently supported.
    """
    if not is_training_eligible_category(mapping.controlled_category):
        return None

    item_key = normalize_category_label(mapping.item_label)
    if (
        mapping.model_target_level == MODEL_TARGET_ITEM_LABEL
        and item_key in config.promoted_item_labels
        and item_label_support >= config.item_label_min_support
    ):
        return item_key

    if (
        mapping.controlled_subcategory
        and mapping.model_target_level == MODEL_TARGET_SUBCATEGORY
        and subcategory_support >= config.subcategory_min_support
    ):
        return mapping.controlled_subcategory

    if category_support >= config.category_min_support:
        return mapping.controlled_category

    return None


def map_project_to_category(project_name: str, project_category: str | None = None) -> TaxonomyMapping:
    """Map a source project label to the controlled rehab hierarchy."""
    item_label = (project_name or "").strip()
    normalized_label = normalize_category_label(item_label)
    source_category = normalize_category_label(project_category or "")
    text = f"{source_category} {normalized_label}".replace("_", " ").strip()

    if not item_label:
        return _mapping(
            raw_label=project_name or "",
            normalized_label=normalized_label,
            category="other_review",
            subcategory=None,
            confidence=CONFIDENCE_MANUAL_REVIEW,
            method=METHOD_FALLBACK,
            manual_review=True,
            model_target_level=MODEL_TARGET_NONE,
            notes="Blank source label cannot be mapped automatically.",
        )

    exact_key = (source_category, normalized_label)
    if exact_key in _EXACT_RULES:
        category, subcategory = _EXACT_RULES[exact_key]
        return _mapping(
            raw_label=item_label,
            normalized_label=normalized_label,
            category=category,
            subcategory=subcategory,
            confidence=CONFIDENCE_HIGH,
            method=METHOD_EXACT,
            manual_review=False,
            model_target_level=MODEL_TARGET_SUBCATEGORY if subcategory else MODEL_TARGET_CATEGORY,
            notes="Exact source-category/project rule.",
        )

    for keywords, category, subcategory, confidence in _KEYWORD_RULES:
        if _keyword_matches(text, keywords):
            manual_review = _is_ambiguous(text, category, confidence)
            return _mapping(
                raw_label=item_label,
                normalized_label=normalized_label,
                category=category,
                subcategory=subcategory,
                confidence=CONFIDENCE_MANUAL_REVIEW if manual_review else confidence,
                method=METHOD_KEYWORD_RULE,
                manual_review=manual_review,
                model_target_level=MODEL_TARGET_SUBCATEGORY if subcategory and not manual_review else MODEL_TARGET_CATEGORY,
                notes=_notes_for_mapping(text, "Keyword rule.", manual_review),
            )

    if source_category in _CATEGORY_FALLBACKS:
        category, subcategory, confidence = _CATEGORY_FALLBACKS[source_category]
        manual_review = _is_ambiguous(text, category, confidence)
        return _mapping(
            raw_label=item_label,
            normalized_label=normalized_label,
            category=category,
            subcategory=subcategory,
            confidence=CONFIDENCE_MANUAL_REVIEW if manual_review else confidence,
            method=METHOD_CATEGORY_RULE,
            manual_review=manual_review,
            model_target_level=MODEL_TARGET_CATEGORY,
            notes=_notes_for_mapping(text, "Source category fallback.", manual_review),
        )

    return _mapping(
        raw_label=item_label,
        normalized_label=normalized_label,
        category="other_review",
        subcategory=None,
        confidence=CONFIDENCE_MANUAL_REVIEW,
        method=METHOD_FALLBACK,
        manual_review=True,
        model_target_level=MODEL_TARGET_NONE,
        notes="No deterministic taxonomy rule matched; manual review required.",
    )


def _mapping(
    *,
    raw_label: str,
    normalized_label: str,
    category: str,
    subcategory: str | None,
    confidence: str,
    method: str,
    manual_review: bool,
    model_target_level: str,
    notes: str,
) -> TaxonomyMapping:
    if category not in CATEGORY_TO_SYSTEM_GROUP:
        category = "other_review"
        subcategory = None
        confidence = CONFIDENCE_MANUAL_REVIEW
        method = METHOD_FALLBACK
        manual_review = True
        model_target_level = MODEL_TARGET_NONE
        notes = "Invalid rule category was forced to other_review."

    if subcategory is not None and SUBCATEGORY_TO_CATEGORY.get(subcategory) != category:
        subcategory = None
        confidence = CONFIDENCE_MANUAL_REVIEW
        method = METHOD_MANUAL
        manual_review = True
        model_target_level = MODEL_TARGET_CATEGORY
        notes = f"{notes} Subcategory is not controlled under the selected parent."

    if category in NON_REHAB_CATEGORIES or category == "other_review":
        model_target_level = MODEL_TARGET_NONE
        manual_review = True if category == "other_review" else manual_review

    return TaxonomyMapping(
        raw_label=raw_label,
        normalized_label=normalized_label,
        system_group=CATEGORY_TO_SYSTEM_GROUP[category],
        controlled_category=category,
        controlled_subcategory=subcategory,
        item_label=raw_label,
        mapping_confidence=confidence,
        mapping_method=method,
        manual_review_required=manual_review,
        model_target_level=model_target_level,
        notes=notes,
    )


def _is_ambiguous(text: str, category: str, confidence: str) -> bool:
    if category in NON_REHAB_CATEGORIES:
        return False
    if confidence == CONFIDENCE_LOW:
        return True
    return any(term in text for term in AMBIGUOUS_REVIEW_TERMS)


def _notes_for_mapping(text: str, base: str, manual_review: bool) -> str:
    if manual_review:
        return f"{base} Broad or ambiguous scope; reviewer should confirm before promotion."
    return base


def _keyword_matches(text: str, keywords: tuple[str, ...]) -> bool:
    """Match whole keywords or phrases without substring leaks like door/outdoor."""
    for keyword in keywords:
        normalized = keyword.strip().lower()
        if not normalized:
            continue
        if _compiled_keyword_pattern(normalized).search(text):
            return True
    return False


@lru_cache(maxsize=None)
def _compiled_keyword_pattern(normalized_keyword: str) -> re.Pattern[str]:
    """Compile each controlled keyword once per process for bulk adapters."""

    pattern = (
        r"(?<![a-z0-9])"
        + re.escape(normalized_keyword).replace(r"\ ", r"\s+")
        + r"(?![a-z0-9])"
    )
    return re.compile(pattern)
