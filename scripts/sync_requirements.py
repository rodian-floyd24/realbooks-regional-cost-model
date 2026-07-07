"""Regenerate requirements.txt from pyproject.toml (the source of truth).

Usage: python scripts/sync_requirements.py   (requires Python 3.11+)
"""
from __future__ import annotations

import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

project = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]
lines = [
    "# Generated from pyproject.toml — pyproject is the source of truth.",
    "# Regenerate: python scripts/sync_requirements.py",
]
lines += sorted(project["dependencies"], key=str.lower)
lines += sorted(project["optional-dependencies"]["dev"], key=str.lower)
(REPO / "requirements.txt").write_text("\n".join(lines) + "\n")
print("wrote requirements.txt:")
print("\n".join(lines))
