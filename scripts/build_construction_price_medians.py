"""Build construction-aware starting medians from every usable source.

The output is an aggregate pricing artifact. RealBooks rows are mapped only at
the confidence supported by their historical accounting taxonomy. External
inputs must already be normalized to the six-column observation contract.
Synthetic and benchmark rows retain their prior roles in source composition.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from realbooks_cost_model.pricing.construction_taxonomy import (
    build_median_price_table,
    construction_subcategory_for,
    job_type_for,
)
from realbooks_cost_model.pricing.scope_catalog import load_scope_catalog
from realbooks_cost_model.evaluation.property_operations import (
    DEFAULT_OPERATIONAL_STORE,
    CompletionStatus,
    FinalOutcomeRecord,
    ProspectiveEstimateRecord,
    RecordOrigin,
    ScopeAlignmentStatus,
    final_scope_reconciliation_matches,
    read_operational_store,
)
from realbooks_cost_model.governance.median_artifact import (
    MedianInputRecord,
    sha256_file,
    write_median_manifest,
)


DEFAULT_CANONICAL = Path("outputs/canonical_expenses/transactions.csv")
DEFAULT_SYNTHETIC = Path("data/synthetic/faster_freedom_scope_synthetic_v1.csv.gz")
DEFAULT_EXTERNAL = Path("data/processed/external_scope_observations.csv")
DEFAULT_OUTPUT = Path("outputs/scope_pricing/construction_price_medians.csv")
DEFAULT_MANIFEST = Path("outputs/scope_pricing/construction_price_medians.manifest.json")
OBSERVATION_COLUMNS = [
    "scope_id", "construction_subcategory", "job_type",
    "normalized_unit_cost", "source_role", "mapping_confidence",
    "maximum_specificity",
]


def _catalog_observations() -> pd.DataFrame:
    catalog = load_scope_catalog()
    return pd.DataFrame(
        [
            {
                "scope_id": entry.scope_id,
                "construction_subcategory": construction_subcategory_for(
                    entry.material_class, entry.scope_id
                ),
                "job_type": job_type_for(entry.operation, entry.work_action).value,
                "normalized_unit_cost": entry.static_unit_cost,
                "source_role": "static_catalog_prior",
                "mapping_confidence": 1.0,
                "maximum_specificity": "exact_scope_subcategory_job",
            }
            for entry in catalog.entries.values()
        ]
    )


def _historical_observations(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=OBSERVATION_COLUMNS)
    source = pd.read_csv(path, dtype={"zip_code": "string"})
    amount_column = "amount" if "amount" in source else "line_item_amount"
    if amount_column not in source:
        return pd.DataFrame(columns=OBSERVATION_COLUMNS)
    catalog = load_scope_catalog()
    rows: list[dict[str, object]] = []
    for entry in catalog.entries.values():
        # Historical rows have no reliable quantity. Only job-basis scopes can
        # be normalized without inventing a denominator.
        if entry.unit != "job" or entry.basis_quantity != 1:
            continue
        category = str(entry.metadata.get("realbooks_proxy_service_category", ""))
        subcategory = str(entry.metadata.get("realbooks_proxy_sub_category", ""))
        match = source["service_category"].astype(str).eq(category)
        if "sub_category" in source and subcategory:
            match &= source["sub_category"].astype(str).eq(subcategory)
        confidence = (
            0.70
            if entry.metadata.get("realbooks_proxy_match_level") == "subcategory_proxy"
            else 0.45
        )
        for amount in pd.to_numeric(source.loc[match, amount_column], errors="coerce"):
            if pd.isna(amount) or float(amount) <= 0:
                continue
            rows.append(
                {
                    "scope_id": entry.scope_id,
                    "construction_subcategory": construction_subcategory_for(
                        entry.material_class, entry.scope_id
                    ),
                    "job_type": job_type_for(entry.operation, entry.work_action).value,
                    "normalized_unit_cost": float(amount),
                    "source_role": "observed_transaction",
                    "mapping_confidence": confidence,
                    "maximum_specificity": "scope",
                }
            )
    return pd.DataFrame(rows, columns=OBSERVATION_COLUMNS)


def _synthetic_observations(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=OBSERVATION_COLUMNS)
    source = pd.read_csv(path)
    unit_cost = pd.to_numeric(source["simulated_unit_cost"], errors="coerce")
    result = pd.DataFrame(
        {
            "scope_id": source["scope_id"].astype(str),
            "construction_subcategory": source["material_class"].astype(str),
            "job_type": source.apply(
                lambda row: job_type_for(
                    str(row["operation"]), str(row["work_action"])
                ).value,
                axis=1,
            ),
            "normalized_unit_cost": unit_cost,
            "source_role": "synthetic_prior",
            "mapping_confidence": 1.0,
            "maximum_specificity": "exact_scope_subcategory_job",
        }
    )
    return result


def _standardized_external_observations(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=OBSERVATION_COLUMNS)
    source = pd.read_csv(path, dtype={"scope_id": "string"})
    missing = set(OBSERVATION_COLUMNS).difference(source.columns)
    if missing:
        raise ValueError(f"external normalized observations missing: {sorted(missing)}")
    result = source[OBSERVATION_COLUMNS].copy()
    result["source_role"] = "external_benchmark_prior"
    return result


def _operational_outcome_observations(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=OBSERVATION_COLUMNS)
    records = read_operational_store(path)
    estimates = {
        item.operational_estimate_id: item
        for item in (
            ProspectiveEstimateRecord.model_validate(raw)
            for raw in records["estimate"]
        )
        if item.record_origin == RecordOrigin.prospective_live and item.eligible_for_prospective_gates
    }
    rows: list[dict[str, object]] = []
    for raw in records["outcome"]:
        outcome = FinalOutcomeRecord.model_validate(raw)
        estimate = estimates.get(outcome.operational_estimate_id)
        if (
            estimate is None
            or outcome.completion_status != CompletionStatus.completed
            or outcome.scope_aligned_final_amount is None
            or not final_scope_reconciliation_matches(estimate, outcome)
            or outcome.scope_reconciliation.status
            not in {
                ScopeAlignmentStatus.exact_original_scope,
                ScopeAlignmentStatus.reviewed_reconciled,
            }
        ):
            continue
        by_line = {line.line_id: line for line in estimate.scope_lines}
        scope_outcome_ids = [line.scope_line_id for line in outcome.scope_outcomes]
        if len(scope_outcome_ids) != len(set(scope_outcome_ids)):
            continue
        for final in outcome.scope_outcomes:
            line = by_line.get(final.scope_line_id)
            if line is None or not final.accounting_ambiguity_resolved or not final.reviewed_for_median:
                continue
            if final.unit != line.unit:
                continue
            rows.append({
                "scope_id": line.scope_id,
                "construction_subcategory": line.construction_subcategory,
                "job_type": line.job_type,
                "normalized_unit_cost": final.final_amount / final.final_quantity,
                "source_role": "finalized_operational_outcome",
                "mapping_confidence": final.mapping_confidence,
                "maximum_specificity": (
                    "exact_scope_subcategory_job"
                    if line.construction_subcategory and line.job_type
                    else "scope_subcategory" if line.construction_subcategory else "scope"
                ),
            })
    return pd.DataFrame(rows, columns=OBSERVATION_COLUMNS)


def _require_sources(paths: dict[str, Path], allowed_missing: set[str]) -> list[MedianInputRecord]:
    records = []
    for role, path in paths.items():
        present = path.exists()
        required = role not in allowed_missing
        if required and not present:
            raise FileNotFoundError(f"required median input is missing: {role}={path}")
        records.append(MedianInputRecord(
            role=role, path=str(path), required=required, present=present,
            sha256=sha256_file(path) if present else None,
        ))
    return records


def _validate_promotion_record(path: Path, artifact_version: str) -> dict[str, object]:
    if not path.exists():
        raise FileNotFoundError("a recorded evidence-promotion decision is required")
    payload = json.loads(path.read_text())
    required = {"promotion_id", "approved_by", "approved_at", "to_artifact_version"}
    missing = required.difference(payload)
    if missing:
        raise ValueError(f"promotion record missing fields: {sorted(missing)}")
    if payload["to_artifact_version"] != artifact_version:
        raise ValueError("promotion record does not authorize this artifact version")
    if artifact_version == "construction-price-medians.v1":
        raise ValueError("the frozen research-only v1 version cannot be overwritten")
    return payload


def build_all_source_medians(
    canonical: Path = DEFAULT_CANONICAL,
    synthetic: Path = DEFAULT_SYNTHETIC,
    external: Path = DEFAULT_EXTERNAL,
    operational_store: Path = DEFAULT_OPERATIONAL_STORE,
    allowed_missing: set[str] | None = None,
) -> pd.DataFrame:
    """Map usable sources and calculate exact and fallback medians."""

    _require_sources(
        {"historical": canonical, "synthetic": synthetic, "external": external, "operational": operational_store},
        allowed_missing or set(),
    )
    sources = [
            _catalog_observations(),
            _historical_observations(canonical),
            _standardized_external_observations(external),
            _synthetic_observations(synthetic),
            _operational_outcome_observations(operational_store),
    ]
    observations = pd.concat(
        [source for source in sources if not source.empty], ignore_index=True
    )
    result = build_median_price_table(observations)
    result["source_composition"] = result["source_composition"].map(
        lambda value: json.dumps(value, sort_keys=True, separators=(",", ":"))
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--canonical", type=Path, default=DEFAULT_CANONICAL)
    parser.add_argument("--synthetic", type=Path, default=DEFAULT_SYNTHETIC)
    parser.add_argument("--external", type=Path, default=DEFAULT_EXTERNAL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--artifact-version", required=True)
    parser.add_argument("--promotion-record", type=Path, required=True)
    parser.add_argument("--operational-store", type=Path, default=DEFAULT_OPERATIONAL_STORE)
    parser.add_argument("--allow-missing", action="append", choices=["historical", "synthetic", "external", "operational"], default=[])
    args = parser.parse_args()
    promotion = _validate_promotion_record(args.promotion_record, args.artifact_version)
    input_paths = {"historical": args.canonical, "synthetic": args.synthetic, "external": args.external, "operational": args.operational_store}
    input_records = _require_sources(input_paths, set(args.allow_missing))
    result = build_all_source_medians(args.canonical, args.synthetic, args.external, args.operational_store, set(args.allow_missing))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(args.output, index=False)
    manifest = write_median_manifest(
        artifact=args.output, manifest_path=args.manifest,
        artifact_version=args.artifact_version, inputs=input_records,
        row_count=len(result), promotion_id=str(promotion["promotion_id"]),
        promotion_record_sha256=sha256_file(args.promotion_record),
    )
    print(f"Wrote {args.output} ({len(result)} median levels; sha256={manifest.artifact_sha256})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
