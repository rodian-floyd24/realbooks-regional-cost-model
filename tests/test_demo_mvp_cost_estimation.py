import subprocess
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEMO_PATH = PROJECT_ROOT / "examples" / "demo_mvp_cost_estimation.py"

spec = spec_from_file_location("demo_mvp_cost_estimation", DEMO_PATH)
assert spec is not None
assert spec.loader is not None
demo_module = module_from_spec(spec)
spec.loader.exec_module(demo_module)

build_demo_result = demo_module.build_demo_result
main = demo_module.main


def test_demo_result_is_synthetic_and_deterministic():
    result = build_demo_result()
    estimate = result["estimate"]

    assert "synthetic" in result["disclaimer"].lower()
    assert result["normalized_zip_examples"]["whitespace"] == "34232"
    assert result["normalized_zip_examples"]["integer"] == "34232"
    assert result["normalized_zip_examples"]["zip_plus_four"] == "34236"
    assert result["normalized_zip_examples"]["leading_zero"] == "03301"
    assert all(
        isinstance(zip_code, str)
        for zip_code in result["normalized_zip_examples"].values()
    )

    assert result["direct_zone_id"] == "SRQ_CENTRAL_LWR_ADJACENT"
    assert result["sparse_zip"] == "34238"
    assert result["inherited_zone_id"] == "SRQ_CENTRAL_LWR_ADJACENT"

    assert result["seed_cost"] == 15000.0
    assert result["external_benchmark_cost"] == 16500.0
    assert result["live_cost"] == 14200.0
    assert result["n_live"] == 15

    assert estimate.prior_cost == 15300.0
    assert estimate.live_weight == 0.375
    assert estimate.estimated_cost == 14887.5
    assert estimate.method == "seed_external_live_blend"


def test_demo_main_prints_required_diagnostics(capsys):
    main()
    captured = capsys.readouterr()

    assert "RealBooks Regional Rehab-Cost MVP Demo" in captured.out
    assert "All values in this demo are synthetic" in captured.out
    assert "ZIP normalization" in captured.out
    assert "Provisional Sarasota zone assignment" in captured.out
    assert "Sparse ZIP geographic inheritance" in captured.out
    assert "Synthetic cost inputs" in captured.out
    assert "prior_cost:" in captured.out
    assert "live_weight:" in captured.out
    assert "estimated_cost:" in captured.out
    assert "method:" in captured.out


def test_demo_script_runs_from_repo_root():
    completed = subprocess.run(
        [sys.executable, "examples/demo_mvp_cost_estimation.py"],
        cwd=PROJECT_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )

    assert "RealBooks Regional Rehab-Cost MVP Demo" in completed.stdout
    assert "estimated_cost: $14,887.50" in completed.stdout
