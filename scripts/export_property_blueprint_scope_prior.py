#!/usr/bin/env python3
"""Export PropertyBlueprint rows into a dedicated national scope-prior file.

PropertyBlueprint is a national scope-structure prior, not a geographic
observation. This CLI regenerates its rows out of the combined external-seed
batch into ``data/external/property_blueprint_scope_prior.csv`` with explicit
role columns (``geography_precision=national``,
``cost_role=scope_structure_prior``, not-truth / not-geo-validation /
not-geo-coefficient-eligible) while preserving the full scope decomposition and
provenance. It also audits the whole batch for fake ZIP precision.

Offline only; reads the already-emitted CSV (no live network).

Example:
    python scripts/export_property_blueprint_scope_prior.py
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.seed.external_ingestion import seed_roles  # noqa: E402

DEFAULT_INPUT = "data/processed/external_seed_costs.csv"
DEFAULT_OUTPUT = "data/external/property_blueprint_scope_prior.csv"


def _resolve(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else PROJECT_ROOT / p


def export_scope_prior(input_csv: Path, output_csv: Path) -> dict[str, object]:
    with input_csv.open(newline="", encoding="utf-8") as handle:
        all_rows = list(csv.DictReader(handle))

    # Batch-wide guardrail: no row anywhere may assert fake ZIP precision.
    seed_roles.assert_no_fake_zip_precision(all_rows)

    pb_rows = [r for r in all_rows if r.get("source_site") == seed_roles.PROPERTY_BLUEPRINT_SITE]
    if not pb_rows:
        raise ValueError(
            f"No PropertyBlueprint rows found in {input_csv}. Run the ingestion first."
        )

    projected = [seed_roles.scope_prior_row(r) for r in pb_rows]
    base_columns = list(pb_rows[0].keys())
    columns = base_columns + [c for c in seed_roles.SCOPE_PRIOR_ROLE_COLUMNS if c not in base_columns]

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(projected, key=lambda r: (r.get("record_hash") or ""))
    with output_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(ordered)

    return {
        "pb_rows": len(pb_rows),
        "scope_tier": dict(Counter(r["scope_tier"] for r in pb_rows)),
        "quality_tier": dict(Counter(r.get("quality_tier", "") for r in pb_rows)),
        "geo_precision": dict(seed_roles.audit_geography_precision(pb_rows)),
        "distinct_taxonomy_node": len({r["taxonomy_node"] for r in pb_rows}),
        "distinct_taxonomy_category": len({r["taxonomy_category"] for r in pb_rows}),
        "manual_review_required": sum(r.get("manual_review_required") == "True" for r in pb_rows),
        "independent_geo_observations": seed_roles.independent_geo_observation_count(pb_rows),
        "value_min": min(float(r["value"]) for r in pb_rows),
        "value_max": max(float(r["value"]) for r in pb_rows),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", default=DEFAULT_INPUT)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    input_csv, output_csv = _resolve(args.input), _resolve(args.output)
    if not input_csv.exists():
        print(f"error: input batch not found: {input_csv}", file=sys.stderr)
        return 1
    try:
        summary = export_scope_prior(input_csv, output_csv)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"Wrote PropertyBlueprint scope prior: {output_csv}")
    print("Usability summary (national scope-structure prior — NOT geo evidence):")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    print(
        "\nRole: geography_precision=national, cost_role=scope_structure_prior; "
        "not transaction truth, not geo-validation evidence, not eligible for "
        "geographic-coefficient fitting (independent_geo_observations must be 0)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
