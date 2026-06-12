"""Controlled service-subcategory taxonomy and deterministic assignment helper.

Why this exists
---------------
The two highest-count K5 service categories are internally heterogeneous:
``repairs_maintenance`` (n=533, CV≈2.3) mixes plumbing, electrical, appliance,
and big-box material purchases; ``contractor_labor`` (n=165, IQR≈$1.6k) mixes
painting, flooring, tile, demolition, and general-contractor invoices. Broad
categories force one median to summarize very different jobs, which inflates
baseline error and makes weak geographic signal even harder to detect. This
module adds a *refinement layer* on top of the existing categories — it never
deletes or renames an existing ``service_category``.

What this is NOT
----------------
- NOT a trained classifier. Assignment is conservative, deterministic keyword
  matching intended to *propose* labels for **manual review**.
- NOT a pricing input. No estimator, resolver, zone mapping, or demo reads
  these labels. They are additive schema + evaluation fields only.

Determinism: rule order, keyword order, and tie-breaking are all fixed, so the
same inputs always produce the same proposal.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Mapping

import pandas as pd

# ---------------------------------------------------------------------------
# Confidence labels (controlled)
# ---------------------------------------------------------------------------
CONFIDENCE_HIGH = "manual_rule_high"
CONFIDENCE_MEDIUM = "manual_rule_medium"
CONFIDENCE_LOW = "manual_rule_low"
CONFIDENCE_UNASSIGNED = "unassigned"

METHOD_TEXT_RULE = "keyword_rule_text"
METHOD_VENDOR_RULE = "keyword_rule_vendor_only"
METHOD_NO_MATCH = "no_rule_matched"
METHOD_UNSUPPORTED_PARENT = "unsupported_parent_category"

_DEFAULT_WARNING = (
    "Proposed by deterministic keyword rules, not a trained classifier; "
    "treat as a suggestion pending manual review."
)


# ---------------------------------------------------------------------------
# Taxonomy definitions
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SubcategoryDefinition:
    """One controlled subcategory label under a parent service category."""

    label: str
    parent_category: str
    description: str
    example_keywords: tuple[str, ...]
    ambiguity_notes: str


def _defn(label: str, parent: str, description: str, keywords: tuple[str, ...], notes: str) -> SubcategoryDefinition:
    return SubcategoryDefinition(
        label=label, parent_category=parent, description=description,
        example_keywords=keywords, ambiguity_notes=notes,
    )


REPAIRS_MAINTENANCE = "repairs_maintenance"
CONTRACTOR_LABOR = "contractor_labor"

REPAIRS_MAINTENANCE_SUBCATEGORIES: tuple[SubcategoryDefinition, ...] = (
    _defn("plumbing_repair", REPAIRS_MAINTENANCE,
          "Plumbing fixes: leaks, fixtures, drains, water heaters, supply lines.",
          ("plumb", "leak", "faucet", "toilet", "drain", "water heater", "pipe", "sewer"),
          "Water-related utility bills are NOT plumbing repairs; parts bought at big-box stores may be materials, not labor."),
    _defn("electrical_repair", REPAIRS_MAINTENANCE,
          "Electrical fixes: outlets, breakers, wiring, panels, fixtures.",
          ("electric", "outlet", "breaker", "wiring", "panel", "light fixture", "gfci"),
          "Electric utility bills are NOT electrical repairs; 'light' alone is too generic to match."),
    _defn("drywall_repair", REPAIRS_MAINTENANCE,
          "Drywall/sheetrock patching, texture, and wall surface repair.",
          ("drywall", "sheetrock", "wall patch", "texture", "joint compound"),
          "Often bundled with painting; if the record mentions paint primarily, prefer painting under contractor_labor."),
    _defn("hvac_repair", REPAIRS_MAINTENANCE,
          "Heating/cooling system repair or servicing.",
          ("hvac", "air condition", "a/c", "furnace", "heat pump", "condenser", "heating and air"),
          "Full system replacement may belong in a capital-improvement category; filters bought retail are materials."),
    _defn("roof_repair", REPAIRS_MAINTENANCE,
          "Roof patching and repair, including shingles, soffit, fascia, gutters.",
          ("roof", "shingle", "soffit", "fascia", "gutter"),
          "Full re-roof is closer to a capital project; 'roof' in a vendor name alone is weak evidence."),
    _defn("flooring_repair", REPAIRS_MAINTENANCE,
          "Floor repair or small-area replacement: vinyl, laminate, carpet, LVP.",
          ("floor", "vinyl", "laminate", "carpet", "lvp", "subfloor"),
          "Flooring *materials* purchases and whole-home installs (contractor_labor/flooring_labor) are easy to confuse with spot repair."),
    _defn("appliance_repair", REPAIRS_MAINTENANCE,
          "Appliance repair or parts: refrigerator, washer/dryer, range, dishwasher.",
          ("appliance", "refrigerator", "fridge", "dishwasher", "washer", "dryer", "oven", "stove", "microwave"),
          "Appliance *purchases* are furnishings/materials, not repairs."),
    _defn("general_handyman", REPAIRS_MAINTENANCE,
          "Small mixed-scope handyman fixes that span trades.",
          ("handyman", "odd job", "misc repair", "general repair"),
          "Catch-all for small jobs; overlaps with every specific trade label, so keep confidence modest."),
    _defn("turnover_repair", REPAIRS_MAINTENANCE,
          "Tenant turnover/make-ready work: rekey, punch list, touch-up bundles.",
          ("turnover", "make ready", "make-ready", "rekey", "re-key", "punch list", "tenant turn"),
          "Turnover bundles mix trades; scope fields (not keywords) are the real fix for this ambiguity."),
    _defn("other_repair", REPAIRS_MAINTENANCE,
          "Manual-review bucket for repairs that fit no specific label.",
          (),
          "Never auto-assigned by keyword rules; reviewers place residual records here explicitly."),
)

CONTRACTOR_LABOR_SUBCATEGORIES: tuple[SubcategoryDefinition, ...] = (
    _defn("painting_labor", CONTRACTOR_LABOR,
          "Interior/exterior painting and wall-covering labor.",
          ("paint", "primer", "wallpaper", "paperhanger"),
          "Paint *materials* bought retail are not labor; drywall repair + paint bundles are ambiguous."),
    _defn("flooring_labor", CONTRACTOR_LABOR,
          "Floor installation labor: LVP, laminate, carpet, wood.",
          ("floor", "lvp", "laminate", "carpet", "hardwood"),
          "Distinguish from flooring materials purchases and from tile work (tile_labor)."),
    _defn("tile_labor", CONTRACTOR_LABOR,
          "Tile, grout, backsplash, and stone-setting labor.",
          ("tile", "grout", "backsplash", "marble", "stone setting"),
          "Bathroom remodels mix tile with plumbing and carpentry; a single keyword may understate scope."),
    _defn("carpentry_labor", CONTRACTOR_LABOR,
          "Carpentry: framing, trim, doors, cabinets, closets, baseboards.",
          ("carpentry", "framing", "trim", "cabinet", "door install", "baseboard", "closet"),
          "Cabinet *purchases* are materials; 'closet install' vendors often include materials in the invoice."),
    _defn("demolition_labor", CONTRACTOR_LABOR,
          "Demolition and tear-out labor.",
          ("demo", "demolition", "tear out", "tear-out", "teardown"),
          "'Demo' can be shorthand in mixed invoices; verify it is the main scope."),
    _defn("concrete_labor", CONTRACTOR_LABOR,
          "Concrete, slab, driveway, paver, and masonry labor.",
          ("concrete", "slab", "driveway", "paver", "masonry"),
          "Sealing/coating work may be a distinct service category; check existing labels first."),
    _defn("landscaping_labor", CONTRACTOR_LABOR,
          "Landscaping projects billed through contractors (not recurring lawn care).",
          ("landscap", "tree removal", "sod", "irrigation", "mulch"),
          "Recurring lawn service already has its own category; only project work belongs here."),
    _defn("cleanout_labor", CONTRACTOR_LABOR,
          "Cleanout/junk-haul labor, including dumpster-adjacent work.",
          ("cleanout", "clean out", "junk", "haul", "debris"),
          "Dumpster rentals are debris_removal; this label is for labor, not container fees."),
    _defn("general_labor", CONTRACTOR_LABOR,
          "General/handyman labor without a single dominant trade.",
          ("handyman", "general labor", "day labor", "odd job"),
          "K5's large 'general_contractor' bucket is genuinely multi-trade; do NOT force it here without review."),
    _defn("other_contractor_labor", CONTRACTOR_LABOR,
          "Manual-review bucket for contractor labor that fits no specific label.",
          (),
          "Never auto-assigned by keyword rules; reviewers place residual records here explicitly."),
)

SERVICE_SUBCATEGORY_TAXONOMY: Mapping[str, tuple[SubcategoryDefinition, ...]] = {
    REPAIRS_MAINTENANCE: REPAIRS_MAINTENANCE_SUBCATEGORIES,
    CONTRACTOR_LABOR: CONTRACTOR_LABOR_SUBCATEGORIES,
}


def list_supported_parent_categories() -> list[str]:
    """Parent service categories that have a refinement taxonomy."""
    return list(SERVICE_SUBCATEGORY_TAXONOMY.keys())


def get_subcategory_definitions(parent_category: str) -> tuple[SubcategoryDefinition, ...]:
    """Definitions for a parent category; empty tuple for unsupported parents."""
    return SERVICE_SUBCATEGORY_TAXONOMY.get(_norm_key(parent_category), ())


def is_valid_subcategory(parent_category: str, label: str) -> bool:
    """True when ``label`` is a controlled subcategory of ``parent_category``."""
    return any(d.label == _norm_key(label) for d in get_subcategory_definitions(parent_category))


# ---------------------------------------------------------------------------
# Deterministic assignment helper
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SubcategoryProposal:
    """A *suggested* subcategory label for manual review — never ground truth."""

    parent_category: str
    proposed_subcategory: str | None
    assignment_method: str
    confidence: str
    matched_keywords: tuple[str, ...] = ()
    warning: str = _DEFAULT_WARNING


def _norm(value: object) -> str:
    """Normalize free text for keyword matching: lowercase, separators -> spaces."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    return re.sub(r"[\s_/\-]+", " ", str(value).strip().lower()).strip()


def _norm_key(value: object) -> str:
    """Normalize a category/label for dictionary lookup: snake_case form."""
    return _norm(value).replace(" ", "_")


def _match_keywords(text: str, definitions: Iterable[SubcategoryDefinition]) -> dict[str, list[str]]:
    """Keyword hits per subcategory label, in fixed definition order."""
    hits: dict[str, list[str]] = {}
    if not text:
        return hits
    for definition in definitions:
        matched = [kw for kw in definition.example_keywords if _norm(kw) and _norm(kw) in text]
        if matched:
            hits[definition.label] = matched
    return hits


def _best_label(hits: dict[str, list[str]], definitions: tuple[SubcategoryDefinition, ...]) -> tuple[str, list[str]] | None:
    """Label with the most keyword hits; ties broken by definition order."""
    if not hits:
        return None
    order = {d.label: i for i, d in enumerate(definitions)}
    best = sorted(hits.items(), key=lambda item: (-len(item[1]), order[item[0]]))[0]
    return best


def propose_subcategory(
    service_category: str,
    description: str | None = None,
    vendor_name: str | None = None,
    item_name: str | None = None,
    invoice_description: str | None = None,
    notes: str | None = None,
    existing_subcategory: str | None = None,
) -> SubcategoryProposal:
    """Propose a controlled subcategory from transaction text fields.

    Deterministic keyword matching with conservative confidence:

    - ≥2 distinct keyword hits in strong text fields (description, item name,
      invoice description, notes, existing structured sub_category)
      -> ``manual_rule_high``
    - exactly 1 strong-field hit -> ``manual_rule_medium``
    - hits only in the vendor name -> ``manual_rule_low`` (vendors sell many
      things; a name is weak evidence of job scope)
    - no hits, or unsupported parent category -> ``unassigned`` with
      ``proposed_subcategory=None``

    The result is a *suggestion to support manual review*, never unquestioned
    truth, and it is never consumed by the canonical resolver or demo.
    """
    parent_label = _norm_key(service_category) or "unknown"
    definitions = SERVICE_SUBCATEGORY_TAXONOMY.get(parent_label, ())
    if not definitions:
        return SubcategoryProposal(
            parent_category=parent_label,
            proposed_subcategory=None,
            assignment_method=METHOD_UNSUPPORTED_PARENT,
            confidence=CONFIDENCE_UNASSIGNED,
            warning=(
                f"No subcategory taxonomy is defined for parent category "
                f"'{parent_label}'; record left unassigned (this is expected, not an error)."
            ),
        )

    strong_text = " | ".join(
        _norm(part) for part in (description, item_name, invoice_description, notes, existing_subcategory) if part
    )
    vendor_text = _norm(vendor_name)

    strong_hits = _match_keywords(strong_text, definitions)
    best_strong = _best_label(strong_hits, definitions)
    if best_strong is not None:
        label, matched = best_strong
        confidence = CONFIDENCE_HIGH if len(matched) >= 2 else CONFIDENCE_MEDIUM
        return SubcategoryProposal(
            parent_category=parent_label,
            proposed_subcategory=label,
            assignment_method=METHOD_TEXT_RULE,
            confidence=confidence,
            matched_keywords=tuple(matched),
        )

    vendor_hits = _match_keywords(vendor_text, definitions)
    best_vendor = _best_label(vendor_hits, definitions)
    if best_vendor is not None:
        label, matched = best_vendor
        return SubcategoryProposal(
            parent_category=parent_label,
            proposed_subcategory=label,
            assignment_method=METHOD_VENDOR_RULE,
            confidence=CONFIDENCE_LOW,
            matched_keywords=tuple(matched),
            warning=(
                "Matched only on the vendor name, which is weak evidence of job "
                "scope (a vendor may sell many services); manual review required."
            ),
        )

    return SubcategoryProposal(
        parent_category=parent_label,
        proposed_subcategory=None,
        assignment_method=METHOD_NO_MATCH,
        confidence=CONFIDENCE_UNASSIGNED,
        warning=(
            "No keyword rule matched; record left unassigned rather than guessed. "
            "Reviewers may place it in the parent's manual-review bucket "
            "(other_repair / other_contractor_labor)."
        ),
    )


# Output columns added by propose_subcategories_for_frame (all additive).
PROPOSAL_COLUMNS = (
    "proposed_service_subcategory",
    "subcategory_assignment_method",
    "subcategory_confidence",
    "subcategory_matched_keywords",
    "subcategory_warning",
)


def propose_subcategories_for_frame(
    df: pd.DataFrame,
    category_col: str = "service_category",
    description_col: str | None = "description",
    vendor_col: str | None = "vendor_id",
    item_name_col: str | None = "item_name",
    invoice_col: str | None = "invoice_description",
    notes_col: str | None = "notes",
    existing_sub_col: str | None = "sub_category",
) -> pd.DataFrame:
    """Return a copy of ``df`` with proposal columns appended (additive only).

    Missing input columns are simply skipped — old frames without text fields
    still work and yield ``unassigned`` proposals. Redacted notes (e.g.
    ``[REDACTED_FOR_PRIVACY]``) match no keywords and are therefore harmless.
    """
    def col(name: str | None) -> pd.Series:
        if name and name in df.columns:
            return df[name]
        return pd.Series([None] * len(df), index=df.index, dtype=object)

    category = col(category_col)
    inputs = {
        "description": col(description_col),
        "vendor_name": col(vendor_col),
        "item_name": col(item_name_col),
        "invoice_description": col(invoice_col),
        "notes": col(notes_col),
        "existing_subcategory": col(existing_sub_col),
    }

    proposals = [
        propose_subcategory(category.iloc[i], **{key: series.iloc[i] for key, series in inputs.items()})
        for i in range(len(df))
    ]
    out = df.copy()
    out["proposed_service_subcategory"] = [p.proposed_subcategory for p in proposals]
    out["subcategory_assignment_method"] = [p.assignment_method for p in proposals]
    out["subcategory_confidence"] = [p.confidence for p in proposals]
    out["subcategory_matched_keywords"] = ["; ".join(p.matched_keywords) for p in proposals]
    out["subcategory_warning"] = [p.warning for p in proposals]
    return out
