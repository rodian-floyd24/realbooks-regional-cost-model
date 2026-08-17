"""Scope-aligned geography priors and descriptive evidence products.

The Faster Freedom catalog starts from a Florida/Sarasota policy anchor.
Public state cost indices and Florida metro wage indices provide static,
benchmark-only broad-geography factors. Historical RealBooks accounting rows
are aggregated through explicit proxy mappings and remain descriptive because
they predate the new ``scope_id`` contract. Synthetic rows use the exact new
scope schema but never count as observed outcomes or credibility support.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_GEOGRAPHY_PROFILES_PATH = (
    REPOSITORY_ROOT / "data/reference/scope_geography_profiles.csv"
)
DEFAULT_REALBOOKS_AGGREGATES_PATH = (
    REPOSITORY_ROOT
    / "outputs/canonical_expenses/faster_freedom_scope_realbooks_aggregates.csv"
)
DEFAULT_SYNTHETIC_SCOPE_PATH = (
    REPOSITORY_ROOT
    / "data/synthetic/faster_freedom_scope_synthetic_v1.csv.gz"
)
DEFAULT_SYNTHETIC_AGGREGATES_PATH = (
    REPOSITORY_ROOT
    / "data/synthetic/faster_freedom_scope_synthetic_v1_aggregates.csv"
)

GEOGRAPHY_PROFILE_VERSION = "scope-static-geography-prior.v2"
REALBOOKS_AGGREGATE_VERSION = "scope-realbooks-proxy-aggregate.v1"
SYNTHETIC_SCOPE_VERSION = "scope-aligned-synthetic.v1"
REFERENCE_STATE = "FL"

FLORIDA_METRO_ZIPS = {
    "North Port-Sarasota-Bradenton, FL": "34236",
    "Tampa-St. Petersburg-Clearwater, FL": "33602",
    "Orlando-Kissimmee-Sanford, FL": "32801",
    "Miami-Fort Lauderdale-West Palm Beach, FL": "33130",
    "Jacksonville, FL": "32202",
}

FINISH_FACTORS = {"basic": 0.85, "standard": 1.0, "premium": 1.25}
COMPLEXITY_FACTORS = {"simple": 0.90, "typical": 1.0, "complex": 1.20}


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _bool_value(value: object) -> bool:
    """Parse serialized booleans without treating non-empty strings as true."""

    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


def _int_value(value: object, *, default: int) -> int:
    """Parse an optional aggregate count while handling CSV nulls."""

    if value is None or pd.isna(value):
        return default
    return int(value)


def metro_profile_id(state: str, metro_area: str) -> str:
    """Return a stable broad-market identifier without ZIP-level pricing."""

    cleaned = re.sub(r",\s*[A-Z]{2}$", "", str(metro_area).strip())
    return f"metro:{state.upper()}:{_slug(cleaned)}"


class GeographyPriorProfile(BaseModel):
    """One static broad-geography benchmark profile."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    profile_version: str = GEOGRAPHY_PROFILE_VERSION
    profile_id: str
    profile_name: str
    geography_level: str
    state: str = Field(pattern=r"^[A-Z]{2}$")
    metro_area: str | None = None
    representative_zip: str | None = Field(default=None, pattern=r"^\d{5}$")
    state_benchmark_index: float = Field(gt=0, allow_inf_nan=False)
    reference_state: str = REFERENCE_STATE
    reference_state_index: float = Field(gt=0, allow_inf_nan=False)
    rebased_state_multiplier: float = Field(gt=0, allow_inf_nan=False)
    state_labor_index: float = Field(default=1.0, gt=0, allow_inf_nan=False)
    state_material_index: float = Field(default=1.0, gt=0, allow_inf_nan=False)
    metro_labor_index: float = Field(gt=0, allow_inf_nan=False)
    source_role: str
    source_name: str
    source_url: str
    source_vintage: str
    notes: str

    @model_validator(mode="after")
    def validate_profile(self) -> "GeographyPriorProfile":
        if self.geography_level not in {"state", "metro"}:
            raise ValueError("geography_level must be state or metro")
        if self.geography_level == "metro" and not self.metro_area:
            raise ValueError("metro profiles require metro_area")
        if self.source_role != "static_benchmark_geography_prior":
            raise ValueError("geography profiles must retain benchmark-prior role")
        return self


@dataclass(frozen=True)
class ScopeGeographyResolution:
    """Scope-specific static factor derived from one geography profile."""

    profile: GeographyPriorProfile
    labor_share_prior: float
    labor_factor: float
    multiplier: float


class ScopeEvidenceSummary(BaseModel):
    """Transport-safe descriptive aggregate attached to one scope result."""

    aggregate_version: str
    evidence_role: str
    scope_id: str
    geography_profile_id: str
    geography_label: str
    match_level: str
    amount_basis: str
    source_service_category: str | None = None
    source_sub_category: str | None = None
    row_count: int = Field(ge=0)
    total_amount: float = Field(ge=0)
    mean_amount: float | None = None
    median_amount: float | None = None
    p10_amount: float | None = None
    p90_amount: float | None = None
    property_count: int = Field(default=0, ge=0)
    zip_count: int = Field(default=0, ge=0)
    shared_scope_count: int = Field(default=1, ge=1)
    eligible_for_dynamic_weight: bool = False
    data_role_statement: str


def build_geography_profiles(
    state_priors: pd.DataFrame,
    wage_index: pd.DataFrame,
) -> pd.DataFrame:
    """Build state and Florida-metro profiles, rebased to the Florida anchor."""

    required_state = {
        "state",
        "multiplier",
        "state_labor_index",
        "state_material_index",
        "source",
        "source_url",
        "source_year",
        "notes",
    }
    required_wage = {
        "metro",
        "relative_labor_cost_index",
        "source_name",
        "source_url",
        "vintage",
    }
    if missing := required_state - set(state_priors.columns):
        raise ValueError(f"state priors missing columns: {sorted(missing)}")
    if missing := required_wage - set(wage_index.columns):
        raise ValueError(f"wage index missing columns: {sorted(missing)}")

    state = state_priors.copy()
    state["state"] = state["state"].astype(str).str.upper()
    for column in ("multiplier", "state_labor_index", "state_material_index"):
        state[column] = pd.to_numeric(state[column], errors="raise")
    reference_rows = state.loc[state["state"].eq(REFERENCE_STATE)]
    if len(reference_rows) != 1:
        raise ValueError("state priors require exactly one Florida reference row")
    reference_index = float(reference_rows.iloc[0]["multiplier"])

    rows: list[dict[str, Any]] = []
    for row in state.sort_values("state").to_dict(orient="records"):
        state_code = str(row["state"])
        state_index = float(row["multiplier"])
        rows.append(
            {
                "profile_version": GEOGRAPHY_PROFILE_VERSION,
                "profile_id": f"state:{state_code}",
                "profile_name": f"{state_code} statewide benchmark",
                "geography_level": "state",
                "state": state_code,
                "metro_area": None,
                "representative_zip": None,
                "state_benchmark_index": state_index,
                "reference_state": REFERENCE_STATE,
                "reference_state_index": reference_index,
                "rebased_state_multiplier": state_index,
                "state_labor_index": float(row["state_labor_index"]),
                "state_material_index": float(row["state_material_index"]),
                "metro_labor_index": 1.0,
                "source_role": "static_benchmark_geography_prior",
                "source_name": str(row["source"]),
                "source_url": str(row["source_url"]),
                "source_vintage": str(row["source_year"]),
                "notes": (
                    "Active official state benchmark rebased to the Florida "
                    "catalog anchor. "
                    + str(row["notes"])
                ),
            }
        )

    wage = wage_index.copy()
    wage["relative_labor_cost_index"] = pd.to_numeric(
        wage["relative_labor_cost_index"], errors="raise"
    )
    florida_row = reference_rows.iloc[0]
    for metro, group in wage.groupby("metro", sort=True):
        metro_name = str(metro)
        if metro_name not in FLORIDA_METRO_ZIPS:
            continue
        rows.append(
            {
                "profile_version": GEOGRAPHY_PROFILE_VERSION,
                "profile_id": metro_profile_id("FL", metro_name),
                "profile_name": metro_name,
                "geography_level": "metro",
                "state": "FL",
                "metro_area": metro_name,
                "representative_zip": FLORIDA_METRO_ZIPS[metro_name],
                "state_benchmark_index": reference_index,
                "reference_state": REFERENCE_STATE,
                "reference_state_index": reference_index,
                "rebased_state_multiplier": 1.0,
                "state_labor_index": float(florida_row["state_labor_index"]),
                "state_material_index": float(
                    florida_row["state_material_index"]
                ),
                "metro_labor_index": float(
                    group["relative_labor_cost_index"].median()
                ),
                "source_role": "static_benchmark_geography_prior",
                "source_name": (
                    f"{florida_row['source']}; "
                    f"{group.iloc[0]['source_name']}"
                ),
                "source_url": (
                    f"{florida_row['source_url']}; "
                    f"{group.iloc[0]['source_url']}"
                ),
                "source_vintage": str(group.iloc[0]["vintage"]),
                "notes": (
                    "Florida state factor remains 1.0 after rebasing. Metro "
                    "labor index is the median across tracked construction trades; "
                    "nearby ZIPs inside the market receive no separate adjustment."
                ),
            }
        )

    result = pd.DataFrame(rows)
    if result["profile_id"].duplicated().any():
        raise ValueError("geography profile IDs must be unique")
    if len(result.loc[result["geography_level"].eq("state")]) != len(state):
        raise ValueError("every state prior must produce one profile")
    return result


def load_geography_profiles(
    path: str | Path = DEFAULT_GEOGRAPHY_PROFILES_PATH,
) -> dict[str, GeographyPriorProfile]:
    """Load the checked-in broad-geography profile table."""

    frame = pd.read_csv(path, dtype={"state": "string", "representative_zip": "string"})
    profiles: dict[str, GeographyPriorProfile] = {}
    for raw in frame.to_dict(orient="records"):
        payload = {
            key: (None if pd.isna(value) else value)
            for key, value in raw.items()
        }
        profile = GeographyPriorProfile(**payload)
        if profile.profile_id in profiles:
            raise ValueError(f"duplicate geography profile: {profile.profile_id}")
        profiles[profile.profile_id] = profile
    return profiles


def resolve_scope_geography(
    scope_entry: Any,
    profile: GeographyPriorProfile,
) -> ScopeGeographyResolution:
    """Apply a benchmark state factor plus a damped broad-market labor factor."""

    raw_share = scope_entry.metadata.get("labor_share_prior", 0.50)
    labor_share = float(raw_share)
    if not 0 <= labor_share <= 1 or not math.isfinite(labor_share):
        raise ValueError("scope labor_share_prior must be in [0, 1]")
    material_share = 1.0 - labor_share
    state_factor = (
        labor_share * profile.state_labor_index
        + material_share * profile.state_material_index
    )
    labor_factor = 1.0 + labor_share * (profile.metro_labor_index - 1.0)
    multiplier = state_factor * labor_factor
    return ScopeGeographyResolution(
        profile=profile,
        labor_share_prior=labor_share,
        labor_factor=labor_factor,
        multiplier=multiplier,
    )


def build_realbooks_scope_aggregates(
    transactions: pd.DataFrame,
    catalog: Any,
) -> pd.DataFrame:
    """Aggregate historical accounting proxies for every catalog scope.

    These rows are descriptive. A transaction may support several scope proxy
    summaries because the old accounting taxonomy is broader than ``scope_id``.
    """

    required = {
        "amount",
        "service_category",
        "sub_category",
        "state",
        "metro_area",
        "zip_code",
        "property_id",
    }
    if missing := required - set(transactions.columns):
        raise ValueError(f"RealBooks transactions missing columns: {sorted(missing)}")
    frame = transactions.copy()
    frame["amount"] = pd.to_numeric(frame["amount"], errors="coerce")
    frame = frame.loc[frame["amount"].gt(0)].copy()
    if "source_type" in frame:
        frame = frame.loc[
            ~frame["source_type"].astype(str).str.lower().isin({"synthetic", "seed"})
        ].copy()

    proxy_keys = [
        (
            str(entry.metadata["realbooks_proxy_service_category"]),
            str(entry.metadata["realbooks_proxy_sub_category"]),
        )
        for entry in catalog.entries.values()
        if entry.active
    ]
    sharing = pd.Series(proxy_keys).value_counts().to_dict()
    rows: list[dict[str, Any]] = []
    for entry in catalog.entries.values():
        if not entry.active:
            continue
        service = str(entry.metadata["realbooks_proxy_service_category"])
        subcategory = str(entry.metadata["realbooks_proxy_sub_category"])
        selected = frame.loc[
            frame["service_category"].astype(str).eq(service)
            & frame["sub_category"].astype(str).eq(subcategory)
        ].copy()
        if selected.empty:
            raise ValueError(
                f"scope {entry.scope_id} proxy has no RealBooks rows: "
                f"{service}/{subcategory}"
            )

        groups: list[tuple[str, str, pd.DataFrame]] = [
            ("all:realbooks", "All available RealBooks history", selected)
        ]
        for state, group in selected.groupby("state", dropna=True):
            state_code = str(state).upper()
            groups.append((f"state:{state_code}", f"{state_code} history", group))
        for (state, metro), group in selected.groupby(
            ["state", "metro_area"], dropna=True
        ):
            profile_id = metro_profile_id(str(state), str(metro))
            groups.append((profile_id, str(metro), group))

        for profile_id, geography_label, group in groups:
            amount = pd.to_numeric(group["amount"], errors="raise")
            rows.append(
                {
                    "aggregate_version": REALBOOKS_AGGREGATE_VERSION,
                    "evidence_role": "descriptive_realbooks_proxy",
                    "scope_id": entry.scope_id,
                    "category": entry.category,
                    "scope_name": entry.scope_name,
                    "geography_profile_id": profile_id,
                    "geography_label": geography_label,
                    "match_level": str(
                        entry.metadata["realbooks_proxy_match_level"]
                    ),
                    "amount_basis": "historical_transaction_amount",
                    "source_service_category": service,
                    "source_sub_category": subcategory,
                    "row_count": int(len(group)),
                    "total_amount": float(amount.sum()),
                    "mean_amount": float(amount.mean()),
                    "median_amount": float(amount.median()),
                    "p10_amount": float(amount.quantile(0.10)),
                    "p90_amount": float(amount.quantile(0.90)),
                    "property_count": int(group["property_id"].nunique(dropna=True)),
                    "zip_count": int(group["zip_code"].nunique(dropna=True)),
                    "shared_scope_count": int(sharing[(service, subcategory)]),
                    "eligible_for_dynamic_weight": False,
                    "proxy_rationale": str(
                        entry.metadata["realbooks_proxy_rationale"]
                    ),
                    "data_role_statement": (
                        "Historical accounting proxy only. The source rows predate "
                        "scope_id and cannot earn direct scope credibility."
                    ),
                }
            )
    result = pd.DataFrame(rows)
    overall = result.loc[result["geography_profile_id"].eq("all:realbooks")]
    if len(overall) != len(catalog.entries):
        raise ValueError("every scope must have one overall RealBooks proxy aggregate")
    return result


def _sample_quantity(unit: str, basis_quantity: float, rng: np.random.Generator) -> float:
    if unit == "sqft":
        return float(rng.choice([100, 250, 500, 1_000, 1_500, 2_500]))
    if unit == "opening":
        return float(rng.integers(1, 13))
    if unit == "each":
        return float(rng.integers(1, 5))
    if unit == "cubic_yard":
        return float(rng.choice([10, 20, 30, 40]))
    return float(max(basis_quantity, rng.integers(1, 4)))


def build_scope_aligned_synthetic(
    catalog: Any,
    profiles: dict[str, GeographyPriorProfile],
    *,
    rows_per_scope_profile: int = 6,
    seed: int = 20260728,
) -> pd.DataFrame:
    """Generate K5-free synthetic rows using the exact scope-catalog contract."""

    if rows_per_scope_profile <= 0:
        raise ValueError("rows_per_scope_profile must be positive")
    rng = np.random.default_rng(seed)
    rows: list[dict[str, Any]] = []
    row_number = 1
    for entry in catalog.entries.values():
        if not entry.active:
            continue
        for profile in profiles.values():
            geography = resolve_scope_geography(entry, profile)
            for _ in range(rows_per_scope_profile):
                finish = str(rng.choice(list(FINISH_FACTORS)))
                complexity = str(rng.choice(list(COMPLEXITY_FACTORS)))
                quantity = _sample_quantity(entry.unit, entry.basis_quantity, rng)
                noise = float(
                    np.exp(np.clip(rng.normal(0.0, 0.18), -0.54, 0.54))
                )
                simulated_unit_cost = (
                    entry.static_unit_cost
                    * geography.multiplier
                    * FINISH_FACTORS[finish]
                    * COMPLEXITY_FACTORS[complexity]
                    * noise
                )
                simulated_total = float(
                    round(
                        simulated_unit_cost
                        * quantity
                        / entry.basis_quantity
                    )
                )
                labor_share = float(
                    np.clip(
                        rng.normal(geography.labor_share_prior, 0.05),
                        0.05,
                        0.95,
                    )
                )
                labor_total = round(simulated_total * labor_share, 2)
                material_total = round(simulated_total - labor_total, 2)
                rows.append(
                    {
                        "synthetic_scope_row_id": f"SYNSCOPE-{row_number:08d}",
                        "scope_id": entry.scope_id,
                        "catalog_version": catalog.version,
                        "category": entry.category,
                        "scope_name": entry.scope_name,
                        "component": entry.component,
                        "operation": entry.operation,
                        "work_action": entry.work_action,
                        "labor_trade": entry.labor_trade,
                        "material_class": entry.material_class,
                        "physical_scope": entry.physical_scope,
                        "finish_quality_tier": finish,
                        "property_complexity": complexity,
                        "quantity": quantity,
                        "unit": entry.unit,
                        "basis_quantity": entry.basis_quantity,
                        "base_static_unit_cost": entry.static_unit_cost,
                        "geography_profile_id": profile.profile_id,
                        "geography_level": profile.geography_level,
                        "state": profile.state,
                        "metro_area": profile.metro_area,
                        "representative_zip": profile.representative_zip,
                        "rebased_state_multiplier": profile.rebased_state_multiplier,
                        "metro_labor_index": profile.metro_labor_index,
                        "labor_share_prior": geography.labor_share_prior,
                        "static_geography_multiplier": geography.multiplier,
                        "static_geographic_unit_cost": (
                            entry.static_unit_cost * geography.multiplier
                        ),
                        "simulated_unit_cost": round(simulated_unit_cost, 2),
                        "simulated_total": simulated_total,
                        "labor_total": labor_total,
                        "material_total": material_total,
                        "synthetic": True,
                        "observed_transaction": False,
                        "eligible_as_training_observation": False,
                        "eligible_for_production_training": False,
                        "eligible_for_dynamic_weight": False,
                        "eligible_for_prospective_gate": False,
                        "model_role": "synthetic_scope_scenario_prior",
                        "source_type": "synthetic",
                        "source_role": "synthetic_scenario_prior",
                        "verification_status": "simulated_not_verified",
                        "synthetic_generator_version": SYNTHETIC_SCOPE_VERSION,
                        "synthetic_generation_method": (
                            "catalog_geography_rule_constrained"
                        ),
                        "synthetic_seed": seed,
                        "source_prior_ids": (
                            f"{entry.source_snapshot_sha256[:16]};"
                            f"{profile.profile_id};"
                            f"{GEOGRAPHY_PROFILE_VERSION}"
                        ),
                    }
                )
                row_number += 1
    result = pd.DataFrame(rows)
    expected = len(catalog.entries) * len(profiles) * rows_per_scope_profile
    if len(result) != expected:
        raise ValueError("scope-aligned synthetic row count is incomplete")
    if result["eligible_for_dynamic_weight"].map(_bool_value).any():
        raise ValueError("synthetic rows cannot earn dynamic credibility")
    return result


def build_synthetic_scope_aggregates(frame: pd.DataFrame) -> pd.DataFrame:
    """Summarize scope-aligned synthetic scenarios for display only."""

    required = {
        "scope_id",
        "category",
        "scope_name",
        "geography_profile_id",
        "simulated_total",
        "simulated_unit_cost",
        "synthetic",
        "eligible_for_dynamic_weight",
    }
    if missing := required - set(frame.columns):
        raise ValueError(f"synthetic scope rows missing columns: {sorted(missing)}")
    if not frame["synthetic"].map(_bool_value).all():
        raise ValueError("scope synthetic aggregate input must be entirely synthetic")
    if frame["eligible_for_dynamic_weight"].map(_bool_value).any():
        raise ValueError("synthetic rows cannot be dynamic evidence")

    def summarize(group: pd.DataFrame) -> pd.Series:
        total = pd.to_numeric(group["simulated_total"], errors="raise")
        amount = pd.to_numeric(group["simulated_unit_cost"], errors="raise")
        return pd.Series(
            {
                "row_count": int(len(group)),
                "total_amount": float(total.sum()),
                "mean_amount": float(amount.mean()),
                "median_amount": float(amount.median()),
                "p10_amount": float(amount.quantile(0.10)),
                "p90_amount": float(amount.quantile(0.90)),
            }
        )

    grouped = (
        frame.groupby(
            [
                "scope_id",
                "category",
                "scope_name",
                "geography_profile_id",
            ],
            dropna=False,
            sort=True,
        )
        .apply(summarize, include_groups=False)
        .reset_index()
    )
    grouped.insert(0, "aggregate_version", SYNTHETIC_SCOPE_VERSION)
    grouped.insert(1, "evidence_role", "synthetic_scope_scenario")
    grouped["geography_label"] = grouped["geography_profile_id"]
    grouped["match_level"] = "exact_synthetic_scope_schema"
    grouped["amount_basis"] = "normalized_unit_cost_per_catalog_basis"
    grouped["source_service_category"] = None
    grouped["source_sub_category"] = None
    grouped["property_count"] = 0
    grouped["zip_count"] = 0
    grouped["shared_scope_count"] = 1
    grouped["eligible_for_dynamic_weight"] = False
    grouped["data_role_statement"] = (
        "Synthetic scenario rows match the scope schema but are not observed "
        "RealBooks outcomes and receive zero dynamic credibility."
    )
    return grouped


def load_scope_aggregate_frame(path: str | Path) -> pd.DataFrame:
    """Load an aggregate file or return an empty frame when optional locally."""

    source = Path(path)
    if not source.exists():
        return pd.DataFrame()
    return pd.read_csv(source)


def select_scope_evidence(
    frame: pd.DataFrame | None,
    *,
    scope_id: str,
    geography_profile_id: str,
    fallback_profile_id: str | None = None,
) -> ScopeEvidenceSummary | None:
    """Select exact broad geography evidence, optionally falling back to overall."""

    if frame is None or frame.empty:
        return None
    rows = frame.loc[
        frame["scope_id"].astype(str).eq(scope_id)
        & frame["geography_profile_id"].astype(str).eq(geography_profile_id)
    ]
    if rows.empty and fallback_profile_id:
        rows = frame.loc[
            frame["scope_id"].astype(str).eq(scope_id)
            & frame["geography_profile_id"].astype(str).eq(fallback_profile_id)
        ]
    if rows.empty:
        return None
    row = rows.iloc[0]
    payload = {
        "aggregate_version": str(row["aggregate_version"]),
        "evidence_role": str(row["evidence_role"]),
        "scope_id": str(row["scope_id"]),
        "geography_profile_id": str(row["geography_profile_id"]),
        "geography_label": str(row["geography_label"]),
        "match_level": str(row["match_level"]),
        "amount_basis": str(row["amount_basis"]),
        "source_service_category": (
            None if pd.isna(row.get("source_service_category")) else str(
                row.get("source_service_category")
            )
        ),
        "source_sub_category": (
            None if pd.isna(row.get("source_sub_category")) else str(
                row.get("source_sub_category")
            )
        ),
        "row_count": int(row["row_count"]),
        "total_amount": float(row["total_amount"]),
        "mean_amount": None if pd.isna(row["mean_amount"]) else float(row["mean_amount"]),
        "median_amount": (
            None if pd.isna(row["median_amount"]) else float(row["median_amount"])
        ),
        "p10_amount": None if pd.isna(row["p10_amount"]) else float(row["p10_amount"]),
        "p90_amount": None if pd.isna(row["p90_amount"]) else float(row["p90_amount"]),
        "property_count": _int_value(row.get("property_count"), default=0),
        "zip_count": _int_value(row.get("zip_count"), default=0),
        "shared_scope_count": _int_value(
            row.get("shared_scope_count"),
            default=1,
        ),
        "eligible_for_dynamic_weight": _bool_value(
            row["eligible_for_dynamic_weight"]
        ),
        "data_role_statement": str(row["data_role_statement"]),
    }
    return ScopeEvidenceSummary(**payload)
