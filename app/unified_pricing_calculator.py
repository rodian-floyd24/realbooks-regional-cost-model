"""Governed calculator for the unified, source-aware pricing estimator.

This calculator serves only the canonical unit-cost and source-basis job-cost
heads.  It requires both the versioned unified model artifact and the exact
canonical evidence table fingerprinted by that artifact.  Missing, stale, or
unsupported inputs cause an explicit abstention; there is no legacy or
synthetic fallback.  A separately governed provisional state benchmark is
applied after the geography-neutral model lookup.

Run: ``streamlit run app/unified_pricing_calculator.py``
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Mapping

import pandas as pd
import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.pricing.unified_serving import (  # noqa: E402
    UnifiedPricingRequest,
    UnifiedPricingResponse,
    UnifiedPricingServingAdapter,
)
from realbooks_cost_model.pricing.regional_adjustment import (  # noqa: E402
    STATE_MULTIPLIER_VERSION,
    StateMultiplierRecord,
    load_state_multipliers,
)
from realbooks_cost_model.training.unified_pricing import (  # noqa: E402
    MODEL_ARTIFACT_VERSION,
)


MODEL_PATH_ENV = "REALBOOKS_UNIFIED_PRICING_MODEL"
EVIDENCE_PATH_ENV = "REALBOOKS_CANONICAL_PRICING_EVIDENCE"
DISPOSITIONS_PATH_ENV = "REALBOOKS_UNIFIED_PRICING_DISPOSITIONS"
RELEASE_PATH_ENV = "REALBOOKS_UNIFIED_PRICING_RELEASE"
RELEASE_SHA256_ENV = "REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256"
STATE_MULTIPLIERS_PATH_ENV = "REALBOOKS_STATE_MULTIPLIERS"
PUBLIC_BUNDLE_PATH_ENV = "REALBOOKS_PUBLIC_PRICING_BUNDLE"
PUBLIC_BUNDLE_MANIFEST_PATH_ENV = "REALBOOKS_PUBLIC_PRICING_BUNDLE_MANIFEST"
PUBLIC_BUNDLE_MANIFEST_SHA256_ENV = (
    "REALBOOKS_PUBLIC_PRICING_BUNDLE_MANIFEST_SHA256"
)
DEFAULT_MODEL_PATH = PROJECT_ROOT / "artifacts/unified_pricing_estimator.v1.json"
DEFAULT_EVIDENCE_PATH = (
    PROJECT_ROOT
    / "data/processed/pricing/canonical_pricing_evidence.v1.csv"
)
DEFAULT_DISPOSITIONS_PATH = (
    PROJECT_ROOT / "data/processed/pricing/unified_pricing_dispositions.v1.csv"
)
DEFAULT_RELEASE_PATH = (
    PROJECT_ROOT / "data/manifests/unified_pricing_release.v1.json"
)
DEFAULT_STATE_MULTIPLIERS_PATH = (
    PROJECT_ROOT / "data/reference/florida_rebased_state_multipliers.v1.csv"
)
DEFAULT_PUBLIC_BUNDLE_PATH = (
    PROJECT_ROOT / "artifacts/public/unified_pricing_calculator_bundle.v1.json"
)
DEFAULT_PUBLIC_BUNDLE_MANIFEST_PATH = (
    PROJECT_ROOT
    / "artifacts/public/unified_pricing_calculator_bundle.v1.manifest.json"
)
RELEASE_MANIFEST_VERSION = "unified-pricing-release-manifest.v1"
PUBLIC_BUNDLE_VERSION = "public-pricing-calculator-bundle.v1"
PUBLIC_BUNDLE_MANIFEST_VERSION = "public-pricing-calculator-bundle-manifest.v1"
CALCULATOR_VERSION = "unified-pricing-calculator.v3"
ALLOWANCE_CALCULATION_VERSION = "unified-pricing-allowance.v2"
CONTINGENCY_RATE = Decimal("0.10")
_CENT = Decimal("0.01")
_RESULT_STATE_KEY = "unified_pricing_current_result_v1"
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

# Historical billing totals and system allowances remain in the one governed
# artifact as separate compatibility heads, but they are not unit/job price
# targets for this calculator.
SERVABLE_PARTITIONS: Mapping[str, str] = {
    "base_unit_cost": "Unit cost",
    "scope_job_cost": "Job-basis cost",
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
FORBIDDEN_PUBLIC_CHOICE_COLUMNS = frozenset(
    {
        "evidence_record_id",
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
_FORBIDDEN_SOURCE_PATTERN = re.compile(r"synthetic", flags=re.IGNORECASE)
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


@dataclass(frozen=True)
class CalculatorPaths:
    model: Path
    evidence: Path
    dispositions: Path
    release: Path
    state_multipliers: Path
    expected_release_sha256: str | None = None


@dataclass(frozen=True)
class CalculatorAssets:
    adapter: UnifiedPricingServingAdapter
    model_payload: Mapping[str, object]
    choices: pd.DataFrame
    paths: CalculatorPaths
    evidence_sha256: str
    dispositions_sha256: str
    model_sha256: str
    release_manifest_sha256: str
    state_multipliers_sha256: str
    state_multipliers: Mapping[str, StateMultiplierRecord]


@dataclass(frozen=True)
class PublicCalculatorPaths:
    """Public-safe derived serving assets used by the deployed calculator."""

    bundle: Path
    manifest: Path
    state_multipliers: Path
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
    contingency_rate: Decimal = CONTINGENCY_RATE
    calculation_version: str = ALLOWANCE_CALCULATION_VERSION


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
        release=release,
        state_multipliers=state_multipliers,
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
        expected_manifest_sha256=values.get(
            PUBLIC_BUNDLE_MANIFEST_SHA256_ENV
        ),
    )


def sha256_file(path: Path) -> str:
    """Return the SHA-256 digest without loading a private table into logs."""

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _text(value: object) -> str:
    if value is None or value is pd.NA:
        return ""
    try:
        if bool(pd.isna(value)):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _validate_model_payload(payload: Mapping[str, object]) -> None:
    if payload.get("schema_version") != MODEL_ARTIFACT_VERSION:
        raise CalculatorSetupError(
            "the model is not a supported governed unified-pricing artifact"
        )
    heads = payload.get("heads")
    if not isinstance(heads, Mapping):
        raise CalculatorSetupError("the unified model artifact has no governed heads")
    servable = sorted(set(heads).intersection(SERVABLE_PARTITIONS))
    if not servable:
        raise CalculatorSetupError(
            "the unified model has no supported unit-cost or job-cost head"
        )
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
    state_multipliers_sha256: str,
) -> None:
    """Bind both local serving artifacts to the tracked release decision."""

    if payload.get("schema_version") != RELEASE_MANIFEST_VERSION:
        raise CalculatorSetupError(
            "the unified pricing release manifest has an unsupported schema"
        )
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
        "promotion_status": "internal_candidate_only_not_production_promoted",
        "streamlit_calculator_version": CALCULATOR_VERSION,
        "streamlit_allowance_calculation_version": ALLOWANCE_CALCULATION_VERSION,
        "streamlit_contingency_rate": str(CONTINGENCY_RATE),
        "streamlit_stale_result_blocking": True,
        "lookup_cell_source_lineage_required": True,
    }
    for field, expected in required_architecture.items():
        if architecture.get(field) != expected:
            raise CalculatorSetupError(
                f"the unified pricing release has an invalid {field} control"
            )
    if payload.get("generator_version") != "unified-pricing-release-builder.v1":
        raise CalculatorSetupError("the unified pricing release generator is unsupported")
    artifacts = payload.get("artifacts")
    if not isinstance(artifacts, Mapping):
        raise CalculatorSetupError("the unified pricing release lacks artifact lineage")
    expected = {
        "model": model_sha256,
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
        "version": STATE_MULTIPLIER_VERSION,
        "sha256": state_multipliers_sha256,
        "row_count": 50,
        "baseline_state": "FL",
        "baseline_multiplier": "1.00000000",
        "geography_level": "state",
        "validation_status": "provisional_benchmark_adjustment",
        "cost_role": "benchmark_prior",
        "eligible_for_training_truth": False,
        "applied_after_model_lookup": True,
        "model_prediction_feature": False,
    }
    for field, expected_value in required_state_controls.items():
        if state_adjustment.get(field) != expected_value:
            raise CalculatorSetupError(
                f"the unified pricing release has an invalid state-adjustment {field}"
            )


def _source_display_name(value: object) -> str:
    labels = {
        "insurance_2026_q2": "Insurance Q2 costbook",
        "faster_freedom": "Faster Freedom CPI prior",
        "k5": "K5 historical billing",
        "realbooks": "RealBooks system allowance",
    }
    text = _text(value).casefold()
    return labels.get(text, _human(text))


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
    target = SERVABLE_PARTITIONS.get(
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


def build_governed_choices(
    evidence: pd.DataFrame,
    model_payload: Mapping[str, object],
    *,
    admitted_evidence_ids: frozenset[str],
) -> pd.DataFrame:
    """Build requests from the exact precomputed estimator dispositions."""

    missing = (REQUIRED_CHOICE_COLUMNS | {"evidence_record_id"}).difference(
        evidence.columns
    )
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
    allowed_partitions = set(heads).intersection(SERVABLE_PARTITIONS)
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
    choices = governed.loc[mask, sorted(REQUIRED_CHOICE_COLUMNS)].copy()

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
            "the governed model and canonical table share no supported unit/job choices"
        )

    choices["controlled_scope_key"] = choices.apply(_controlled_scope_key, axis=1)
    choices["controlled_scope_label"] = choices.apply(
        _controlled_scope_label, axis=1
    )
    feature_columns = [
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


@st.cache_resource(
    show_spinner="Loading the governed pricing release…",
    max_entries=8,
)
def _load_calculator_assets_cached(
    *,
    model_path: str,
    evidence_path: str,
    dispositions_path: str,
    release_path: str,
    state_multipliers_path: str,
    model_sha256: str,
    evidence_sha256: str,
    dispositions_sha256: str,
    state_multipliers_sha256: str,
    release_manifest_sha256: str,
    expected_admitted_count: int,
) -> CalculatorAssets:
    """Load expensive table state once for an exact content-hash tuple."""

    resolved = CalculatorPaths(
        model=Path(model_path),
        evidence=Path(evidence_path),
        dispositions=Path(dispositions_path),
        release=Path(release_path),
        state_multipliers=Path(state_multipliers_path),
        expected_release_sha256=release_manifest_sha256,
    )
    try:
        payload = json.loads(resolved.model.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CalculatorSetupError(f"unified model artifact is unreadable: {exc}") from exc
    if not isinstance(payload, Mapping):
        raise CalculatorSetupError("unified model artifact root must be an object")
    _validate_model_payload(payload)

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
            resolved.evidence,
            dtype="string",
            usecols=sorted(REQUIRED_CHOICE_COLUMNS | {"evidence_record_id"}),
        )
        dispositions = pd.read_csv(
            resolved.dispositions,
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
    )
    try:
        adapter = UnifiedPricingServingAdapter.from_artifact_path(resolved.model)
    except (OSError, ValueError) as exc:
        raise CalculatorSetupError(f"unified serving adapter rejected the model: {exc}") from exc
    try:
        state_multipliers = load_state_multipliers(resolved.state_multipliers)
    except (OSError, ValueError) as exc:
        raise CalculatorSetupError(
            f"governed state multiplier table is unreadable: {exc}"
        ) from exc
    if set(state_multipliers) != set(STATE_NAMES):
        raise CalculatorSetupError(
            "governed state multiplier table must contain exactly the 50 states"
        )
    return CalculatorAssets(
        adapter=adapter,
        model_payload=payload,
        choices=choices,
        paths=resolved,
        evidence_sha256=evidence_sha256,
        dispositions_sha256=dispositions_sha256,
        model_sha256=model_sha256,
        release_manifest_sha256=release_manifest_sha256,
        state_multipliers_sha256=state_multipliers_sha256,
        state_multipliers=state_multipliers,
    )


def load_calculator_assets(paths: CalculatorPaths | None = None) -> CalculatorAssets:
    """Load hash-pinned serving assets, caching expensive canonical-table parsing."""

    resolved = paths or configured_paths()
    missing = [
        ("governed unified model artifact", resolved.model),
        ("canonical pricing evidence table", resolved.evidence),
        ("unified pricing disposition table", resolved.dispositions),
        ("tracked unified pricing release manifest", resolved.release),
        ("governed state multiplier table", resolved.state_multipliers),
    ]
    for label, path in missing:
        if not path.is_file():
            raise CalculatorSetupError(f"{label} is missing: {path}")

    model_sha256 = sha256_file(resolved.model)
    evidence_sha256 = sha256_file(resolved.evidence)
    dispositions_sha256 = sha256_file(resolved.dispositions)
    release_manifest_sha256 = sha256_file(resolved.release)
    state_multipliers_sha256 = sha256_file(resolved.state_multipliers)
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
    try:
        release_payload = json.loads(resolved.release.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CalculatorSetupError(
            f"unified pricing release manifest is unreadable: {exc}"
        ) from exc
    if not isinstance(release_payload, Mapping):
        raise CalculatorSetupError("unified pricing release manifest root must be an object")
    _validate_release_payload(
        release_payload,
        model_sha256=model_sha256,
        evidence_sha256=evidence_sha256,
        dispositions_sha256=dispositions_sha256,
        state_multipliers_sha256=state_multipliers_sha256,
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
        release_path=str(resolved.release.resolve()),
        state_multipliers_path=str(resolved.state_multipliers.resolve()),
        model_sha256=model_sha256,
        evidence_sha256=evidence_sha256,
        dispositions_sha256=dispositions_sha256,
        state_multipliers_sha256=state_multipliers_sha256,
        release_manifest_sha256=release_manifest_sha256,
        expected_admitted_count=expected_admitted_count,
    )


def _validate_public_bundle_manifest(
    payload: Mapping[str, object],
    *,
    bundle_sha256: str,
    state_multipliers_sha256: str,
) -> None:
    """Validate the public bundle against its compact deployment manifest."""

    if payload.get("schema_version") != PUBLIC_BUNDLE_MANIFEST_VERSION:
        raise CalculatorSetupError("the public bundle manifest is unsupported")
    publication = payload.get("publication")
    if not isinstance(publication, Mapping) or publication.get(
        "public_distribution_authorized"
    ) is not True:
        raise CalculatorSetupError(
            "the public bundle manifest lacks publication authorization"
        )
    bundle = payload.get("bundle")
    if not isinstance(bundle, Mapping):
        raise CalculatorSetupError("the public bundle manifest lacks bundle lineage")
    required_bundle = {
        "sha256": bundle_sha256,
        "schema_version": PUBLIC_BUNDLE_VERSION,
        "calculator_version": CALCULATOR_VERSION,
        "allowance_calculation_version": ALLOWANCE_CALCULATION_VERSION,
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
    required_state = {
        "version": STATE_MULTIPLIER_VERSION,
        "sha256": state_multipliers_sha256,
        "row_count": 50,
        "baseline_state": "FL",
        "applied_after_model_lookup": True,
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
    }
    if not isinstance(excluded, list) or not required_exclusions.issubset(
        {_text(value) for value in excluded}
    ):
        raise CalculatorSetupError(
            "the public bundle manifest does not prove private row artifacts are excluded"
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
    bundle_sha256: str,
    manifest_sha256: str,
    state_multipliers_sha256: str,
) -> CalculatorAssets:
    """Load only public derived lookup values and controlled serving choices."""

    try:
        payload = json.loads(Path(bundle_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CalculatorSetupError(f"public pricing bundle is unreadable: {exc}") from exc
    if not isinstance(payload, Mapping) or payload.get("schema_version") != PUBLIC_BUNDLE_VERSION:
        raise CalculatorSetupError("the public pricing bundle is unsupported")
    publication = payload.get("publication")
    if not isinstance(publication, Mapping) or publication.get(
        "public_distribution_authorized"
    ) is not True:
        raise CalculatorSetupError(
            "the public pricing bundle lacks publication authorization"
        )
    model_payload = payload.get("model")
    if not isinstance(model_payload, Mapping):
        raise CalculatorSetupError("the public pricing bundle lacks a governed model")
    _validate_model_payload(model_payload)
    raw_choices = payload.get("choices")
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
    source_identity = (
        choices["source_system"].fillna("").astype(str)
        + " "
        + choices["source_role"].fillna("").astype(str)
    )
    if source_identity.str.contains(_FORBIDDEN_SOURCE_PATTERN, na=False).any():
        raise CalculatorSetupError("synthetic choices are forbidden from the public bundle")
    lineage = payload.get("lineage")
    if not isinstance(lineage, Mapping):
        raise CalculatorSetupError("the public pricing bundle lacks source lineage")
    expected_choice_count = lineage.get("choice_count")
    if isinstance(expected_choice_count, bool) or not isinstance(
        expected_choice_count, int
    ) or expected_choice_count != len(choices):
        raise CalculatorSetupError("the public pricing bundle choice count is invalid")
    try:
        state_multipliers = load_state_multipliers(Path(state_multipliers_path))
    except (OSError, ValueError) as exc:
        raise CalculatorSetupError(
            f"governed state multiplier table is unreadable: {exc}"
        ) from exc
    if set(state_multipliers) != set(STATE_NAMES):
        raise CalculatorSetupError(
            "governed state multiplier table must contain exactly the 50 states"
        )
    return CalculatorAssets(
        adapter=UnifiedPricingServingAdapter(model_payload),
        model_payload=model_payload,
        choices=choices,
        paths=CalculatorPaths(
            model=Path(bundle_path),
            evidence=Path(bundle_path),
            dispositions=Path(bundle_path),
            release=Path(manifest_path),
            state_multipliers=Path(state_multipliers_path),
            expected_release_sha256=manifest_sha256,
        ),
        evidence_sha256=_text(lineage.get("canonical_evidence_sha256")),
        dispositions_sha256=_text(lineage.get("dispositions_sha256")),
        model_sha256=_text(lineage.get("model_sha256")),
        release_manifest_sha256=_text(lineage.get("release_manifest_sha256")),
        state_multipliers_sha256=state_multipliers_sha256,
        state_multipliers=state_multipliers,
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
    ):
        if not path.is_file():
            raise CalculatorSetupError(f"{label} is missing: {path}")
    bundle_sha256 = sha256_file(resolved.bundle)
    manifest_sha256 = sha256_file(resolved.manifest)
    state_multipliers_sha256 = sha256_file(resolved.state_multipliers)
    expected_manifest_hash = _text(resolved.expected_manifest_sha256).casefold()
    uses_default_manifest = (
        resolved.manifest.resolve() == DEFAULT_PUBLIC_BUNDLE_MANIFEST_PATH.resolve()
    )
    if not uses_default_manifest and not expected_manifest_hash:
        raise CalculatorSetupError(
            "an overridden public bundle manifest requires an independent expected "
            f"SHA-256 in {PUBLIC_BUNDLE_MANIFEST_SHA256_ENV}"
        )
    if expected_manifest_hash:
        if not re.fullmatch(r"[0-9a-f]{64}", expected_manifest_hash):
            raise CalculatorSetupError("the expected public manifest SHA-256 is invalid")
        if manifest_sha256 != expected_manifest_hash:
            raise CalculatorSetupError(
                "the public bundle manifest does not match its deployment trust anchor"
            )
    try:
        manifest_payload = json.loads(resolved.manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CalculatorSetupError(
            f"public bundle manifest is unreadable: {exc}"
        ) from exc
    if not isinstance(manifest_payload, Mapping):
        raise CalculatorSetupError("public bundle manifest root must be an object")
    _validate_public_bundle_manifest(
        manifest_payload,
        bundle_sha256=bundle_sha256,
        state_multipliers_sha256=state_multipliers_sha256,
    )
    return _load_public_calculator_assets_cached(
        bundle_path=str(resolved.bundle.resolve()),
        manifest_path=str(resolved.manifest.resolve()),
        state_multipliers_path=str(resolved.state_multipliers.resolve()),
        bundle_sha256=bundle_sha256,
        manifest_sha256=manifest_sha256,
        state_multipliers_sha256=state_multipliers_sha256,
    )


def load_serving_assets() -> CalculatorAssets:
    """Prefer the public deployment bundle; retain private local validation."""

    private_override_requested = any(
        os.environ.get(name)
        for name in (
            MODEL_PATH_ENV,
            EVIDENCE_PATH_ENV,
            DISPOSITIONS_PATH_ENV,
            RELEASE_PATH_ENV,
        )
    )
    if private_override_requested:
        return load_calculator_assets(configured_paths())
    public_paths = configured_public_paths()
    public_override_requested = any(
        os.environ.get(name)
        for name in (PUBLIC_BUNDLE_PATH_ENV, PUBLIC_BUNDLE_MANIFEST_PATH_ENV)
    )
    bundle_exists = public_paths.bundle.is_file()
    manifest_exists = public_paths.manifest.is_file()
    if public_override_requested or bundle_exists or manifest_exists:
        if not bundle_exists or not manifest_exists:
            raise CalculatorSetupError(
                "the public deployment bundle and manifest must be present together"
            )
        return load_public_calculator_assets(public_paths)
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
) -> UnifiedPricingResponse:
    """Estimate one governed choice; adapter abstentions pass through unchanged."""

    return assets.adapter.estimate(request_from_choice(row, quantity=quantity))


def _human(value: object) -> str:
    text = _text(value).replace("_", " ").strip()
    return text.title() if text else "Unspecified"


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
) -> AllowanceAmounts:
    """Apply the governed state benchmark, then the versioned contingency."""

    if (
        response.status != "estimated"
        or response.unit_estimate is None
        or response.extended_estimate is None
        or response.currency != "USD"
    ):
        raise ValueError("allowance amounts require an estimated USD response")
    base_unit_price = Decimal(str(response.unit_estimate)).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    base_extended_price = Decimal(str(response.extended_estimate)).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    multiplier = Decimal(str(state_multiplier.multiplier))
    unit_price = (Decimal(str(response.unit_estimate)) * multiplier).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    extended_price = (
        Decimal(str(response.extended_estimate)) * multiplier
    ).quantize(_CENT, rounding=ROUND_HALF_UP)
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
    )


def calculation_signature(
    assets: CalculatorAssets,
    row: pd.Series,
    *,
    quantity: float,
    state_multiplier: StateMultiplierRecord,
) -> str:
    """Bind a visible result to all inputs and governed artifact identities."""

    payload = {
        "controlled_scope_key": _text(row.get("controlled_scope_key")),
        "normalized_unit": _text(row.get("normalized_unit")),
        "quantity": str(Decimal(str(quantity)).normalize()),
        "state_code": state_multiplier.state,
        "state_multiplier": str(state_multiplier.multiplier),
        "state_multiplier_version": state_multiplier.version,
        "state_multipliers_sha256": assets.state_multipliers_sha256,
        "model_sha256": assets.model_sha256,
        "evidence_sha256": assets.evidence_sha256,
        "release_manifest_sha256": assets.release_manifest_sha256,
        "allowance_calculation_version": ALLOWANCE_CALCULATION_VERSION,
        "contingency_rate": str(CONTINGENCY_RATE),
    }
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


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


def _render_result(
    assets: CalculatorAssets,
    response: UnifiedPricingResponse,
    amounts: AllowanceAmounts | None,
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
        return

    unit_label = _priced_unit_label(response.value_unit)
    metrics = st.columns(4)
    metrics[0].metric(f"Unit price / {unit_label}", _money(float(amounts.unit_price), "USD"))
    metrics[1].metric("Extended price", _money(float(amounts.extended_price), "USD"))
    metrics[2].metric(
        f"Contingency ({amounts.contingency_rate:.0%})",
        _money(float(amounts.contingency), "USD"),
    )
    metrics[3].metric("Final allowance", _money(float(amounts.final_allowance), "USD"))

    source_names = [
        _source_display_name(source) for source in response.evidence_sources_used
    ]
    state_record = assets.state_multipliers[amounts.state_code]
    source_names.append("Cost To Renovate state-index prior")
    st.markdown(
        "**Evidence sources actually used:** "
        + (", ".join(source_names) if source_names else "Unavailable")
    )
    st.markdown(f"**Matching hierarchy:** {_human(response.fallback_level)}")
    st.markdown(
        "**Artifact version:** "
        + _text(response.lineage.get("model_version"))
    )
    st.markdown(f"**Fallback:** {_fallback_display(assets, response)}")
    state_name = STATE_NAMES[amounts.state_code]
    st.markdown(
        "**State benchmark adjustment:** "
        f"{state_name} ({amounts.state_code}) × {amounts.state_multiplier:.4f}"
    )
    st.caption(
        "The state factor is a provisional benchmark applied after the base-price "
        "lookup. It is not a learned local-market effect or observed contractor outcome."
    )

    with st.expander("Optional lineage"):
        st.json(
            {
                **dict(response.lineage),
                "support_count": response.support_count,
                "source_count": response.source_count,
                "allowance_calculation_version": amounts.calculation_version,
                "contingency_rate": str(amounts.contingency_rate),
                "geographic_adjustment_applied": True,
                "geographic_adjustment_level": "state",
                "state_code": amounts.state_code,
                "state_name": STATE_NAMES[amounts.state_code],
                "state_multiplier": str(amounts.state_multiplier),
                "state_multiplier_version": amounts.state_multiplier_version,
                "state_multiplier_validation_status": (
                    amounts.state_validation_status
                ),
                "state_multiplier_source": state_record.source,
                "state_multiplier_source_url": state_record.source_url,
                "state_multiplier_source_year": state_record.source_year,
                "state_multiplier_sha256": assets.state_multipliers_sha256,
                "base_unit_price_before_state_adjustment": str(
                    amounts.base_unit_price
                ),
                "base_extended_price_before_state_adjustment": str(
                    amounts.base_extended_price
                ),
                "model_sha256": assets.model_sha256,
                "canonical_evidence_sha256": assets.evidence_sha256,
                "release_manifest_sha256": assets.release_manifest_sha256,
            }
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
            f"{PUBLIC_BUNDLE_PATH_ENV}={DEFAULT_PUBLIC_BUNDLE_PATH}\n"
            f"{PUBLIC_BUNDLE_MANIFEST_PATH_ENV}={DEFAULT_PUBLIC_BUNDLE_MANIFEST_PATH}\n"
            f"{STATE_MULTIPLIERS_PATH_ENV}={DEFAULT_STATE_MULTIPLIERS_PATH}\n\n"
            "Private local verification may instead provide the governed model, "
            "evidence, dispositions, and release manifest."
        )


def main() -> None:
    st.set_page_config(page_title="RealBooks unified pricing", page_icon="↗", layout="centered")
    st.title("Rehab allowance calculator")
    st.caption(
        "Choose a controlled scope and state, enter quantity and unit, then calculate."
    )

    try:
        assets = load_serving_assets()
    except CalculatorSetupError as exc:
        _show_setup_abstention(exc)
        return

    choices = assets.choices
    scope_table = choices.loc[
        :, ["controlled_scope_key", "controlled_scope_label"]
    ].drop_duplicates()
    scope_labels = dict(
        zip(
            scope_table["controlled_scope_key"],
            scope_table["controlled_scope_label"],
            strict=True,
        )
    )
    scope_keys = scope_table.sort_values(
        "controlled_scope_label", kind="mergesort"
    )["controlled_scope_key"].tolist()
    controlled_scope_key = st.selectbox(
        "1. Controlled scope",
        scope_keys,
        format_func=lambda key: scope_labels[key],
    )
    filtered = choices.loc[
        choices["controlled_scope_key"].eq(controlled_scope_key)
    ].copy()

    state_codes = sorted(
        assets.state_multipliers,
        key=lambda code: STATE_NAMES[code],
    )
    state_code = st.selectbox(
        "2. State",
        state_codes,
        index=state_codes.index("FL"),
        format_func=lambda code: f"{STATE_NAMES[code]} ({code})",
    )
    selected_state_multiplier = assets.state_multipliers[state_code]

    quantity_column, unit_column = st.columns(2)
    quantity = quantity_column.number_input(
        "3. Quantity",
        min_value=0.01,
        value=1.0,
        step=1.0,
    )
    unit_values = sorted(filtered["normalized_unit"].dropna().unique().tolist())
    unit = unit_column.selectbox("Unit", unit_values, format_func=_human)
    filtered = filtered.loc[filtered["normalized_unit"].eq(unit)].copy()
    if len(filtered) != 1:
        st.warning(
            "Estimator abstained: the controlled scope and unit do not resolve "
            "to exactly one governed request."
        )
        st.session_state.pop(_RESULT_STATE_KEY, None)
        return

    selected = filtered.iloc[0]
    signature = calculation_signature(
        assets,
        selected,
        quantity=float(quantity),
        state_multiplier=selected_state_multiplier,
    )
    calculate = st.button("4. Calculate", type="primary", use_container_width=True)
    stored = st.session_state.get(_RESULT_STATE_KEY)
    if stored is not None and not isinstance(stored, Mapping):
        st.session_state.pop(_RESULT_STATE_KEY, None)
        stored = None

    if calculate:
        response = estimate_choice(assets, selected, quantity=float(quantity))
        amounts = (
            calculate_allowance(response, selected_state_multiplier)
            if response.status == "estimated"
            else None
        )
        stored = {
            "signature": signature,
            "response": response,
            "amounts": amounts,
        }
        st.session_state[_RESULT_STATE_KEY] = stored
    elif isinstance(stored, Mapping) and stored.get("signature") != signature:
        st.session_state.pop(_RESULT_STATE_KEY, None)
        st.warning(
            "Inputs changed. The previous result is stale and has been hidden. "
            "Select Calculate to refresh it."
        )
        return

    if not isinstance(stored, Mapping):
        st.caption(
            "Changing the scope, state, quantity, or unit invalidates any previous result."
        )
        return

    st.subheader("5. Allowance")
    _render_result(assets, stored["response"], stored.get("amounts"))


if __name__ == "__main__":
    main()
