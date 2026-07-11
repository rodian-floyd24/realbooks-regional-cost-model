"""Refresh (or verify) the Date header of docs/CURRENT_STATE.md.

The one-page status stakeholders read must be re-dated at every substantive
merge (docs/NEXT_STEPS_PLAN.md item 10). This encodes the refresh as a
repeatable step instead of a one-off edit:

    python scripts/refresh_current_state.py            # stamp today, keep history note
    python scripts/refresh_current_state.py --check    # exit 1 if > --max-age-days old

`--check` is what a merge procedure runs: it fails when the page has gone
stale, forcing the merger to update the content (this script only moves the
date; the *content* update is human/agent work the failure prompts for).
"""

from __future__ import annotations

import argparse
import re
from datetime import date
from pathlib import Path

DOC = Path(__file__).resolve().parents[1] / "docs/CURRENT_STATE.md"
DATE_LINE = re.compile(r"^Date: (\d{4}-\d{2}-\d{2})(.*)$", re.MULTILINE)


def current_date_stamp(text: str) -> date:
    match = DATE_LINE.search(text)
    if not match:
        raise SystemExit("docs/CURRENT_STATE.md has no 'Date: YYYY-MM-DD' header line.")
    return date.fromisoformat(match.group(1))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="Verify freshness instead of stamping.")
    parser.add_argument("--max-age-days", type=int, default=30)
    args = parser.parse_args()

    text = DOC.read_text()
    stamped = current_date_stamp(text)
    today = date.today()

    if args.check:
        age = (today - stamped).days
        if age > args.max_age_days:
            print(f"STALE: docs/CURRENT_STATE.md is {age} days old "
                  f"(> {args.max_age_days}). Update the content, then re-stamp "
                  "with scripts/refresh_current_state.py.")
            return 1
        print(f"OK: docs/CURRENT_STATE.md is {age} days old.")
        return 0

    if stamped == today:
        print(f"Already stamped {today.isoformat()}.")
        return 0

    def _restamp(match: re.Match) -> str:
        # Preserve everything after the date; swap only the parenthetical
        # provenance note (or insert one) so trailing sentences survive.
        rest = re.sub(r"^\s*\(refreshed; previous edition \d{4}-\d{2}-\d{2}\)", "", match.group(2))
        return (f"Date: {today.isoformat()} (refreshed; previous edition "
                f"{stamped.isoformat()}){rest}")

    new_text = DATE_LINE.sub(_restamp, text, count=1)
    DOC.write_text(new_text)
    print(f"Stamped {today.isoformat()} (was {stamped.isoformat()}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
