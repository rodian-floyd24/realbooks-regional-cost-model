#!/usr/bin/env python3
"""Build the unified, target-aware RealBooks pricing evidence table."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPOSITORY_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from realbooks_cost_model.pricing.canonical_evidence import (
    CanonicalEvidenceError,
    KNOWN_SOURCES,
    RequiredPricingSourceMissing,
    build_canonical_pricing_evidence_from_paths,
    write_canonical_pricing_evidence,
)
from realbooks_cost_model.pricing.scope_governance_v2 import (
    DEFAULT_SCOPE_DECISION_LEDGER_PATH,
    ScopeGovernanceError,
    trusted_scope_decision_set_sha256,
    validate_scope_state_ledger_binding_v2,
)


DEFAULT_INSURANCE = (
    REPOSITORY_ROOT
    / "data/processed/insurance_costbook/insurance_2026_q2_costbook_all_rows.v1.csv"
)
DEFAULT_INSURANCE_SCOPE_MAPPING = (
    REPOSITORY_ROOT
    / "data/processed/insurance_costbook/insurance_2026_q2_job_scope_mapping.v1.csv"
)
DEFAULT_INSURANCE_SCOPE_CANDIDATE_MAPPING = (
    REPOSITORY_ROOT
    / "data/processed/insurance_costbook/insurance_scope_decision_compilation.v1"
    / "candidate_mapping.v1.csv"
)
DEFAULT_INSURANCE_SCOPE_DECISION_SUMMARY = (
    REPOSITORY_ROOT
    / "data/processed/insurance_costbook/insurance_scope_decision_compilation.v1"
    / "summary.v1.json"
)
STALE_FASTER_FREEDOM = (
    REPOSITORY_ROOT / "data/reference/faster_freedom_scope_catalog.csv"
)
ADJUSTED_FASTER_FREEDOM = (
    REPOSITORY_ROOT
    / "data/reference/faster_freedom_scope_catalog_cpi_2026_06.v1.csv"
)
DEFAULT_FASTER_FREEDOM = (
    ADJUSTED_FASTER_FREEDOM
    if ADJUSTED_FASTER_FREEDOM.is_file()
    else STALE_FASTER_FREEDOM
)
DEFAULT_K5 = (
    REPOSITORY_ROOT / "outputs/canonical_expenses/transactions.csv"
)
DEFAULT_CROSSWALK = (
    REPOSITORY_ROOT
    / "data/crosswalks/realbooks_scope_to_rehab_property_crosswalk.v1.csv"
)
DEFAULT_REALBOOKS_SCOPE_CATALOG = (
    REPOSITORY_ROOT / "data/reference/faster_freedom_scope_catalog.csv"
)
DEFAULT_SOURCE_INPUT_MANIFEST = (
    REPOSITORY_ROOT / "data/manifests/unified_pricing_source_inputs.v1.json"
)
DEFAULT_SCOPE_GOVERNANCE_STATE = (
    REPOSITORY_ROOT / "data/manifests/scope_mapping_governance_state.v2.json"
)
DEFAULT_OUTPUT = (
    REPOSITORY_ROOT
    / "data/processed/pricing/canonical_pricing_evidence.v1.csv"
)
DEFAULT_SUMMARY = (
    REPOSITORY_ROOT
    / "data/processed/pricing/canonical_pricing_evidence_summary.v1.json"
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Unify Insurance, Faster Freedom, K5, and RealBooks pricing evidence "
            "without pooling incompatible target grains. Governed required sources "
            "fail closed for release writes."
        )
    )
    parser.add_argument("--insurance", type=Path, default=DEFAULT_INSURANCE)
    parser.add_argument(
        "--insurance-scope-mapping",
        type=Path,
        default=DEFAULT_INSURANCE_SCOPE_MAPPING,
        help=(
            "Governed item-family bridge from Insurance evidence into the "
            "existing Faster Freedom scope catalog."
        ),
    )
    parser.add_argument(
        "--insurance-scope-candidate-mapping",
        type=Path,
        default=DEFAULT_INSURANCE_SCOPE_CANDIDATE_MAPPING,
        help=(
            "Compiled, versioned overlay of reviewed exact, component, assembly, "
            "reject, and defer decisions. It never replaces the immutable base mapping."
        ),
    )
    parser.add_argument(
        "--insurance-scope-decision-summary",
        type=Path,
        default=DEFAULT_INSURANCE_SCOPE_DECISION_SUMMARY,
        help="Hash-bound accepted compilation summary for the candidate mapping.",
    )
    parser.add_argument(
        "--faster-freedom",
        "--faster-freedom-adjusted",
        dest="faster_freedom",
        type=Path,
        default=DEFAULT_FASTER_FREEDOM,
        help=(
            "Governed CPI-adjusted Faster Freedom catalog. A stale catalog is "
            "retained but quarantined."
        ),
    )
    parser.add_argument("--k5", type=Path, default=DEFAULT_K5)
    parser.add_argument(
        "--realbooks-export",
        type=Path,
        default=None,
        help="Authorized separated-JSON RealBooks rehab export (optional/private).",
    )
    parser.add_argument(
        "--realbooks-crosswalk", type=Path, default=DEFAULT_CROSSWALK
    )
    parser.add_argument(
        "--realbooks-reviewed-item-sidecar",
        type=Path,
        default=None,
        help=(
            "Governed item-level RealBooks semantic decisions. The sidecar is "
            "validated and overlaid only in memory; the source export is unchanged."
        ),
    )
    parser.add_argument(
        "--realbooks-scope-catalog",
        type=Path,
        default=DEFAULT_REALBOOKS_SCOPE_CATALOG,
        help="Governed scope catalog used to validate the reviewed sidecar.",
    )
    parser.add_argument(
        "--source-input-manifest",
        type=Path,
        default=DEFAULT_SOURCE_INPUT_MANIFEST,
        help=(
            "Tracked four-source hash/count contract. Present source artifacts "
            "must match it byte-for-byte; path substitution is hash-bound."
        ),
    )
    parser.add_argument(
        "--require-source",
        action="append",
        default=[],
        choices=sorted(KNOWN_SOURCES),
        help="Fail closed if this source is absent; repeat for multiple sources.",
    )
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help=(
            "Permit a diagnostic build with governed required sources absent. "
            "This is allowed only with --check and never writes a v1 artifact."
        ),
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate and summarize without writing artifacts.",
    )
    return parser


def _validate_scope_governance_state() -> None:
    """Refuse canonical rebuilds after any unintegrated v2 mapping decision."""

    try:
        state = json.loads(
            DEFAULT_SCOPE_GOVERNANCE_STATE.read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise CanonicalEvidenceError(
            "scope mapping governance state is missing or unreadable"
        ) from exc
    if state.get("schema_version") != "scope-mapping-governance-state.v2":
        raise CanonicalEvidenceError("scope mapping governance state is unsupported")
    try:
        validate_scope_state_ledger_binding_v2(
            state,
            ledger_path=DEFAULT_SCOPE_DECISION_LEDGER_PATH,
            trusted_decision_set_sha256=(
                trusted_scope_decision_set_sha256()
            ),
        )
    except ScopeGovernanceError as exc:
        raise CanonicalEvidenceError(str(exc)) from exc
    ledger = state.get("decision_ledger")
    queue = state.get("queue")
    compiled = state.get("compiled_candidate")
    if not all(isinstance(value, dict) for value in (ledger, queue, compiled)):
        raise CanonicalEvidenceError("scope mapping governance state is malformed")
    if queue.get("unseen_or_stale_binding_count") != 0:
        raise CanonicalEvidenceError(
            "source mapping drift must be reviewed before canonical rebuild"
        )
    if ledger.get("decision_count") != 0 or compiled.get(
        "canonical_rebuild_allowed"
    ) is not True:
        raise CanonicalEvidenceError(
            "v2 scope decisions require an exact materialized active crosswalk "
            "and complete downstream invalidation before canonical rebuild"
        )


def main() -> int:
    args = _parser().parse_args()
    if args.allow_partial and not args.check:
        print("ERROR: --allow-partial is diagnostic-only and requires --check", file=sys.stderr)
        return 2
    try:
        _validate_scope_governance_state()
        result = build_canonical_pricing_evidence_from_paths(
            insurance_path=args.insurance,
            insurance_scope_mapping_path=args.insurance_scope_mapping,
            insurance_scope_candidate_mapping_path=(
                args.insurance_scope_candidate_mapping
            ),
            insurance_scope_decision_summary_path=(
                args.insurance_scope_decision_summary
            ),
            faster_freedom_path=args.faster_freedom,
            k5_path=args.k5,
            realbooks_export_path=args.realbooks_export,
            realbooks_crosswalk_path=args.realbooks_crosswalk,
            realbooks_reviewed_item_sidecar_path=(
                args.realbooks_reviewed_item_sidecar
            ),
            realbooks_scope_catalog_path=args.realbooks_scope_catalog,
            required_sources=args.require_source,
            source_input_manifest_path=args.source_input_manifest,
            allow_partial_sources=args.allow_partial,
        )
        if not args.check:
            write_canonical_pricing_evidence(
                result,
                table_path=args.output,
                summary_path=args.summary,
                overwrite=args.overwrite,
            )
    except (CanonicalEvidenceError, RequiredPricingSourceMissing, FileExistsError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result.summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
