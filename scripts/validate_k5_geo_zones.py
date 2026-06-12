from pathlib import Path
import sys


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from realbooks_cost_model.geo.zone_validation import run_k5_geographic_zone_validation


def main() -> int:
    result = run_k5_geographic_zone_validation()
    print(
        "K5 geographic zone validation complete: "
        f"zips={len(result['zip_validation'])}, zones={len(result['zone_summary'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
