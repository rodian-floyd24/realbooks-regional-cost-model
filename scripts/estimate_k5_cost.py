"""Baseline diagnostic CLI for the K5 median estimator.

This command intentionally delegates to ``models.K5MVPBaselineEstimator`` for
historical baseline/evaluation use. Production-style quote/resolution demos
should use ``scripts/demo_geographic_pricing_resolution.py`` or import
``realbooks_cost_model.pricing.resolve_price_for_location``.
"""

from pathlib import Path
import sys


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from realbooks_cost_model.models.baseline_estimators import main


if __name__ == "__main__":
    raise SystemExit(main())
