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


DEFAULT_CANONICAL = Path("outputs/canonical_expenses/transactions.csv")
DEFAULT_SYNTHETIC = Path("data/synthetic/faster_freedom_scope_synthetic_v1.csv.gz")
DEFAULT_EXTERNAL = Path("data/processed/external_scope_observations.csv")
DEFAULT_OUTPUT = Path("outputs/scope_pricing/construction_price_medians.csv")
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


def build_all_source_medians(
    canonical: Path = DEFAULT_CANONICAL,
    synthetic: Path = DEFAULT_SYNTHETIC,
    external: Path = DEFAULT_EXTERNAL,
) -> pd.DataFrame:
    """Map usable sources and calculate exact and fallback medians."""

    sources = [
            _catalog_observations(),
            _historical_observations(canonical),
            _standardized_external_observations(external),
            _synthetic_observations(synthetic),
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
    args = parser.parse_args()
    result = build_all_source_medians(args.canonical, args.synthetic, args.external)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(args.output, index=False)
    print(f"Wrote {args.output} ({len(result)} median levels)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
