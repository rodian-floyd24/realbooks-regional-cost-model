"""Freeze stakeholder approval of the governed Florida county-zone map.

The approval changes assignment governance only.  It deliberately preserves a
neutral local pricing factor until scope-aligned local bids and final-paid
outcomes support a separately reviewed multiplier version.
"""

from __future__ import annotations

import argparse
import csv
from hashlib import sha256
import io
import json
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / "data/reference/florida_county_pricing_zones.v1.csv"
OUTPUT = REPO / "data/reference/florida_county_pricing_zones.v2.csv"
MANIFEST = REPO / "data/reference/florida_county_pricing_zones.v2.manifest.json"
IDENTITY = REPO / "data/reference/florida_county_identity_2010.csv"

VERSION = "florida-county-pricing-zones.v2"
APPROVED_BY = "Raymond Odian-Floyd"
APPROVED_AT = "2026-08-17"
DECISION_ID = "raymond-florida-zone-approval-2026-08-17"
PRICING_EVIDENCE_STATUS = "neutral_pending_scope_aligned_outcomes"


def _sha256(payload: bytes) -> str:
    return sha256(payload).hexdigest()


def _csv_bytes(rows: list[dict[str, object]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def _json_bytes(payload: dict[str, object]) -> bytes:
    return (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_or_check(path: Path, payload: bytes, *, check: bool) -> None:
    if check:
        if not path.is_file() or path.read_bytes() != payload:
            raise SystemExit(f"stale or missing artifact: {path.relative_to(REPO)}")
        print(f"current: {path.relative_to(REPO)}")
        return
    path.write_bytes(payload)
    print(f"wrote: {path.relative_to(REPO)}")


def build_rows() -> list[dict[str, object]]:
    """Return the approved v2 rows without changing any county assignment."""

    with SOURCE.open(newline="", encoding="utf-8-sig") as handle:
        source_rows = list(csv.DictReader(handle))
    if len(source_rows) != 67:
        raise ValueError(f"expected 67 Florida counties; found {len(source_rows)}")
    if len({row["county_fips"] for row in source_rows}) != 67:
        raise ValueError("source Florida zone map contains duplicate counties")

    rows: list[dict[str, object]] = []
    for source in source_rows:
        row = dict(source)
        row["multiplier"] = "1.00"
        row["effective_date"] = APPROVED_AT
        row["version"] = VERSION
        row["stakeholder_review_status"] = "approved"
        row["technical_review_notes"] = (
            "County identity and coarse zone assignment passed technical checks; "
            "stakeholder approved the seven-zone assignment on 2026-08-17. "
            "Local pricing factor remains neutral pending scope-aligned outcomes."
        )
        row["stakeholder_reviewed_by"] = APPROVED_BY
        row["stakeholder_reviewed_at"] = APPROVED_AT
        row["stakeholder_review_decision_id"] = DECISION_ID
        row["pricing_evidence_status"] = PRICING_EVIDENCE_STATUS
        rows.append(row)
    return rows


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    rows = build_rows()
    output_bytes = _csv_bytes(rows)
    zones = sorted({str(row["pricing_zone_id"]) for row in rows})
    if len(zones) != 7:
        raise ValueError(f"expected seven Florida zones; found {len(zones)}")
    if any(float(row["multiplier"]) != 1.0 for row in rows):
        raise ValueError("approval must not activate unvalidated local price factors")
    manifest = {
        "artifact": str(OUTPUT.relative_to(REPO)),
        "artifact_sha256": _sha256(output_bytes),
        "artifact_version": VERSION,
        "approved_at": APPROVED_AT,
        "approved_by": APPROVED_BY,
        "county_count": len(rows),
        "decision_id": DECISION_ID,
        "decision_scope": "county-to-zone assignments only",
        "identity_reference": str(IDENTITY.relative_to(REPO)),
        "identity_reference_sha256": _sha256(IDENTITY.read_bytes()),
        "local_multiplier_policy": (
            "identity 1.00 until a separately versioned, scope-aligned local "
            "outcome review is approved"
        ),
        "pricing_evidence_status": PRICING_EVIDENCE_STATUS,
        "source_artifact": str(SOURCE.relative_to(REPO)),
        "source_artifact_sha256": _sha256(SOURCE.read_bytes()),
        "stakeholder_review_status": "approved",
        "zone_count": len(zones),
        "zone_ids": zones,
    }
    _write_or_check(OUTPUT, output_bytes, check=args.check)
    _write_or_check(MANIFEST, _json_bytes(manifest), check=args.check)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
