from __future__ import annotations

from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def test_governed_integration_documentation_links_resolve() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/check_documentation_links.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
