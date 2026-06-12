"""Render the readable code documentation PDF from docs/archive/code_documentation.md."""

from __future__ import annotations

import subprocess
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_MARKDOWN = PROJECT_ROOT / "docs" / "archive" / "code_documentation.md"
OUTPUT_PDF = PROJECT_ROOT / "outputs" / "reports" / "Code_Documentation.pdf"


def render_code_documentation() -> Path:
    """
    Render the project code documentation PDF.

    The source Markdown is intentionally curated for readability instead of
    being regenerated from raw AST/docstring output.
    """
    if not SOURCE_MARKDOWN.exists():
        raise FileNotFoundError(f"Missing source document: {SOURCE_MARKDOWN}")

    command = [
        "pandoc",
        str(SOURCE_MARKDOWN),
        "-o",
        str(OUTPUT_PDF),
        "--pdf-engine=xelatex",
        "--toc",
        "--number-sections",
        "-V",
        "colorlinks=true",
        "-V",
        "linkcolor=blue",
        "-V",
        "urlcolor=blue",
    ]
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)
    return OUTPUT_PDF


if __name__ == "__main__":
    pdf_path = render_code_documentation()
    print(f"Rendered {pdf_path}")
