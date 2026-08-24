#!/usr/bin/env python3
"""Run the portable integrity matrix in a normal clone or Git-less archive."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def _run(command: list[str], *, environment: dict[str, str]) -> None:
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "unknown failure"
        raise RuntimeError(f"portable check failed: {' '.join(command)}\n{detail}")
    if result.stdout.strip():
        print(result.stdout.strip())


def main() -> int:
    has_git = (ROOT / ".git").exists()
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        with tempfile.TemporaryDirectory(prefix="realbooks-compile-") as cache:
            environment["PYTHONPYCACHEPREFIX"] = cache
            commands = [
                [sys.executable, "scripts/build_unified_pricing_release.py", "--check"],
                [sys.executable, "scripts/check_unified_pricing_documentation.py"],
                [sys.executable, "scripts/check_documentation_links.py"],
                [sys.executable, "scripts/check_artifact_governance.py"],
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "tests/test_unified_pricing_operations.py",
                    "-k",
                    "not portable_matrix",
                ],
                [
                    sys.executable,
                    "scripts/build_data_snapshot.py",
                    "--check" if has_git else "--source-archive-check",
                ],
                [
                    sys.executable,
                    "-m",
                    "compileall",
                    "-q",
                    "src",
                    "tests",
                    "app",
                    "scripts",
                ],
            ]
            for command in commands:
                _run(command, environment=environment)
        mode = "normal clone" if has_git else "Git-less source archive"
        print(f"Portable unified-pricing checks passed in {mode}")
        return 0
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
