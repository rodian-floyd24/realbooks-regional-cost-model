#!/usr/bin/env python3
"""Fail-closed deployment entrypoint for the unified pricing Streamlit app."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
for entry in (str(ROOT), str(SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from app.unified_pricing_calculator import (  # noqa: E402
    CalculatorSetupError,
    LAUNCHER_PREFLIGHT_FD_ENV,
    LAUNCHER_PREFLIGHT_TOKEN_ENV,
    configured_serving_asset_mode,
    launcher_preflight_attestation_bytes,
    load_serving_assets,
)
from scripts.preflight_unified_pricing_deployment import (  # noqa: E402
    DeploymentPreflightError,
    smoke_calculator_assets,
)


APP = ROOT / "app/unified_pricing_calculator.py"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "streamlit_args",
        nargs=argparse.REMAINDER,
        help="arguments passed after -- to streamlit run",
    )
    args = parser.parse_args(argv)
    streamlit_args = list(args.streamlit_args)
    if streamlit_args[:1] == ["--"]:
        streamlit_args = streamlit_args[1:]
    try:
        mode = configured_serving_asset_mode()
        assets = load_serving_assets()
        smoke = smoke_calculator_assets(assets)
    except (CalculatorSetupError, DeploymentPreflightError) as exc:
        print(f"application startup BLOCKED: {exc}", file=sys.stderr)
        return 2

    print(
        json.dumps(
            {"asset_mode": mode, "preflight": "ready", "smoke": smoke},
            sort_keys=True,
        ),
        flush=True,
    )
    command = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(APP),
        *streamlit_args,
    ]
    token = secrets.token_hex(32)
    attestation = tempfile.TemporaryFile()
    attestation.write(launcher_preflight_attestation_bytes(token))
    attestation.flush()
    attestation.seek(0)
    os.set_inheritable(attestation.fileno(), True)
    environment = dict(os.environ)
    environment[LAUNCHER_PREFLIGHT_TOKEN_ENV] = token
    environment[LAUNCHER_PREFLIGHT_FD_ENV] = str(attestation.fileno())
    try:
        os.execvpe(sys.executable, command, environment)
    finally:
        attestation.close()
    raise AssertionError("streamlit process replacement unexpectedly returned")


if __name__ == "__main__":
    raise SystemExit(main())
