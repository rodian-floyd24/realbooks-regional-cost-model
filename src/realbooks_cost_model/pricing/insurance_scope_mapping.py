"""Governed Insurance item-family to Faster Freedom job-scope mapping.

The Insurance costbook is granular unit-cost evidence while the Faster Freedom
catalog contains 56 investor-planning scopes, including bundled ``job`` rows.
This module proposes a deterministic candidate for every Insurance item family
without pretending that unlike units or grains are interchangeable.

Only an unambiguous explicit semantic rule with an exact normalized unit and a
compatible work action can be approved automatically.  Bundled job scopes,
opening conversions, ambiguous rules, and controlled-category fallbacks remain
quarantined for review.  Unknown future item-family keys are never assigned a
fallback during application; they are emitted to a fail-closed review queue.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path
import re
from typing import Iterable, Mapping

import pandas as pd


MAPPING_VERSION = "insurance-job-scope-crosswalk.v1"
GENERATOR_VERSION = "automation:insurance-job-scope-crosswalk.v1"
SOURCE_SYSTEM = "insurance_2026_q2"
SOURCE_COSTBOOK_VERSION = "insurance-2026-q2.v1"
SOURCE_CATEGORY_KEY_VERSION = "insurance-category-key.v1"
TARGET_SCOPE_NAMESPACE = "faster_freedom"
TARGET_CATALOG_VERSION = "faster-freedom-scope-catalog.v2"
TARGET_CATALOG_SHA256 = (
    "ac0d11f9d3868be1ed4c6669313a9a6dbfe7565844d203936658a3f7f1745697"
)
SOURCE_WORKBOOK_SHA256 = (
    "6076ef5ac258d1cea816d93fc9f90a4b23cb6f441b5a507a7d0a6c19bde0f08b"
)
SOURCE_ADAPTER_SHA256 = (
    "9e9d2a8bfb098f4d1109ac40ef2ff197217310fabc0aca780d68c54a168be989"
)
AUTHORIZATION_REFERENCE = "user_request:2026-08-19"
AUTHORIZATION_EFFECTIVE_DATE = "2026-08-19"
AUTHORIZATION_REVIEWED_AT = "2026-08-19T00:00:00Z"

EXPECTED_SOURCE_ROWS = 11_649
EXPECTED_SOURCE_FAMILIES = 11_518

EXPECTED_SCOPE_IDS = frozenset(
    {
        "kitchen__full_replacement",
        "kitchen__paint_cabinets",
        "kitchen__appliance_package",
        "kitchen__countertops_laminate",
        "kitchen__countertops_granite",
        "kitchen__countertops_sprayed",
        "bathroom__full_replacement",
        "bathroom__vanity_toilet_mirror_light",
        "bathroom__spray_tub",
        "bathroom__flooring",
        "basement_foundation__crack_injection",
        "basement_foundation__drain_tile_and_sump_pump",
        "basement_foundation__rec_room",
        "paint__ceilings_walls_doors_trim",
        "paint__ceilings_walls",
        "flooring__carpet",
        "flooring__luxury_vinyl_plank",
        "flooring__sheet_vinyl",
        "flooring__laminate",
        "flooring__refinish_hardwood",
        "mechanical__furnace_and_ac",
        "mechanical__furnace",
        "mechanical__ac_and_ac_coil",
        "mechanical__service_hvac",
        "mechanical__water_heater",
        "plumbing__stack_replacement",
        "electrical__panel",
        "electrical__panel_service_cable",
        "electrical__panel_service_cable_and_mast",
        "electrical__outlets_and_switches",
        "electrical__light_fixtures",
        "millwork_and_trim__doors",
        "millwork_and_trim__door_hardware",
        "millwork_and_trim__baseboards",
        "garage__opener",
        "garage__1_car_door",
        "garage__2_car_door",
        "exterior__windows",
        "exterior__roof_tear_off",
        "exterior__roof_overlay",
        "exterior__vinyl_siding",
        "exterior__soffits",
        "exterior__gutters",
        "exterior__concrete_driveway",
        "exterior__ashphalt_drivway",
        "exterior__deck_replacement",
        "exterior__concrete_porch_patio",
        "exterior__seal_driveway",
        "exterior__powerwash",
        "exterior__misc_exterior_paint",
        "exterior__light_landscaping",
        "exterior__door_handles",
        "exterior__light_fixtures",
        "miscellaneous__junk_removal_demo",
        "miscellaneous__cleaning",
        "miscellaneous__pro_pictures",
    }
)

REQUIRED_SOURCE_COLUMNS = frozenset(
    {
        "source_record_id",
        "source_excel_row",
        "source_artifact_sha256",
        "costbook_version",
        "raw_category",
        "category_normalized",
        "raw_description",
        "description_normalized",
        "raw_unit",
        "controlled_unit",
        "work_action",
        "finish_tier",
        "material_class",
        "crew_code",
        "controlled_category",
        "duplicate_family_id",
        "duplicate_status",
        "identity_conflict_group_id",
        "taxonomy_mapping_status",
        "unit_crosswalk_status",
        "row_disposition",
        "reason_codes",
    }
)

MAPPING_COLUMNS = (
    "crosswalk_version",
    "generator_version",
    "authorization_reference",
    "source_system",
    "source_costbook_version",
    "source_category_key",
    "duplicate_family_id",
    "source_item_family_id",
    "category_normalized",
    "description_normalized",
    "source_category_labels_json",
    "source_description_labels_json",
    "source_raw_units_json",
    "controlled_unit",
    "work_action",
    "finish_tier",
    "material_class",
    "crew_code",
    "source_row_count",
    "source_excel_row_first",
    "source_excel_row_last",
    "source_record_ids_sha256",
    "source_duplicate_statuses_json",
    "source_reason_codes_json",
    "target_scope_namespace",
    "target_scope_catalog_version",
    "target_scope_id",
    "target_canonical_scope_key",
    "target_category",
    "target_scope_name",
    "target_unit",
    "target_normalized_unit",
    "target_operation",
    "target_work_action",
    "candidate_rule_id",
    "candidate_rule_kind",
    "candidate_scope_ids_json",
    "candidate_rank",
    "candidate_count",
    "candidate_score",
    "bridge_kind",
    "unit_bridge_status",
    "unit_conversion_factor",
    "action_bridge_status",
    "mapping_status",
    "mapping_confidence",
    "mapping_method",
    "manual_review_required",
    "is_new_source_category",
    "is_new_source_variant",
    "review_reason_codes_json",
    "reviewed_by",
    "reviewed_at",
    "effective_from",
    "effective_to",
    "source_workbook_sha256",
    "source_adapter_sha256",
    "target_catalog_sha256",
    "notes",
)

UNSEEN_REVIEW_COLUMNS = (
    "duplicate_family_id",
    "source_item_family_id",
    "source_category_key",
    "category_normalized",
    "source_row_count",
    "mapping_status",
    "manual_review_required",
    "is_new_source_category",
    "is_new_source_variant",
    "review_reason_codes_json",
)

_TARGET_UNIT_ALIASES = {
    "sqft": "square_foot",
    "square_foot": "square_foot",
    "opening": "opening",
    "each": "each",
    "job": "job",
    "cubic_yard": "cubic_yard",
}


class InsuranceScopeMappingError(ValueError):
    """Raised when a source, catalog, or mapping violates the bridge contract."""


@dataclass(frozen=True)
class SemanticRule:
    """One explicit, deterministic source-text candidate rule."""

    rule_id: str
    target_scope_id: str
    pattern: str
    priority: int
    approval_eligible: bool = True

    def matches(self, text: str) -> bool:
        return re.search(self.pattern, text, flags=re.IGNORECASE) is not None


def _rule(
    target_scope_id: str,
    pattern: str,
    priority: int,
    *,
    approval_eligible: bool = True,
) -> SemanticRule:
    slug = target_scope_id.replace("__", "_")
    return SemanticRule(
        rule_id=f"semantic:{slug}",
        target_scope_id=target_scope_id,
        pattern=pattern,
        priority=priority,
        approval_eligible=approval_eligible,
    )


# Specific composite rules have higher priority than their component rules.
# Approval still requires the independent unit/action/grain checks below.
SEMANTIC_RULES: tuple[SemanticRule, ...] = (
    _rule("kitchen__full_replacement", r"\b(?:full|complete) kitchen\b|\bkitchen (?:remodel|renovation)\b", 220),
    _rule("kitchen__paint_cabinets", r"\b(?:paint|refinish|spray)(?:ed|ing)?\b.*\bcabinet|\bcabinet\b.*\b(?:paint|refinish|spray)", 210),
    _rule("kitchen__appliance_package", r"\b(?:kitchen )?appliance (?:package|set)\b|\bcomplete appliance", 205),
    _rule("kitchen__countertops_laminate", r"\blaminate\b.*\bcounter ?top|\bcounter ?top\b.*\blaminate\b", 210),
    _rule("kitchen__countertops_granite", r"\bgranite\b.*\bcounter ?top|\bcounter ?top\b.*\bgranite\b", 210),
    _rule("kitchen__countertops_sprayed", r"\bcounter ?top\b.*\b(?:spray|refinish|resurface)|\b(?:spray|refinish|resurface)\w*\b.*\bcounter ?top\b", 215),
    _rule("bathroom__full_replacement", r"\b(?:full|complete) bath(?:room)?\b|\bbathroom (?:remodel|renovation)\b", 220),
    _rule("bathroom__vanity_toilet_mirror_light", r"\bvanity\b.*\b(?:toilet|mirror|light)\b|\b(?:bathroom|bath) vanity\b", 205),
    _rule("bathroom__spray_tub", r"\b(?:spray|refinish|resurface|reglaz)\w*\b.*\b(?:tub|bathtub)\b|\b(?:tub|bathtub)\b.*\b(?:spray|refinish|resurface|reglaz)", 215),
    _rule("bathroom__flooring", r"\bbath(?:room)?\b.*\bfloor(?:ing)?\b|\bfloor(?:ing)?\b.*\bbath(?:room)?\b", 205),
    _rule("basement_foundation__crack_injection", r"\bcrack injection\b|\binject\w*\b.*\b(?:foundation|concrete) crack\b", 220),
    _rule("basement_foundation__drain_tile_and_sump_pump", r"\bdrain tile\b|\bsump pump\b", 210),
    _rule("basement_foundation__rec_room", r"\brec(?:reation)? room\b|\bbasement\b.*\b(?:finish|room)\b", 195),
    _rule("paint__ceilings_walls_doors_trim", r"\bceiling\w*\b.*\bwall\w*\b.*\b(?:door|trim)\w*\b|\b(?:door|trim)\w*\b.*\bceiling\w*\b.*\bwall\w*\b", 215),
    _rule("paint__ceilings_walls", r"\bceiling\w*\b.*\bwall\w*\b|\bwall\w*\b.*\bceiling\w*\b", 205),
    _rule("flooring__luxury_vinyl_plank", r"\bluxury vinyl plank\b|\blvp\b", 220),
    _rule("flooring__sheet_vinyl", r"\bsheet vinyl\b", 220),
    _rule("flooring__refinish_hardwood", r"\brefinish\w*\b.*\b(?:hardwood|wood floor)\b|\b(?:hardwood|wood floor)\b.*\brefinish\w*\b", 220),
    _rule("flooring__laminate", r"\blaminate (?:floor|flooring)\b|\b(?:floor|flooring)\b.*\blaminate\b", 210),
    _rule("flooring__carpet", r"\bcarpet(?:ing)?\b", 190),
    _rule("mechanical__furnace_and_ac", r"\bfurnace\b.*\b(?:a ?c|air condition)\w*\b|\b(?:a ?c|air condition)\w*\b.*\bfurnace\b", 225),
    _rule("mechanical__ac_and_ac_coil", r"\b(?:a ?c|air condition|condenser|evaporator)\w*\b.*\bcoil\b|\bac coil\b", 215),
    _rule("mechanical__service_hvac", r"\b(?:hvac|furnace|air condition)\w*\b.*\b(?:service|repair|tune[ -]?up)\b", 210),
    _rule("mechanical__water_heater", r"\bwater heater\b", 215),
    _rule("mechanical__furnace", r"\bfurnace\b", 170),
    _rule("plumbing__stack_replacement", r"\b(?:soil|waste|plumbing|drain) stack\b|\bstack replacement\b", 215),
    _rule("electrical__panel_service_cable_and_mast", r"\bpanel\b.*\bservice (?:cable|entrance)\b.*\bmast\b|\bmast\b.*\bpanel\b", 230),
    _rule("electrical__panel_service_cable", r"\bpanel\b.*\bservice (?:cable|entrance)\b|\bservice (?:cable|entrance)\b.*\bpanel\b", 220),
    _rule("electrical__panel", r"\b(?:breaker |electrical |service )?panel\b", 165),
    _rule("electrical__outlets_and_switches", r"\b(?:outlet|receptacle|wall switch|light switch|gfci)\w*\b", 190),
    _rule("electrical__light_fixtures", r"\b(?:light|lighting) fixture\w*\b", 175),
    _rule("millwork_and_trim__door_hardware", r"\b(?:door hardware|lockset|door knob|door handle|hinge)\w*\b", 205),
    _rule("millwork_and_trim__baseboards", r"\bbase ?board\w*\b", 205),
    _rule("millwork_and_trim__doors", r"\binterior door\w*\b|\bdoor slab\w*\b", 170),
    _rule("garage__opener", r"\bgarage door opener\b|\bgarage opener\b", 220),
    _rule("garage__2_car_door", r"\b(?:2|two)[ -]?car garage door\b|\b(?:16|18)[’'\"]?\s*(?:wide )?garage door\b", 215),
    _rule("garage__1_car_door", r"\b(?:1|one)[ -]?car garage door\b|\b(?:8|9|10)[’'\"]?\s*(?:wide )?garage door\b", 210),
    _rule("exterior__windows", r"\b(?:exterior )?window\w*\b", 170),
    _rule("exterior__roof_tear_off", r"\b(?:roof|shingle)\w*\b.*\b(?:tear[ -]?off|remove|removal)\b|\b(?:tear[ -]?off|remove|removal)\b.*\b(?:roof|shingle)\w*\b", 225),
    _rule("exterior__roof_overlay", r"\broof overlay\b|\boverlay\b.*\b(?:roof|shingle)\w*\b", 220),
    _rule("exterior__vinyl_siding", r"\bvinyl siding\b", 215),
    _rule("exterior__soffits", r"\bsoffit\w*\b", 205),
    _rule("exterior__gutters", r"\b(?:gutter|downspout)\w*\b", 200),
    _rule("exterior__concrete_driveway", r"\bconcrete driveway\b|\bdriveway\b.*\bconcrete\b", 215),
    _rule("exterior__ashphalt_drivway", r"\basphalt driveway\b|\bdriveway\b.*\basphalt\b", 215),
    _rule("exterior__deck_replacement", r"\bdeck\b.*\b(?:replace|replacement|rebuild)\w*\b|\b(?:replace|replacement|rebuild)\w*\b.*\bdeck\b", 205),
    _rule("exterior__concrete_porch_patio", r"\b(?:concrete )?(?:porch|patio)\b", 190),
    _rule("exterior__seal_driveway", r"\b(?:seal|sealing|reseal)\w*\b.*\bdriveway\b|\bdriveway\b.*\b(?:seal|sealing|reseal)\w*\b", 215),
    _rule("exterior__powerwash", r"\b(?:power|pressure)[ -]?wash\w*\b", 210),
    _rule("exterior__misc_exterior_paint", r"\bexterior\b.*\bpaint\w*\b|\bpaint\w*\b.*\bexterior\b", 205),
    _rule("exterior__light_landscaping", r"\b(?:light landscaping|landscap|sod|mulch|shrub|tree trimming)\w*\b", 175),
    _rule("exterior__door_handles", r"\bexterior door (?:handle|hardware|lockset)\w*\b", 220),
    _rule("exterior__light_fixtures", r"\b(?:exterior|outdoor)\b.*\b(?:light|lighting) fixture\w*\b", 220),
    _rule(
        "miscellaneous__junk_removal_demo",
        r"\b(?:junk removal|debris removal|haul(?:ing)?|dumpster|demolition|tear[ -]?out)\b",
        185,
        # The catalog scope combines junk removal and demolition.  A generic
        # Insurance demolition line is a useful candidate, but it is not
        # direct identity evidence for that combined planning scope.
        approval_eligible=False,
    ),
    _rule("miscellaneous__cleaning", r"\b(?:final cleaning|general cleaning|cleaning service|clean up|cleanup)\b", 175),
    _rule("miscellaneous__pro_pictures", r"\b(?:professional|pro) (?:photo|picture|photograph)\w*\b|\bproperty photograph\w*\b", 205),
)


FALLBACK_TARGET_BY_CONTROLLED_CATEGORY: Mapping[str, str] = {
    "appliances_fixtures": "kitchen__appliance_package",
    "basement_attic_conversion": "basement_foundation__rec_room",
    "bathroom": "bathroom__full_replacement",
    "cabinets_countertops": "kitchen__full_replacement",
    "cleaning_turnover": "miscellaneous__cleaning",
    "demolition_disposal": "miscellaneous__junk_removal_demo",
    "design_engineering": "miscellaneous__pro_pictures",
    "driveway_concrete_pavers": "exterior__concrete_driveway",
    "drywall_plaster": "paint__ceilings_walls",
    "electrical": "electrical__outlets_and_switches",
    "fencing_deck_patio": "exterior__deck_replacement",
    "flooring": "flooring__laminate",
    "foundation_structural": "basement_foundation__crack_injection",
    "framing_carpentry": "basement_foundation__rec_room",
    "garage_carport": "garage__2_car_door",
    "gutters_drainage": "exterior__gutters",
    "hvac": "mechanical__service_hvac",
    "kitchen": "kitchen__full_replacement",
    "laundry_utility_room": "mechanical__water_heater",
    "office_admin_non_rehab": "miscellaneous__pro_pictures",
    "other_review": "miscellaneous__junk_removal_demo",
    "outdoor_living": "exterior__concrete_porch_patio",
    "painting": "paint__ceilings_walls",
    "permits_inspection": "miscellaneous__pro_pictures",
    "plumbing": "plumbing__stack_replacement",
    "pool_spa": "exterior__concrete_porch_patio",
    "roofing": "exterior__roof_tear_off",
    "safety_security": "electrical__outlets_and_switches",
    "septic_sewer": "plumbing__stack_replacement",
    "siding_exterior": "exterior__vinyl_siding",
    "stairs_railings": "basement_foundation__rec_room",
    "trim_doors_finish_carpentry": "millwork_and_trim__baseboards",
    "water_heater": "mechanical__water_heater",
    "windows_doors": "exterior__windows",
}
DEFAULT_FALLBACK_TARGET = "miscellaneous__junk_removal_demo"


def sha256_path(path: str | Path) -> str:
    """Return the streaming SHA-256 digest for one artifact."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_category_key(category_normalized: object) -> str:
    """Return a stable, non-raw category key for new-category detection."""

    value = "" if category_normalized is None else str(category_normalized).strip()
    payload = f"{SOURCE_CATEGORY_KEY_VERSION}|{value}"
    return f"icc_{hashlib.sha256(payload.encode('utf-8')).hexdigest()}"


def _json_array(values: Iterable[object]) -> str:
    clean = sorted({str(value) for value in values if str(value)})
    return json.dumps(clean, ensure_ascii=False, separators=(",", ":"))


def _json_reason_array(values: Iterable[str]) -> str:
    return json.dumps(sorted({value for value in values if value}), separators=(",", ":"))


def _source_record_ids_sha256(values: Iterable[object]) -> str:
    payload = json.dumps(
        sorted(str(value) for value in values),
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _single(group: pd.DataFrame, column: str) -> str:
    values = sorted({str(value) for value in group[column]})
    if len(values) != 1:
        raise InsuranceScopeMappingError(
            f"source item family spans multiple {column} values: {values[:5]}"
        )
    return values[0]


def validate_source_frame(frame: pd.DataFrame) -> None:
    """Validate source columns and stable family/category identity."""

    missing = sorted(REQUIRED_SOURCE_COLUMNS - set(frame.columns))
    if missing:
        raise InsuranceScopeMappingError(f"Insurance mapping source missing columns: {missing}")
    if frame.empty:
        raise InsuranceScopeMappingError("Insurance mapping source cannot be empty")
    if frame["source_record_id"].astype(str).duplicated().any():
        raise InsuranceScopeMappingError("Insurance source_record_id values must be unique")
    if frame["duplicate_family_id"].astype(str).eq("").any():
        raise InsuranceScopeMappingError("Insurance duplicate_family_id cannot be blank")
    workbook_hashes = set(frame["source_artifact_sha256"].astype(str))
    if len(workbook_hashes) != 1:
        raise InsuranceScopeMappingError("Insurance source must have one workbook SHA-256")
    versions = set(frame["costbook_version"].astype(str))
    if versions != {SOURCE_COSTBOOK_VERSION}:
        raise InsuranceScopeMappingError(
            f"Insurance costbook version must be {SOURCE_COSTBOOK_VERSION}: {sorted(versions)}"
        )


def validate_scope_catalog(
    catalog: pd.DataFrame,
    *,
    catalog_sha256: str,
    enforce_pinned_hash: bool = True,
) -> None:
    """Require the exact 56-scope v2 identity surface."""

    required = {
        "catalog_version",
        "scope_id",
        "category",
        "scope_name",
        "operation",
        "work_action",
        "unit",
        "active",
    }
    missing = sorted(required - set(catalog.columns))
    if missing:
        raise InsuranceScopeMappingError(f"Scope catalog missing columns: {missing}")
    if enforce_pinned_hash and catalog_sha256 != TARGET_CATALOG_SHA256:
        raise InsuranceScopeMappingError(
            "Faster Freedom catalog SHA-256 mismatch: "
            f"expected {TARGET_CATALOG_SHA256}, got {catalog_sha256}"
        )
    if len(catalog) != len(EXPECTED_SCOPE_IDS):
        raise InsuranceScopeMappingError(
            f"expected 56 target scopes, got {len(catalog)}"
        )
    scope_ids = catalog["scope_id"].astype(str)
    if scope_ids.duplicated().any() or frozenset(scope_ids) != EXPECTED_SCOPE_IDS:
        missing_ids = sorted(EXPECTED_SCOPE_IDS - set(scope_ids))
        extra_ids = sorted(set(scope_ids) - EXPECTED_SCOPE_IDS)
        raise InsuranceScopeMappingError(
            f"target scope IDs changed; missing={missing_ids}, extra={extra_ids}"
        )
    if set(catalog["catalog_version"].astype(str)) != {TARGET_CATALOG_VERSION}:
        raise InsuranceScopeMappingError("target catalog version changed")
    active = catalog["active"].astype(str).str.strip().str.lower()
    if not active.eq("true").all():
        raise InsuranceScopeMappingError("all 56 target scopes must remain active")
    unknown_units = sorted(set(catalog["unit"].astype(str)) - set(_TARGET_UNIT_ALIASES))
    if unknown_units:
        raise InsuranceScopeMappingError(f"unsupported target units: {unknown_units}")


def load_source_csv(path: str | Path) -> pd.DataFrame:
    """Load the local canonical Insurance table with all identifiers as strings."""

    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    validate_source_frame(frame)
    return frame


def load_scope_catalog(path: str | Path) -> tuple[pd.DataFrame, str]:
    """Load and hash-validate the exact tracked 56-scope catalog."""

    catalog_path = Path(path)
    catalog_hash = sha256_path(catalog_path)
    frame = pd.read_csv(catalog_path, dtype=str, keep_default_na=False)
    validate_scope_catalog(frame, catalog_sha256=catalog_hash)
    return frame, catalog_hash


def _candidate_for_family(
    *,
    text: str,
    controlled_category: str,
) -> tuple[str, str, str, list[str], int, int, bool]:
    matches = [rule for rule in SEMANTIC_RULES if rule.matches(text)]
    if matches:
        best_priority = max(rule.priority for rule in matches)
        best = [rule for rule in matches if rule.priority == best_priority]
        target_ids = sorted({rule.target_scope_id for rule in best})
        selected_target = target_ids[0]
        selected_rules = sorted(
            rule.rule_id for rule in best if rule.target_scope_id == selected_target
        )
        selected = next(
            rule for rule in best if rule.target_scope_id == selected_target
        )
        return (
            selected_target,
            selected_rules[0],
            "explicit_semantic",
            target_ids,
            len(target_ids),
            best_priority,
            selected.approval_eligible,
        )
    target = FALLBACK_TARGET_BY_CONTROLLED_CATEGORY.get(
        controlled_category, DEFAULT_FALLBACK_TARGET
    )
    return (
        target,
        f"fallback:{controlled_category or 'blank'}",
        "controlled_category_fallback",
        [target],
        1,
        25,
        False,
    )


def _unit_bridge(source_unit: str, target_unit: str) -> tuple[str, str, str]:
    normalized_target = _TARGET_UNIT_ALIASES[target_unit]
    if target_unit == "job":
        return "assembly_component", "assembly_required", ""
    if not source_unit:
        return "unit_review_required", "unresolved", ""
    if source_unit == normalized_target:
        return "direct_unit", "exact", "1"
    if source_unit == "each" and normalized_target == "opening":
        return "unit_review_required", "conversion_required", ""
    return "unit_review_required", "incompatible", ""


def _action_bridge(source_action: str, target: Mapping[str, str]) -> str:
    operation = target["operation"]
    compatible_by_operation = {
        "installation": {"installation"},
        "replacement": {"replacement", "removal_plus_replacement"},
        "painting": {"refinishing"},
        "maintenance": {"cleaning", "refinishing", "repair"},
        "refinishing": {"refinishing"},
        "repair": {"repair"},
        "demolition": {"removal_or_demolition"},
        "cleaning": {"cleaning"},
        "documentation": {"unspecified"},
    }
    if source_action == "unspecified":
        return "unresolved" if operation != "documentation" else "compatible"
    if source_action in compatible_by_operation.get(operation, set()):
        return "compatible"
    return "incompatible"


def _source_reason_codes(group: pd.DataFrame) -> list[str]:
    result: set[str] = set()
    for value in group["reason_codes"].astype(str):
        result.update(reason for reason in value.split(";") if reason)
    return sorted(result)


def build_insurance_scope_mapping(
    source: pd.DataFrame,
    catalog: pd.DataFrame,
    *,
    source_adapter_sha256: str,
    target_catalog_sha256: str,
    enforce_pinned_catalog_hash: bool = True,
    enforce_pinned_source_adapter_hash: bool = True,
) -> pd.DataFrame:
    """Build one deterministic governed candidate per Insurance item family."""

    validate_source_frame(source)
    validate_scope_catalog(
        catalog,
        catalog_sha256=target_catalog_sha256,
        enforce_pinned_hash=enforce_pinned_catalog_hash,
    )
    workbook_hash = _single(source, "source_artifact_sha256")
    if workbook_hash != SOURCE_WORKBOOK_SHA256:
        raise InsuranceScopeMappingError(
            "Insurance workbook lineage changed: "
            f"expected {SOURCE_WORKBOOK_SHA256}, got {workbook_hash}"
        )
    if (
        enforce_pinned_source_adapter_hash
        and source_adapter_sha256 != SOURCE_ADAPTER_SHA256
    ):
        raise InsuranceScopeMappingError(
            "Insurance adapter SHA-256 mismatch: "
            f"expected {SOURCE_ADAPTER_SHA256}, got {source_adapter_sha256}"
        )

    targets = {
        str(row["scope_id"]): {key: str(value) for key, value in row.items()}
        for row in catalog.to_dict(orient="records")
    }
    records: list[dict[str, object]] = []
    grouped = source.groupby("duplicate_family_id", sort=True, dropna=False)
    for family_id, group in grouped:
        category_normalized = _single(group, "category_normalized")
        description_normalized = _single(group, "description_normalized")
        controlled_unit = _single(group, "controlled_unit")
        work_action = _single(group, "work_action")
        finish_tier = _single(group, "finish_tier")
        material_class = _single(group, "material_class")
        crew_code = _single(group, "crew_code")
        controlled_category = _single(group, "controlled_category")
        text = f"{category_normalized} {description_normalized}".strip()
        (
            target_scope_id,
            rule_id,
            rule_kind,
            candidate_scope_ids,
            candidate_count,
            priority,
            approval_eligible,
        ) = _candidate_for_family(
            text=text,
            controlled_category=controlled_category,
        )
        target = targets[target_scope_id]
        bridge_kind, unit_status, unit_factor = _unit_bridge(
            controlled_unit, target["unit"]
        )
        action_status = _action_bridge(work_action, target)
        unambiguous = candidate_count == 1
        approved = (
            rule_kind == "explicit_semantic"
            and approval_eligible
            and unambiguous
            and bridge_kind == "direct_unit"
            and unit_status == "exact"
            and action_status == "compatible"
            and bool(category_normalized)
        )
        reasons: list[str] = []
        if not approved:
            reasons.append("candidate_requires_review")
            if rule_kind != "explicit_semantic":
                reasons.append("controlled_category_fallback_not_identity_evidence")
            elif not approval_eligible:
                reasons.append("semantic_rule_not_approval_eligible")
            if not unambiguous:
                reasons.append("ambiguous_semantic_candidates")
            if unit_status != "exact":
                reasons.append(f"unit_bridge_{unit_status}")
            if action_status != "compatible":
                reasons.append(f"action_bridge_{action_status}")
            if not category_normalized:
                reasons.append("blank_source_category")

        mapping_status = "approved" if approved else "quarantined"
        mapping_method = (
            "explicit_semantic_direct_rule.v1"
            if approved
            else (
                "deterministic_semantic_candidate.v1"
                if rule_kind == "explicit_semantic"
                else "controlled_category_fallback_candidate.v1"
            )
        )
        row_count = len(group)
        excel_rows = pd.to_numeric(group["source_excel_row"], errors="raise").astype(int)
        source_reasons = _source_reason_codes(group)
        target_normalized_unit = _TARGET_UNIT_ALIASES[target["unit"]]
        records.append(
            {
                "crosswalk_version": MAPPING_VERSION,
                "generator_version": GENERATOR_VERSION,
                "authorization_reference": AUTHORIZATION_REFERENCE,
                "source_system": SOURCE_SYSTEM,
                "source_costbook_version": SOURCE_COSTBOOK_VERSION,
                "source_category_key": source_category_key(category_normalized),
                "duplicate_family_id": str(family_id),
                "source_item_family_id": str(family_id),
                "category_normalized": category_normalized,
                "description_normalized": description_normalized,
                "source_category_labels_json": _json_array(group["raw_category"]),
                "source_description_labels_json": _json_array(group["raw_description"]),
                "source_raw_units_json": _json_array(group["raw_unit"]),
                "controlled_unit": controlled_unit,
                "work_action": work_action,
                "finish_tier": finish_tier,
                "material_class": material_class,
                "crew_code": crew_code,
                "source_row_count": str(row_count),
                "source_excel_row_first": str(int(excel_rows.min())),
                "source_excel_row_last": str(int(excel_rows.max())),
                "source_record_ids_sha256": _source_record_ids_sha256(
                    group["source_record_id"]
                ),
                "source_duplicate_statuses_json": _json_array(
                    group["duplicate_status"]
                ),
                "source_reason_codes_json": _json_reason_array(source_reasons),
                "target_scope_namespace": TARGET_SCOPE_NAMESPACE,
                "target_scope_catalog_version": TARGET_CATALOG_VERSION,
                "target_scope_id": target_scope_id,
                "target_canonical_scope_key": (
                    f"{TARGET_SCOPE_NAMESPACE}:{TARGET_CATALOG_VERSION}:"
                    f"{target_scope_id}"
                ),
                "target_category": target["category"],
                "target_scope_name": target["scope_name"],
                "target_unit": target["unit"],
                "target_normalized_unit": target_normalized_unit,
                "target_operation": target["operation"],
                "target_work_action": target["work_action"],
                "candidate_rule_id": rule_id,
                "candidate_rule_kind": rule_kind,
                "candidate_scope_ids_json": _json_array(candidate_scope_ids),
                "candidate_rank": "1",
                "candidate_count": str(candidate_count),
                "candidate_score": f"{min(priority / 250, 1):.4f}",
                "bridge_kind": bridge_kind,
                "unit_bridge_status": unit_status,
                "unit_conversion_factor": unit_factor,
                "action_bridge_status": action_status,
                "mapping_status": mapping_status,
                "mapping_confidence": "1.0000" if approved else "",
                "mapping_method": mapping_method,
                "manual_review_required": "false" if approved else "true",
                "is_new_source_category": "false",
                "is_new_source_variant": "false",
                "review_reason_codes_json": _json_reason_array(reasons),
                "reviewed_by": GENERATOR_VERSION if approved else "",
                "reviewed_at": AUTHORIZATION_REVIEWED_AT if approved else "",
                "effective_from": AUTHORIZATION_EFFECTIVE_DATE,
                "effective_to": "",
                "source_workbook_sha256": workbook_hash,
                "source_adapter_sha256": source_adapter_sha256,
                "target_catalog_sha256": target_catalog_sha256,
                "notes": (
                    "Direct semantic/unit/action bridge authorized by the "
                    "2026-08-19 user request."
                    if approved
                    else "Automated candidate only; explicit review remains required."
                ),
            }
        )
    mapping = pd.DataFrame(records, columns=MAPPING_COLUMNS).sort_values(
        "duplicate_family_id", kind="mergesort"
    ).reset_index(drop=True)
    validate_mapping_frame(
        mapping,
        source=source,
        catalog=catalog,
        source_adapter_sha256=source_adapter_sha256,
        target_catalog_sha256=target_catalog_sha256,
        enforce_pinned_catalog_hash=enforce_pinned_catalog_hash,
        enforce_pinned_source_adapter_hash=enforce_pinned_source_adapter_hash,
    )
    return mapping


def validate_mapping_frame(
    mapping: pd.DataFrame,
    *,
    source: pd.DataFrame,
    catalog: pd.DataFrame,
    source_adapter_sha256: str,
    target_catalog_sha256: str,
    enforce_pinned_catalog_hash: bool = True,
    enforce_pinned_source_adapter_hash: bool = True,
) -> None:
    """Validate coverage, provenance, target identity, and approval invariants."""

    validate_source_frame(source)
    validate_scope_catalog(
        catalog,
        catalog_sha256=target_catalog_sha256,
        enforce_pinned_hash=enforce_pinned_catalog_hash,
    )
    if (
        enforce_pinned_source_adapter_hash
        and source_adapter_sha256 != SOURCE_ADAPTER_SHA256
    ):
        raise InsuranceScopeMappingError(
            "Insurance adapter SHA-256 does not match the pinned source snapshot"
        )
    if _single(source, "source_artifact_sha256") != SOURCE_WORKBOOK_SHA256:
        raise InsuranceScopeMappingError(
            "Insurance source workbook lineage does not match the pinned snapshot"
        )
    if tuple(mapping.columns) != MAPPING_COLUMNS:
        raise InsuranceScopeMappingError("mapping columns do not match MAPPING_COLUMNS")
    if mapping["duplicate_family_id"].duplicated().any():
        raise InsuranceScopeMappingError("mapping item-family keys must be unique")
    if not mapping["duplicate_family_id"].equals(mapping["source_item_family_id"]):
        raise InsuranceScopeMappingError(
            "source_item_family_id must be an exact duplicate_family_id alias"
        )
    source_families = set(source["duplicate_family_id"].astype(str))
    mapping_families = set(mapping["duplicate_family_id"].astype(str))
    if source_families != mapping_families:
        raise InsuranceScopeMappingError(
            "mapping family coverage mismatch; "
            f"missing={len(source_families - mapping_families)}, "
            f"extra={len(mapping_families - source_families)}"
        )
    expected_counts = source.groupby("duplicate_family_id").size().astype(int)
    actual_counts = mapping.set_index("duplicate_family_id")["source_row_count"].astype(int)
    actual_counts = actual_counts.reindex(expected_counts.index)
    if not actual_counts.equals(expected_counts):
        raise InsuranceScopeMappingError("mapping source_row_count does not cover source exactly")
    if int(actual_counts.sum()) != len(source):
        raise InsuranceScopeMappingError("mapping source-row coverage sum changed")

    targets = catalog.set_index("scope_id", drop=False)
    source_groups = {
        str(family_id): group
        for family_id, group in source.groupby(
            "duplicate_family_id", sort=False, dropna=False
        )
    }
    if not set(mapping["target_scope_id"]).issubset(EXPECTED_SCOPE_IDS):
        raise InsuranceScopeMappingError("mapping references an unknown target scope")
    if not set(mapping["mapping_status"]).issubset({"approved", "quarantined"}):
        raise InsuranceScopeMappingError(
            "current mapping may contain only approved or quarantined candidates"
        )
    if mapping["mapping_status"].eq("unmatched").any():
        raise InsuranceScopeMappingError("current mapping cannot contain unmatched candidates")

    for row_number, row in enumerate(mapping.to_dict(orient="records"), start=2):
        group = source_groups[row["duplicate_family_id"]]
        category_normalized = _single(group, "category_normalized")
        description_normalized = _single(group, "description_normalized")
        controlled_unit = _single(group, "controlled_unit")
        work_action = _single(group, "work_action")
        controlled_category = _single(group, "controlled_category")
        excel_rows = pd.to_numeric(group["source_excel_row"], errors="raise").astype(int)
        expected_source_fields = {
            "crosswalk_version": MAPPING_VERSION,
            "generator_version": GENERATOR_VERSION,
            "authorization_reference": AUTHORIZATION_REFERENCE,
            "source_system": SOURCE_SYSTEM,
            "source_costbook_version": SOURCE_COSTBOOK_VERSION,
            "category_normalized": category_normalized,
            "description_normalized": description_normalized,
            "source_category_labels_json": _json_array(group["raw_category"]),
            "source_description_labels_json": _json_array(group["raw_description"]),
            "source_raw_units_json": _json_array(group["raw_unit"]),
            "controlled_unit": controlled_unit,
            "work_action": work_action,
            "finish_tier": _single(group, "finish_tier"),
            "material_class": _single(group, "material_class"),
            "crew_code": _single(group, "crew_code"),
            "source_row_count": str(len(group)),
            "source_excel_row_first": str(int(excel_rows.min())),
            "source_excel_row_last": str(int(excel_rows.max())),
            "source_record_ids_sha256": _source_record_ids_sha256(
                group["source_record_id"]
            ),
            "source_duplicate_statuses_json": _json_array(
                group["duplicate_status"]
            ),
            "source_reason_codes_json": _json_reason_array(
                _source_reason_codes(group)
            ),
            "target_scope_namespace": TARGET_SCOPE_NAMESPACE,
            "target_scope_catalog_version": TARGET_CATALOG_VERSION,
            "effective_from": AUTHORIZATION_EFFECTIVE_DATE,
            "effective_to": "",
        }
        for field, expected in expected_source_fields.items():
            if row[field] != expected:
                raise InsuranceScopeMappingError(
                    f"mapping row {row_number} has stale source/provenance data: "
                    f"{field}"
                )
        candidate = _candidate_for_family(
            text=f"{category_normalized} {description_normalized}".strip(),
            controlled_category=controlled_category,
        )
        (
            expected_target_scope_id,
            expected_rule_id,
            expected_rule_kind,
            expected_candidate_scope_ids,
            expected_candidate_count,
            expected_priority,
            approval_eligible,
        ) = candidate
        expected_candidates = {
            "target_scope_id": expected_target_scope_id,
            "candidate_rule_id": expected_rule_id,
            "candidate_rule_kind": expected_rule_kind,
            "candidate_scope_ids_json": _json_array(expected_candidate_scope_ids),
            "candidate_rank": "1",
            "candidate_count": str(expected_candidate_count),
            "candidate_score": f"{min(expected_priority / 250, 1):.4f}",
        }
        for field, expected in expected_candidates.items():
            if row[field] != expected:
                raise InsuranceScopeMappingError(
                    f"mapping row {row_number} has a stale deterministic candidate: "
                    f"{field}"
                )

        target = targets.loc[row["target_scope_id"]]
        if row["source_category_key"] != source_category_key(row["category_normalized"]):
            raise InsuranceScopeMappingError(
                f"mapping row {row_number} has a stale source_category_key"
            )
        expected_key = (
            f"{TARGET_SCOPE_NAMESPACE}:{TARGET_CATALOG_VERSION}:"
            f"{row['target_scope_id']}"
        )
        if row["target_canonical_scope_key"] != expected_key:
            raise InsuranceScopeMappingError(
                f"mapping row {row_number} has an invalid canonical scope key"
            )
        target_pairs = {
            "target_category": "category",
            "target_scope_name": "scope_name",
            "target_unit": "unit",
            "target_operation": "operation",
            "target_work_action": "work_action",
        }
        for output_column, source_column in target_pairs.items():
            if row[output_column] != str(target[source_column]):
                raise InsuranceScopeMappingError(
                    f"mapping row {row_number} target metadata is stale: {output_column}"
                )
        expected_normalized_unit = _TARGET_UNIT_ALIASES[str(target["unit"])]
        if row["target_normalized_unit"] != expected_normalized_unit:
            raise InsuranceScopeMappingError(
                f"mapping row {row_number} target normalized unit is stale"
            )
        expected_bridge, expected_unit_status, expected_factor = _unit_bridge(
            controlled_unit, str(target["unit"])
        )
        expected_action_status = _action_bridge(
            work_action,
            {key: str(value) for key, value in target.to_dict().items()},
        )
        bridge_fields = {
            "bridge_kind": expected_bridge,
            "unit_bridge_status": expected_unit_status,
            "unit_conversion_factor": expected_factor,
            "action_bridge_status": expected_action_status,
        }
        for field, expected in bridge_fields.items():
            if row[field] != expected:
                raise InsuranceScopeMappingError(
                    f"mapping row {row_number} has a stale bridge decision: {field}"
                )
        if row["source_adapter_sha256"] != source_adapter_sha256:
            raise InsuranceScopeMappingError(
                f"mapping row {row_number} source adapter hash mismatch"
            )
        if row["target_catalog_sha256"] != target_catalog_sha256:
            raise InsuranceScopeMappingError(
                f"mapping row {row_number} target catalog hash mismatch"
            )
        if row["source_workbook_sha256"] != SOURCE_WORKBOOK_SHA256:
            raise InsuranceScopeMappingError(
                f"mapping row {row_number} workbook hash mismatch"
            )
        if row["is_new_source_category"] != "false" or row["is_new_source_variant"] != "false":
            raise InsuranceScopeMappingError(
                "generated current-snapshot mappings cannot be marked new"
            )
        expected_approved = (
            expected_rule_kind == "explicit_semantic"
            and approval_eligible
            and expected_candidate_count == 1
            and expected_bridge == "direct_unit"
            and expected_unit_status == "exact"
            and expected_action_status == "compatible"
            and bool(category_normalized)
        )
        expected_status = "approved" if expected_approved else "quarantined"
        if row["mapping_status"] != expected_status:
            raise InsuranceScopeMappingError(
                f"mapping row {row_number} violates the deterministic approval gate"
            )
        expected_reasons: list[str] = []
        if not expected_approved:
            expected_reasons.append("candidate_requires_review")
            if expected_rule_kind != "explicit_semantic":
                expected_reasons.append(
                    "controlled_category_fallback_not_identity_evidence"
                )
            elif not approval_eligible:
                expected_reasons.append("semantic_rule_not_approval_eligible")
            if expected_candidate_count != 1:
                expected_reasons.append("ambiguous_semantic_candidates")
            if expected_unit_status != "exact":
                expected_reasons.append(f"unit_bridge_{expected_unit_status}")
            if expected_action_status != "compatible":
                expected_reasons.append(f"action_bridge_{expected_action_status}")
            if not category_normalized:
                expected_reasons.append("blank_source_category")
        expected_method = (
            "explicit_semantic_direct_rule.v1"
            if expected_approved
            else (
                "deterministic_semantic_candidate.v1"
                if expected_rule_kind == "explicit_semantic"
                else "controlled_category_fallback_candidate.v1"
            )
        )
        expected_decision_fields = {
            "mapping_method": expected_method,
            "manual_review_required": "false" if expected_approved else "true",
            "review_reason_codes_json": _json_reason_array(expected_reasons),
            "notes": (
                "Direct semantic/unit/action bridge authorized by the "
                "2026-08-19 user request."
                if expected_approved
                else "Automated candidate only; explicit review remains required."
            ),
        }
        for field, expected in expected_decision_fields.items():
            if row[field] != expected:
                raise InsuranceScopeMappingError(
                    f"mapping row {row_number} has stale decision evidence: {field}"
                )
        approved = row["mapping_status"] == "approved"
        if approved:
            required = {
                "candidate_rule_kind": "explicit_semantic",
                "candidate_count": "1",
                "bridge_kind": "direct_unit",
                "unit_bridge_status": "exact",
                "unit_conversion_factor": "1",
                "action_bridge_status": "compatible",
                "manual_review_required": "false",
                "mapping_method": "explicit_semantic_direct_rule.v1",
                "mapping_confidence": "1.0000",
                "reviewed_by": GENERATOR_VERSION,
                "reviewed_at": AUTHORIZATION_REVIEWED_AT,
            }
            for field, expected in required.items():
                if row[field] != expected:
                    raise InsuranceScopeMappingError(
                        f"approved mapping row {row_number} violates {field} invariant"
                    )
        else:
            if row["manual_review_required"] != "true":
                raise InsuranceScopeMappingError(
                    f"quarantined mapping row {row_number} must require review"
                )
            if row["mapping_confidence"] or row["reviewed_by"] or row["reviewed_at"]:
                raise InsuranceScopeMappingError(
                    f"quarantined mapping row {row_number} cannot claim approval evidence"
                )


def detect_unseen_mapping_keys(
    source: pd.DataFrame,
    mapping: pd.DataFrame,
) -> pd.DataFrame:
    """Return fail-closed review rows for unseen future families.

    A category is "new" when its stable category key has never appeared in the
    approved/quarantined bridge.  Otherwise the row is a new variant within a
    known category.  Reuse of a known family ID with a different category key
    is also quarantined as an identity conflict.  This function never proposes
    or copies a target scope.
    """

    missing = sorted({"duplicate_family_id", "category_normalized"} - set(source.columns))
    if missing:
        raise InsuranceScopeMappingError(f"future source missing columns: {missing}")
    if not set(MAPPING_COLUMNS).issubset(mapping.columns):
        raise InsuranceScopeMappingError("mapping frame lacks governed columns")
    if mapping["duplicate_family_id"].astype(str).duplicated().any():
        raise InsuranceScopeMappingError("mapping family keys must be unique")
    known_family_categories = dict(
        zip(
            mapping["duplicate_family_id"].astype(str),
            mapping["source_category_key"].astype(str),
            strict=True,
        )
    )
    known_categories = set(mapping["source_category_key"].astype(str))
    records: list[dict[str, object]] = []
    for family_id, group in source.groupby("duplicate_family_id", sort=True):
        category = _single(group, "category_normalized")
        category_key = source_category_key(category)
        known_category_key = known_family_categories.get(str(family_id))
        if known_category_key == category_key:
            continue
        is_new_category = category_key not in known_categories
        reason = "new_source_category" if is_new_category else "new_source_variant"
        reasons = [reason, "unseen_mapping_key_fail_closed"]
        if known_category_key is not None:
            reasons.append("existing_source_family_category_conflict")
        records.append(
            {
                "duplicate_family_id": str(family_id),
                "source_item_family_id": str(family_id),
                "source_category_key": category_key,
                "category_normalized": category,
                "source_row_count": str(len(group)),
                "mapping_status": "quarantined",
                "manual_review_required": "true",
                "is_new_source_category": "true" if is_new_category else "false",
                "is_new_source_variant": "false" if is_new_category else "true",
                "review_reason_codes_json": _json_reason_array(reasons),
            }
        )
    return pd.DataFrame(records, columns=UNSEEN_REVIEW_COLUMNS)


def mapping_csv_bytes(mapping: pd.DataFrame) -> bytes:
    """Serialize the mapping deterministically."""

    if tuple(mapping.columns) != MAPPING_COLUMNS:
        raise InsuranceScopeMappingError("cannot serialize mapping with unexpected columns")
    buffer = io.StringIO(newline="")
    mapping.to_csv(buffer, index=False, lineterminator="\n")
    return buffer.getvalue().encode("utf-8")


def build_mapping_summary(
    mapping: pd.DataFrame,
    *,
    source_row_count: int,
    source_adapter_sha256: str,
    target_catalog_sha256: str,
    mapping_sha256: str,
) -> dict[str, object]:
    """Return aggregate, privacy-safer coverage and disposition metadata."""

    family_status = mapping["mapping_status"].value_counts().to_dict()
    row_status = (
        mapping.assign(_rows=mapping["source_row_count"].astype(int))
        .groupby("mapping_status")["_rows"]
        .sum()
        .to_dict()
    )
    scope_coverage: list[dict[str, object]] = []
    for scope_id in sorted(EXPECTED_SCOPE_IDS):
        rows = mapping.loc[mapping["target_scope_id"].eq(scope_id)]
        approved = rows.loc[rows["mapping_status"].eq("approved")]
        quarantined = rows.loc[rows["mapping_status"].eq("quarantined")]
        scope_coverage.append(
            {
                "scope_id": scope_id,
                "candidate_family_count": int(len(rows)),
                "candidate_source_row_count": int(
                    rows["source_row_count"].astype(int).sum()
                ),
                "approved_family_count": int(len(approved)),
                "approved_source_row_count": int(
                    approved["source_row_count"].astype(int).sum()
                ),
                "quarantined_family_count": int(len(quarantined)),
                "quarantined_source_row_count": int(
                    quarantined["source_row_count"].astype(int).sum()
                ),
            }
        )
    return {
        "schema_version": "insurance-job-scope-mapping-summary.v1",
        "crosswalk_version": MAPPING_VERSION,
        "generator_version": GENERATOR_VERSION,
        "authorization_reference": AUTHORIZATION_REFERENCE,
        "effective_from": AUTHORIZATION_EFFECTIVE_DATE,
        "source": {
            "source_system": SOURCE_SYSTEM,
            "costbook_version": SOURCE_COSTBOOK_VERSION,
            "workbook_sha256": SOURCE_WORKBOOK_SHA256,
            "adapter_sha256": source_adapter_sha256,
            "source_record_count": int(source_row_count),
            "source_family_count": int(len(mapping)),
            "source_category_count": int(
                mapping.loc[
                    mapping["category_normalized"].astype(str).ne(""),
                    "source_category_key",
                ].nunique()
            ),
            "source_category_key_count": int(
                mapping["source_category_key"].nunique()
            ),
            "blank_source_category_family_count": int(
                mapping["category_normalized"].astype(str).eq("").sum()
            ),
            "blank_source_category_row_count": int(
                mapping.loc[
                    mapping["category_normalized"].astype(str).eq(""),
                    "source_row_count",
                ].astype(int).sum()
            ),
        },
        "target": {
            "scope_namespace": TARGET_SCOPE_NAMESPACE,
            "catalog_version": TARGET_CATALOG_VERSION,
            "catalog_sha256": target_catalog_sha256,
            "catalog_scope_count": len(EXPECTED_SCOPE_IDS),
            "candidate_scope_count": int(mapping["target_scope_id"].nunique()),
            "approved_scope_count": int(
                mapping.loc[
                    mapping["mapping_status"].eq("approved"), "target_scope_id"
                ].nunique()
            ),
        },
        "mapping": {
            "sha256": mapping_sha256,
            "family_counts": {
                "approved": int(family_status.get("approved", 0)),
                "quarantined": int(family_status.get("quarantined", 0)),
                "unmatched": int(family_status.get("unmatched", 0)),
            },
            "source_row_counts": {
                "approved": int(row_status.get("approved", 0)),
                "quarantined": int(row_status.get("quarantined", 0)),
                "unmatched": int(row_status.get("unmatched", 0)),
            },
            "source_rows_covered_exactly_once": bool(
                int(mapping["source_row_count"].astype(int).sum()) == source_row_count
            ),
            "unseen_key_policy": "fail_closed_to_manual_review",
            "automatic_new_target_creation": False,
        },
        "scope_coverage": scope_coverage,
    }


def summary_json_bytes(summary: Mapping[str, object]) -> bytes:
    """Serialize the mapping summary deterministically."""

    return (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode("utf-8")


def render_mapping_artifacts(
    source: pd.DataFrame,
    catalog: pd.DataFrame,
    *,
    source_adapter_sha256: str,
    target_catalog_sha256: str,
    enforce_pinned_catalog_hash: bool = True,
    enforce_pinned_source_adapter_hash: bool = True,
) -> tuple[pd.DataFrame, bytes, dict[str, object], bytes]:
    """Build the mapping and return deterministic CSV/summary artifacts."""

    mapping = build_insurance_scope_mapping(
        source,
        catalog,
        source_adapter_sha256=source_adapter_sha256,
        target_catalog_sha256=target_catalog_sha256,
        enforce_pinned_catalog_hash=enforce_pinned_catalog_hash,
        enforce_pinned_source_adapter_hash=enforce_pinned_source_adapter_hash,
    )
    csv_bytes = mapping_csv_bytes(mapping)
    mapping_hash = hashlib.sha256(csv_bytes).hexdigest()
    summary = build_mapping_summary(
        mapping,
        source_row_count=len(source),
        source_adapter_sha256=source_adapter_sha256,
        target_catalog_sha256=target_catalog_sha256,
        mapping_sha256=mapping_hash,
    )
    summary_bytes = summary_json_bytes(summary)
    return mapping, csv_bytes, summary, summary_bytes


__all__ = [
    "AUTHORIZATION_REFERENCE",
    "EXPECTED_SCOPE_IDS",
    "EXPECTED_SOURCE_FAMILIES",
    "EXPECTED_SOURCE_ROWS",
    "GENERATOR_VERSION",
    "InsuranceScopeMappingError",
    "MAPPING_COLUMNS",
    "MAPPING_VERSION",
    "SOURCE_ADAPTER_SHA256",
    "SOURCE_WORKBOOK_SHA256",
    "TARGET_CATALOG_SHA256",
    "TARGET_CATALOG_VERSION",
    "build_insurance_scope_mapping",
    "build_mapping_summary",
    "detect_unseen_mapping_keys",
    "load_scope_catalog",
    "load_source_csv",
    "mapping_csv_bytes",
    "render_mapping_artifacts",
    "sha256_path",
    "source_category_key",
    "summary_json_bytes",
    "validate_mapping_frame",
    "validate_scope_catalog",
    "validate_source_frame",
]
