from pathlib import Path
import importlib.util
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "check_artifact_governance.py"
spec = importlib.util.spec_from_file_location("check_artifact_governance", SCRIPT_PATH)
assert spec is not None and spec.loader is not None
artifact_governance = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = artifact_governance
spec.loader.exec_module(artifact_governance)
scan_repository = artifact_governance.scan_repository


def test_forbidden_root_artifacts_fail(tmp_path: Path):
    (tmp_path / "handoff.csv").write_text("private,data\n", encoding="utf-8")
    (tmp_path / "deck.pdf").write_text("rendered", encoding="utf-8")

    violations = scan_repository(tmp_path)

    paths = {violation.path.as_posix() for violation in violations}
    assert "handoff.csv" in paths
    assert "deck.pdf" in paths


def test_known_private_and_raw_files_fail(tmp_path: Path):
    raw = tmp_path / "data" / "raw"
    raw.mkdir(parents=True)
    (raw / "K5_Investments_2023_historical_transactions.xlsx").write_text("private", encoding="utf-8")
    (raw / "notes.csv").write_text("private", encoding="utf-8")

    violations = scan_repository(tmp_path)

    assert any("known private" in violation.reason for violation in violations)
    assert any(violation.path == Path("data/raw/notes.csv") for violation in violations)


def test_processed_private_outputs_fail_even_with_synthetic_name(tmp_path: Path):
    """Synthetic/fixture data is allowed by LOCATION (data/synthetic/,
    tests/fixtures/), not by name substring: a private dump renamed
    '*_fixture.csv' inside a forbidden directory must still fail."""
    processed = tmp_path / "data" / "processed"
    synthetic_dir = tmp_path / "data" / "synthetic"
    fixtures_dir = tmp_path / "tests" / "fixtures"
    processed.mkdir(parents=True)
    synthetic_dir.mkdir(parents=True)
    fixtures_dir.mkdir(parents=True)
    (processed / "k5_2023_historical_transactions_cleaned.csv").write_text("private", encoding="utf-8")
    (processed / "synthetic_fixture.csv").write_text("mislabeled", encoding="utf-8")
    (synthetic_dir / "synthetic_transactions_v2.csv").write_text("labeled synthetic", encoding="utf-8")
    (fixtures_dir / "sample_rows.csv").write_text("test fixture", encoding="utf-8")

    violations = scan_repository(tmp_path)

    paths = {violation.path.as_posix() for violation in violations}
    assert "data/processed/k5_2023_historical_transactions_cleaned.csv" in paths
    assert "data/processed/synthetic_fixture.csv" in paths
    assert "data/synthetic/synthetic_transactions_v2.csv" not in paths
    assert "tests/fixtures/sample_rows.csv" not in paths


def test_credential_names_are_never_allowlisted(tmp_path: Path):
    """A credential-looking filename must fail even when it carries a
    'synthetic'/'fixture' token or sits in an allowlisted location."""
    fixtures_dir = tmp_path / "tests" / "fixtures"
    fixtures_dir.mkdir(parents=True)
    (fixtures_dir / "credentials_fixture.json").write_text("{}", encoding="utf-8")
    (tmp_path / ".env.synthetic").write_text("TOKEN=x", encoding="utf-8")

    violations = scan_repository(tmp_path)

    paths = {violation.path.as_posix() for violation in violations}
    assert "tests/fixtures/credentials_fixture.json" in paths
    assert ".env.synthetic" in paths


def test_credentials_and_rendered_docs_fail(tmp_path: Path):
    (tmp_path / ".env").write_text("TOKEN=x", encoding="utf-8")
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "briefing.html").write_text("<html></html>", encoding="utf-8")

    violations = scan_repository(tmp_path)

    paths = {violation.path.as_posix() for violation in violations}
    assert ".env" in paths
    assert "docs/briefing.html" in paths


def test_allowed_templates_and_reference_files_pass(tmp_path: Path):
    reference = tmp_path / "data" / "reference"
    templates = tmp_path / "data" / "templates"
    outputs = tmp_path / "outputs" / "tables"
    reference.mkdir(parents=True)
    templates.mkdir(parents=True)
    outputs.mkdir(parents=True)
    (reference / "k5_zip_county_cbsa_crosswalk.csv").write_text("zip_code,state\n", encoding="utf-8")
    (templates / "realbooks_historical_transaction_template.xlsx").write_text("blank template", encoding="utf-8")
    (outputs / "angies_list_manual_collection_template.csv").write_text("template", encoding="utf-8")

    assert scan_repository(tmp_path) == []


def test_git_ignored_private_files_are_not_commitable_violations(tmp_path: Path):
    import subprocess

    raw = tmp_path / "data" / "raw"
    raw.mkdir(parents=True)
    (raw / "K5_Investments_2023_historical_transactions.xlsx").write_text("private", encoding="utf-8")
    (tmp_path / "handoff.csv").write_text("private,data\n", encoding="utf-8")

    # Without git, the strict scan flags both.
    strict_paths = {v.path.as_posix() for v in scan_repository(tmp_path)}
    assert "data/raw/K5_Investments_2023_historical_transactions.xlsx" in strict_paths
    assert "handoff.csv" in strict_paths

    # With git ignoring data/raw/, only the commit-able root CSV remains.
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("data/raw/*\n", encoding="utf-8")

    commitable_paths = {v.path.as_posix() for v in scan_repository(tmp_path)}
    assert "data/raw/K5_Investments_2023_historical_transactions.xlsx" not in commitable_paths
    assert "handoff.csv" in commitable_paths
