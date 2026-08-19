"""Generate or verify the JSON Schema for canonical RealBooks rehab exports."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.integration.realbooks_rehab import (  # noqa: E402
    CanonicalRealBooksRehabExport,
)


OUTPUT = Path(
    "data/contracts/realbooks/realbooks_rehab_export_payload.schema.v1.json"
)


def render_schema() -> str:
    """Return a deterministic Draft 2020-12 schema from the runtime model."""

    schema = CanonicalRealBooksRehabExport.model_json_schema(mode="validation")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "urn:realbooks:rehab-export:v1"
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    destination = ROOT / OUTPUT
    expected = render_schema()
    if args.check:
        if not destination.is_file() or destination.read_text(encoding="utf-8") != expected:
            parser.error(
                "generated export schema is missing or stale; "
                "run this command without --check"
            )
        print(f"Validated {OUTPUT}")
        return 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(expected, encoding="utf-8")
    print(f"Wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
