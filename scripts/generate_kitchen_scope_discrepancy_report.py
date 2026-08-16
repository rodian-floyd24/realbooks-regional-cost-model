"""Generate or verify the governed kitchen discrepancy review.

Usage:
    python scripts/generate_kitchen_scope_discrepancy_report.py
    python scripts/generate_kitchen_scope_discrepancy_report.py --check
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.pricing.kitchen_scope_review import (
    DEFAULT_KITCHEN_DISCREPANCY_REPORT_PATH,
    build_kitchen_scope_discrepancy_report,
    render_kitchen_scope_discrepancy_markdown,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_KITCHEN_DISCREPANCY_REPORT_PATH
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit nonzero when the checked-in report does not match governed inputs.",
    )
    args = parser.parse_args()

    rendered = render_kitchen_scope_discrepancy_markdown(
        build_kitchen_scope_discrepancy_report()
    )
    if args.check:
        if not args.output.exists() or args.output.read_text(encoding="utf-8") != rendered:
            print(f"kitchen discrepancy report is stale: {args.output}", file=sys.stderr)
            return 1
        print(f"kitchen discrepancy report is current: {args.output}")
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered, encoding="utf-8")
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
