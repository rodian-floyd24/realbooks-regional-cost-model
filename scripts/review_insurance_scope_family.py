#!/usr/bin/env python3
"""Inspect exactly one Insurance source family for local governance review.

This interface is read-only.  It never records a decision, edits a generated
queue, compiles a mapping, or promotes serving.  Use ``--decision-template``
to print a binding skeleton to stdout; save and complete it only in the
authorized private governance boundary.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.pricing.scope_governance_v2 import (  # noqa: E402
    ScopeDisposition,
    build_scope_review_queue_v2,
    dependent_artifacts,
    load_scope_decision_ledger_v2,
    trusted_scope_decision_set_sha256,
    validate_scope_governance_contract,
)


DEFAULT_MAPPING = Path(
    "data/processed/insurance_costbook/insurance_2026_q2_job_scope_mapping.v1.csv"
)
DEFAULT_SOURCE = Path(
    "data/processed/insurance_costbook/insurance_2026_q2_costbook_all_rows.v1.csv"
)
DEFAULT_CANDIDATE_MAPPING = Path(
    "data/processed/insurance_costbook/insurance_scope_decision_compilation.v1/"
    "candidate_mapping.v1.csv"
)
DEFAULT_TARGET_CATALOG = Path("data/reference/faster_freedom_scope_catalog.csv")
DEFAULT_DECISION_LEDGER = Path(
    "data/private/insurance_costbook/scope_family_decisions.v2.jsonl"
)


def _read_family(path: Path, family: str, *, required: bool) -> pd.DataFrame:
    if not path.is_file():
        if required:
            raise SystemExit(f"required local reviewer input is unavailable: {path}")
        return pd.DataFrame()
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, low_memory=False)
    if "duplicate_family_id" not in frame:
        raise SystemExit(f"reviewer input lacks duplicate_family_id: {path}")
    return frame.loc[frame["duplicate_family_id"].eq(family)].copy()


def _read_frame(path: Path, *, required: bool) -> pd.DataFrame:
    if not path.is_file():
        if required:
            raise SystemExit(f"required local reviewer input is unavailable: {path}")
        return pd.DataFrame()
    return pd.read_csv(path, dtype=str, keep_default_na=False, low_memory=False)


def _sha256(path: Path) -> str:
    if not path.is_file():
        raise SystemExit(f"required local reviewer input is unavailable: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_review_payload(
    *,
    family: str,
    mapping_path: Path = DEFAULT_MAPPING,
    source_path: Path = DEFAULT_SOURCE,
    candidate_mapping_path: Path = DEFAULT_CANDIDATE_MAPPING,
    target_catalog_path: Path = DEFAULT_TARGET_CATALOG,
    decision_ledger_path: Path = DEFAULT_DECISION_LEDGER,
) -> dict[str, object]:
    """Build one privacy-bound local reviewer payload."""

    mapping = _read_frame(mapping_path, required=True)
    if "duplicate_family_id" not in mapping:
        raise SystemExit(f"reviewer input lacks duplicate_family_id: {mapping_path}")
    if int(mapping["duplicate_family_id"].eq(family).sum()) != 1:
        raise SystemExit(
            f"family must resolve exactly once in the immutable base mapping: {family}"
        )
    source = _read_frame(source_path, required=True)
    contract = validate_scope_governance_contract()
    graph = contract["downstream_dependency_graph"]
    downstream = dependent_artifacts(
        ("scope_decisions_v2",), dependency_graph=graph
    )
    prior_decisions: dict[str, list[str]] = {}
    for decision in load_scope_decision_ledger_v2(
        decision_ledger_path,
        trusted_decision_set_sha256=trusted_scope_decision_set_sha256(),
    ):
        prior_decisions.setdefault(decision.source_family_key, []).append(
            decision.decision_id
        )
    queue = build_scope_review_queue_v2(
        mapping,
        source_rows=source,
        actual_source_rows_sha256=_sha256(source_path),
        actual_target_catalog_sha256=_sha256(target_catalog_path),
        downstream_artifacts=downstream,
        prior_decisions_by_family=prior_decisions,
    )
    matching = [item for item in queue if item.source_family_key == family]
    if len(matching) != 1:
        raise SystemExit(
            "family must resolve to one current exact variant; source drift is "
            f"queued and requires regenerated mapping: {family}"
        )
    record = matching[0]
    prior = _read_family(candidate_mapping_path, family, required=False)
    prior_lineage: list[dict[str, object]] = []
    if not prior.empty:
        row = prior.iloc[0]
        for field in (
            "candidate_mapping_version",
            "decision_compiler_version",
            "substantive_disposition",
            "governance_status",
            "compiled_relationship_kind",
            "compiled_mapping_status",
            "cross_source_pooling_eligible",
            "human_signoff_required",
            "decision_file_sha256",
            "decision_queue_sha256",
        ):
            if field in prior:
                prior_lineage.append({"field": field, "value": str(row[field])})
    return {
        "interface_version": "insurance-scope-family-review-cli.v2",
        "mode": "read_only_local_non_production",
        "family": record.model_dump(mode="json"),
        "prior_candidate_lineage": prior_lineage,
        "allowed_dispositions": sorted(item.value for item in ScopeDisposition),
        "governance_notice": (
            "component_of and assembly_candidate are relationships only; "
            "no decision automatically rebuilds or promotes downstream artifacts"
        ),
    }


def decision_template(payload: dict[str, object]) -> dict[str, object]:
    family = payload["family"]
    assert isinstance(family, dict)
    return {
        "schema_version": "scope-family-decision.v2",
        "decision_id": "",
        "source_family_key": family["source_family_key"],
        "source_variant_key": family["source_variant_key"],
        "queue_record_sha256": family["queue_record_sha256"],
        "disposition": "",
        "target_scope_id": family["proposed_target_scope_id"],
        "reviewer_id": "",
        "reviewed_at": "",
        "rationale": "",
        "reason_codes": [],
        "compatibility": {
            "unit_compatible": False,
            "grain_compatible": False,
            "action_compatible": False,
            "component_compatible": False,
            "reason_codes": ["reviewer_assessment_required"]
        },
        "effective_from": family["effective_from"],
        "effective_to": family["effective_to"],
        "source_costbook_version": family["source_costbook_version"],
        "source_artifact_sha256": family["source_artifact_sha256"],
        "source_adapter_sha256": family["source_adapter_sha256"],
        "target_catalog_version": family["target_catalog_version"],
        "target_catalog_sha256": family["target_catalog_sha256"],
        "supersedes_decision_id": None,
        "rollback_of_decision_id": None,
        "status": "final",
        "decision_sha256": "generated_only_after_complete_validation"
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--family", required=True)
    parser.add_argument("--mapping", type=Path, default=DEFAULT_MAPPING)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument(
        "--candidate-mapping", type=Path, default=DEFAULT_CANDIDATE_MAPPING
    )
    parser.add_argument("--target-catalog", type=Path, default=DEFAULT_TARGET_CATALOG)
    parser.add_argument(
        "--decision-ledger", type=Path, default=DEFAULT_DECISION_LEDGER
    )
    parser.add_argument("--decision-template", action="store_true")
    args = parser.parse_args()
    payload = build_review_payload(
        family=args.family,
        mapping_path=args.mapping,
        source_path=args.source,
        candidate_mapping_path=args.candidate_mapping,
        target_catalog_path=args.target_catalog,
        decision_ledger_path=args.decision_ledger,
    )
    output = decision_template(payload) if args.decision_template else payload
    print(json.dumps(output, indent=2, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
