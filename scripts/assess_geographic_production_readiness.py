#!/usr/bin/env python3
"""Print the fail-closed geographic production-readiness assessment.

This command is read-only: it writes no artifact and never changes a release.
Use ``--local-preflight`` only when the authorized local canonical evidence and
public serving bundle are available.  Missing optional inputs remain blockers.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.evaluation.geographic_production_readiness import (  # noqa: E402
    NOT_READY,
    ReadinessPaths,
    assess_geographic_production_readiness,
    render_json,
    render_markdown,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--local-preflight",
        action="store_true",
        help=(
            "Read authorized local canonical evidence and the public-bundle manifest; "
            "without this flag, use tracked aggregate evidence only."
        ),
    )
    parser.add_argument(
        "--format",
        choices=("json", "markdown"),
        default="json",
        help="Output format; output is printed to stdout and never written to the repo.",
    )
    args = parser.parse_args(argv)
    assessment = assess_geographic_production_readiness(
        ReadinessPaths.from_root(ROOT), include_local=args.local_preflight
    )
    renderer = render_json if args.format == "json" else render_markdown
    sys.stdout.write(renderer(assessment))
    return 1 if assessment["status"] == NOT_READY else 0


if __name__ == "__main__":
    raise SystemExit(main())
