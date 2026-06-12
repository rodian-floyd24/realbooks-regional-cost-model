"""Proposed crosswalk: BRRRS seed categories -> K5 service taxonomy.

Additive and review-gated. Every entry is a *proposal* with explicit
confidence and rationale; **all entries start review_required=True** and the
blend layer may only consume entries returned by
`reviewed_crosswalk_entries()` — which stays empty until Aaron/Michael sign
off (decision register S3/A5). Uncertain matches are left with
``service_subcategory=None`` rather than forced.

Seed categories come from the section headers of the BRRRS workbook's
``Rehab`` sheet (kitchen, bathrooms, basement/foundation, paint, flooring,
mechanical, plumbing, electrical, millwork & trim, garage, exterior, misc).
Service categories/subcategories come from the K5 data and the additive
taxonomy in `taxonomy/service_taxonomy.py`; this module never modifies either
vocabulary.
"""

from dataclasses import dataclass

VALID_CONFIDENCES = frozenset({"high", "medium", "low"})


@dataclass(frozen=True)
class SeedCategoryCrosswalkEntry:
    """One proposed seed->service mapping, pending human review."""

    seed_category: str
    service_category: str
    service_subcategory: str | None
    confidence: str
    review_required: bool
    rationale: str

    def __post_init__(self) -> None:
        if self.confidence not in VALID_CONFIDENCES:
            raise ValueError(
                f"confidence must be one of {sorted(VALID_CONFIDENCES)}, "
                f"got {self.confidence!r}"
            )


PROPOSED_SEED_TO_SERVICE_CROSSWALK: tuple[SeedCategoryCrosswalkEntry, ...] = (
    SeedCategoryCrosswalkEntry(
        seed_category="paint",
        service_category="contractor_labor",
        service_subcategory="painting_labor",
        confidence="high",
        review_required=True,
        rationale=(
            "Workbook 'Paint' section prices interior painting per SF; maps "
            "directly to the painting_labor taxonomy label."
        ),
    ),
    SeedCategoryCrosswalkEntry(
        seed_category="flooring",
        service_category="contractor_labor",
        service_subcategory="flooring_labor",
        confidence="high",
        review_required=True,
        rationale=(
            "Workbook 'Flooring' section prices carpet/LVP/laminate/hardwood "
            "installation per SF; flooring_labor covers install labor. "
            "All-inclusive seed prices bundle materials, which flooring_labor "
            "invoices may not — reviewer should confirm comparability."
        ),
    ),
    SeedCategoryCrosswalkEntry(
        seed_category="millwork_and_trim",
        service_category="contractor_labor",
        service_subcategory="carpentry_labor",
        confidence="high",
        review_required=True,
        rationale=(
            "Doors, door hardware, and baseboards match carpentry_labor's "
            "trim/doors/baseboard scope."
        ),
    ),
    SeedCategoryCrosswalkEntry(
        seed_category="electrical",
        service_category="repairs_maintenance",
        service_subcategory="electrical_repair",
        confidence="medium",
        review_required=True,
        rationale=(
            "Panels, service cable, outlets, fixtures match electrical_repair "
            "keywords, but panel upgrades may be capital improvements rather "
            "than repairs in K5 labeling — reviewer to confirm."
        ),
    ),
    SeedCategoryCrosswalkEntry(
        seed_category="plumbing",
        service_category="repairs_maintenance",
        service_subcategory="plumbing_repair",
        confidence="medium",
        review_required=True,
        rationale=(
            "Stack replacement is plumbing scope; taxonomy notes full "
            "replacements may exceed 'repair' semantics — reviewer to confirm."
        ),
    ),
    SeedCategoryCrosswalkEntry(
        seed_category="mechanical",
        service_category="repairs_maintenance",
        service_subcategory="hvac_repair",
        confidence="medium",
        review_required=True,
        rationale=(
            "Service HVAC matches hvac_repair cleanly; furnace/AC/water-heater "
            "FULL REPLACEMENTS may belong in a capital bucket per the taxonomy "
            "ambiguity note. Water heater could also map to plumbing_repair."
        ),
    ),
    SeedCategoryCrosswalkEntry(
        seed_category="basement_foundation",
        service_category="contractor_labor",
        service_subcategory=None,
        confidence="low",
        review_required=True,
        rationale=(
            "Crack injection / drain tile / rec room span foundation, "
            "plumbing, and finishing trades; no single taxonomy label fits — "
            "not forced."
        ),
    ),
    SeedCategoryCrosswalkEntry(
        seed_category="kitchen",
        service_category="contractor_labor",
        service_subcategory=None,
        confidence="low",
        review_required=True,
        rationale=(
            "Kitchen remodel is multi-trade (carpentry, plumbing, electrical, "
            "tile); K5's general_contractor reality fits contractor_labor but "
            "no subcategory label is honest — not forced."
        ),
    ),
    SeedCategoryCrosswalkEntry(
        seed_category="bathroom",
        service_category="contractor_labor",
        service_subcategory=None,
        confidence="low",
        review_required=True,
        rationale=(
            "Bathroom full replacement mixes tile, plumbing, and carpentry; "
            "taxonomy itself warns single labels understate remodel scope — "
            "not forced."
        ),
    ),
    SeedCategoryCrosswalkEntry(
        seed_category="garage",
        service_category="contractor_labor",
        service_subcategory=None,
        confidence="low",
        review_required=True,
        rationale=(
            "Garage doors/openers have no taxonomy label; other_contractor_labor "
            "is reviewer-assigned by design, so it is not auto-proposed."
        ),
    ),
    SeedCategoryCrosswalkEntry(
        seed_category="exterior",
        service_category="contractor_labor",
        service_subcategory=None,
        confidence="low",
        review_required=True,
        rationale=(
            "Exterior section spans roofing (repairs_maintenance/roof_repair), "
            "concrete (concrete_labor), landscaping (landscaping_labor), siding, "
            "and powerwashing; mapping must happen at line-item level during "
            "review, not at section level — not forced."
        ),
    ),
    SeedCategoryCrosswalkEntry(
        seed_category="misc_costs",
        service_category="contractor_labor",
        service_subcategory=None,
        confidence="low",
        review_required=True,
        rationale=(
            "Junk removal/cleaning resemble cleanout_labor, but 'Pro Pictures' "
            "is not a rehab service at all; line-item review required."
        ),
    ),
)


def reviewed_crosswalk_entries() -> tuple[SeedCategoryCrosswalkEntry, ...]:
    """Entries approved for blending — empty until stakeholder sign-off.

    The seed->live blend may only join seed prices to live categories through
    entries returned here. Keeping this empty is the enforcement point for
    'no blend without a reviewed crosswalk' (docs/methodology/seed_to_live_blending.md).
    """
    return tuple(
        entry for entry in PROPOSED_SEED_TO_SERVICE_CROSSWALK if not entry.review_required
    )
