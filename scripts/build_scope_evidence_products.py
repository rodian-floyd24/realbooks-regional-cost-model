"""Build scope-level geography, RealBooks aggregate, and synthetic products.

Outputs:

- tracked public profile table:
  ``data/reference/scope_geography_profiles.csv``;
- private/local descriptive RealBooks proxy aggregates:
  ``outputs/canonical_expenses/faster_freedom_scope_realbooks_aggregates.csv``;
- tracked K5-free scope-aligned synthetic rows and aggregates under
  ``data/synthetic/``.

Historical RealBooks rows predate ``scope_id`` and therefore enter only through
versioned descriptive proxy mappings. They never earn direct dynamic weight.
Synthetic rows use the exact new scope contract but remain scenario priors with
zero observed-data credibility.
"""

from __future__ import annotations

import argparse
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

import pandas as pd


REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.pricing.scope_catalog import load_scope_catalog  # noqa: E402
from realbooks_cost_model.pricing.scope_evidence import (  # noqa: E402
    DEFAULT_GEOGRAPHY_PROFILES_PATH,
    DEFAULT_REALBOOKS_AGGREGATES_PATH,
    DEFAULT_SYNTHETIC_AGGREGATES_PATH,
    DEFAULT_SYNTHETIC_SCOPE_PATH,
    GEOGRAPHY_PROFILE_VERSION,
    GeographyPriorProfile,
    REALBOOKS_AGGREGATE_VERSION,
    SYNTHETIC_SCOPE_VERSION,
    build_geography_profiles,
    build_realbooks_scope_aggregates,
    build_scope_aligned_synthetic,
    build_synthetic_scope_aggregates,
)


DEFAULT_STATE_PRIORS = (
    REPO / "data/reference/cost_to_renovate_state_multiplier_priors.csv"
)
DEFAULT_WAGE_INDEX = REPO / "data/reference/oews_fl_metro_wage_index.csv"
DEFAULT_REALBOOKS_TRANSACTIONS = (
    REPO / "data/processed/k5_canonical_transactions.csv"
)
DEFAULT_MANIFEST = (
    REPO / "data/synthetic/faster_freedom_scope_synthetic_v1.manifest.json"
)
DEFAULT_ROWS_PER_SCOPE_PROFILE = 6
DEFAULT_SEED = 20260728


def _csv_bytes(frame: pd.DataFrame) -> bytes:
    buffer = io.StringIO()
    frame.to_csv(buffer, index=False, lineterminator="\n")
    return buffer.getvalue().encode("utf-8")


def _gzip_bytes(frame: pd.DataFrame) -> bytes:
    raw = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as stream:
        stream.write(_csv_bytes(frame))
    return raw.getvalue()


def _sha256_bytes(payload: bytes) -> str:
    return sha256(payload).hexdigest()


def _write_or_check(path: Path, payload: bytes, *, check: bool) -> None:
    if check:
        if not path.exists():
            raise FileNotFoundError(path)
        if path.read_bytes() != payload:
            raise SystemExit(f"{path.relative_to(REPO)} is stale")
        print(f"current: {path.relative_to(REPO)}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    print(f"wrote: {path.relative_to(REPO)}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-priors", type=Path, default=DEFAULT_STATE_PRIORS)
    parser.add_argument("--wage-index", type=Path, default=DEFAULT_WAGE_INDEX)
    parser.add_argument(
        "--realbooks-transactions",
        type=Path,
        default=DEFAULT_REALBOOKS_TRANSACTIONS,
    )
    parser.add_argument(
        "--geography-output",
        type=Path,
        default=DEFAULT_GEOGRAPHY_PROFILES_PATH,
    )
    parser.add_argument(
        "--realbooks-output",
        type=Path,
        default=DEFAULT_REALBOOKS_AGGREGATES_PATH,
    )
    parser.add_argument(
        "--synthetic-output",
        type=Path,
        default=DEFAULT_SYNTHETIC_SCOPE_PATH,
    )
    parser.add_argument(
        "--synthetic-aggregates-output",
        type=Path,
        default=DEFAULT_SYNTHETIC_AGGREGATES_PATH,
    )
    parser.add_argument("--manifest-output", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument(
        "--rows-per-scope-profile",
        type=int,
        default=DEFAULT_ROWS_PER_SCOPE_PROFILE,
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--skip-realbooks", action="store_true")
    parser.add_argument("--check", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    catalog = load_scope_catalog()
    state_priors = pd.read_csv(args.state_priors, dtype={"state": "string"})
    wage_index = pd.read_csv(args.wage_index)
    geography = build_geography_profiles(state_priors, wage_index)
    geography_payload = _csv_bytes(geography)
    profile_models = {
        profile.profile_id: profile
        for profile in (
            GeographyPriorProfile(
                **{
                    key: (None if pd.isna(value) else value)
                    for key, value in raw.items()
                }
            )
            for raw in geography.to_dict(orient="records")
        )
    }

    synthetic = build_scope_aligned_synthetic(
        catalog,
        profile_models,
        rows_per_scope_profile=args.rows_per_scope_profile,
        seed=args.seed,
    )
    synthetic_aggregates = build_synthetic_scope_aggregates(synthetic)
    synthetic_payload = _gzip_bytes(synthetic)
    aggregate_payload = _csv_bytes(synthetic_aggregates)

    manifest = {
        "artifact_version": SYNTHETIC_SCOPE_VERSION,
        "catalog_version": catalog.version,
        "geography_profile_version": GEOGRAPHY_PROFILE_VERSION,
        "realbooks_aggregate_version": REALBOOKS_AGGREGATE_VERSION,
        "seed": args.seed,
        "rows_per_scope_profile": args.rows_per_scope_profile,
        "scope_count": len(catalog.entries),
        "geography_profile_count": len(profile_models),
        "synthetic_row_count": len(synthetic),
        "synthetic_aggregate_row_count": len(synthetic_aggregates),
        "realbooks_rows_used_to_generate_synthetic": 0,
        "eligible_for_dynamic_weight": False,
        "model_role": "synthetic_scope_scenario_prior",
        "inputs": {
            "scope_catalog": "data/reference/faster_freedom_scope_catalog.csv",
            "state_priors": "data/reference/cost_to_renovate_state_multiplier_priors.csv",
            "wage_index": "data/reference/oews_fl_metro_wage_index.csv",
        },
        "artifacts": {
            "synthetic_rows": {
                "path": str(args.synthetic_output.relative_to(REPO)),
                "sha256": _sha256_bytes(synthetic_payload),
            },
            "synthetic_aggregates": {
                "path": str(args.synthetic_aggregates_output.relative_to(REPO)),
                "sha256": _sha256_bytes(aggregate_payload),
            },
            "geography_profiles": {
                "path": str(args.geography_output.relative_to(REPO)),
                "sha256": _sha256_bytes(geography_payload),
            },
        },
    }
    manifest_payload = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )

    _write_or_check(args.geography_output, geography_payload, check=args.check)
    _write_or_check(args.synthetic_output, synthetic_payload, check=args.check)
    _write_or_check(
        args.synthetic_aggregates_output,
        aggregate_payload,
        check=args.check,
    )
    _write_or_check(args.manifest_output, manifest_payload, check=args.check)

    if not args.skip_realbooks:
        if not args.realbooks_transactions.exists():
            if args.check:
                print("skipped: private/local RealBooks aggregate input unavailable")
            else:
                raise FileNotFoundError(args.realbooks_transactions)
        else:
            transactions = pd.read_csv(
                args.realbooks_transactions,
                dtype={"zip_code": "string"},
            )
            realbooks = build_realbooks_scope_aggregates(transactions, catalog)
            _write_or_check(
                args.realbooks_output,
                _csv_bytes(realbooks),
                check=args.check,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
