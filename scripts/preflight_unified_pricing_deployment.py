#!/usr/bin/env python3
"""Fail-closed preflight and UI-neutral smoke for the configured calculator lane."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
for entry in (str(ROOT), str(SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from app.unified_pricing_calculator import (  # noqa: E402
    CalculatorAssets,
    CalculatorSetupError,
    GOVERNED_RECOMMENDATION,
    INTERNAL_RESEARCH,
    configured_serving_asset_mode,
    estimate_choice,
    load_serving_assets,
    pricing_request_fingerprint,
)


class DeploymentPreflightError(ValueError):
    """Raised when validated assets cannot prove the required smoke behavior."""


def smoke_calculator_assets(assets: CalculatorAssets) -> dict[str, Any]:
    """Exercise research, governed abstention, and stale-result invalidation."""

    selected = None
    research = None
    for _, choice in assets.choices.sort_values(
        ["compatibility_partition", "controlled_scope_key"],
        kind="mergesort",
    ).iterrows():
        candidate = estimate_choice(
            assets,
            choice,
            quantity=1.0,
            serving_mode=INTERNAL_RESEARCH,
        )
        if candidate.status == "estimated":
            selected = choice
            research = candidate
            break
    if selected is None or research is None:
        raise DeploymentPreflightError(
            "configured assets have no supported internal-research estimate"
        )
    if research.trust_label not in {"Candidate estimate", "Planning prior"}:
        raise DeploymentPreflightError(
            "internal-research result has an unsupported trust label"
        )

    governed = estimate_choice(
        assets,
        selected,
        quantity=1.0,
        serving_mode=GOVERNED_RECOMMENDATION,
    )
    if governed.status != "abstained":
        raise DeploymentPreflightError(
            "governed mode selected an unpromoted pricing head"
        )
    if any(
        value is not None
        for value in (
            governed.unit_estimate,
            governed.extended_estimate,
        )
    ):
        raise DeploymentPreflightError(
            "governed abstention exposed an unpromoted monetary result"
        )
    blockers = governed.lineage.get("production_blockers")
    if not isinstance(blockers, list) or not blockers:
        raise DeploymentPreflightError(
            "governed abstention lacks actionable production blockers"
        )

    first = pricing_request_fingerprint(
        assets,
        selected,
        quantity=1.0,
        serving_mode=INTERNAL_RESEARCH,
    )
    changed = pricing_request_fingerprint(
        assets,
        selected,
        quantity=2.0,
        serving_mode=INTERNAL_RESEARCH,
    )
    if first == changed:
        raise DeploymentPreflightError(
            "pricing-input change did not invalidate the result fingerprint"
        )

    return {
        "choice_count": int(len(assets.choices)),
        "research": {
            "status": research.status,
            "trust_label": research.trust_label,
            "selected_head": research.lineage.get("selected_head"),
        },
        "governed": {
            "status": governed.status,
            "abstention_reason": governed.abstention_reason,
            "selected_head": governed.lineage.get("selected_head"),
            "production_blockers": blockers,
            "monetary_result_exposed": False,
        },
        "stale_result_invalidation": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="exercise research labeling, governed abstention, and invalidation",
    )
    args = parser.parse_args(argv)
    mode = configured_serving_asset_mode()
    try:
        assets = load_serving_assets()
        result: dict[str, Any] = {
            "asset_mode": mode,
            "preflight": "ready",
        }
        if args.smoke:
            result["smoke"] = smoke_calculator_assets(assets)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except (CalculatorSetupError, DeploymentPreflightError) as exc:
        # Public deployment errors are deliberately path-free. Loader messages
        # name the missing control, not its local filesystem location.
        print(f"deployment preflight BLOCKED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
