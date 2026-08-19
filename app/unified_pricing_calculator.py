"""Governed calculator for the unified, source-aware pricing estimator.

This calculator serves only the canonical unit-cost and source-basis job-cost
heads.  It requires both the versioned unified model artifact and the exact
canonical evidence table fingerprinted by that artifact.  Missing, stale, or
unsupported inputs cause an explicit abstention; there is no legacy,
synthetic, or geographic fallback.

Run: ``streamlit run app/unified_pricing_calculator.py``
"""

from __future__ import annotations

from dataclasses import dataclass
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
from realbooks_cost_model.training.unified_pricing import (  # noqa: E402
    MODEL_ARTIFACT_VERSION,
)


MODEL_PATH_ENV = "REALBOOKS_UNIFIED_PRICING_MODEL"
EVIDENCE_PATH_ENV = "REALBOOKS_CANONICAL_PRICING_EVIDENCE"
DISPOSITIONS_PATH_ENV = "REALBOOKS_UNIFIED_PRICING_DISPOSITIONS"
RELEASE_PATH_ENV = "REALBOOKS_UNIFIED_PRICING_RELEASE"
RELEASE_SHA256_ENV = "REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256"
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
RELEASE_MANIFEST_VERSION = "unified-pricing-release-manifest.v1"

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
    expected_release_sha256 = values.get(RELEASE_SHA256_ENV)
    return CalculatorPaths(
        model=model,
        evidence=evidence,
        dispositions=dispositions,
        release=release,
        expected_release_sha256=expected_release_sha256,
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


def _choice_label(row: pd.Series) -> str:
    name = _text(row.get("description_normalized")) or _text(row.get("scope_id"))
    category = _text(row.get("category_normalized"))
    namespace = _text(row.get("scope_namespace"))
    version = _text(row.get("scope_catalog_version"))
    identity = ":".join(value for value in (namespace, version) if value)
    details = " · ".join(value for value in (category, identity) if value)
    return f"{name} — {details}" if details else name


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

    choices["scope_label"] = choices.apply(_choice_label, axis=1)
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
        "scope_label",
    ]
    choices = choices.loc[:, feature_columns].drop_duplicates()
    return choices.sort_values(
        [
            "compatibility_partition",
            "scope_label",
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
    model_sha256: str,
    evidence_sha256: str,
    dispositions_sha256: str,
    release_manifest_sha256: str,
    expected_admitted_count: int,
) -> CalculatorAssets:
    """Load expensive table state once for an exact content-hash tuple."""

    resolved = CalculatorPaths(
        model=Path(model_path),
        evidence=Path(evidence_path),
        dispositions=Path(dispositions_path),
        release=Path(release_path),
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
    return CalculatorAssets(
        adapter=adapter,
        model_payload=payload,
        choices=choices,
        paths=resolved,
        evidence_sha256=evidence_sha256,
        dispositions_sha256=dispositions_sha256,
        model_sha256=model_sha256,
        release_manifest_sha256=release_manifest_sha256,
    )


def load_calculator_assets(paths: CalculatorPaths | None = None) -> CalculatorAssets:
    """Load hash-pinned serving assets, caching expensive canonical-table parsing."""

    resolved = paths or configured_paths()
    missing = [
        ("governed unified model artifact", resolved.model),
        ("canonical pricing evidence table", resolved.evidence),
        ("unified pricing disposition table", resolved.dispositions),
        ("tracked unified pricing release manifest", resolved.release),
    ]
    for label, path in missing:
        if not path.is_file():
            raise CalculatorSetupError(f"{label} is missing: {path}")

    model_sha256 = sha256_file(resolved.model)
    evidence_sha256 = sha256_file(resolved.evidence)
    dispositions_sha256 = sha256_file(resolved.dispositions)
    release_manifest_sha256 = sha256_file(resolved.release)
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
        model_sha256=model_sha256,
        evidence_sha256=evidence_sha256,
        dispositions_sha256=dispositions_sha256,
        release_manifest_sha256=release_manifest_sha256,
        expected_admitted_count=expected_admitted_count,
    )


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


def _show_setup_abstention(error: CalculatorSetupError, paths: CalculatorPaths) -> None:
    st.error("Estimator abstained: governed serving inputs are not ready.")
    st.write(str(error))
    st.caption(
        "This calculator never falls back to the legacy estimator, stale catalog "
        "prices, synthetic data, or an unverified evidence table."
    )
    with st.expander("Expected local artifacts"):
        st.code(
            f"{MODEL_PATH_ENV}={paths.model}\n"
            f"{EVIDENCE_PATH_ENV}={paths.evidence}\n"
            f"{DISPOSITIONS_PATH_ENV}={paths.dispositions}\n"
            f"{RELEASE_PATH_ENV}={paths.release}\n"
            f"{RELEASE_SHA256_ENV}=<required when release path is overridden>"
        )


def main() -> None:
    st.set_page_config(page_title="RealBooks unified pricing", page_icon="↗", layout="centered")
    st.title("Unified rehab pricing")
    st.caption(
        "One governed estimator across compatible source evidence. Unit and job "
        "partitions stay separate, and no geographic adjustment is applied."
    )

    paths = configured_paths()
    try:
        assets = load_calculator_assets(paths)
    except CalculatorSetupError as exc:
        _show_setup_abstention(exc, paths)
        return

    choices = assets.choices
    partition_values = sorted(choices["compatibility_partition"].unique().tolist())
    partition = st.selectbox(
        "Price target",
        partition_values,
        format_func=lambda value: SERVABLE_PARTITIONS.get(value, _human(value)),
    )
    filtered = choices.loc[choices["compatibility_partition"].eq(partition)].copy()

    scope_values = sorted(filtered["scope_label"].unique().tolist())
    scope_label = st.selectbox("Scope", scope_values)
    filtered = filtered.loc[filtered["scope_label"].eq(scope_label)].copy()

    action_values = sorted(filtered["work_action"].dropna().unique().tolist())
    action = st.selectbox("Work action", action_values, format_func=_human)
    filtered = filtered.loc[filtered["work_action"].eq(action)].copy()

    unit_values = sorted(filtered["normalized_unit"].dropna().unique().tolist())
    unit = st.selectbox("Unit", unit_values, format_func=_human)
    filtered = filtered.loc[filtered["normalized_unit"].eq(unit)].copy()

    tier_values = sorted(filtered["finish_tier"].fillna("").unique().tolist())
    tier = st.selectbox("Finish tier", tier_values, format_func=_human)
    filtered = filtered.loc[filtered["finish_tier"].fillna("").eq(tier)].copy()

    material_values = sorted(filtered["material_class"].fillna("").unique().tolist())
    material = st.selectbox("Material / assembly", material_values, format_func=_human)
    filtered = filtered.loc[
        filtered["material_class"].fillna("").eq(material)
    ].copy()

    if not filtered.empty:
        selected_role = _text(filtered.iloc[0]["source_role"])
        head_status = assets.model_payload.get("head_status", {})
        raw_status = (
            head_status.get(partition, {})
            if isinstance(head_status, Mapping)
            else {}
        )
        status = (
            _text(raw_status.get("status"))
            if isinstance(raw_status, Mapping)
            else ""
        )
        st.caption(
            f"Evidence role: {_human(selected_role)} · model head: "
            f"{_human(status or 'trained')}"
        )
        if selected_role.casefold() == "static_catalog_prior":
            st.warning(
                "This selection is a CPI-adjusted Faster Freedom planning prior. "
                "It is not observed-outcome evaluation truth."
            )

    quantity = st.number_input(
        f"Quantity ({_human(unit)})",
        min_value=0.01,
        value=1.0,
        step=1.0,
    )
    st.info(
        "Geographic calibration is intentionally disabled: this request contains "
        "no ZIP, county, state, metro, or region multiplier."
    )

    if not st.button("Calculate governed estimate", type="primary"):
        return
    if filtered.empty:
        st.warning("Estimator abstained: the selected governed combination is unavailable.")
        return

    response = estimate_choice(assets, filtered.iloc[0], quantity=float(quantity))
    if response.status != "estimated":
        st.warning(
            "Estimator abstained: "
            + (_human(response.abstention_reason) if response.abstention_reason else "unsupported request")
        )
    else:
        left, right = st.columns(2)
        left.metric(
            f"Per {_priced_unit_label(response.value_unit)}",
            _money(response.unit_estimate, response.currency),
        )
        right.metric(
            f"Extended × {response.quantity:g}",
            _money(response.extended_estimate, response.currency),
        )
        st.success(
            f"Fallback: {_human(response.fallback_level)} · "
            f"support rows: {response.support_count} · sources: {response.source_count}"
        )

    with st.expander("Governance and lineage", expanded=response.status != "estimated"):
        st.json(dict(response.lineage))
        st.caption(
            f"Model SHA-256: {assets.model_sha256} · evidence SHA-256: "
            f"{assets.evidence_sha256} · release SHA-256: "
            f"{assets.release_manifest_sha256}"
        )


if __name__ == "__main__":
    main()
