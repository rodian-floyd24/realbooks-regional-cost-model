"""Verify research-only registry labels, hashes, and model smoke predictions."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from realbooks_cost_model.governance.pilot_baseline import (  # noqa: E402
    assert_valid_pilot_baseline,
)
from realbooks_cost_model.research.operational_features import (  # noqa: E402
    RESEARCH_MODEL_ROLE,
    load_operational_tables,
    prepare_research_datasets,
)
from realbooks_cost_model.research.synthetic_estimator_suite import (  # noqa: E402
    load_research_suite,
)

DEFAULT_INPUT = REPO / "outputs/synthetic/rehab_operations_v1"
DEFAULT_ARTIFACTS = REPO / "outputs/synthetic/research_estimator_suite_v1"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--artifact-dir", type=Path, default=DEFAULT_ARTIFACTS)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    pilot = assert_valid_pilot_baseline()
    tables = load_operational_tables(args.input)
    datasets = prepare_research_datasets(tables)
    suite = load_research_suite(args.artifact_dir)
    if set(suite.models) != set(datasets):
        raise ValueError("registry model set does not match the feature contract")
    for name, model in suite.models.items():
        if model.model_role != RESEARCH_MODEL_ROLE:
            raise ValueError(f"{name} is not research-only")
        example = datasets[name].frame.iloc[[0]]
        prediction = model.predict_frame(example)
        if prediction.empty or prediction.isna().all(axis=None):
            raise ValueError(f"{name} failed its smoke prediction")
    print(
        f"research suite valid: {len(suite.models)} models; "
        f"pilot baseline valid: {pilot.pilot_baseline_id}"
    )


if __name__ == "__main__":
    main()
