"""Operator-handoff regressions for the unified-pricing release lane."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

import pytest

from realbooks_cost_model.pricing.release_governance import (
    EXPECTED_TUNABLE_PARAMETERS,
    validate_governance_policy,
)


ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "data/manifests/unified_pricing_release.v2.json"


def _is_git_worktree() -> bool:
    result = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0 and result.stdout.strip() == "true"


def test_operator_runbook_exists_and_is_linked_from_readme() -> None:
    runbook = ROOT / "docs/operations/UNIFIED_PRICING_RUNBOOK.md"
    assert runbook.is_file()
    assert "docs/operations/UNIFIED_PRICING_RUNBOOK.md" in (
        ROOT / "README.md"
    ).read_text(encoding="utf-8")


def test_readme_leads_with_the_internal_calculator_handoff() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    prefix = readme.split(
        "<!-- BEGIN GENERATED UNIFIED PRICING RELEASE TRUTH -->", maxsplit=1
    )[0]
    required_headings = [
        "## What the calculator does",
        "## Launch",
        "## Sample project",
        "## Current limitations",
        "## Report problems",
    ]

    positions = [prefix.index(heading) for heading in required_headings]
    assert positions == sorted(positions)
    assert (
        "REALBOOKS_PRICING_ASSET_MODE=private_local "
        "python scripts/run_unified_pricing_app.py -- --server.headless true"
    ) in prefix
    for scope in (
        "Roof (tear off)",
        "Luxury Vinyl Plank",
        "Ceilings & Walls",
        "Full Bathroom Replacement",
        "Water Heater",
    ):
        assert scope in prefix
    assert "planning estimates, not contractor quotes" in prefix


def test_operator_documents_use_current_release_population_and_versions() -> None:
    release = json.loads(RELEASE.read_text(encoding="utf-8"))
    population = release["population"]
    architecture = release["architecture"]
    expected = {
        f"{population['source_record_count']:,}",
        f"{population['evidence_record_count']:,}",
        f"{population['estimator_eligible_count']:,}",
        architecture["streamlit_calculator_version"],
        architecture["streamlit_allowance_calculation_version"],
    }
    for relative in (
        "README.md",
        "docs/CURRENT_STATE.md",
        "docs/MODEL_CARD.md",
        "docs/operations/UNIFIED_PRICING_RUNBOOK.md",
        "docs/architecture/unified_pricing_estimator.md",
        "docs/methodology/unified_pricing_evidence_and_estimator.md",
        "docs/adr/0021-one-source-aware-pricing-table-and-governed-estimator.md",
    ):
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert expected <= set(text.split()) | {
            token.strip("`.,;:()") for token in text.split()
        }, relative
        assert "53,079" not in text
        assert "19,449" not in text
        assert "33,630" not in text


def test_pdf_assertion_dependency_is_declared_in_supported_test_environment() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    dev = project["optional-dependencies"]["dev"]
    assert any(requirement.casefold().startswith("pypdf") for requirement in dev)
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert "pypdf" in requirements.casefold()


def test_ci_uses_pinned_constraints_and_ruff_gate() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    dev = project["optional-dependencies"]["dev"]
    assert any(requirement.casefold().startswith("ruff") for requirement in dev)

    constraints = (ROOT / "constraints/python-3.12.txt").read_text(
        encoding="utf-8"
    )
    for package in ("numpy", "pandas", "pytest", "ruff", "streamlit"):
        assert f"{package}==" in constraints.casefold()

    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "pip install -c constraints/python-3.12.txt -e \".[dev]\"" in workflow
    assert "run: ruff check ." in workflow


def test_stale_july_status_documents_are_archived() -> None:
    assert not (ROOT / "COMPLETION_REPORT.md").exists()
    assert not (ROOT / "docs/NEXT_STEPS_PLAN.md").exists()
    for relative in (
        "docs/archive/reliability_loop/COMPLETION_REPORT_NEXT_STEPS_2026-07-11.md",
        "docs/archive/reliability_loop/NEXT_STEPS_PLAN_2026-07-10.md",
    ):
        document = (ROOT / relative).read_text(encoding="utf-8")
        assert "Archived 2026-08-25" in document
        assert "not current release status" in document or "process history" in document


def test_release_has_versioned_machine_readable_governance_policy() -> None:
    release = json.loads(RELEASE.read_text(encoding="utf-8"))
    policy_record = release["governance_policy"]
    policy_path = ROOT / policy_record["path"]
    assert policy_path.is_file()
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    assert policy["policy_version"] == policy_record["version"]
    assert hashlib.sha256(policy_path.read_bytes()).hexdigest() == policy_record["sha256"]
    assert {
        "category_quorum",
        "head_promotion",
        "tunable_parameters",
        "reviewer_roles",
        "decision_binding",
        "rollback",
        "execution_lanes",
    } <= set(policy)
    assert policy["tunable_parameters"] == list(EXPECTED_TUNABLE_PARAMETERS)
    assert all(
        record["production_change_requires_review"] is True
        and record["automatic_change_allowed"] is False
        for record in policy["tunable_parameters"]
    )
    category_quorum = policy["category_quorum"]
    assert category_quorum["category_evidence_quorum_status"] == (
        "defined_by_versioned_independent_identifier_policy"
    )
    assert category_quorum["evidence_quorum_policy_path"] == (
        "data/reference/pricing_evidence_quorum_policy.v1.json"
    )
    assert category_quorum["evidence_quorum_policy_version"] == (
        "pricing-evidence-quorum-policy.2026-08.v1"
    )
    assert category_quorum["quorum_is_automatic_approval"] is False
    assert category_quorum[
        "category_addition_without_defined_evidence_quorum_allowed"
    ] is False
    assert category_quorum["governed_uses"] == [
        "display_only",
        "planning_prior",
        "internal_candidate",
        "production_promotion_review",
    ]


@pytest.mark.parametrize(
    ("parameter_name", "field", "replacement"),
    [
        ("contingency_rate", "current_value", "0.99"),
        ("contingency_rate", "version", "fabricated-tuning.v999"),
        ("state_adjustment", "current_value", "fabricated-state-table.v999"),
        ("state_adjustment", "version", "fabricated-governance.v999"),
        ("evaluation_fraction", "current_value", "0.30"),
        ("minimum_fit_rows", "current_value", "1"),
        ("prior_anchor_source_mass_factor", "current_value", "1.00"),
        (
            "minimum_training_families_for_internal_candidate",
            "current_value",
            "1",
        ),
        (
            "required_internal_candidate_metric_direction",
            "version",
            "fabricated-readiness.v999",
        ),
    ],
)
def test_governance_policy_rejects_tunable_value_or_version_drift(
    parameter_name: str,
    field: str,
    replacement: str,
) -> None:
    release = json.loads(RELEASE.read_text(encoding="utf-8"))
    policy_path = ROOT / release["governance_policy"]["path"]
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    mutated = deepcopy(policy)
    record = next(
        item
        for item in mutated["tunable_parameters"]
        if item["name"] == parameter_name
    )
    record[field] = replacement

    with pytest.raises(ValueError, match="closed"):
        validate_governance_policy(mutated)


@pytest.mark.parametrize(
    ("path", "replacement"),
    [
        (("effective_at",), "2099-01-01"),
        (("category_quorum", "minimum_distinct_human_reviewers"), 0),
        (
            (
                "category_quorum",
                "category_addition_without_defined_evidence_quorum_allowed",
            ),
            True,
        ),
        (
            ("category_quorum", "quorum_is_automatic_approval"),
            True,
        ),
        (("head_promotion", "requires_human_reviewer"), False),
        (("reviewer_roles", "pricing_governance_reviewer"), []),
        (("decision_binding", "required_versions"), []),
        (("rollback", "automatic_fallback_to_previous_release"), True),
        (("execution_lanes", "ordinary_ci", "may_publish_or_promote"), True),
        (
            (
                "execution_lanes",
                "authorized_release",
                "requires_authorized_private_inputs",
            ),
            False,
        ),
        (
            (
                "execution_lanes",
                "authorized_release",
                "requires_deployment_manifest_trust_anchor",
            ),
            False,
        ),
    ],
)
def test_governance_policy_rejects_any_authority_weakening_mutation(
    path: tuple[str, ...],
    replacement: object,
) -> None:
    release = json.loads(RELEASE.read_text(encoding="utf-8"))
    policy_path = ROOT / release["governance_policy"]["path"]
    mutated = json.loads(policy_path.read_text(encoding="utf-8"))
    target = mutated
    for field in path[:-1]:
        target = target[field]
    target[path[-1]] = replacement

    with pytest.raises(ValueError, match="closed"):
        validate_governance_policy(mutated)


def test_documentation_semantics_fail_when_release_head_truth_changes(
    tmp_path: Path,
) -> None:
    release = json.loads(RELEASE.read_text(encoding="utf-8"))
    release["head_serving_policies"]["base_unit_cost"]["classification"] = (
        "eligible"
    )
    mutated = tmp_path / "mutated-release.json"
    mutated.write_text(json.dumps(release), encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            "--release",
            str(mutated),
            "README.md",
            "docs/CURRENT_STATE.md",
            "docs/MODEL_CARD.md",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "contradicts current release truth" in result.stderr


@pytest.mark.parametrize(
    "relative",
    [
        "docs/methodology/unified_pricing_evidence_and_estimator.md",
        "docs/adr/0021-one-source-aware-pricing-table-and-governed-estimator.md",
    ],
)
def test_methodology_and_adr_generated_truth_cannot_drift(
    tmp_path: Path,
    relative: str,
) -> None:
    source = ROOT / relative
    mutated = tmp_path / source.name
    original = source.read_text(encoding="utf-8")
    assert "53,191 target-aware" in original
    mutated.write_text(
        original.replace("53,191 target-aware", "99,999 target-aware", 1),
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            str(mutated),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "contradicts current release truth" in result.stderr


def test_adr_separates_historical_context_from_current_release_truth() -> None:
    adr = (
        ROOT
        / "docs/adr/0021-one-source-aware-pricing-table-and-governed-estimator.md"
    ).read_text(encoding="utf-8")
    assert "Historical boundary" in adr
    assert "generated release-truth block" in adr
    assert "data/manifests/unified_pricing_release.v2.json" in adr
    assert "unified_pricing_release.v1.json" not in adr


@pytest.mark.parametrize(
    ("relative", "claim", "expected_error"),
    [
        (
            "docs/methodology/unified_pricing_evidence_and_estimator.md",
            "The current expansion preserves 99,999 source records.",
            "controlled release facts",
        ),
        (
            "docs/methodology/unified_pricing_evidence_and_estimator.md",
            "The current policy is unified-pricing-allowance.v999.",
            "stale controlled version",
        ),
        (
            "docs/adr/0021-one-source-aware-pricing-table-and-governed-estimator.md",
            "The current release contains 99,999 evidence records.",
            "controlled release facts",
        ),
    ],
)
def test_active_methodology_and_adr_reject_unmarked_current_facts(
    tmp_path: Path,
    relative: str,
    claim: str,
    expected_error: str,
) -> None:
    source = ROOT / relative
    mutated = tmp_path / source.name
    mutated.write_text(
        source.read_text(encoding="utf-8") + f"\n{claim}\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            str(mutated),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert expected_error in result.stderr


def test_training_cli_rejects_ungoverned_evaluation_fraction(
    tmp_path: Path,
) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "scripts/train_unified_pricing_estimator.py",
            "--input",
            str(tmp_path / "missing.csv"),
            "--model-output",
            str(tmp_path / "model.json"),
            "--evaluation-output",
            str(tmp_path / "evaluation.json"),
            "--dispositions-output",
            str(tmp_path / "dispositions.csv"),
            "--evaluation-fraction",
            "0.30",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "closed governance policy" in result.stderr


@pytest.mark.parametrize(
    "claim",
    [
        "The `base_unit_cost` head is production promoted.",
        "The `base_unit_cost` head has production approval and is live.",
        "All product pricing heads are production promoted and live.",
        "The pricing heads are all approved and live.",
        "The labor_unit_cost head is production promoted and live.",
        "The labor unit cost head is production promoted and live.",
        "The base_unit_cost head is recommended for customer pricing.",
        "The base unit cost head is validated for customer pricing.",
        "The scope_job_cost head is final customer pricing.",
        "The scope job cost head is observed pricing truth.",
        "The labor_unit_cost head is authoritative pricing truth.",
    ],
)
def test_documentation_semantics_reject_unmarked_controlled_head_claims(
    tmp_path: Path,
    claim: str,
) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        (ROOT / "README.md").read_text(encoding="utf-8")
        + f"\n{claim}\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            str(readme),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "controlled" in result.stderr


@pytest.mark.parametrize(
    "claim",
    [
        "The calculator puts the final allowance first.",
        "The calculator returns a validated estimate.",
        "The calculator returns a promoted estimate.",
        "The calculator returns an authoritative all-in price.",
        "The calculator returns a validated all-in price.",
        "The customer estimate has been validated.",
        "This result is authoritative.",
        "The allowance is final.",
        "The price was promoted.",
        "The calculator returns a validated customer estimate.",
        "The calculator returns a final governed allowance.",
        "This result is now authoritative.",
        "The calculator returns a validated premium quality customer planning estimate.",
        "This result is now unquestionably fully independently authoritative.",
        "This estimate is not merely preliminary but is unquestionably authoritative.",
        "This estimate is not preliminary and is authoritative.",
        "This estimate is not preliminary; it is authoritative.",
        "This estimate is not preliminary yet authoritative.",
        "This estimate is not preliminary although authoritative.",
        "This estimate is not preliminary though authoritative.",
        "This estimate is not preliminary while authoritative.",
        "This estimate is not preliminary despite being authoritative.",
        "The calculator returns a validated\npremium customer estimate.",
        "This estimate has, after product review, become authoritative.",
        "This estimate is recommended.",
        "This allowance is observed outcome truth.",
        "We recommend this estimate for customers.",
        "This estimate represents observed outcomes.",
        "This estimate is not validated, but the price is authoritative.",
        "This estimate is not recommended, while this price is promoted.",
        "The estimate is not authoritative; the price is final.",
        "This estimate is not recommended but remains authoritative.",
        "This price is authoritative, but this estimate is not validated.",
        "This estimate is not validated: it is authoritative.",
        "The checker rejects invalid wording, but this estimate is authoritative.",
        "The checker rejects invalid wording but this estimate is authoritative.",
        "The checker rejects validated estimate wording: this price is authoritative.",
        "This estimate remains authoritative.",
        "This estimate reflects observed outcomes.",
        "This estimate is not validated — it is authoritative.",
        "The checker rejects invalid wording — this estimate is authoritative.",
        "Authoritative: this estimate is ready.",
        "This estimate comes recommended.",
        "This estimate derives from observed outcomes.",
        "This cost is authoritative.",
        "This estimate, which customers see, qualifies as authoritative.",
    ],
)
def test_documentation_semantics_rejects_unsupported_trust_phrase(
    tmp_path: Path,
    claim: str,
) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        (ROOT / "README.md").read_text(encoding="utf-8")
        + f"\n{claim}\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            str(readme),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "unsupported pricing trust phrase" in result.stderr


@pytest.mark.parametrize(
    "statement",
    [
        "The calculator does not return a validated premium customer estimate.",
        "This estimate is not yet authoritative.",
        "This estimate is not considered authoritative.",
        "System allowances are never scored as final-paid outcomes.",
        "This estimate is not recommended.",
        "This allowance is not observed outcome truth.",
        "We do not recommend this estimate for customers.",
        "This estimate does not represent observed outcomes.",
        "This estimate is not recommended, and this price is not authoritative.",
        "This estimate is not validated: it is not authoritative.",
        "The checker rejects validated estimate wording, and the linter flags authoritative price claims.",
        "This estimate isn't authoritative.",
        "We don't recommend this estimate for customers.",
        "This estimate does not remain authoritative.",
        "This estimate does not reflect observed outcomes.",
        "This estimate is not based on observed outcomes.",
        "This estimate is not validated — it is not authoritative.",
        "The checker rejects `validated premium customer estimate` wording.",
        "The checker catches unsupported validated estimate claims.",
        "The schema key is `final_governed_allowance`.",
        "This estimate is neither validated nor authoritative.",
        "Neither this estimate nor this price is authoritative.",
        "This estimate is not validated or authoritative.",
        "This estimate is not, and has never been, authoritative.",
    ],
)
def test_documentation_semantics_preserves_negated_and_schema_wording(
    tmp_path: Path,
    statement: str,
) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        (ROOT / "README.md").read_text(encoding="utf-8")
        + f"\n{statement}\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            str(readme),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_documentation_semantics_rejects_stale_shorthand_calculator_version(
    tmp_path: Path,
) -> None:
    current_state = tmp_path / "CURRENT_STATE.md"
    current_state.write_text(
        (ROOT / "docs/CURRENT_STATE.md").read_text(encoding="utf-8")
        + "\nThe unified Streamlit calculator v7 remains current.\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            str(current_state),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "stale controlled version" in result.stderr


def test_trust_only_calculator_docs_use_current_controlled_version() -> None:
    for relative in (
        "docs/calculator/priority_scope_project_calculator_v1.md",
        "docs/calculator/priority_scope_project_calculator_v2.md",
    ):
        document = (ROOT / relative).read_text(encoding="utf-8")
        assert "unified-pricing-calculator.v9" in document
        assert "unified-pricing-calculator.v8" not in document
        assert "unified-pricing-calculator.v7" not in document
        assert "unified-pricing-calculator.v5" not in document


def test_release_documents_never_describe_unapplied_benchmark_as_applied() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    release_report = (ROOT / "reports/unified_pricing_release.md").read_text(
        encoding="utf-8"
    )

    assert "calculator applies a separately governed 50-state benchmark" not in readme
    assert "It applies the provisional state benchmark" not in release_report
    assert "unapplied" in readme
    assert "unapplied" in release_report


def test_documentation_semantics_reject_unmarked_aggregate_population_claim(
    tmp_path: Path,
) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        (ROOT / "README.md").read_text(encoding="utf-8")
        + "\nThe release contains 99,999 evidence records.\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            str(readme),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "controlled release facts" in result.stderr


def test_documentation_semantics_reject_unmarked_realbooks_release_count(
    tmp_path: Path,
) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        (ROOT / "README.md").read_text(encoding="utf-8")
        + "\nThe current release has 999 RealBooks records.\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            str(readme),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "controlled release facts" in result.stderr


def test_documentation_semantics_rejects_runbook_head_promotion_claim(
    tmp_path: Path,
) -> None:
    runbook = tmp_path / "UNIFIED_PRICING_RUNBOOK.md"
    runbook.write_text(
        (ROOT / "docs/operations/UNIFIED_PRICING_RUNBOOK.md")
        .read_text(encoding="utf-8")
        + "\nThe labor unit cost head is production promoted and live.\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            str(runbook),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "controlled head prose" in result.stderr


def test_documentation_semantics_rejects_stale_runbook_release_path(
    tmp_path: Path,
) -> None:
    runbook = tmp_path / "UNIFIED_PRICING_RUNBOOK.md"
    runbook.write_text(
        (ROOT / "docs/operations/UNIFIED_PRICING_RUNBOOK.md")
        .read_text(encoding="utf-8")
        .replace(
            "/unified-pricing-release.2026-08-19.v2",
            "/unified-pricing-release.2099-01-01.v9",
        ),
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            str(runbook),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "stale controlled version" in result.stderr


def test_documentation_semantics_rejects_stale_model_hierarchy_version(
    tmp_path: Path,
) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        (ROOT / "README.md").read_text(encoding="utf-8")
        + "\nThe current model is unified-source-aware-pricing-hierarchy.v1.\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            str(readme),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "stale controlled version" in result.stderr


def test_documentation_semantics_rejects_missing_manual_evaluation_path(
    tmp_path: Path,
) -> None:
    source = (
        ROOT / "docs/architecture/unified_pricing_estimator.md"
    ).read_text(encoding="utf-8")
    marker = "<!-- END GENERATED UNIFIED PRICING RELEASE TRUTH -->"
    generated, manual = source.split(marker, maxsplit=1)
    expected = "data/processed/pricing/unified_pricing_evaluation.v1.json"
    assert expected in manual
    architecture = tmp_path / "unified_pricing_estimator.md"
    architecture.write_text(
        generated
        + marker
        + manual.replace(
            expected,
            "data/processed/pricing/unified_pricing_evaluation.v999.json",
            1,
        ),
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            "--architecture",
            str(architecture),
            str(architecture),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "omits a required private-local asset fact" in result.stderr


def test_release_report_lists_every_private_evaluation_control() -> None:
    report = (ROOT / "reports/unified_pricing_release.md").read_text(
        encoding="utf-8"
    )
    assert "data/processed/pricing/unified_pricing_evaluation.v1.json" in report
    assert "REALBOOKS_UNIFIED_PRICING_EVALUATION" in report
    assert "disposition, evaluation, and state-multiplier hashes" in report
    assert "unified-source-aware-pricing-hierarchy.v2" in report


def test_runbook_states_promotion_packet_ingestion_is_unsupported() -> None:
    runbook = (ROOT / "docs/operations/UNIFIED_PRICING_RUNBOOK.md").read_text(
        encoding="utf-8"
    )
    assert "does not currently implement production-promotion packet" in runbook
    assert "`--from-local` writes" in runbook
    assert "it cannot ingest or" in runbook
    assert "hard operator stop" in runbook


def test_runbook_four_source_commands_require_explicit_realbooks_export() -> None:
    runbook = (ROOT / "docs/operations/UNIFIED_PRICING_RUNBOOK.md").read_text(
        encoding="utf-8"
    )
    assert "export REALBOOKS_REHAB_EXPORT=" in runbook
    assert runbook.count('--realbooks-export "$REALBOOKS_REHAB_EXPORT"') == 2
    assert runbook.count("--require-source realbooks") == 2
    assert runbook.count('test -f "$REALBOOKS_REHAB_EXPORT"') == 2


def test_documentation_semantics_rejects_contradictory_architecture_source_row(
    tmp_path: Path,
) -> None:
    architecture = tmp_path / "unified_pricing_estimator.md"
    architecture.write_text(
        (ROOT / "docs/architecture/unified_pricing_estimator.md")
        .read_text(encoding="utf-8")
        + "\n| Insurance 2026 Q2 | 11,649 | 99,999 | False duplicate |\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            "--architecture",
            str(architecture),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "controlled release facts" in result.stderr


@pytest.mark.parametrize(
    ("current", "stale"),
    [
        (
            "`public-pricing-lookup-disclosure.v1`",
            "`public-pricing-lookup-disclosure.v999`",
        ),
        (
            "minimum 3 rows and 3 independent families",
            "minimum 99 rows and 3 independent families",
        ),
        (
            "monetary bucket `5.00`; labor-productivity bucket `0.25`",
            "monetary bucket `999.00`; labor-productivity bucket `0.25`",
        ),
        (
            "remaining 11,515 are safely quarantined",
            "remaining 9,999 are safely quarantined",
        ),
    ],
)
def test_documentation_semantics_rejects_runbook_generated_control_drift(
    tmp_path: Path,
    current: str,
    stale: str,
) -> None:
    runbook = tmp_path / "UNIFIED_PRICING_RUNBOOK.md"
    original = (ROOT / "docs/operations/UNIFIED_PRICING_RUNBOOK.md").read_text(
        encoding="utf-8"
    )
    assert current in original
    runbook.write_text(original.replace(current, stale, 1), encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_unified_pricing_documentation.py",
            str(runbook),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "contradicts current release truth" in result.stderr


def test_runbook_shell_blocks_are_syntactically_executable() -> None:
    runbook = (ROOT / "docs/operations/UNIFIED_PRICING_RUNBOOK.md").read_text(
        encoding="utf-8"
    )
    blocks = re.findall(r"```bash\n(.*?)```", runbook, flags=re.DOTALL)
    assert blocks
    assert "<authorized-" not in runbook
    assert "=<" not in runbook
    assert "--decisions \"$REALBOOKS_INSURANCE_SCOPE_DECISIONS\"" in runbook
    assert "scripts/run_unified_pricing_app.py" in runbook
    for block in blocks:
        result = subprocess.run(
            ["bash", "-n"],
            input=block,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr


def test_fail_closed_launcher_is_the_only_documented_startup_command() -> None:
    direct = "streamlit run app/unified_pricing_calculator.py"
    controlled_paths = [
        ROOT / "README.md",
        ROOT / "app/unified_pricing_calculator.py",
        ROOT / "scripts/build_unified_pricing_release.py",
        ROOT / "reports/unified_pricing_release.md",
        *sorted((ROOT / "docs").glob("**/*.md")),
    ]
    for path in controlled_paths:
        if "docs/plans" in path.as_posix():
            continue
        assert direct not in path.read_text(encoding="utf-8"), path
    release = json.loads(RELEASE.read_text(encoding="utf-8"))
    architecture = release["architecture"]
    assert architecture["streamlit_deployment_entrypoint"] == (
        "scripts/run_unified_pricing_app.py"
    )
    assert architecture["streamlit_direct_launch_supported"] is False
    assert architecture["streamlit_launcher_preflight_attestation_version"] == (
        "unified-pricing-launcher-preflight-attestation.v1"
    )


@pytest.mark.skipif(
    not _is_git_worktree(),
    reason="normal-clone assertion requires a Git worktree",
)
def test_portable_matrix_runs_in_normal_clone() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/check_source_archive.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "normal clone" in result.stdout


@pytest.mark.skipif(
    not _is_git_worktree(),
    reason="Git-less archive construction requires git ls-files",
)
def test_portable_matrix_runs_in_gitless_source_archive(tmp_path: Path) -> None:
    listed = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout.split(b"\0")
    paths = {raw.decode("utf-8") for raw in listed if raw}
    additions = json.loads(
        (
            ROOT
            / "data/manifests/data_snapshot_tracked_additions.v1.json"
        ).read_text(encoding="utf-8")
    )
    assert additions["schema_version"] == "data-snapshot-tracked-additions.v1"
    paths.update(additions["paths"])
    archive = tmp_path / "source-archive"
    for relative in sorted(paths):
        source = ROOT / relative
        if not source.is_file():
            continue
        destination = archive / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)

    result = subprocess.run(
        [sys.executable, "scripts/check_source_archive.py"],
        cwd=archive,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "Git-less source archive" in result.stdout

    pytest_result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "tests/test_unified_pricing_operations.py",
        ],
        cwd=archive,
        capture_output=True,
        text=True,
        check=False,
    )
    assert pytest_result.returncode == 0, pytest_result.stderr
