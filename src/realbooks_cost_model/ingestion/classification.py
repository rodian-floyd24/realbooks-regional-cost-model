"""Configurable receipt classification rules + vendor alias map.

Every rule here is explicit, configurable (via :class:`TriageRules`), and
tested on fixtures. The classifier is a pure function of (entry, rules) so it is
deterministic and re-runnable.

Conservative default: whenever the classifier is not confident a receipt line is
clean, observed rehab cost, it returns ``needs_manual_review`` — never silently
``usable_rehab_cost``. Rules are derived from the actual Expensify data; the
team can adjust the keyword sets and alias map in :class:`TriageRules` (and the
companion doc ``docs/methodology/receipt_triage_rules.md``) without touching
this code.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Optional

from realbooks_cost_model.ingestion import provenance as prov


# --------------------------------------------------------------------------- #
# Rule configuration
# --------------------------------------------------------------------------- #
def _default_vendor_aliases() -> dict[str, str]:
    """Map raw/OCR merchant variants -> a single normalized vendor name."""
    return {
        # Lowe's variants incl. a known OCR error ("Love's Home Centers")
        "lowe's home centers llc": "Lowe's",
        "lowes home centers": "Lowe's",
        "lowe's": "Lowe's",
        "lowes": "Lowe's",
        "love's home centers": "Lowe's",
        "the home depot": "The Home Depot",
        "home depot": "The Home Depot",
        "homedepot.com": "The Home Depot",
        "s.o.s. septic, inc.": "SOS Septic",
        "s.o.s. septic": "SOS Septic",
        "sos septic": "SOS Septic",
        "abc plumbing": "ABC Plumbing",
        "amazon.com": "Amazon",
        "amazon": "Amazon",
        "amzn mktp": "Amazon",
        "napa auto parts": "NAPA Auto Parts",
        "napa": "NAPA Auto Parts",
        "starbucks": "Starbucks",
        "dunkin": "Dunkin",
        "dunkin donuts": "Dunkin",
    }


def _default_exclude_merchants() -> frozenset[str]:
    return frozenset({"starbucks", "dunkin", "dunkin donuts", "napa", "napa auto parts"})


def _default_exclude_item_keywords() -> frozenset[str]:
    # Non-rehab items, incl. IT/networking gear (even if mis-filed as Office
    # Supplies) and pet/personal items.
    return frozenset(
        {
            "eero", "mesh wifi", "wifi extender", "xfi pod", "xfi", "router",
            "dog food", "dog carrier", "dog crate", "pet ", "cat food", "litter",
            "coffee", "latte", "espresso", "donut", "doughnut",
            "motor oil", "wiper blade", "air filter (auto)", "brake pad",
        }
    )


def _default_exclude_categories() -> frozenset[str]:
    return frozenset({"meals & entertainment", "meals and entertainment", "auto", "automotive", "travel"})


def _default_professional_service_keywords() -> frozenset[str]:
    return frozenset(
        {
            "plumbing", "plumber", "septic", "electrician", "electrical service",
            "hvac service", "door repair", "roofing", "roof repair", "drywall service",
            "handyman", "labor", "installation service", "repair service", "pest control",
            "landscaping service", "tree removal",
        }
    )


def _default_professional_service_merchants() -> frozenset[str]:
    return frozenset({"sos septic", "abc plumbing", "jd", "jd's", "jd's door repair"})


def _default_tool_keywords() -> frozenset[str]:
    # Durable tools/equipment — distinct from consumed material.
    return frozenset(
        {
            "laser level", "measuring wheel", "drain auger", "tool", "drill", "saw",
            "wrench set", "ladder", "nail gun", "shop vac", "tape measure", "level ",
            "pry bar", "socket set", "impact driver", "angle grinder", "multimeter",
        }
    )


def _default_material_merchants() -> frozenset[str]:
    return frozenset(
        {
            "lowe's", "the home depot", "ferguson", "sherwin-williams", "sherwin williams",
            "menards", "floor & decor", "floor and decor", "build.com", "ace hardware",
            "84 lumber", "abc supply", "beacon", "amazon",
        }
    )


def _default_material_keywords() -> frozenset[str]:
    return frozenset(
        {
            "faucet", "tile", "grout", "paint", "primer", "drywall", "lumber", "flooring",
            "vanity", "toilet", "sink", "fixture", "lighting", "cabinet", "hinge", "screw",
            "caulk", "sealant", "vinyl plank", "lvp", "baseboard", "trim", "door knob",
            "outlet", "switch", "shower head", "valve", "pipe", "fitting", "insulation",
        }
    )


def _default_failed_service_markers() -> frozenset[str]:
    return frozenset(
        {
            "could not", "couldn't", "unable to", "no value", "recommend a plumber",
            "recommend a professional", "not completed", "failed", "no work performed",
        }
    )


def _default_category_to_taxonomy() -> dict[str, str]:
    """Map raw Expensify categories -> backend rehab taxonomy buckets.

    Only clean, confident mappings belong here. An unmapped category routes the
    row to needs_manual_review (the spec's rule).
    """
    return {
        "repairs & maintenance": "repairs_maintenance",
        "repairs and maintenance": "repairs_maintenance",
        "maintenance": "repairs_maintenance",
        "supplies": "materials",
        "materials": "materials",
        "building materials": "materials",
        "hardware": "materials",
        "professional services": "professional_services",
        "contractor": "professional_services",
        "labor": "professional_services",
        "plumbing": "plumbing",
        "electrical": "electrical",
        "landscaping": "landscaping",
    }


@dataclass(frozen=True)
class TriageRules:
    vendor_aliases: dict[str, str] = field(default_factory=_default_vendor_aliases)
    exclude_merchants: frozenset[str] = field(default_factory=_default_exclude_merchants)
    exclude_item_keywords: frozenset[str] = field(default_factory=_default_exclude_item_keywords)
    exclude_categories: frozenset[str] = field(default_factory=_default_exclude_categories)
    professional_service_keywords: frozenset[str] = field(default_factory=_default_professional_service_keywords)
    professional_service_merchants: frozenset[str] = field(default_factory=_default_professional_service_merchants)
    tool_keywords: frozenset[str] = field(default_factory=_default_tool_keywords)
    material_merchants: frozenset[str] = field(default_factory=_default_material_merchants)
    material_keywords: frozenset[str] = field(default_factory=_default_material_keywords)
    failed_service_markers: frozenset[str] = field(default_factory=_default_failed_service_markers)
    category_to_taxonomy: dict[str, str] = field(default_factory=_default_category_to_taxonomy)

    def with_overrides(self, **changes) -> "TriageRules":
        return replace(self, **changes)


# --------------------------------------------------------------------------- #
# Classification
# --------------------------------------------------------------------------- #
@dataclass
class RawExpenseEntry:
    """Normalized one-expense-line input to the classifier (parser output)."""

    merchant: str = ""
    raw_category: str = ""
    amount: Optional[float] = None
    amount_legible: bool = True
    receipt_present: bool = True
    smartscan_mismatch: bool = False
    is_negative_or_return: bool = False
    looks_mixed_order: bool = False
    line_item_skus: tuple[str, ...] = ()
    notes: str = ""


@dataclass
class Classification:
    rehab_relevance: str            # material | professional_service | tool_equipment | non_rehab
    triage: str                     # usable_rehab_cost | usable_benchmark_only | exclude | needs_manual_review
    evidence_type: str
    contamination_flag: bool
    contamination_reason: str
    ocr_warning: bool
    is_return: bool
    normalized_vendor: str
    normalized_cost_category: Optional[str]
    confidence_level: str


REHAB_MATERIAL = "material"
REHAB_PROFESSIONAL = "professional_service"
REHAB_TOOL = "tool_equipment"
REHAB_NON = "non_rehab"


def normalize_vendor(merchant: str, rules: TriageRules) -> str:
    key = (merchant or "").strip().lower()
    if key in rules.vendor_aliases:
        return rules.vendor_aliases[key]
    # token-prefix match (e.g. "AMZN Mktp US*2Y4..." -> Amazon)
    for alias, canonical in rules.vendor_aliases.items():
        if key.startswith(alias):
            return canonical
    return (merchant or "").strip()


def _any_kw(haystack: str, keywords) -> bool:
    return any(kw in haystack for kw in keywords)


def _rehab_relevance(entry: RawExpenseEntry, rules: TriageRules, merchant_key: str, item_blob: str, category_key: str) -> str:
    # Exclusions first (non-rehab wins).
    if merchant_key in rules.exclude_merchants or _any_kw(merchant_key, rules.exclude_merchants):
        return REHAB_NON
    if category_key in rules.exclude_categories:
        return REHAB_NON
    if _any_kw(item_blob, rules.exclude_item_keywords):
        return REHAB_NON
    # Professional service.
    if merchant_key in rules.professional_service_merchants or _any_kw(merchant_key, rules.professional_service_merchants):
        return REHAB_PROFESSIONAL
    if _any_kw(item_blob, rules.professional_service_keywords) or _any_kw(category_key, rules.professional_service_keywords):
        return REHAB_PROFESSIONAL
    # Durable tools (distinct from consumed material).
    if _any_kw(item_blob, rules.tool_keywords):
        return REHAB_TOOL
    # Consumed material.
    if _any_kw(item_blob, rules.material_keywords) or merchant_key in rules.material_merchants or _any_kw(merchant_key, rules.material_merchants):
        return REHAB_MATERIAL
    return ""  # unknown


def _detect_mixed_order(entry: RawExpenseEntry, rules: TriageRules) -> bool:
    if entry.looks_mixed_order:
        return True
    skus = [s.lower() for s in entry.line_item_skus]
    if len(skus) < 2:
        return False
    has_rehab = any(_any_kw(s, rules.material_keywords) or _any_kw(s, rules.tool_keywords) for s in skus)
    has_non_rehab = any(_any_kw(s, rules.exclude_item_keywords) for s in skus)
    return has_rehab and has_non_rehab


def classify(entry: RawExpenseEntry, rules: TriageRules = TriageRules()) -> Classification:
    """Classify one receipt expense line. Pure, deterministic, conservative."""
    merchant_key = (entry.merchant or "").strip().lower()
    category_key = (entry.raw_category or "").strip().lower()
    item_blob = " ".join([*(s.lower() for s in entry.line_item_skus), (entry.notes or "").lower()])
    normalized_vendor = normalize_vendor(entry.merchant, rules)

    rehab_relevance = _rehab_relevance(entry, rules, merchant_key, item_blob, category_key)
    is_return = bool(entry.is_negative_or_return) or (entry.amount is not None and entry.amount < 0)
    ocr_warning = bool(entry.smartscan_mismatch) or not entry.amount_legible
    mixed = _detect_mixed_order(entry, rules)
    failed_service = _any_kw((entry.notes or "").lower(), rules.failed_service_markers)
    mapped_category = rules.category_to_taxonomy.get(category_key)

    # Contamination flag + reason (first reason wins for the short string).
    reasons: list[str] = []
    if rehab_relevance == REHAB_NON:
        reasons.append("non-rehab merchant/category/item")
    if mixed:
        reasons.append("mixed order: rehab + non-rehab items on one receipt")
    if is_return:
        reasons.append("return/negative amount — do not net out without review")
    if failed_service:
        reasons.append("paid service with no value delivered")
    if ocr_warning:
        reasons.append("OCR/SmartScan amount mismatch or illegible amount")
    if not entry.receipt_present:
        reasons.append("cash entry with no receipt — lower evidence")
    # Mis-categorization: non-rehab item under a rehab-ish category.
    if rehab_relevance == REHAB_NON and mapped_category is not None:
        reasons.append("non-rehab item mis-categorized under a rehab category")
    contamination_flag = bool(reasons)
    contamination_reason = "; ".join(reasons)

    # Triage decision — conservative; never silently include.
    if rehab_relevance == REHAB_NON and not mixed:
        triage = prov.Triage.EXCLUDE.value
        confidence = prov.ConfidenceLevel.HIGH.value
    elif not entry.amount_legible:
        triage = prov.Triage.NEEDS_MANUAL_REVIEW.value          # never fabricate an amount
        confidence = prov.ConfidenceLevel.LOW.value
    elif mixed or is_return or failed_service or not entry.receipt_present:
        triage = prov.Triage.NEEDS_MANUAL_REVIEW.value
        confidence = prov.ConfidenceLevel.LOW.value
    elif rehab_relevance == REHAB_TOOL:
        triage = prov.Triage.NEEDS_MANUAL_REVIEW.value          # durable vs consumed — human decides
        confidence = prov.ConfidenceLevel.MEDIUM.value
    elif rehab_relevance in (REHAB_MATERIAL, REHAB_PROFESSIONAL) and mapped_category is not None and not contamination_flag:
        triage = prov.Triage.USABLE_REHAB_COST.value
        confidence = prov.ConfidenceLevel.HIGH.value
    else:
        # Confident-enough rehab relevance but no clean taxonomy mapping, or any
        # residual uncertainty -> conservative default.
        triage = prov.Triage.NEEDS_MANUAL_REVIEW.value
        confidence = prov.ConfidenceLevel.MEDIUM.value

    evidence_type = "observed_receipt" if entry.receipt_present else "observed_cash_no_receipt"

    return Classification(
        rehab_relevance=rehab_relevance or "unknown",
        triage=triage,
        evidence_type=evidence_type,
        contamination_flag=contamination_flag,
        contamination_reason=contamination_reason,
        ocr_warning=ocr_warning,
        is_return=is_return,
        normalized_vendor=normalized_vendor,
        normalized_cost_category=mapped_category,
        confidence_level=confidence,
    )
