"""Governed empirical synthetic data for model-development experiments.

This module fits a deliberately small, interpretable statistical simulator to
the canonical positive-billing-event table.  It is not a production estimator
and it does not create new evidence.  Generated rows are:

* sampled from a Dirichlet-smoothed category/subcategory distribution;
* priced with a partially pooled, asymmetric Student-t model in log-cost space;
* assigned opaque synthetic property and project identifiers;
* assigned geography independently of cost, preserving the production
  geographic weight of zero; and
* labeled as synthetic, non-observed, and ineligible for production training or
  prospective review gates.

The simulator intentionally omits quantity, repair-versus-replacement, and
finish effects because the current canonical data cannot identify those
effects.  Those columns remain present as explicit unknowns so downstream
pipelines can be prepared without learning invented relationships.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import t as student_t

GENERATOR_VERSION = "hierarchical-robust-empirical.v1"
GENERATION_METHOD = "dirichlet_partial_pool_asymmetric_student_t"
DEFAULT_SEED = 20260727
DEFAULT_ROWS = 100_000
MISSING_SUBCATEGORY = "unspecified"

REQUIRED_SOURCE_COLUMNS = {
    "service_category",
    "sub_category",
    "realized_cost",
    "zip_code",
    "canonical_event_date",
}

OUTPUT_COLUMNS = [
    "synthetic_transaction_id",
    "synthetic_property_id",
    "synthetic_project_id",
    "transaction_date",
    "time_block",
    "service_category",
    "sub_category",
    "zip_code",
    "county",
    "metro_area",
    "amount",
    "realized_cost",
    "log_realized_cost",
    "estimate_grain",
    "quantity",
    "quantity_unit",
    "work_action",
    "finish_quality",
    "scope_field_status",
    "source_scope_support",
    "scope_pooling_weight",
    "scope_location_log",
    "scope_lower_scale_log",
    "scope_upper_scale_log",
    "geography_cost_effect",
    "research_split",
    "source_type",
    "cost_role",
    "synthetic",
    "observed_transaction",
    "eligible_as_training_observation",
    "eligible_for_production_training",
    "eligible_for_prospective_gate",
    "model_role",
    "training_role",
    "verification_status",
    "synthetic_generator_version",
    "synthetic_generation_method",
    "synthetic_seed",
    "source_snapshot_sha256",
]


@dataclass(frozen=True)
class EmpiricalGeneratorConfig:
    """Configuration for the empirical synthetic simulator.

    The pooling constants behave like prior sample sizes.  A scope cell with
    ``n`` rows receives weight ``n / (n + pooling_strength)`` on its own robust
    estimate and the remaining weight on its parent estimate.
    """

    n_rows: int = DEFAULT_ROWS
    seed: int = DEFAULT_SEED
    category_pooling_strength: float = 10.0
    subcategory_pooling_strength: float = 20.0
    dirichlet_alpha: float = 0.5
    student_t_df: float = 5.0
    minimum_log_scale: float = 0.08
    maximum_log_scale: float = 2.00
    tail_clip: float = 5.0
    target_rows_per_property: int = 40
    target_rows_per_project: int = 8

    def validate(self) -> None:
        """Raise when a configuration cannot define a valid simulation."""
        if self.n_rows <= 0:
            raise ValueError("n_rows must be positive")
        if self.category_pooling_strength <= 0:
            raise ValueError("category_pooling_strength must be positive")
        if self.subcategory_pooling_strength <= 0:
            raise ValueError("subcategory_pooling_strength must be positive")
        if self.dirichlet_alpha <= 0:
            raise ValueError("dirichlet_alpha must be positive")
        if self.student_t_df <= 2:
            raise ValueError("student_t_df must exceed 2")
        if not 0 < self.minimum_log_scale <= self.maximum_log_scale:
            raise ValueError("log-scale bounds are invalid")
        if self.tail_clip <= 0:
            raise ValueError("tail_clip must be positive")
        if self.target_rows_per_property <= 0:
            raise ValueError("target_rows_per_property must be positive")
        if self.target_rows_per_project <= 0:
            raise ValueError("target_rows_per_project must be positive")


@dataclass(frozen=True)
class EmpiricalFit:
    """Sufficient statistics used by the empirical simulator."""

    source: pd.DataFrame
    scope_parameters: pd.DataFrame
    scope_probabilities: np.ndarray
    geography: pd.DataFrame
    geography_probabilities: np.ndarray
    time_blocks: tuple[str, ...]
    time_probabilities: np.ndarray
    global_log_lower_bound: float
    global_log_upper_bound: float
    source_snapshot_sha256: str
    source_row_count: int
    positive_source_row_count: int
    source_property_count: int


def sha256_file(path: str | Path) -> str:
    """Return the SHA-256 digest of ``path`` without loading it all at once."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_canonical_source(path: str | Path) -> pd.DataFrame:
    """Load the canonical source while preserving ZIP codes as strings."""
    return pd.read_csv(
        path,
        dtype={
            "zip_code": "string",
            "service_category": "string",
            "sub_category": "string",
            "property_id": "string",
            "vendor_id": "string",
            "canonical_transaction_id": "string",
            "observation_id": "string",
        },
    )


def fit_empirical_distribution(
    source: pd.DataFrame,
    *,
    source_snapshot_sha256: str,
    config: EmpiricalGeneratorConfig | None = None,
) -> EmpiricalFit:
    """Fit robust hierarchical sufficient statistics to canonical rows.

    No identifier, free-text note, vendor, or individual source row is retained
    in the returned parameter table.  Cost parameters are computed only at the
    global, service-category, and category/subcategory levels.
    """
    cfg = config or EmpiricalGeneratorConfig()
    cfg.validate()
    clean = _prepare_source(source)

    global_stats = _robust_log_stats(clean["log_cost"], cfg)
    category_stats: dict[str, dict[str, float]] = {}
    for category, group in clean.groupby("service_category", sort=True):
        raw = _robust_log_stats(group["log_cost"], cfg)
        weight = _pooling_weight(len(group), cfg.category_pooling_strength)
        category_stats[str(category)] = {
            "location": _blend(raw["location"], global_stats["location"], weight),
            "lower_scale": _blend(
                raw["lower_scale"], global_stats["lower_scale"], weight
            ),
            "upper_scale": _blend(
                raw["upper_scale"], global_stats["upper_scale"], weight
            ),
            "support": float(len(group)),
            "pooling_weight": weight,
        }

    records: list[dict[str, Any]] = []
    grouped = clean.groupby(["service_category", "sub_category"], sort=True)
    scopes_per_category = (
        clean.groupby("service_category")["sub_category"].nunique().to_dict()
    )
    for (category, subcategory), group in grouped:
        parent = category_stats[str(category)]
        raw = _robust_log_stats(group["log_cost"], cfg)
        support = len(group)
        weight = _pooling_weight(support, cfg.subcategory_pooling_strength)
        # A category with one observed subcategory has no within-category
        # contrast to estimate.  Reapplying shrinkage would count the same
        # evidence twice, so its scope parameters equal its pooled category.
        only_scope = scopes_per_category[str(category)] == 1
        records.append(
            {
                "service_category": str(category),
                "sub_category": str(subcategory),
                "support": int(support),
                "pooling_weight": (
                    parent["pooling_weight"] if only_scope else weight
                ),
                "location": (
                    parent["location"]
                    if only_scope
                    else _blend(raw["location"], parent["location"], weight)
                ),
                "lower_scale": (
                    parent["lower_scale"]
                    if only_scope
                    else _blend(raw["lower_scale"], parent["lower_scale"], weight)
                ),
                "upper_scale": (
                    parent["upper_scale"]
                    if only_scope
                    else _blend(raw["upper_scale"], parent["upper_scale"], weight)
                ),
            }
        )
    scope_parameters = pd.DataFrame.from_records(records)
    counts = scope_parameters["support"].to_numpy(dtype=float)
    scope_probabilities = (counts + cfg.dirichlet_alpha) / (
        counts.sum() + cfg.dirichlet_alpha * len(counts)
    )

    geography = (
        clean.groupby(["zip_code", "county", "metro_area"], dropna=False)
        .size()
        .rename("support")
        .reset_index()
        .sort_values(["zip_code", "county", "metro_area"], kind="stable")
        .reset_index(drop=True)
    )
    geo_counts = geography["support"].to_numpy(dtype=float)
    geography_probabilities = (geo_counts + cfg.dirichlet_alpha) / (
        geo_counts.sum() + cfg.dirichlet_alpha * len(geo_counts)
    )

    time_counts = clean["time_block"].value_counts(sort=False).sort_index()
    block_counts = time_counts.to_numpy(dtype=float)
    time_probabilities = (block_counts + cfg.dirichlet_alpha) / (
        block_counts.sum() + cfg.dirichlet_alpha * len(block_counts)
    )

    # Permit modest extrapolation beyond observed extrema without creating a
    # synthetic project-cost regime that the source data does not identify.
    log_min = float(clean["log_cost"].min())
    log_max = float(clean["log_cost"].max())
    log_span_margin = 0.10 * (log_max - log_min)

    property_count = 0
    if "property_id" in source.columns:
        property_count = int(source["property_id"].nunique(dropna=True))

    return EmpiricalFit(
        source=clean,
        scope_parameters=scope_parameters,
        scope_probabilities=scope_probabilities,
        geography=geography,
        geography_probabilities=geography_probabilities,
        time_blocks=tuple(str(value) for value in time_counts.index),
        time_probabilities=time_probabilities,
        global_log_lower_bound=log_min - log_span_margin,
        global_log_upper_bound=log_max + log_span_margin,
        source_snapshot_sha256=source_snapshot_sha256,
        source_row_count=int(len(source)),
        positive_source_row_count=int(len(clean)),
        source_property_count=property_count,
    )


def generate_empirical_synthetic(
    fit: EmpiricalFit,
    *,
    config: EmpiricalGeneratorConfig | None = None,
) -> pd.DataFrame:
    """Generate a deterministic, labeled empirical synthetic dataframe."""
    cfg = config or EmpiricalGeneratorConfig()
    cfg.validate()
    rng = np.random.default_rng(cfg.seed)
    n_rows = cfg.n_rows

    # Draw one posterior categorical distribution so the synthetic population
    # reflects finite-sample uncertainty rather than copying source shares
    # exactly.
    posterior_scope_probabilities = rng.dirichlet(
        fit.scope_parameters["support"].to_numpy(dtype=float)
        + cfg.dirichlet_alpha
    )
    scope_index = rng.choice(
        len(fit.scope_parameters),
        size=n_rows,
        p=posterior_scope_probabilities,
    )
    scopes = fit.scope_parameters.iloc[scope_index].reset_index(drop=True)

    standardized_residual = np.clip(
        rng.standard_t(cfg.student_t_df, size=n_rows),
        -cfg.tail_clip,
        cfg.tail_clip,
    )
    scale = np.where(
        standardized_residual < 0,
        scopes["lower_scale"].to_numpy(dtype=float),
        scopes["upper_scale"].to_numpy(dtype=float),
    )
    log_cost = scopes["location"].to_numpy(dtype=float) + standardized_residual * scale
    log_cost = np.clip(
        log_cost,
        fit.global_log_lower_bound,
        fit.global_log_upper_bound,
    )
    amount = np.round(np.exp(log_cost), 2)
    amount = _avoid_exact_amount_matches(
        amount,
        fit.source["realized_cost"].to_numpy(dtype=float),
    )
    log_cost = np.log(amount)

    property_ids, project_ids = _synthetic_group_ids(n_rows, rng, cfg)
    split = np.array([_split_for_property(value, cfg.seed) for value in property_ids])

    # Geography is sampled once per synthetic property and never enters the
    # cost equation.  Every row for a property therefore has stable geography.
    property_frame = pd.DataFrame({"property_id": property_ids})
    unique_properties = property_frame["property_id"].drop_duplicates().tolist()
    geo_choices = rng.choice(
        len(fit.geography),
        size=len(unique_properties),
        p=fit.geography_probabilities,
    )
    property_to_geo = {
        property_id: int(geo_index)
        for property_id, geo_index in zip(unique_properties, geo_choices, strict=True)
    }
    row_geo_index = np.array(
        [property_to_geo[property_id] for property_id in property_ids], dtype=int
    )
    geo = fit.geography.iloc[row_geo_index].reset_index(drop=True)

    block_index = rng.choice(
        len(fit.time_blocks),
        size=n_rows,
        p=fit.time_probabilities,
    )
    time_blocks = np.array(fit.time_blocks, dtype=object)[block_index]
    transaction_dates = [
        _random_date_in_quarter(str(block), rng) for block in time_blocks
    ]

    frame = pd.DataFrame(
        {
            "synthetic_transaction_id": [
                f"SYNEMP-{index:09d}" for index in range(1, n_rows + 1)
            ],
            "synthetic_property_id": property_ids,
            "synthetic_project_id": project_ids,
            "transaction_date": transaction_dates,
            "time_block": time_blocks,
            "service_category": scopes["service_category"].to_numpy(),
            "sub_category": scopes["sub_category"].to_numpy(),
            "zip_code": geo["zip_code"].astype("string").str.zfill(5).to_numpy(),
            "county": geo["county"].fillna("unknown").astype(str).to_numpy(),
            "metro_area": geo["metro_area"].fillna("unknown").astype(str).to_numpy(),
            "amount": amount,
            "realized_cost": amount,
            "log_realized_cost": log_cost,
            "estimate_grain": "positive_billing_event",
            "quantity": np.nan,
            "quantity_unit": "unknown",
            "work_action": "unknown",
            "finish_quality": "unknown",
            "scope_field_status": "not_simulated_insufficient_real_support",
            "source_scope_support": scopes["support"].to_numpy(dtype=int),
            "scope_pooling_weight": scopes["pooling_weight"].to_numpy(dtype=float),
            "scope_location_log": scopes["location"].to_numpy(dtype=float),
            "scope_lower_scale_log": scopes["lower_scale"].to_numpy(dtype=float),
            "scope_upper_scale_log": scopes["upper_scale"].to_numpy(dtype=float),
            "geography_cost_effect": 0.0,
            "research_split": split,
            "source_type": "synthetic",
            "cost_role": "benchmark_prior",
            "synthetic": True,
            "observed_transaction": False,
            "eligible_as_training_observation": False,
            "eligible_for_production_training": False,
            "eligible_for_prospective_gate": False,
            "model_role": "synthetic_empirical_research",
            "training_role": "synthetic_experiment_only",
            "verification_status": "pending",
            "synthetic_generator_version": GENERATOR_VERSION,
            "synthetic_generation_method": GENERATION_METHOD,
            "synthetic_seed": cfg.seed,
            "source_snapshot_sha256": fit.source_snapshot_sha256,
        }
    )
    return frame[OUTPUT_COLUMNS]


def validate_empirical_synthetic(
    frame: pd.DataFrame,
    *,
    source: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Validate labeling, privacy separation, grouping, and numeric integrity."""
    missing = sorted(set(OUTPUT_COLUMNS) - set(frame.columns))
    if missing:
        raise ValueError(f"synthetic frame is missing columns: {missing}")
    if frame.empty:
        raise ValueError("synthetic frame is empty")
    if frame["synthetic_transaction_id"].duplicated().any():
        raise ValueError("synthetic transaction IDs are not unique")
    if not frame["zip_code"].astype("string").str.fullmatch(r"\d{5}").all():
        raise ValueError("ZIP codes must remain five-character strings")
    if not pd.to_numeric(frame["amount"], errors="coerce").gt(0).all():
        raise ValueError("all synthetic amounts must be positive")

    required_constants = {
        "source_type": "synthetic",
        "cost_role": "benchmark_prior",
        "synthetic": True,
        "observed_transaction": False,
        "eligible_as_training_observation": False,
        "eligible_for_production_training": False,
        "eligible_for_prospective_gate": False,
        "model_role": "synthetic_empirical_research",
        "training_role": "synthetic_experiment_only",
        "geography_cost_effect": 0.0,
        "estimate_grain": "positive_billing_event",
    }
    for column, expected in required_constants.items():
        if not frame[column].eq(expected).all():
            raise ValueError(f"{column} must be constant {expected!r}")

    property_splits = frame.groupby("synthetic_property_id")["research_split"].nunique()
    if not property_splits.eq(1).all():
        raise ValueError("a synthetic property appears in more than one split")

    checks: dict[str, Any] = {
        "rows": int(len(frame)),
        "unique_properties": int(frame["synthetic_property_id"].nunique()),
        "unique_projects": int(frame["synthetic_project_id"].nunique()),
        "unique_scope_cells": int(
            frame[["service_category", "sub_category"]].drop_duplicates().shape[0]
        ),
        "all_positive_amounts": True,
        "zip_codes_preserved_as_five_character_strings": True,
        "property_group_splits_are_disjoint": True,
        "synthetic_labels_complete": True,
        "geography_cost_effect_is_zero": True,
    }

    if source is not None:
        source_amount = pd.to_numeric(
            source.get("realized_cost", source.get("amount")),
            errors="coerce",
        ).dropna()
        generated_cents = set(np.round(frame["amount"].to_numpy(dtype=float), 2))
        source_cents = set(np.round(source_amount.to_numpy(dtype=float), 2))
        overlap = generated_cents.intersection(source_cents)
        if overlap:
            raise ValueError(
                f"{len(overlap)} exact source/synthetic amount matches remain"
            )
        checks["exact_source_amount_matches"] = 0

        forbidden = {
            "canonical_transaction_id",
            "observation_id",
            "property_id",
            "vendor_id",
            "source_transaction_ids",
            "source_report_ids",
            "notes",
        }
        copied_columns = sorted(forbidden.intersection(frame.columns))
        if copied_columns:
            raise ValueError(
                f"source identifier or free-text columns leaked: {copied_columns}"
            )
        checks["source_identifier_columns_copied"] = 0
    return checks


def fidelity_metrics(source: pd.DataFrame, synthetic: pd.DataFrame) -> dict[str, Any]:
    """Return compact distribution-fidelity diagnostics.

    These metrics describe the simulator only.  They are not validation
    evidence for any predictive model.
    """
    source_clean = _prepare_source(source)
    source_scope = (
        source_clean.groupby(["service_category", "sub_category"]).size()
        / len(source_clean)
    )
    synthetic_scope = (
        synthetic.groupby(["service_category", "sub_category"]).size()
        / len(synthetic)
    )
    support = source_scope.index.union(synthetic_scope.index)
    p = source_scope.reindex(support, fill_value=0.0)
    q = synthetic_scope.reindex(support, fill_value=0.0)
    total_variation = 0.5 * float(np.abs(p - q).sum())

    source_cost = source_clean["realized_cost"].to_numpy(dtype=float)
    synthetic_cost = synthetic["realized_cost"].to_numpy(dtype=float)
    quantiles = [0.05, 0.25, 0.50, 0.75, 0.95, 0.99]
    source_q = np.quantile(source_cost, quantiles)
    synthetic_q = np.quantile(synthetic_cost, quantiles)
    quantile_metrics = {
        f"p{int(qtile * 100):02d}": {
            "source": round(float(source_value), 2),
            "synthetic": round(float(synthetic_value), 2),
            "relative_difference": round(
                float((synthetic_value - source_value) / max(source_value, 1e-9)),
                6,
            ),
        }
        for qtile, source_value, synthetic_value in zip(
            quantiles, source_q, synthetic_q, strict=True
        )
    }

    category_medians = []
    for category, group in source_clean.groupby("service_category"):
        if len(group) < 20:
            continue
        synthetic_group = synthetic[synthetic["service_category"].eq(category)]
        if synthetic_group.empty:
            continue
        source_median = float(group["realized_cost"].median())
        synthetic_median = float(synthetic_group["realized_cost"].median())
        category_medians.append(
            {
                "service_category": str(category),
                "source_support": int(len(group)),
                "source_median": round(source_median, 2),
                "synthetic_median": round(synthetic_median, 2),
                "absolute_relative_difference": round(
                    abs(synthetic_median - source_median)
                    / max(source_median, 1e-9),
                    6,
                ),
            }
        )

    return {
        "scope_distribution_total_variation": round(total_variation, 6),
        "cost_quantiles": quantile_metrics,
        "supported_category_medians": category_medians,
        "maximum_supported_category_median_relative_difference": round(
            max(
                (
                    row["absolute_relative_difference"]
                    for row in category_medians
                ),
                default=0.0,
            ),
            6,
        ),
    }


def build_manifest(
    *,
    config: EmpiricalGeneratorConfig,
    fit: EmpiricalFit,
    output_path: str | Path,
    output_sha256: str,
    output_bytes: int,
    validation: dict[str, Any],
    fidelity: dict[str, Any],
) -> dict[str, Any]:
    """Build the auditable manifest for one generated artifact."""
    return {
        "schema_version": "empirical-synthetic-manifest.v1",
        "generator_version": GENERATOR_VERSION,
        "generation_method": GENERATION_METHOD,
        "config": asdict(config),
        "source": {
            "role": "private_canonical_observations_used_for_aggregate_fit",
            "snapshot_sha256": fit.source_snapshot_sha256,
            "rows": fit.source_row_count,
            "positive_rows_used": fit.positive_source_row_count,
            "unique_properties": fit.source_property_count,
            "identifier_rows_exported": 0,
        },
        "output": {
            "path": str(Path(output_path)),
            "sha256": output_sha256,
            "bytes": int(output_bytes),
            "rows": validation["rows"],
            "format": "gzip_compressed_csv",
        },
        "statistical_model": {
            "scope_frequency": "one Dirichlet posterior draw over observed category/subcategory cells",
            "cost_target": "log positive-billing-event realized cost",
            "location": "subcategory median partially pooled to category, then global median",
            "dispersion": "asymmetric robust quartile scales partially pooled on the same hierarchy",
            "residual": f"Student-t(df={config.student_t_df}) clipped at +/-{config.tail_clip}",
            "geography": "sampled independently of cost at synthetic-property grain",
            "quantity_and_scope_effects": "not simulated because current coverage is insufficient",
        },
        "validation": validation,
        "fidelity": fidelity,
        "allowed_uses": [
            "pipeline and schema testing",
            "model pretraining experiments",
            "ablation and robustness experiments",
            "software performance testing",
        ],
        "prohibited_uses": [
            "production estimator training without real-only held-out promotion",
            "production support or credibility counts",
            "prospective pilot review gates",
            "claims of geographic price effects",
            "claims about quantity, repair-versus-replacement, or finish effects",
            "evaluation of predictive accuracy",
        ],
        "recommended_experiment_contract": {
            "target": "log_realized_cost",
            "starter_features": ["service_category", "sub_category"],
            "group_column": "synthetic_property_id",
            "split_column": "research_split",
            "metadata_not_features": [
                "source_scope_support",
                "scope_pooling_weight",
                "scope_location_log",
                "scope_lower_scale_log",
                "scope_upper_scale_log",
                "synthetic_seed",
                "source_snapshot_sha256",
            ],
            "final_evaluation": "held-out real data only",
        },
        "privacy_statement": {
            "differentially_private": False,
            "safe_harbor_claimed": False,
            "exact_real_amount_matches_allowed": False,
            "real_identifiers_or_notes_exported": False,
            "storage": "local ignored output; treat as derived private data",
        },
        "known_limitations": [
            "The source contains only about 1.2k positive billing-event rows and few independent properties.",
            "This is not a whole-project rehabilitation cost distribution.",
            "Sparse categories and subcategories are dominated by partial pooling.",
            "Project linkage is a synthetic design prior because source project_id is missing.",
            "Geography has zero causal or predictive cost effect in this generator.",
            "Quantity, action, room/system, finish, and labor/material effects are not identified.",
            "High synthetic row count reduces Monte Carlo noise; it does not create information.",
        ],
    }


def _prepare_source(source: pd.DataFrame) -> pd.DataFrame:
    missing = sorted(REQUIRED_SOURCE_COLUMNS - set(source.columns))
    if missing:
        raise ValueError(f"canonical source is missing columns: {missing}")
    if "source_type" in source.columns:
        synthetic_source = (
            source["source_type"].fillna("").astype(str).str.lower().eq("synthetic")
        )
        if synthetic_source.any():
            raise ValueError("canonical source contains synthetic rows")

    realized_cost = pd.to_numeric(source["realized_cost"], errors="coerce")
    event_date = pd.to_datetime(source["canonical_event_date"], errors="coerce")
    valid = (
        realized_cost.gt(0)
        & source["service_category"].notna()
        & source["zip_code"].notna()
        & event_date.notna()
    )
    clean = pd.DataFrame(
        {
            "service_category": source.loc[valid, "service_category"]
            .astype(str)
            .str.strip(),
            "sub_category": source.loc[valid, "sub_category"]
            .fillna(MISSING_SUBCATEGORY)
            .astype(str)
            .str.strip()
            .replace("", MISSING_SUBCATEGORY),
            "realized_cost": realized_cost.loc[valid].astype(float),
            "zip_code": source.loc[valid, "zip_code"]
            .astype("string")
            .str.extract(r"(\d{5})", expand=False)
            .str.zfill(5),
            "county": _optional_text(source, valid, "county"),
            "metro_area": _optional_text(source, valid, "metro_area"),
            "event_date": event_date.loc[valid],
        }
    ).reset_index(drop=True)
    if clean.empty:
        raise ValueError("canonical source has no usable positive-cost rows")
    if clean["service_category"].eq("").any():
        raise ValueError("service_category cannot be blank")
    if clean["zip_code"].isna().any():
        raise ValueError("ZIP codes must contain five digits")
    clean["log_cost"] = np.log(clean["realized_cost"])
    clean["time_block"] = (
        clean["event_date"].dt.year.astype(str)
        + "Q"
        + clean["event_date"].dt.quarter.astype(str)
    )
    return clean


def _optional_text(
    source: pd.DataFrame,
    valid: pd.Series,
    column: str,
) -> pd.Series:
    if column not in source.columns:
        return pd.Series("unknown", index=source.index[valid], dtype="string")
    return (
        source.loc[valid, column]
        .fillna("unknown")
        .astype(str)
        .str.strip()
        .replace("", "unknown")
    )


def _robust_log_stats(
    values: pd.Series,
    config: EmpiricalGeneratorConfig,
) -> dict[str, float]:
    array = np.asarray(values, dtype=float)
    location = float(np.median(array))
    lower_quartile, upper_quartile = np.quantile(array, [0.25, 0.75])
    quartile_t = float(student_t.ppf(0.75, df=config.student_t_df))
    lower_scale = max((location - float(lower_quartile)) / quartile_t, 0.0)
    upper_scale = max((float(upper_quartile) - location) / quartile_t, 0.0)
    lower_scale = float(
        np.clip(lower_scale, config.minimum_log_scale, config.maximum_log_scale)
    )
    upper_scale = float(
        np.clip(upper_scale, config.minimum_log_scale, config.maximum_log_scale)
    )
    return {
        "location": location,
        "lower_scale": lower_scale,
        "upper_scale": upper_scale,
    }


def _pooling_weight(support: int, strength: float) -> float:
    return float(support / (support + strength))


def _blend(child: float, parent: float, weight: float) -> float:
    return float(weight * child + (1.0 - weight) * parent)


def _avoid_exact_amount_matches(
    synthetic_amount: np.ndarray,
    source_amount: np.ndarray,
) -> np.ndarray:
    """Perturb cents deterministically until no exact source amount is copied."""
    source_cents = {int(round(float(value) * 100)) for value in source_amount}
    result_cents = np.round(synthetic_amount * 100).astype(np.int64)
    offsets = (13, 37, 61, 89, 7, 19, 43, 71)
    for index, cents in enumerate(result_cents):
        if int(cents) not in source_cents:
            continue
        base = int(cents)
        for offset in offsets:
            candidate = base + offset
            if candidate > 0 and candidate not in source_cents:
                result_cents[index] = candidate
                break
        else:  # pragma: no cover - implausible dense cent-level source support
            candidate = base + 1
            while candidate in source_cents:
                candidate += 1
            result_cents[index] = candidate
    return result_cents.astype(float) / 100.0


def _synthetic_group_ids(
    n_rows: int,
    rng: np.random.Generator,
    config: EmpiricalGeneratorConfig,
) -> tuple[np.ndarray, np.ndarray]:
    n_properties = max(1, int(np.ceil(n_rows / config.target_rows_per_property)))
    raw_weight = rng.lognormal(mean=0.0, sigma=0.65, size=n_properties)
    property_sizes = rng.multinomial(n_rows, raw_weight / raw_weight.sum())
    property_ids: list[str] = []
    project_ids: list[str] = []
    project_number = 1
    for property_number, size in enumerate(property_sizes, start=1):
        if size == 0:
            continue
        property_id = f"SYNPROP-{property_number:07d}"
        remaining = int(size)
        while remaining > 0:
            project_size = min(
                remaining,
                int(
                    np.clip(
                        rng.geometric(1.0 / config.target_rows_per_project),
                        1,
                        30,
                    )
                ),
            )
            property_ids.extend([property_id] * project_size)
            project_ids.extend([f"SYNPROJ-{project_number:08d}"] * project_size)
            project_number += 1
            remaining -= project_size

    order = rng.permutation(n_rows)
    return (
        np.asarray(property_ids, dtype=object)[order],
        np.asarray(project_ids, dtype=object)[order],
    )


def _split_for_property(property_id: str, seed: int) -> str:
    token = hashlib.sha256(f"{seed}:{property_id}".encode("utf-8")).digest()
    bucket = int.from_bytes(token[:4], byteorder="big") % 100
    if bucket < 70:
        return "train"
    if bucket < 85:
        return "validation"
    return "test"


def _random_date_in_quarter(block: str, rng: np.random.Generator) -> str:
    try:
        year = int(block[:4])
        quarter = int(block[-1])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid time block {block!r}") from exc
    if quarter not in {1, 2, 3, 4}:
        raise ValueError(f"invalid time block {block!r}")
    start = pd.Timestamp(year=year, month=3 * (quarter - 1) + 1, day=1)
    end = start + pd.offsets.QuarterEnd(startingMonth=3 * quarter)
    offset = int(rng.integers(0, (end - start).days + 1))
    return (start + pd.Timedelta(days=offset)).strftime("%Y-%m-%d")
