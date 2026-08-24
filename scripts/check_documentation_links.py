"""Validate local Markdown links in the governed integration documentation."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DOCUMENTS = (
    "README.md",
    "data/reference/README.md",
    "docs/CURRENT_STATE.md",
    "docs/MODEL_CARD.md",
    "docs/operations/UNIFIED_PRICING_RUNBOOK.md",
    "docs/PROPERTY_ESTIMATOR_WORKFLOW.md",
    "docs/architecture/realbooks_rehab_integration.md",
    "docs/architecture/unified_pricing_estimator.md",
    "docs/methodology/insurance_costbook_training.md",
    "docs/methodology/insurance_costbook_reporting.md",
    "docs/methodology/unified_pricing_evidence_and_estimator.md",
    "docs/adr/0020-authoritative-insurance-costbook-and-realbooks-rehab-adapter.md",
    "docs/adr/0021-one-source-aware-pricing-table-and-governed-estimator.md",
    "docs/reports/authoritative_costbook_integration_audit_2026-08-18.md",
    "reports/unified_pricing_release.md",
)
MARKDOWN_LINK = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")


def local_targets(document: Path) -> list[Path]:
    targets: list[Path] = []
    for raw in MARKDOWN_LINK.findall(document.read_text(encoding="utf-8")):
        target = raw.strip().split(maxsplit=1)[0].strip("<>")
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        path_text = unquote(target.split("#", 1)[0])
        if not path_text:
            continue
        targets.append((document.parent / path_text).resolve())
    return targets


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("documents", nargs="*", default=list(DEFAULT_DOCUMENTS))
    args = parser.parse_args()
    failures: list[str] = []
    checked = 0
    for relative in args.documents:
        document = (ROOT / relative).resolve()
        if not document.is_file():
            failures.append(f"missing document: {relative}")
            continue
        for target in local_targets(document):
            checked += 1
            if not target.exists():
                failures.append(
                    f"{document.relative_to(ROOT)} -> {target} (missing)"
                )
    if failures:
        parser.error("documentation link validation failed:\n" + "\n".join(failures))
    print(f"Validated {checked} local links in {len(args.documents)} documents")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
