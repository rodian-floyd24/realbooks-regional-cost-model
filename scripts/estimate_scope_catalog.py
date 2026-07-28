"""Estimate a predefined Faster Freedom scope with transparent feedback weight.

Examples:
    python scripts/estimate_scope_catalog.py --list
    python scripts/estimate_scope_catalog.py \
        --scope-id kitchen__full_replacement --quantity 1

The command is read-only unless ``--capture`` is supplied. Captured requests
enter the existing private estimate-request store with immutable lineage.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.data.estimate_requests import (
    DEFAULT_STORE_PATH,
    EstimateRequestStore,
)
from realbooks_cost_model.pricing.scope_catalog import (
    DEFAULT_SCOPE_CATALOG_PATH,
    GeographyAdjustment,
    ScopeEstimateRequest,
    build_scope_catalog_request_record,
    estimate_scope_cost,
    load_scope_catalog,
)
from realbooks_cost_model.pricing.scope_evidence import (
    DEFAULT_REALBOOKS_AGGREGATES_PATH,
    DEFAULT_SYNTHETIC_AGGREGATES_PATH,
    load_geography_profiles,
    load_scope_aggregate_frame,
    resolve_scope_geography,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_SCOPE_CATALOG_PATH)
    parser.add_argument("--feedback-store", type=Path, default=DEFAULT_STORE_PATH)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--scope-id")
    parser.add_argument("--quantity", type=float, default=1.0)
    parser.add_argument("--unit")
    parser.add_argument("--location")
    parser.add_argument("--project-id")
    parser.add_argument("--property-id")
    parser.add_argument(
        "--geography-profile",
        default="metro:FL:north-port-sarasota-bradenton",
        help="Static broad-market profile ID from scope_geography_profiles.csv",
    )
    parser.add_argument(
        "--region-multiplier",
        type=float,
        help="Explicit governed override; prefer --geography-profile",
    )
    parser.add_argument(
        "--region-status",
        choices=["not_promoted", "validated_broad_region"],
        default="validated_broad_region",
    )
    parser.add_argument("--region-validation-reference")
    parser.add_argument("--capture", action="store_true")
    args = parser.parse_args()

    catalog = load_scope_catalog(args.catalog)
    if args.list:
        for category in catalog.categories():
            print(category)
            for entry in catalog.scopes_for_category(category):
                print(
                    f"  {entry.scope_id}: {entry.scope_name} — "
                    f"${entry.static_unit_cost:,.2f} per "
                    f"{entry.basis_quantity:g} {entry.unit}"
                )
        return 0
    if not args.scope_id:
        parser.error("--scope-id is required unless --list is used")

    entry = catalog.get(args.scope_id)
    unit = args.unit or entry.unit
    feedback = (
        pd.read_csv(args.feedback_store)
        if args.feedback_store.exists()
        else pd.DataFrame()
    )
    profiles = load_geography_profiles()
    try:
        profile = profiles[args.geography_profile]
    except KeyError as exc:
        parser.error(
            f"unknown --geography-profile {args.geography_profile!r}; "
            f"choose one of {sorted(profiles)}"
        )
        raise AssertionError("unreachable") from exc
    resolution = resolve_scope_geography(entry, profile)
    geography = GeographyAdjustment(
        multiplier=resolution.multiplier,
        status="static_benchmark_prior",
        profile_id=profile.profile_id,
        profile_name=profile.profile_name,
        geography_level=profile.geography_level,
        state=profile.state,
        metro_area=profile.metro_area,
        source_role=profile.source_role,
        source_reference=f"{profile.source_name} | {profile.source_url}",
        state_multiplier=profile.rebased_state_multiplier,
        metro_labor_index=profile.metro_labor_index,
        labor_share_prior=resolution.labor_share_prior,
    )
    if args.region_multiplier is not None:
        geography = GeographyAdjustment(
            multiplier=args.region_multiplier,
            status=args.region_status,
            profile_id=f"override:{args.geography_profile}",
            profile_name=f"Governed override for {profile.profile_name}",
            geography_level=profile.geography_level,
            state=profile.state,
            metro_area=profile.metro_area,
            validation_reference=args.region_validation_reference,
        )
    request = ScopeEstimateRequest(
        scope_id=entry.scope_id,
        quantity=args.quantity,
        unit=unit,
        location=args.location,
        project_id=args.project_id,
        property_id=args.property_id,
        geography=geography,
    )
    estimate = estimate_scope_cost(
        request,
        catalog,
        feedback,
        realbooks_aggregates=load_scope_aggregate_frame(
            DEFAULT_REALBOOKS_AGGREGATES_PATH
        ),
        synthetic_aggregates=load_scope_aggregate_frame(
            DEFAULT_SYNTHETIC_AGGREGATES_PATH
        ),
    )
    response = estimate.model_dump(mode="json")
    if args.capture:
        record = build_scope_catalog_request_record(request, estimate)
        EstimateRequestStore(args.feedback_store).append(record)
        response["estimate_request_id"] = record.estimate_request_id
    print(json.dumps(response, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
