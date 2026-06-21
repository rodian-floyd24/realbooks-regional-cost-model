"""Record SHA-256 hashes of the raw source inputs for provenance & integrity.

The raw inputs (expense-report PDFs, source workbooks, the K5 transaction extract)
are private and gitignored, but their hashes are version-controlled so anyone can
verify that a local copy matches the inputs this analysis was built on.

Output: data/reference/source_file_manifest.csv  (version-controlled)
"""
from __future__ import annotations

import hashlib
import os

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "data", "reference", "source_file_manifest.csv")

# (relative path, kind). Directories are hashed recursively.
SOURCES = [
    ("data/raw/expense_reports", "expense_report_pdf"),
    ("data/raw/cost_to_renovate_by_zip.xlsx", "external_workbook"),
    ("data/raw/K5_Investments_2023_historical_transactions.xlsx", "k5_source_workbook"),
    ("data/processed/k5_2023_historical_transactions_cleaned.csv", "k5_reconciliation_base"),
]


def _sha256(path: str) -> tuple[str, int]:
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
            n += len(chunk)
    return h.hexdigest(), n


def _iter_files(rel: str):
    abs_path = os.path.join(REPO, rel)
    if os.path.isdir(abs_path):
        for name in sorted(os.listdir(abs_path)):
            p = os.path.join(abs_path, name)
            if os.path.isfile(p):
                yield os.path.join(rel, name)
    elif os.path.isfile(abs_path):
        yield rel


def main() -> None:
    rows = []
    missing = []
    for rel, kind in SOURCES:
        files = list(_iter_files(rel))
        if not files:
            missing.append(rel)
        for f in files:
            sha, size = _sha256(os.path.join(REPO, f))
            rows.append({"path": f, "kind": kind, "sha256": sha, "bytes": size})

    df = pd.DataFrame(rows, columns=["path", "kind", "sha256", "bytes"]).sort_values("path")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    df.to_csv(OUT, index=False)
    print(f"Wrote {len(df)} source-file hashes -> {OUT}")
    if missing:
        print(f"NOTE: not present locally (skipped): {missing}")


if __name__ == "__main__":
    main()
