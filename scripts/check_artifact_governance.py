#!/usr/bin/env python3
"""Fail on private/generated artifacts in commit-able repository locations.

The check is intentionally non-destructive: it prints violations and exits with
status 1. It does not delete, move, or rewrite files.
"""

from __future__ import annotations

import argparse
import subprocess
from dataclasses import dataclass
from pathlib import Path


FORBIDDEN_ROOT_SUFFIXES = {".xlsx", ".xls", ".csv", ".pdf"}
FORBIDDEN_RAW_DIRS = {
    Path("data/raw"),
    Path("data/private"),
}
FORBIDDEN_DERIVED_DIRS = {
    Path("data/processed"),
}
KNOWN_PRIVATE_FILENAMES = {
    "K5_Investments_2023_historical_transactions.xlsx",
    "BRRRS Calculator (1).xlsx",
    "aaron_transactions_original.csv",
}
CREDENTIAL_NAME_TOKENS = (
    ".env",
    "credential",
    "credentials",
    "password",
    "secret",
    "service_account",
    "token",
)
IGNORED_DIR_NAMES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "archive",
    "venv",
}
ALLOWED_EXACT_RELATIVE = {
    Path("data/reference/angies_list_manual_benchmarks.csv"),
    Path("data/reference/canonical_provider_entities_template.csv"),
    Path("data/reference/geographic_pricing_reference_template.csv"),
    Path("data/reference/k5_zip_county_cbsa_crosswalk.csv"),
    Path("data/reference/provider_listing_instances_template.csv"),
    Path("data/templates/realbooks_historical_transaction_template.xlsx"),
    Path("data/templates/seed_pricing_mapping_template.csv"),
    Path("outputs/tables/angies_list_manual_collection_template.csv"),
}


@dataclass(frozen=True)
class ArtifactViolation:
    """One artifact-governance violation."""

    path: Path
    reason: str
    remediation: str

    def format(self) -> str:
        return f"{self.path}: {self.reason}. {self.remediation}"


def scan_repository(root: str | Path) -> list[ArtifactViolation]:
    """Return artifact-governance violations under ``root``.

    Only commit-able files are violations: when ``root`` is a git work tree,
    files matched by ``.gitignore`` are skipped (private data is *supposed* to
    live locally in ignored locations such as ``data/raw/``). Without git the
    scan is strict and reports every forbidden artifact present.
    """
    repo_root = Path(root).resolve()
    violations: list[ArtifactViolation] = []
    for path in _iter_files(repo_root):
        rel = path.relative_to(repo_root)
        if _is_allowed(rel):
            continue
        violation = _violation_for(rel)
        if violation is not None:
            violations.append(violation)
    violations = _drop_git_ignored(repo_root, violations)
    return sorted(violations, key=lambda item: item.path.as_posix())


def _drop_git_ignored(repo_root: Path, violations: list[ArtifactViolation]) -> list[ArtifactViolation]:
    """Drop violations for files git already ignores (not commit-able)."""
    if not violations:
        return violations
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root), "check-ignore", "--stdin", "-z"],
            input="\0".join(v.path.as_posix() for v in violations) + "\0",
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return violations
    # Exit 128 => not a git repository (or git error): keep the strict result.
    if result.returncode not in (0, 1):
        return violations
    ignored = {entry for entry in result.stdout.split("\0") if entry}
    return [v for v in violations if v.path.as_posix() not in ignored]


def _iter_files(root: Path):
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(root).parts
        if any(part in IGNORED_DIR_NAMES for part in rel_parts[:-1]):
            continue
        yield path


def _is_allowed(rel: Path) -> bool:
    # Credential-looking and known-private filenames are NEVER allowlisted:
    # a name-substring escape hatch here would override the exact checks this
    # scanner exists for (e.g. "credentials_fixture.env" must still fail).
    if _is_credential_filename(rel) or rel.name in KNOWN_PRIVATE_FILENAMES:
        return False
    if rel.name == ".gitkeep":
        return True
    if rel in ALLOWED_EXACT_RELATIVE:
        return True
    lower_name = rel.name.lower()
    # Synthetic/fixture data is allowed by LOCATION, not by name substring:
    # "synthetic" anywhere in a filename must not exempt a file sitting in
    # data/raw/ or at the repo root from the location rules.
    if rel.parts[:2] in {("data", "synthetic"), ("tests", "fixtures")}:
        return True
    if rel.parts[:2] == ("data", "reference") and rel.suffix.lower() in {".csv", ".json"}:
        return True
    if rel.parts[:2] == ("data", "templates") and rel.suffix.lower() in {".csv", ".xlsx"}:
        return True
    if rel.parts[:2] == ("outputs", "tables") and "template" in lower_name and rel.suffix.lower() == ".csv":
        return True
    return False


def _violation_for(rel: Path) -> ArtifactViolation | None:
    suffix = rel.suffix.lower()
    if rel.name in KNOWN_PRIVATE_FILENAMES:
        return ArtifactViolation(
            rel,
            "known private RealBooks/K5 artifact",
            "Keep this file local under ignored private storage; do not stage it.",
        )
    if _is_credential_filename(rel):
        return ArtifactViolation(
            rel,
            "credential/token-looking filename",
            "Move credentials outside the repo and use local environment configuration.",
        )
    if len(rel.parts) == 1 and suffix in FORBIDDEN_ROOT_SUFFIXES:
        return ArtifactViolation(
            rel,
            "root-level spreadsheet/CSV/PDF artifact",
            "Move raw/private inputs to data/raw/ locally or generated outputs to reports/outputs.",
        )
    if _is_under_any(rel, FORBIDDEN_RAW_DIRS):
        return ArtifactViolation(
            rel,
            "raw/private data location is never commit-able",
            "Keep raw client data local and ignored; use synthetic fixtures for tests.",
        )
    if _is_under_any(rel, FORBIDDEN_DERIVED_DIRS):
        return ArtifactViolation(
            rel,
            "processed data is derived from private inputs",
            "Regenerate locally from raw inputs; commit only approved synthetic fixtures/templates.",
        )
    if rel.parts and rel.parts[0] in {"docs", "reports"} and suffix in {".pdf", ".html", ".htm"}:
        return ArtifactViolation(
            rel,
            "rendered documentation artifact",
            "Commit the source markdown; keep rendered files in archive/ or regenerate on demand.",
        )
    return None


def _is_credential_filename(rel: Path) -> bool:
    name = rel.name.lower()
    if name == ".env" or name.startswith(".env."):
        return True
    return any(token in name for token in CREDENTIAL_NAME_TOKENS if token != ".env")


def _is_under_any(rel: Path, roots: set[Path]) -> bool:
    return any(rel == root or rel.is_relative_to(root) for root in roots)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        default=Path(__file__).resolve().parents[1],
        type=Path,
        help="Repository root to scan. Defaults to this script's repository.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    violations = scan_repository(args.root)
    if not violations:
        print("Artifact governance check passed.")
        return 0

    print("Artifact governance check failed:")
    for violation in violations:
        print(f"  - {violation.format()}")
    print("\nNo files were deleted. Move or remove forbidden artifacts before review.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
