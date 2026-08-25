"""Validated, display-only calculator taxonomy configuration.

Stable scope identifiers remain pricing identities.  This module controls only
labels, ordering, display grouping, and an allowlisted set of presentation
metadata.  Configuration cannot change units, actions, target kinds, prices,
or serving eligibility.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


PRESENTATION_TAXONOMY_SCHEMA_VERSION = "calculator-presentation-taxonomy.v2"
PRESENTATION_TAXONOMY_VERSION = "realbooks-calculator-presentation.2026-08.v2"
DEFAULT_PRESENTATION_TAXONOMY_PATH = (
    Path(__file__).resolve().parents[3]
    / "data/reference/calculator_presentation_taxonomy.v2.json"
)
SAFE_METADATA_FIELD_ALLOWLIST = frozenset(
    {"finish_tier", "material_class", "crew_trade"}
)
VARIANT_FIELD_ALLOWLIST = frozenset(
    {"description_normalized", "category_normalized", *SAFE_METADATA_FIELD_ALLOWLIST}
)
CONTROLLED_ACTIONS = frozenset(
    {
        "installation",
        "new_installation",
        "replacement",
        "full_replacement",
        "partial_replacement",
        "removal_plus_replacement",
        "remove_then_reinstall",
        "removal_or_demolition",
        "repair",
        "cleaning",
        "maintenance",
        "refinishing",
        "add_or_upgrade",
        "minimum_charge",
        "not_applicable",
    }
)
CONTROLLED_HEADS = frozenset({"base_unit_cost", "scope_job_cost"})
_SAFE_ID = re.compile(r"^[a-z][a-z0-9_]{0,79}$")
_SAFE_SCOPE_ID = re.compile(r"^[a-z][a-z0-9_]{0,79}(?::[a-z0-9_]{1,80})?$")


class PresentationTaxonomyError(ValueError):
    """Raised when display configuration is unsafe or semantically expansive."""


def _safe_label(value: str, field_name: str) -> str:
    normalized = re.sub(r"\s+", " ", value).strip()
    if (
        not normalized
        or len(normalized) > 110
        or any(character in normalized for character in "<>`{}")
        or any(ord(character) < 32 for character in normalized)
    ):
        raise ValueError(f"{field_name} is not an accessibility-safe label")
    return normalized


class PresentationCategory(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    category_id: str
    label: str
    order: int = Field(ge=0)
    parent_id: str | None = None

    @field_validator("category_id", "parent_id")
    @classmethod
    def _identifier(cls, value: str | None) -> str | None:
        if value is not None and not _SAFE_ID.fullmatch(value):
            raise ValueError("category identifiers must be stable lowercase IDs")
        return value

    @field_validator("label")
    @classmethod
    def _label(cls, value: str) -> str:
        return _safe_label(value, "category label")


class PresentationScopeRule(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str
    match_kind: Literal["exact", "prefix"]
    match_value: str = Field(min_length=1, max_length=160)
    category_id: str

    @field_validator("rule_id", "category_id")
    @classmethod
    def _identifier(cls, value: str) -> str:
        if not _SAFE_ID.fullmatch(value):
            raise ValueError("scope-rule identifiers must be stable lowercase IDs")
        return value

    @field_validator("match_value")
    @classmethod
    def _safe_match_value(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if not normalized or any(token in normalized for token in ("/", "\\", "..", "@")):
            raise ValueError("scope rule match values must be opaque source IDs")
        return normalized


class SafeMetadataField(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    field_id: str
    label: str
    order: int = Field(ge=0)
    public: bool

    @field_validator("field_id")
    @classmethod
    def _allowlisted_field(cls, value: str) -> str:
        if value not in SAFE_METADATA_FIELD_ALLOWLIST:
            raise ValueError("unknown or pricing-semantic metadata field")
        return value

    @field_validator("label")
    @classmethod
    def _label(cls, value: str) -> str:
        return _safe_label(value, "metadata label")


class VariantPresentationField(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    field_id: str
    label: str
    order: int = Field(ge=0)
    include_field_label: bool
    compare_to_work_subject: bool
    suppressed_values: tuple[str, ...] = ()

    @field_validator("field_id")
    @classmethod
    def _allowlisted_field(cls, value: str) -> str:
        if value not in VARIANT_FIELD_ALLOWLIST:
            raise ValueError("unknown or pricing-semantic variant field")
        return value

    @field_validator("label")
    @classmethod
    def _label(cls, value: str) -> str:
        return _safe_label(value, "variant field label")

    @field_validator("suppressed_values")
    @classmethod
    def _suppressed_values(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        normalized = tuple(sorted({item.strip().casefold() for item in value if item.strip()}))
        return normalized


class VariantPresentation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    default_label: str
    separator: Literal[" · "]
    maximum_items: int = Field(ge=1, le=6)
    maximum_label_length: int = Field(ge=40, le=110)
    fields: tuple[VariantPresentationField, ...]

    @field_validator("default_label")
    @classmethod
    def _default_label(cls, value: str) -> str:
        return _safe_label(value, "default variant label")

    @model_validator(mode="after")
    def _unique_fields(self) -> "VariantPresentation":
        field_ids = [item.field_id for item in self.fields]
        orders = [item.order for item in self.fields]
        if not field_ids or len(field_ids) != len(set(field_ids)):
            raise ValueError("variant field IDs must be populated and unique")
        if len(orders) != len(set(orders)):
            raise ValueError("variant field order slots must be unique")
        return self


class HomeownerProject(BaseModel):
    """A small display-only scope basket organized around homeowner intent."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    project_id: str
    label: str
    description: str
    scope_ids: tuple[str, ...]

    @field_validator("project_id")
    @classmethod
    def _project_identifier(cls, value: str) -> str:
        if not _SAFE_ID.fullmatch(value):
            raise ValueError("homeowner project IDs must be stable lowercase IDs")
        return value

    @field_validator("label")
    @classmethod
    def _project_label(cls, value: str) -> str:
        return _safe_label(value, "homeowner project label")

    @field_validator("description")
    @classmethod
    def _project_description(cls, value: str) -> str:
        normalized = re.sub(r"\s+", " ", value).strip()
        if (
            not normalized
            or len(normalized) > 240
            or any(character in normalized for character in "<>`{}")
            or any(ord(character) < 32 for character in normalized)
        ):
            raise ValueError("homeowner project description is not display-safe")
        return normalized

    @field_validator("scope_ids")
    @classmethod
    def _project_scopes(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not 1 <= len(value) <= 12 or len(value) != len(set(value)):
            raise ValueError("homeowner projects require 1-12 unique scopes")
        if any(not _SAFE_SCOPE_ID.fullmatch(scope_id) for scope_id in value):
            raise ValueError("homeowner project scopes must use stable lowercase IDs")
        if "miscellaneous__pro_pictures" in value:
            raise ValueError("professional pictures are not a rehab scope")
        return value


class KnownOverlapPolicy(BaseModel):
    """Truthful coverage statement for project-basket overlap protection."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    policy_version: Literal["known-homeowner-scope-overlap.v1"]
    coverage: Literal["duplicates_and_enumerated_pairs_only"]
    catalog_complete: Literal[False]
    advanced_catalog_warning_required: Literal[True]


class CalculatorPresentationTaxonomy(BaseModel):
    """Complete display-only taxonomy contract used by the calculator."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["calculator-presentation-taxonomy.v2"]
    config_version: Literal["realbooks-calculator-presentation.2026-08.v2"]
    role: Literal["display_only_no_pricing_semantics"]
    pricing_semantics_mutable: Literal[False]
    quorum_policy_version: Literal["pricing-evidence-quorum-policy.2026-08.v1"]
    default_category_id: str
    categories: tuple[PresentationCategory, ...]
    scope_rules: tuple[PresentationScopeRule, ...]
    head_display_labels: dict[str, str]
    action_display_labels: dict[str, str]
    safe_metadata_fields: tuple[SafeMetadataField, ...]
    variant_presentation: VariantPresentation
    homeowner_projects: tuple[HomeownerProject, ...]
    known_overlap_policy: KnownOverlapPolicy
    known_scope_conflict_pairs: tuple[tuple[str, str], ...]

    @model_validator(mode="after")
    def _closed_taxonomy(self) -> "CalculatorPresentationTaxonomy":
        category_ids = [item.category_id for item in self.categories]
        category_orders = [item.order for item in self.categories]
        if not category_ids or len(category_ids) != len(set(category_ids)):
            raise ValueError("category IDs must be populated and unique")
        if len(category_orders) != len(set(category_orders)):
            raise ValueError("category order slots must be unique")
        known = set(category_ids)
        if self.default_category_id not in known:
            raise ValueError("default category is missing")
        parents = {
            item.category_id: item.parent_id
            for item in self.categories
            if item.parent_id is not None
        }
        if any(parent not in known for parent in parents.values()):
            raise ValueError("presentation category parent is missing")
        for category_id in known:
            visited: set[str] = set()
            current: str | None = category_id
            while current is not None:
                if current in visited:
                    raise ValueError("presentation category hierarchy contains a cycle")
                visited.add(current)
                current = parents.get(current)

        rule_ids = [rule.rule_id for rule in self.scope_rules]
        rule_bindings = [(rule.match_kind, rule.match_value) for rule in self.scope_rules]
        if len(rule_ids) != len(set(rule_ids)) or len(rule_bindings) != len(
            set(rule_bindings)
        ):
            raise ValueError("scope rules cannot duplicate IDs or match bindings")
        if any(rule.category_id not in known for rule in self.scope_rules):
            raise ValueError("scope rule references a missing category")

        if set(self.head_display_labels) != CONTROLLED_HEADS:
            raise ValueError("head display labels must cover exactly the controlled heads")
        if set(self.action_display_labels) != CONTROLLED_ACTIONS:
            raise ValueError(
                "action display labels must cover exactly the controlled actions"
            )
        for key, label in self.head_display_labels.items():
            _safe_label(label, f"display label {key}")
        for key, label in self.action_display_labels.items():
            if key == "not_applicable" and label == "":
                continue
            _safe_label(label, f"display label {key}")

        metadata_ids = [field.field_id for field in self.safe_metadata_fields]
        metadata_orders = [field.order for field in self.safe_metadata_fields]
        if len(metadata_ids) != len(set(metadata_ids)) or len(metadata_orders) != len(
            set(metadata_orders)
        ):
            raise ValueError("safe metadata IDs and order slots must be unique")
        configured_variant_fields = {
            item.field_id for item in self.variant_presentation.fields
        }
        required_core = {"description_normalized", "category_normalized"}
        public_metadata = {
            item.field_id for item in self.safe_metadata_fields if item.public
        }
        if configured_variant_fields != required_core | public_metadata:
            raise ValueError(
                "variant fields must cover core descriptors and every public safe "
                "metadata field exactly"
            )

        project_ids = [project.project_id for project in self.homeowner_projects]
        project_labels = [project.label for project in self.homeowner_projects]
        if not project_ids or len(project_ids) != len(set(project_ids)):
            raise ValueError("homeowner project IDs must be populated and unique")
        if len(project_labels) != len(set(project_labels)):
            raise ValueError("homeowner project labels must be unique")
        configured_scopes = {
            scope_id
            for project in self.homeowner_projects
            for scope_id in project.scope_ids
        }
        normalized_pairs: set[frozenset[str]] = set()
        for pair in self.known_scope_conflict_pairs:
            if len(pair) != 2 or pair[0] == pair[1]:
                raise ValueError("known scope conflicts require two distinct scopes")
            if any(not _SAFE_SCOPE_ID.fullmatch(scope_id) for scope_id in pair):
                raise ValueError("known scope conflicts require stable scope IDs")
            if not set(pair).issubset(configured_scopes):
                raise ValueError(
                    "known scope conflicts must reference configured homeowner scopes"
                )
            normalized = frozenset(pair)
            if normalized in normalized_pairs:
                raise ValueError("known scope conflict pairs must be unique")
            normalized_pairs.add(normalized)
        return self

    @property
    def category_labels_in_order(self) -> tuple[str, ...]:
        return tuple(
            item.label for item in sorted(self.categories, key=lambda item: item.order)
        )

    @property
    def public_metadata_field_ids(self) -> tuple[str, ...]:
        return tuple(
            item.field_id
            for item in sorted(self.safe_metadata_fields, key=lambda item: item.order)
            if item.public
        )

    @property
    def known_scope_conflicts(self) -> frozenset[frozenset[str]]:
        """Return the enumerated known conflicts as order-independent pairs."""

        return frozenset(frozenset(pair) for pair in self.known_scope_conflict_pairs)

    def category_label_for_scope(self, scope_id: object) -> str:
        normalized = str(scope_id or "").strip().casefold()
        categories = {item.category_id: item.label for item in self.categories}
        exact = {
            rule.match_value: rule.category_id
            for rule in self.scope_rules
            if rule.match_kind == "exact"
        }
        if normalized in exact:
            return categories[exact[normalized]]
        prefixes = sorted(
            (
                (rule.match_value, rule.category_id)
                for rule in self.scope_rules
                if rule.match_kind == "prefix"
            ),
            key=lambda item: (-len(item[0]), item[0]),
        )
        for prefix, category_id in prefixes:
            if normalized == prefix or normalized.startswith(f"{prefix}__"):
                return categories[category_id]
        return categories[self.default_category_id]


def load_presentation_taxonomy(
    path: str | Path = DEFAULT_PRESENTATION_TAXONOMY_PATH,
) -> CalculatorPresentationTaxonomy:
    """Load and validate one versioned display taxonomy artifact."""

    config_path = Path(path)
    try:
        return CalculatorPresentationTaxonomy.model_validate_json(
            config_path.read_text(encoding="utf-8")
        )
    except (OSError, ValueError) as exc:
        raise PresentationTaxonomyError(
            f"invalid calculator presentation taxonomy {config_path}: {exc}"
        ) from exc


def presentation_taxonomy_sha256(
    path: str | Path = DEFAULT_PRESENTATION_TAXONOMY_PATH,
) -> str:
    """Return the exact configuration artifact fingerprint."""

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


__all__ = [
    "CalculatorPresentationTaxonomy",
    "HomeownerProject",
    "KnownOverlapPolicy",
    "DEFAULT_PRESENTATION_TAXONOMY_PATH",
    "PRESENTATION_TAXONOMY_SCHEMA_VERSION",
    "PRESENTATION_TAXONOMY_VERSION",
    "PresentationTaxonomyError",
    "SAFE_METADATA_FIELD_ALLOWLIST",
    "load_presentation_taxonomy",
    "presentation_taxonomy_sha256",
]
