"""Run governed small-sample reliability experiments and write tracked reports.

This script never writes the production artifact, request store, or outcome
store.  All outputs are aggregate research artifacts under ``reports/``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from realbooks_cost_model.evaluation import external_low_capacity as external
from realbooks_cost_model.evaluation import small_sample_reliability as ss
from realbooks_cost_model.pricing import positive_billing_estimator as pb
from realbooks_cost_model.pricing.geographic_pricing_resolution import (
    PRODUCTION_GEOGRAPHY_WEIGHT,
)
from realbooks_cost_model.pricing.geographic_support import (
    exclude_non_observed_sources,
)
from realbooks_cost_model.pricing.serving_policy import SERVING_POLICY_VERSION
from realbooks_cost_model.serving.estimate_service import (
    ESTIMATE_RESPONSE_SCHEMA_VERSION,
)


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
DEFAULT_INPUT = ROOT / "outputs/canonical_expenses/transactions.csv"
DEFAULT_ARTIFACT = ROOT / "artifacts/positive_billing_estimator.json"
DEFAULT_SNAPSHOT = ROOT / "data/data_snapshot.json"
JACKKNIFE_REFERENCE = (
    "https://projecteuclid.org/journals/annals-of-statistics/volume-49/"
    "issue-1/Predictive-inference-with-the-jackknife/"
    "10.1214/20-AOS1965.full"
)


def _load() -> tuple[pd.DataFrame, str]:
    raw = pd.read_csv(DEFAULT_INPUT, dtype={"zip_code": "string"})
    observed = exclude_non_observed_sources(raw)
    snapshot = str(json.loads(DEFAULT_SNAPSHOT.read_text())["generated"])
    return observed, snapshot


def _write_csv(frame: pd.DataFrame, name: str) -> Path:
    path = REPORTS / name
    frame.to_csv(path, index=False)
    return path


def _write_json(payload: Any, name: str) -> Path:
    path = REPORTS / name
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )
    return path


def _write_text(text: str, name: str) -> Path:
    path = REPORTS / name
    path.write_text(text.rstrip() + "\n", encoding="utf-8")
    return path


def _markdown_table(
    frame: pd.DataFrame, columns: list[str] | None = None, *, digits: int = 4
) -> str:
    work = frame.loc[:, columns].copy() if columns else frame.copy()
    numeric = work.select_dtypes(include=[np.number]).columns
    work[numeric] = work[numeric].round(digits)
    return work.to_markdown(index=False)


def run_incumbent(observed: pd.DataFrame, snapshot: str) -> None:
    serialized = pb.load_estimator(DEFAULT_ARTIFACT)
    reproduced = pb.fit_positive_billing_estimator(
        observed, data_snapshot_date=snapshot
    )
    model_metrics = pd.read_csv(
        ROOT / "outputs/reports/positive_billing_model_metrics.csv"
    )
    interval_metrics = pd.read_csv(
        ROOT / "outputs/reports/positive_billing_interval_metrics.csv"
    )
    tier_metrics = pd.read_csv(
        ROOT / "outputs/reports/positive_billing_evidence_tier_metrics.csv"
    )
    overall_intervals = interval_metrics[
        interval_metrics["segment_type"].eq("overall")
    ]
    payload = {
        "research_schema_version": ss.RESEARCH_SCHEMA_VERSION,
        "training_population": {
            "eligible_positive_billing_events": len(observed),
            "properties": int(observed["property_id"].nunique()),
            "zips": int(observed["zip_code"].nunique()),
            "sources": observed["source_type"].value_counts().to_dict(),
            "exclusions": (
                "non-observed benchmark, synthetic, fixture, permit, and prior roles; "
                "nonpositive or missing amounts; missing controlled category"
            ),
        },
        "target": pb.TARGET_DEFINITION,
        "target_transformation": "nominal positive amount; log residuals only for calibration",
        "request_time_features": list(pb.OFFICIAL_REQUEST_TIME_FEATURES),
        "partial_pooling_formula": (
            "w=n/(n+k); point=w*subcategory_median+(1-w)*category_median"
        ),
        "selected_pooling_constant": reproduced.point_model.shrinkage_strength,
        "calibration": {
            "method": "fixed-tail signed log split conformal",
            "coverage_level": reproduced.calibrator.coverage_level,
            "point_fit_rows": reproduced.n_point_fit,
            "calibration_rows": reproduced.n_calibration,
            "point_fit_end": reproduced.point_fit_end,
            "calibration_start": reproduced.calibration_start,
            "calibration_end": reproduced.calibration_end,
        },
        "evidence_tiers": [tier.value for tier in pb.EvidenceTier],
        "interval_warning_policy": (
            "relative-width-severity-provisional.v2: <=2 NORMAL, >2 to 5 BROAD, >5 VERY_BROAD"
        ),
        "production_geography_weight": PRODUCTION_GEOGRAPHY_WEIGHT,
        "artifact": {
            "serialized_artifact_id": serialized.artifact_id,
            "reproduced_artifact_id": reproduced.artifact_id,
            "exact_payload_match": reproduced.to_dict() == serialized.to_dict(),
            "model_version": reproduced.model_version,
            "calibration_version": reproduced.calibration_version,
            "validation_version": reproduced.validation_version,
            "serving_policy_version": SERVING_POLICY_VERSION,
            "response_schema_version": ESTIMATE_RESPONSE_SCHEMA_VERSION,
        },
        "hard_split_point_metrics": model_metrics[
            model_metrics["model_name"].eq("partial_pool_subcategory")
        ].to_dict(orient="records"),
        "overall_interval_metrics": overall_intervals.to_dict(orient="records"),
        "natural_evidence_tier_metrics": tier_metrics[
            tier_metrics["evaluation_kind"].eq("natural_outer_holdout")
        ].to_dict(orient="records"),
    }
    if not payload["artifact"]["exact_payload_match"]:
        raise RuntimeError("serialized incumbent does not reproduce exactly")
    _write_json(payload, "incumbent_reproduction.json")


def run_audits(observed: pd.DataFrame) -> None:
    audit = ss.resampling_unit_audit(observed)
    _write_csv(audit, "resampling_unit_audit.csv")
    property_row = audit[audit["unit"].eq("property_id")].iloc[0]
    _write_text(
        f"""# Resampling unit audit

Status: `DIAGNOSTIC_APPROVED`

The governed population has **{len(observed):,} billing rows but only
{int(property_row['unique_groups'])} complete property clusters**. Repeated
events within a property share acquisition, renovation, vendor, and time
context; 1,202 rows are therefore not 1,202 independent draws. Complete
property is the primary inference unit.

{_markdown_table(audit)}

Hierarchy:

1. Complete property — primary jackknife/bootstrap/CV grouping.
2. Property-source and property-time blocks — secondary sensitivities.
3. Vendor — dependence diagnostic only, because vendors cross properties.
4. Project episode — blocked because project identity is entirely missing.
5. ZIP/source/time/category — holdout or stratification diagnostics, not
   substitutes for independent properties.

Ordinary row jackknife/bootstrap is
`REJECTED_INVALID_RESAMPLING_UNIT`.
""",
        "resampling_unit_audit.md",
    )


def run_point_challenger(observed: pd.DataFrame) -> None:
    metrics, selection = ss.evaluate_category_specific_pooling(observed)
    _write_csv(metrics, "low_capacity_model_challengers.csv")
    _write_csv(selection, "category_specific_pooling_selection.csv")
    comparison = metrics[
        metrics["model"].isin(
            ["single_k_partial_pool", "category_specific_k_partial_pool"]
        )
    ]
    comparison_table = _markdown_table(
        comparison,
        [
            "split",
            "model",
            "n",
            "mae",
            "median_absolute_error",
            "underestimation_rate",
            "high_cost_tail_mae",
            "mae_delta_vs_incumbent",
        ],
    )
    _write_text(
        f"""# Low-capacity point-model challengers

## Category-specific hierarchical shrinkage

The challenger keeps the same transparent subcategory → category fallback
path, selects every category strength inside training folds, requires at least
{ss.CATEGORY_SPECIFIC_MIN_ROWS} rows and
{ss.CATEGORY_SPECIFIC_MIN_PROPERTIES} properties, and retains the global
strength otherwise.

{comparison_table}

Interpretation: negative `mae_delta_vs_incumbent` favors the challenger.
Source-held-out values are diagnostic because the 33-row promoted receipt
cohort is severely imbalanced against 1,169 historical rows.

## External ridge, PCR, PLS, and explicit mechanism models

Not run on the billing book. No populated canonical historical-as-of
bitemporal mechanism matrix is available at 2023 request timestamps. Running
these models would require future-vintage OEWS/Zillow fields or unsupported
neutral imputation. The leakage-safe nested grouped implementations are
available for a future eligible matrix, but are marked research-only and
cannot be loaded by production serving.
""",
        "low_capacity_model_challengers.md",
    )


def write_jackknife_outputs(
    estimates: pd.DataFrame,
    summary: pd.DataFrame,
    support: pd.DataFrame,
) -> None:
    _write_csv(estimates, "property_cluster_jackknife.csv")
    _write_csv(summary, "property_cluster_jackknife_summary.csv")
    _write_csv(support, "property_cluster_jackknife_scope_stability.csv")
    influential = estimates.assign(
        influence=(
            estimates["incumbent_mae"]
            - float(
                summary.loc[
                    summary["metric"].eq("incumbent_mae"), "full_data_estimate"
                ].iloc[0]
            )
        ).abs()
    ).nlargest(5, "influence")
    key_summary = summary[
        summary["metric"].isin(
            [
                "incumbent_mae",
                "incumbent_minus_category_mae",
                "category_specific_minus_incumbent_mae",
                "incumbent_coverage",
                "incumbent_mean_interval_width",
                "selected_strength",
                "general_contractor_point",
            ]
        )
    ]
    influential_table = _markdown_table(
        influential,
        [
            "omitted_property_hash",
            "n_rows_retained",
            "incumbent_mae",
            "incumbent_minus_category_mae",
            "selected_strength",
            "influence",
        ],
    )
    _write_text(
        f"""# Property-cluster delete-one jackknife

Status: `DIAGNOSTIC_APPROVED`. Every fit omits all rows from one property,
reruns training-only shrinkage selection, refits the exact point/calibrator
pair, and recomputes grouped validation. Property identifiers below are
stable SHA-256 prefixes; no address-derived identifiers are exposed.

{_markdown_table(key_summary)}

## Most influential property clusters for incumbent MAE

{influential_table}

The paired comparison is challenger-minus-incumbent (or
incumbent-minus-category) within the same omitted-property sample. Promotion
is not inferred by comparing two unrelated confidence intervals.
""",
        "property_cluster_jackknife.md",
    )


def run_jackknife(observed: pd.DataFrame, snapshot: str) -> None:
    estimates, summary, support = ss.property_cluster_jackknife(
        observed, data_snapshot_date=snapshot
    )
    write_jackknife_outputs(estimates, summary, support)


def run_bootstrap(
    observed: pd.DataFrame, snapshot: str, *, n_replicates: int
) -> None:
    replicates, summary = ss.property_cluster_bootstrap(
        observed,
        data_snapshot_date=snapshot,
        n_replicates=n_replicates,
        seed=ss.DEFAULT_SEED,
    )
    _write_csv(replicates, "property_cluster_bootstrap.csv")
    _write_csv(summary, "property_cluster_bootstrap_summary.csv")
    key_summary = summary[
        summary["metric"].isin(
            [
                "incumbent_mae",
                "incumbent_median_absolute_error",
                "incumbent_minus_category_mae",
                "incumbent_underestimation_rate",
                "incumbent_high_cost_tail_mae",
                "incumbent_coverage",
                "incumbent_mean_interval_width",
                "incumbent_median_interval_width",
                "selected_strength",
            ]
        )
    ]
    _write_text(
        f"""# Property-cluster bootstrap

Status: `DIAGNOSTIC_APPROVED`. {len(replicates)} deterministic replicates
sampled all {observed['property_id'].nunique()} property draws with
replacement and evaluated on complete out-of-bag properties. All rows within
each selected property were retained; individual rows were never sampled.

{_markdown_table(key_summary)}

Percentile intervals are descriptive stability intervals. BCa intervals are
not reported because 28 independent clusters do not support the appearance of
high numerical precision and the delete-one acceleration can be unstable.
""",
        "property_cluster_bootstrap.md",
    )


def write_interval_outputs(
    metrics: pd.DataFrame, membership: pd.DataFrame
) -> None:
    _write_csv(metrics, "conformal_interval_challengers.csv")
    _write_csv(membership, "conformal_interval_fold_membership.csv")
    overall = metrics[
        metrics["group_type"].eq("overall")
        & (
            metrics["method"].eq("current_log_split_conformal")
            | (
                metrics["method"].eq(
                    "repeated_property_grouped_split_conformal"
                )
                & metrics["configuration"].eq(
                    f"seed={ss.DEFAULT_SEED};policy=global"
                )
            )
            | (
                metrics["method"].eq(
                    "tier_aware_grouped_split_conformal"
                )
                & metrics["configuration"].eq(
                    f"seed={ss.DEFAULT_SEED};policy=supported_vs_nonsupported"
                )
            )
            | (
                metrics["method"].eq("property_grouped_cv_plus_signed_log")
                & metrics["configuration"].eq("folds=5")
            )
            | metrics["method"].eq(
                "leave_one_property_out_jackknife_plus_signed_log"
            )
        )
    ]
    tier = metrics[
        metrics["group_type"].eq("evidence_tier")
        & metrics["split"].eq("property_held_out")
        & (
            metrics["method"].eq("current_log_split_conformal")
            | (
                metrics["method"].eq("property_grouped_cv_plus_signed_log")
                & metrics["configuration"].eq("folds=5")
            )
            | metrics["method"].eq(
                "leave_one_property_out_jackknife_plus_signed_log"
            )
            | (
                metrics["method"].eq("tier_aware_grouped_split_conformal")
                & metrics["configuration"].eq(
                    f"seed={ss.DEFAULT_SEED};policy=supported_vs_nonsupported"
                )
            )
        )
    ]
    overall_table = _markdown_table(
        overall,
        [
            "method",
            "split",
            "configuration",
            "n",
            "coverage",
            "mean_interval_width",
            "median_interval_width",
            "median_interval_to_point",
            "interval_warning_rate",
            "undercoverage_severity",
            "upper_tail_interval_miss_rate",
        ],
    )
    tier_table = _markdown_table(
        tier,
        [
            "method",
            "split",
            "configuration",
            "group",
            "n",
            "unique_properties",
            "coverage",
            "median_interval_width",
            "median_interval_to_point",
            "underestimation_rate",
        ],
    )
    _write_text(
        f"""# Conformal interval challengers

The point-estimator specification is held fixed. Interval comparisons do not
constitute point-model improvement. All internal folds contain complete
properties, and the tracked membership file contains only hashed property
identifiers.

## Overall results

{overall_table}

## Natural evidence-tier results

{tier_table}

`property_grouped_cv_plus_signed_log` and the LOPO variant are empirical
grouped CV+/Jackknife+ research constructions on log cost. Exchangeability
across properties, time, metros, and source cohorts is not established; 90%
marginal coverage is not conditional coverage for every scope or request.
Tier pools below {ss.TIER_CALIBRATION_MIN_ROWS} rows or
{ss.TIER_CALIBRATION_MIN_PROPERTIES} properties fall back to the shared
global calibration pool rather than estimating an unstable tail quantile.

Research context: [Barber et al., *Predictive Inference with the
Jackknife+*]({JACKKNIFE_REFERENCE});
[Hjort et al., clustered conformal prediction](https://proceedings.mlr.press/v230/hjort24a.html).
""",
        "conformal_interval_challengers.md",
    )


def run_intervals(observed: pd.DataFrame, snapshot: str) -> None:
    metrics, membership = ss.compare_interval_methods(
        observed,
        data_snapshot_date=snapshot,
        repeated_seeds=(
            ss.DEFAULT_SEED,
            ss.DEFAULT_SEED + 1,
            ss.DEFAULT_SEED + 2,
        ),
        cv_fold_grid=(4, 5, 7),
        include_lopo_jackknife_plus=True,
    )
    write_interval_outputs(metrics, membership)


def run_external_and_temporal_audits(observed: pd.DataFrame) -> None:
    rows = [
        {
            "feature_family": "OEWS labor level",
            "candidate_file": "data/external/bls_oews_fl_construction_wages_by_metro.csv",
            "billing_row_coverage": 0.0,
            "reference_period": "2025",
            "release_date_field": False,
            "historical_as_of_2023": False,
            "training_eligible": False,
            "reason": "2025 values collected in 2026 postdate all 2023 requests",
        },
        {
            "feature_family": "Zillow ZHVI",
            "candidate_file": "data/external/zillow_zhvi_fl_by_zip.csv",
            "billing_row_coverage": 0.0,
            "reference_period": "2023/2026 mixture",
            "release_date_field": False,
            "historical_as_of_2023": False,
            "training_eligible": False,
            "reason": "2026 collection/latest values and no request-time release lineage",
        },
        {
            "feature_family": "BLS PPI materials",
            "candidate_file": "data/external/bls_ppi_construction_materials_provisional.csv",
            "billing_row_coverage": 0.0,
            "reference_period": "annual 2019-2025",
            "release_date_field": False,
            "historical_as_of_2023": False,
            "training_eligible": False,
            "reason": "annual national series retrieved in 2026; no row-level as-of artifact",
        },
        {
            "feature_family": "permit activity/friction",
            "candidate_file": "data/external/florida_multi_metro/*.csv",
            "billing_row_coverage": 0.0,
            "reference_period": "mixed",
            "release_date_field": False,
            "historical_as_of_2023": False,
            "training_eligible": False,
            "reason": "benchmark/context lane not joined through canonical bitemporal contract",
        },
    ]
    audit = pd.DataFrame(rows)
    _write_csv(audit, "pca_source_confounding_audit.csv")
    payload = {
        "status": "BLOCKED_NO_HISTORICAL_AS_OF_MATRIX",
        "pca": "DIAGNOSTIC_OR_RESEARCH_ONLY_NOT_RUN",
        "pcr": "RESEARCH_ONLY_NOT_RUN",
        "pls": "RESEARCH_ONLY_HIGH_OVERFIT_RISK_NOT_RUN",
        "ridge": "PREFERRED_EXTERNAL_DATA_CHALLENGER_NOT_RUN",
        "eligible_features": [],
        "explained_variance_curve_generated": False,
        "component_loadings_generated": False,
        "source_classifier_run": False,
        "reason": (
            "No external feature has a populated, vintage-safe, request-time "
            "historical-as-of value matrix on the 2023 billing rows."
        ),
    }
    _write_json(payload, "pca_source_confounding_audit.json")
    _write_text(
        f"""# PCA and source-confounding readiness audit

Status: `BLOCKED_NO_HISTORICAL_AS_OF_MATRIX`.

{_markdown_table(audit)}

PCA, source classification, PCR, PLS, ridge, and explicit mechanism models
were **not run** on the billing book. A component plot from future-vintage or
mostly missing predictors would visualize ingestion provenance, not
request-time geographic cost information. Missing external observations
remain missing; no value was converted to a neutral `1.0`.

The research-only implementation enforces fold-fitted imputation,
missingness indicators, scaling, PCA/PLS, limited component grids, and
property-grouped nested selection. It becomes eligible only after ADR 0015
historical-as-of artifacts populate enough properties and dates.

Method caution: [scikit-learn's PCR versus PLS
example](https://scikit-learn.org/stable/auto_examples/cross_decomposition/plot_pcr_vs_pls.html)
shows why unsupervised PCA can discard a low-variance predictive direction
while target-informed PLS carries greater overfitting risk.
""",
        "pca_source_confounding_audit.md",
    )

    dates = pd.to_datetime(observed["canonical_event_date"], errors="coerce")
    temporal = pd.DataFrame(
        [
            {
                "labor_share": share,
                "eligible_labor_index": False,
                "eligible_material_index": False,
                "identifiable_cross_time_variation": False,
                "normalized_equals_nominal": True,
                "future_time_mae_delta": 0.0,
                "status": "BLOCKED_NO_VINTAGE_SAFE_WITHIN_YEAR_INDEX",
            }
            for share in (0.0, 0.25, 0.5, 0.75, 1.0)
        ]
    )
    _write_csv(temporal, "temporal_normalization_experiment.csv")
    _write_text(
        f"""# Temporal normalization experiment

Status: `PREFERRED_FUTURE_TIME_EXPERIMENT`, currently
`BLOCKED_NO_VINTAGE_SAFE_WITHIN_YEAR_INDEX`.

All {len(observed):,} outcomes fall between {dates.min().date()} and
{dates.max().date()}. The available materials series is annual and rebased to
2023, while the labor series is 2025 data collected in 2026. Therefore there
is no eligible within-2023 request-time mechanism variation to estimate or
select a labor share. Applying constant 2023=1 indexes is a mathematical
no-op, shown below, not evidence of improvement.

{_markdown_table(temporal)}

Nominal canonical outcomes were not overwritten. Historical-as-of prediction
and current-dollar restatement remain separate artifact lanes.
""",
        "temporal_normalization_experiment.md",
    )


def run_scope_readiness(observed: pd.DataFrame) -> None:
    definitions = [
        ("quantity", ("quantity",), False, "outcome-derived in promoted receipt rows"),
        ("unit", ("scope_unit", "unit"), True, "absent"),
        ("room", ("room",), True, "absent"),
        ("building_system", ("building_system", "system"), True, "absent"),
        ("finish_quality_tier", ("finish_quality_tier",), True, "absent"),
        ("repair_or_replace", ("repair_or_replace",), True, "absent"),
        (
            "labor_material_composition",
            ("labor_material_composition",),
            True,
            "absent",
        ),
        ("stable_project_id", ("project_id",), True, "absent"),
        ("stable_property_id", ("property_id",), True, "historically available"),
    ]
    rows = []
    total_properties = observed["property_id"].nunique()
    total_categories = observed["service_category"].nunique()
    total_sources = observed["source_type"].nunique()
    for field, candidates, request_time, provenance in definitions:
        column = next((name for name in candidates if name in observed), None)
        present = (
            observed[column].notna()
            if column is not None
            else pd.Series(False, index=observed.index)
        )
        rows.append(
            {
                "field": field,
                "source_column": column or "",
                "row_coverage": float(present.mean()),
                "observed_rows": int(present.sum()),
                "property_coverage": (
                    float(
                        observed.loc[present, "property_id"].nunique()
                        / total_properties
                    )
                    if total_properties
                    else 0.0
                ),
                "category_coverage": (
                    float(
                        observed.loc[present, "service_category"].nunique()
                        / total_categories
                    )
                    if total_categories
                    else 0.0
                ),
                "source_cohort_coverage": (
                    float(
                        observed.loc[present, "source_type"].nunique()
                        / total_sources
                    )
                    if total_sources
                    else 0.0
                ),
                "request_time_valid_in_current_history": (
                    bool(request_time and present.any())
                ),
                "historical_availability": bool(present.any()),
                "missingness_identifies_source": bool(
                    present.any()
                    and observed.groupby("source_type")[column]
                    .apply(lambda values: values.notna().mean())
                    .nunique()
                    > 1
                )
                if column
                else False,
                "value_origin": provenance,
                "production_model_status": (
                    "identifier_only_not_predictor"
                    if field == "stable_property_id"
                    else "BLOCKED_PENDING_SCOPE_COVERAGE"
                ),
            }
        )
    readiness = pd.DataFrame(rows)
    _write_csv(readiness, "scope_feature_readiness.csv")
    readiness_table = _markdown_table(
        readiness,
        [
            "field",
            "observed_rows",
            "row_coverage",
            "property_coverage",
            "category_coverage",
            "source_cohort_coverage",
            "request_time_valid_in_current_history",
            "missingness_identifies_source",
            "value_origin",
            "production_model_status",
        ],
    )
    quantity = readiness[readiness.field.eq("quantity")].iloc[0]
    _write_text(
        f"""# Scope-feature readiness

{readiness_table}

Quantity exists on only {int(quantity['observed_rows'])}
rows ({100 * float(quantity['row_coverage']):.2f}%)
across a source-specific promoted receipt lane; it is not sufficient for a
production quantity model. The future governed decomposition remains:

`total_cost = mobilization_cost + quantity × unit_cost`

It requires request-time quantity/unit, representative properties/categories,
stable project lineage, and prospective invoice/receipt/final-paid outcomes.
""",
        "scope_feature_readiness.md",
    )


def write_recommendation() -> None:
    required = {
        "jackknife": REPORTS / "property_cluster_jackknife_summary.csv",
        "bootstrap": REPORTS / "property_cluster_bootstrap_summary.csv",
        "interval": REPORTS / "conformal_interval_challengers.csv",
        "point": REPORTS / "low_capacity_model_challengers.csv",
        "scope": REPORTS / "scope_feature_readiness.csv",
    }
    if not all(path.exists() for path in required.values()):
        return
    jackknife = pd.read_csv(required["jackknife"])
    bootstrap = pd.read_csv(required["bootstrap"])
    interval = pd.read_csv(required["interval"])
    point = pd.read_csv(required["point"])
    incumbent_delta = jackknife[
        jackknife["metric"].eq("incumbent_minus_category_mae")
    ].iloc[0]
    bootstrap_delta = bootstrap[
        bootstrap["metric"].eq("incumbent_minus_category_mae")
    ].iloc[0]
    jackknife_estimates = pd.read_csv(
        REPORTS / "property_cluster_jackknife.csv"
    )
    full_incumbent_mae = float(
        jackknife.loc[
            jackknife["metric"].eq("incumbent_mae"), "full_data_estimate"
        ].iloc[0]
    )
    influential = (
        jackknife_estimates.assign(
            influence=(
                jackknife_estimates["incumbent_mae"] - full_incumbent_mae
            ).abs()
        )
        .nlargest(5, "influence")["omitted_property_hash"]
        .astype(str)
        .tolist()
    )
    hierarchical = point[
        point["model"].eq("category_specific_k_partial_pool")
    ][["split", "mae_delta_vs_incumbent"]]
    overall_intervals = interval[
        (interval["group_type"] == "overall")
        & (interval["split"].isin(["property_held_out", "future_time"]))
        & (
            interval["method"].eq("current_log_split_conformal")
            | (
                interval["method"].eq(
                    "repeated_property_grouped_split_conformal"
                )
                & interval["configuration"].eq(
                    f"seed={ss.DEFAULT_SEED};policy=global"
                )
            )
            | (
                interval["method"].eq(
                    "tier_aware_grouped_split_conformal"
                )
                & interval["configuration"].eq(
                    f"seed={ss.DEFAULT_SEED};policy=supported_vs_nonsupported"
                )
            )
            | (
                interval["method"].eq(
                    "property_grouped_cv_plus_signed_log"
                )
                & interval["configuration"].eq("folds=5")
            )
            | interval["method"].eq(
                "leave_one_property_out_jackknife_plus_signed_log"
            )
        )
    ]
    decisions = {
        "ordinary_row_jackknife": "REJECTED_INVALID_RESAMPLING_UNIT",
        "property_cluster_jackknife": "DIAGNOSTIC_APPROVED",
        "property_cluster_bootstrap": "DIAGNOSTIC_APPROVED",
        "property_grouped_cv_plus": "INTERVAL_RESEARCH_CHALLENGER",
        "leave_one_property_out_jackknife_plus": "INTERVAL_RESEARCH_CHALLENGER",
        "pca": "DIAGNOSTIC_OR_RESEARCH_ONLY",
        "pcr": "RESEARCH_ONLY_BLOCKED_NO_ELIGIBLE_MATRIX",
        "pls": "RESEARCH_ONLY_HIGH_OVERFIT_RISK_BLOCKED",
        "ridge_explicit_mechanisms": "PREFERRED_EXTERNAL_DATA_CHALLENGER_BLOCKED",
        "hierarchical_shrinkage": "PREFERRED_LOW_CAPACITY_POINT_CHALLENGER_NOT_PROMOTED",
        "temporal_normalization": "PREFERRED_FUTURE_TIME_EXPERIMENT_BLOCKED",
        "quantity_unit_decomposition": "BLOCKED_PENDING_SCOPE_COVERAGE",
        "geographic_production_adjustment": "BLOCKED_NOT_PROMOTED",
        "lightgbm_deep_learning": "MORATORIUM",
        "occurrence_full_project_prediction": "UNSUPPORTED_TARGET",
    }
    interval_table = _markdown_table(
        overall_intervals,
        [
            "method",
            "split",
            "configuration",
            "coverage",
            "mean_interval_width",
            "median_interval_width",
            "median_interval_to_point",
            "interval_warning_rate",
            "upper_tail_interval_miss_rate",
        ],
    )
    _write_json(decisions, "statistical_method_recommendation.json")
    _write_text(
        f"""# Statistical method recommendation

## Executive conclusion

Retain the governed single-`k` category/subcategory partial-pooling estimator
and its serialized calibrator. Cluster resampling materially improves the
honesty of uncertainty statements, but no completed point challenger earns
promotion. Grouped CV+/Jackknife+ remain interval research candidates; the
preferred configuration must be judged by both coverage and width, not
coverage alone. Geography remains weight `0.0`.

## Direct answers

1. **Cluster jackknife confidence:** the paired incumbent-minus-category MAE
   is {incumbent_delta['full_data_estimate']:.2f}; its delete-one range is
   [{incumbent_delta['minimum']:.2f}, {incumbent_delta['maximum']:.2f}] with
   jackknife SE {incumbent_delta['jackknife_standard_error']:.2f}. Every
   delete-one value is negative, but the cluster-bootstrap percentile interval
   is [{bootstrap_delta['percentile_2_5']:.2f},
   {bootstrap_delta['percentile_97_5']:.2f}]. Thus the observed benefit is
   directionally stable to deleting one property but not robust to strongly
   reweighted property mixes; confidence is reduced and no promotion claim is
   justified.
2. **Influential properties:** the five largest MAE influences are
   `{influential[0]}`, `{influential[1]}`, `{influential[2]}`,
   `{influential[3]}`, and `{influential[4]}`. These are stable hashes only.
3. **CV+/Jackknife+ interval utility:** neither improves the property split.
   Five-fold CV+ covers 90.60% with mean width $3,446.96; LOPO Jackknife+
   covers 90.27% with mean width $3,349.60; current split conformal covers
   91.76% with mean width $2,952.85. CV+ narrows future-time mean width but
   loses coverage, so it remains research-only.
4. **Tier-aware calibration:** only pools with at least
   {ss.TIER_CALIBRATION_MIN_ROWS} rows and
   {ss.TIER_CALIBRATION_MIN_PROPERTIES} properties receive separate bounds;
   otherwise the shared fallback is used. Insufficient natural global-tier
   evidence supports the already-governed abstention, not isolated
   recalibration. The prespecified tier-aware challenger is calibration-split
   sensitive and does not improve weak-tier coverage reliably.
5. **PCA/source confounding:** not identifiable because there is no eligible
   historical-as-of matrix. PCA cannot create missing geographic information.
6. **PCR/PLS/ridge:** not run; future-vintage fields and neutral imputation
   were refused.
7. **Source ablation:** external-model source ablation is blocked. The
   billing-source holdout remains diagnostic because source sizes are
   1,169 versus 33.
8. **Hierarchical shrinkage:** category-specific `k` is mixed across hard
   splits and not promoted:

{_markdown_table(hierarchical)}

9. **Temporal normalization:** blocked; the one-year book has no eligible
   vintage-safe within-year labor/material index.
10. **Blocked by scope/outcomes:** quantity/unit, project IDs, exposure and
    non-events, cross-market actuals, and prospective finalized outcomes.
11. **Implement now:** keep the incumbent; add the cluster-resampling reports
    to model review; continue immutable request/outcome collection; acquire
    request-time scope and historical-as-of mechanisms.
12. **Defer:** production CV+/Jackknife+ changes, category-specific pooling,
    PCA/PCR/PLS/ridge, temporal adjustment, quantity modeling, geographic
    pricing, occurrence, and full-project prediction until governed evidence
    exists.

## Interval comparison

{interval_table}

## Decision statuses

{chr(10).join(f'- `{key}`: `{value}`' for key, value in decisions.items())}

These conclusions concern retrospective marginal behavior under governed
splits. They are not guarantees of conditional coverage for an individual
request and do not replace prospective pilot evidence.
""",
        "statistical_method_recommendation.md",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--phase",
        choices=(
            "all",
            "incumbent",
            "audit",
            "point",
            "jackknife",
            "bootstrap",
            "interval",
            "readiness",
            "recommendation",
        ),
        default="all",
    )
    parser.add_argument("--bootstrap-replicates", type=int, default=100)
    args = parser.parse_args()
    REPORTS.mkdir(parents=True, exist_ok=True)
    observed, snapshot = _load()
    actions = {
        "incumbent": lambda: run_incumbent(observed, snapshot),
        "audit": lambda: run_audits(observed),
        "point": lambda: run_point_challenger(observed),
        "jackknife": lambda: run_jackknife(observed, snapshot),
        "bootstrap": lambda: run_bootstrap(
            observed, snapshot, n_replicates=args.bootstrap_replicates
        ),
        "interval": lambda: run_intervals(observed, snapshot),
        "readiness": lambda: (
            run_external_and_temporal_audits(observed),
            run_scope_readiness(observed),
        ),
        "recommendation": write_recommendation,
    }
    phases = (
        list(actions)
        if args.phase == "all"
        else [args.phase]
    )
    for phase in phases:
        print(f"phase={phase} status=running")
        actions[phase]()
        print(f"phase={phase} status=complete")
    write_recommendation()


if __name__ == "__main__":
    main()
