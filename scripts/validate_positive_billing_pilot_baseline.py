"""Validate the frozen positive-billing pilot baseline against local artifacts."""

from __future__ import annotations

from realbooks_cost_model.governance.pilot_baseline import (
    assert_valid_pilot_baseline,
)


def main() -> None:
    result = assert_valid_pilot_baseline()
    print(
        f"PASS pilot_baseline={result.pilot_baseline_id} "
        f"artifact={result.artifact_id}"
    )


if __name__ == "__main__":
    main()
