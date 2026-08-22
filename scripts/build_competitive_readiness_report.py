"""Build the honest competitive-evaluation readiness report from governed inputs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from realbooks_cost_model.data.gold_set import gold_set_readiness, load_gold_set


ROOT = Path(__file__).resolve().parents[1]
REPORT_VERSION = "competitive-rehab-readiness-report.v1"
CANDIDATES = (
    "active_calculator",
    "global_robust_median",
    "controlled_scope_median",
    "hierarchical_scope_median",
    "partial_pooled_scope",
    "faster_freedom_allowance",
    "realbooks_typical_cost_allowance",
    "insurance_assembly",
    "public_benchmark",
    "contractor_quote",
    "accepted_contractor_bid",
    "approved_contract",
    "final_paid_amount",
)


def build() -> tuple[pd.DataFrame, dict[str, object], str]:
    registry = pd.read_csv(
        ROOT / "data/reference/rehab_priority_scope_registry.v1.csv", dtype=str
    )
    priority = registry.loc[registry["priority_tier"].eq("priority"), "scope_id"].tolist()
    template = ROOT / "data/templates/reviewed_rehab_gold_set_intake.v1.csv"
    observations = load_gold_set(template)
    readiness = gold_set_readiness(observations, priority_scope_ids=priority)
    assembly = json.loads(
        (ROOT / "data/reference/insurance_installed_assemblies.v1.json").read_text(encoding="utf-8")
    )
    expansion = pd.read_csv(ROOT / "reports/rehab_scope_expansion_queue.v1.csv", dtype=str)
    candidate_results = {
        candidate: {
            "status": "NOT_EVALUATED",
            "reason": "no_reviewed_nonsynthetic_scope_aligned_outcome_truth",
            "metrics": None,
        }
        for candidate in CANDIDATES
    }
    payload: dict[str, object] = {
        "report_version": REPORT_VERSION,
        "status": "NOT_READY",
        "reviewed_gold_set_observations": len(observations),
        "reviewed_original_scope_final_paid_observations": 0,
        "priority_scope_count": len(priority),
        "priority_scopes_with_evaluation_support": 0,
        "candidate_results": candidate_results,
        "promotion_gate": {
            "policy_version": "competitive-rehab-promotion-gates.v1",
            "status": "not_eligible",
            "eligible_for_human_review": False,
            "automatic_production_promotion": False,
            "failure_reasons": [
                "no_reviewed_outcome_truth",
                "no_eligible_incumbent_comparison",
                "interval_coverage_not_evaluated",
                "tail_risk_not_evaluated",
                "source_diversity_not_demonstrated",
            ],
        },
        "insurance_assemblies": {
            "complete": int(assembly["actual_complete_assembly_count"]),
            "blocked": len(assembly["definitions"]),
            "blockers": assembly["blockers"],
        },
        "scope_expansion": {
            "nonpriority_scope_count": len(expansion),
            "eligible_for_human_review": int(expansion["status"].eq("eligible_for_human_review").sum()),
            "not_ready": int(expansion["status"].eq("NOT_READY").sum()),
        },
        "readiness": {
            "functional_calculator": "READY_FOR_RESEARCH_USE",
            "benchmark_evaluation_harness": "READY_FOR_REVIEWED_DATA",
            "production_pricing": "NOT_READY",
            "geography": "NOT_READY_PROVISIONAL_POST_MODEL_BENCHMARK_ONLY",
            "outcome_data": "NOT_READY_ZERO_REVIEWED_GOLD_SET_ROWS",
            "competitor_superiority_claim": "NOT_AUTHORIZED",
        },
    }
    priority_names = registry.loc[
        registry["priority_tier"].eq("priority"), ["rank", "scope_id", "scope_name", "selection_reasons"]
    ]
    lines = [
        "# Competitive rehab calculator readiness",
        "",
        f"Report version: `{REPORT_VERSION}`",
        "",
        "## Current decision",
        "",
        "`NOT_READY` for production pricing or competitor-superiority claims. The multi-scope calculator is functional for research planning and the evaluation harness is ready to ingest reviewed observations, but the actual reviewed gold set contains zero rows.",
        "",
        "## Priority scopes",
        "",
    ]
    for row in priority_names.to_dict(orient="records"):
        lines.append(f"{int(row['rank'])}. `{row['scope_id']}` — {row['scope_name']}")
    lines.extend(
        [
            "",
            "Selection is deterministic from controlled unit readiness, reviewed public-benchmark coverage, prior dollar exposure, canonical partition availability, and the versioned investor-turn business-importance policy. Historical frequency is marked unavailable rather than inferred from allowances or priors.",
            "",
            "## Actual gold-set readiness",
            "",
            "Reviewed nonsynthetic observations: **0**. Original-scope final-paid observations: **0**. Every priority scope is `NOT_READY`; collection goals are not reported as achieved support.",
            "",
            "## Insurance assemblies",
            "",
            f"Complete: **{assembly['actual_complete_assembly_count']}**. Blocked definitions: **{len(assembly['definitions'])}** (vinyl siding and junk-removal/demolition). Pending or rejected mappings are excluded.",
            "",
            "## Candidate comparison and promotion gates",
            "",
            "All registered candidates are `NOT_EVALUATED` because there is no admissible reviewed outcome truth. No MAE, MdAPE, tail-risk, interval-coverage, or superiority result is claimed. The promotion gate is `not_eligible`, and even a future computed pass can only produce `eligible_for_human_review`.",
            "",
            "## Scope expansion",
            "",
            f"All **{len(expansion)}** nonpriority scopes remain `NOT_READY`. The ranked CSV identifies missing reviewed mappings, assemblies, benchmarks, source diversity, outcomes, leakage-safe evaluation, tail-risk evaluation, and human review.",
            "",
            "## Readiness distinctions",
            "",
            "- Functional calculator: `READY_FOR_RESEARCH_USE`",
            "- Benchmark evaluation harness: `READY_FOR_REVIEWED_DATA`",
            "- Production pricing: `NOT_READY`",
            "- Geography: `NOT_READY`; provisional post-model state benchmark only",
            "- Outcome data: `NOT_READY`; zero reviewed gold-set rows",
            "- Competitor superiority claim: `NOT_AUTHORIZED`",
            "",
        ]
    )
    return readiness, payload, "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    readiness, payload, markdown = build()
    outputs = {
        ROOT / "reports/reviewed_gold_set_readiness.v1.csv": readiness.to_csv(index=False, lineterminator="\n"),
        ROOT / "reports/competitive_rehab_readiness.v1.json": json.dumps(payload, indent=2, sort_keys=True) + "\n",
        ROOT / "reports/competitive_rehab_readiness.v1.md": markdown,
    }
    for path, text in outputs.items():
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != text:
                raise SystemExit(f"generated competitive readiness artifact is stale: {path}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

