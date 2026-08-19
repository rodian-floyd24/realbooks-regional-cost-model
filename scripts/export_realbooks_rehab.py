"""Export canonical RealBooks rehab rows through a read-only private-data lane."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC = REPOSITORY_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.integration.realbooks_rehab_export import (  # noqa: E402
    COHORTS,
    ExportDriftError,
    PrivateOutputError,
    ReadOnlyTransactionError,
    export_from_environment,
    validate_private_output_path,
    write_private_export,
)


DEFAULT_CATALOG_VERSION = "faster-freedom-scope-catalog.v2"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cohort",
        required=True,
        choices=tuple(COHORTS),
        help="Audited cohort/count gate; current uses no item timestamp cutoff.",
    )
    parser.add_argument(
        "--catalog-version",
        default=DEFAULT_CATALOG_VERSION,
        help="Estimator catalog context only; the exporter creates no scope mappings.",
    )
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="New ignored repository path or explicit path outside the repository.",
    )
    parser.add_argument(
        "--dotenv",
        type=Path,
        default=REPOSITORY_ROOT / ".env",
        help=argparse.SUPPRESS,
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        validate_private_output_path(
            output=args.output,
            repository_root=REPOSITORY_ROOT,
        )
        cohort = COHORTS[args.cohort]
        export = export_from_environment(
            cohort=cohort,
            catalog_version=args.catalog_version,
            dotenv_path=args.dotenv,
        )
        transport_sha256 = write_private_export(
            export,
            output=args.output,
            repository_root=REPOSITORY_ROOT,
        )
    except (ExportDriftError, PrivateOutputError, ReadOnlyTransactionError) as exc:
        parser.error(str(exc))
    except RuntimeError as exc:
        # Configuration/optional-dependency errors contain variable names only.
        parser.error(str(exc))
    except Exception:
        # Driver errors may embed host/account details; never render them.
        parser.error(
            "canonical export failed before output; verify private-network access, "
            "database credentials, and canonical schema availability"
        )
    print(
        json.dumps(
            {
                "cohort": export.cohort_name,
                "rehab_calculation_item_count": len(export.rehab_calculation_items),
                "rehab_calculation_count": len(export.rehab_calculations),
                "source_snapshot_sha256": export.source_snapshot_sha256,
                "transport_sha256": transport_sha256,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
