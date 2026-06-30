"""Stage-0 data-trust contract tests.

Acceptance criterion (prompt §6 Stage 0): the Pandera schema must reject a
targeted synthetic violation fixture for EACH of invariants §3.1–§3.7, and pass
on the real canonical frame. One failing fixture per invariant is provided
below, plus a happy-path validation of ``k5_canonical_transactions.csv``.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from pandera.errors import SchemaError, SchemaErrors

from realbooks_cost_model.data import modeling_contract as mc
from realbooks_cost_model.data import stage0_governance as gov

CANONICAL_CSV = Path("data/processed/k5_canonical_transactions.csv")


# ---------------------------------------------------------------------------
# §2.4 anti-gaming guard: the frozen Stage-0 thresholds are strengthen-only.
# A later self-correction must not loosen them to make a downstream gate pass.
# ---------------------------------------------------------------------------
def test_frozen_thresholds_are_not_weakened():
    assert gov.CALIBRATION_MASS_GATE >= 50, "mass gate may only be raised, never lowered"
    assert gov.REGION_CONDITIONAL_COVERAGE_ENABLED is False, "region-conditional stays off"
    assert "scope_x_region" not in gov.ALLOWED_GROUPING_LEVELS
    assert "project_held_out" not in gov.ACCEPTED_GROUPED_SPLITS
    assert gov.PROJECT_HELD_OUT_AVAILABLE is False


# ---------------------------------------------------------------------------
# A small, valid base frame the fixtures perturb one invariant at a time.
# ---------------------------------------------------------------------------
def _valid_base() -> pd.DataFrame:
    # 9 rows across 3 assets / several vendors so job_size tertiles and grouped
    # keys are well-defined.
    rows = []
    layout = {
        "prop_a": 1, "prop_b": 3, "prop_c": 5,  # asset -> line count (drives job_size)
    }
    vendors = ["v1", "v2", "v3", "v4", "v5"]
    vi = 0
    for asset, n in layout.items():
        for _ in range(n):
            rows.append(
                {
                    mc.COST_COLUMN: 100.0 + vi,
                    mc.ASSET_COLUMN: asset,
                    mc.VENDOR_COLUMN: vendors[vi % len(vendors)],
                    mc.DATE_COLUMN: "2023-05-01",
                    mc.SOURCE_TYPE_COLUMN: "live_transaction",
                    mc.SCOPE_TIER_COLUMN: "contractor_labor",
                    mc.ZIP_COLUMN: "34293",
                    mc.COUNTY_COLUMN: "Sarasota",
                    mc.GEO_METHOD_COLUMN: "zip_exact",
                }
            )
            vi += 1
    return pd.DataFrame(rows)


def _flag_and_validate(df: pd.DataFrame) -> pd.DataFrame:
    flagged = mc.add_contract_flags(df, live_geo=False)
    return mc.modeling_frame_schema().validate(flagged, lazy=False)


def test_valid_base_passes():
    out = _flag_and_validate(_valid_base())
    assert len(out) == 9
    assert set(out[mc.JOB_SIZE_COLUMN].unique()) <= set(mc.VALID_JOB_SIZES)


# ---------------------------------------------------------------------------
# §3.1 — canonical cost
# ---------------------------------------------------------------------------
def test_invariant_3_1_nonpositive_cost_rejected():
    df = _valid_base()
    df.loc[0, mc.COST_COLUMN] = 0.0  # non-positive cost
    with pytest.raises((SchemaError, SchemaErrors)):
        _flag_and_validate(df)


def test_invariant_3_1_exclusion_logs_reason():
    df = _valid_base()
    df.loc[0, mc.COST_COLUMN] = None  # missing cost -> excluded WITH reason, not dropped silently
    log = mc.enforce_canonical_cost(df)
    assert log.n_excluded == 1
    assert log.excluded["exclusion_reason"].iloc[0] == "missing_or_nonnumeric_cost"


# ---------------------------------------------------------------------------
# §3.2 — canonical date or date_quality_flag; batch-sentinel detection
# ---------------------------------------------------------------------------
def test_invariant_3_2_missing_date_without_flag_rejected():
    df = _valid_base()
    flagged = mc.add_contract_flags(df, live_geo=False)
    flagged.loc[0, mc.DATE_COLUMN] = None
    flagged.loc[0, mc.DATE_QUALITY_COLUMN] = mc.DATE_QUALITY_OK  # claims ok but no date
    with pytest.raises((SchemaError, SchemaErrors)):
        mc.modeling_frame_schema().validate(flagged, lazy=False)


def test_invariant_3_2_batch_sentinel_literal_flagged():
    df = _valid_base()
    df[mc.DATE_COLUMN] = "1970-01-01"  # epoch sentinel
    flag = mc.detect_batch_sentinel(df)
    assert (flag == mc.DATE_QUALITY_SENTINEL).all()


def test_invariant_3_2_batch_sentinel_concentration_flagged():
    # Many rows, many vendors, one date -> batch-export fingerprint.
    n = mc.SENTINEL_MIN_ROWS_ON_DATE + 5
    df = pd.DataFrame(
        {
            mc.DATE_COLUMN: ["2023-12-31"] * n,
            mc.VENDOR_COLUMN: [f"v{i}" for i in range(n)],  # all distinct
        }
    )
    flag = mc.detect_batch_sentinel(df)
    assert (flag == mc.DATE_QUALITY_SENTINEL).all()


# ---------------------------------------------------------------------------
# §3.3 — canonical asset link or unresolved_provenance flag
# ---------------------------------------------------------------------------
def test_invariant_3_3_missing_asset_without_flag_rejected():
    df = _valid_base()
    flagged = mc.add_contract_flags(df, live_geo=False)
    flagged.loc[0, mc.ASSET_COLUMN] = None
    flagged.loc[0, mc.UNRESOLVED_PROVENANCE_COLUMN] = False  # claims resolved but no asset
    with pytest.raises((SchemaError, SchemaErrors)):
        mc.modeling_frame_schema().validate(flagged, lazy=False)


# ---------------------------------------------------------------------------
# §3.4 — geography derived from the asset (consistent per asset)
# ---------------------------------------------------------------------------
def test_invariant_3_4_asset_with_two_zips_rejected():
    df = _valid_base()
    # Same asset, two different ZIPs -> geography is not asset-derived.
    mask = df[mc.ASSET_COLUMN] == "prop_c"
    df.loc[df[mask].index[0], mc.ZIP_COLUMN] = "33950"
    with pytest.raises((SchemaError, SchemaErrors)):
        _flag_and_validate(df)


def test_invariant_3_4_state_fallback_flagged_unresolved():
    df = _valid_base()
    df.loc[0, mc.GEO_METHOD_COLUMN] = "state_fallback"
    flagged = mc.add_contract_flags(df, live_geo=False)
    assert bool(flagged.loc[0, mc.UNRESOLVED_GEOGRAPHY_COLUMN]) is True


# ---------------------------------------------------------------------------
# §3.5 — no benchmark row in the observed-transaction training frame
# ---------------------------------------------------------------------------
def test_invariant_3_5_benchmark_source_rejected():
    df = _valid_base()
    df.loc[0, mc.SOURCE_TYPE_COLUMN] = "public_cost_guide"  # a benchmark source
    with pytest.raises((SchemaError, SchemaErrors)):
        _flag_and_validate(df)


# ---------------------------------------------------------------------------
# §3.6 — grouped-split keys present and populated
# ---------------------------------------------------------------------------
def test_invariant_3_6_missing_vendor_key_rejected():
    df = _valid_base()
    df.loc[0, mc.VENDOR_COLUMN] = None  # split key not populated
    with pytest.raises((SchemaError, SchemaErrors)):
        _flag_and_validate(df)


# ---------------------------------------------------------------------------
# §3.7 — job_size is a non-cost feature
# ---------------------------------------------------------------------------
def test_invariant_3_7_cost_derived_job_size_rejected():
    df = _valid_base()
    flagged = mc.add_contract_flags(df, live_geo=False)
    # Overwrite job_size with a COST-derived bucket; the non-cost re-derivation
    # will disagree and the §3.7 wide check must fail.
    flagged[mc.JOB_SIZE_COLUMN] = pd.qcut(
        flagged[mc.COST_COLUMN], q=3, labels=list(mc.VALID_JOB_SIZES)
    ).astype("object")
    with pytest.raises((SchemaError, SchemaErrors)):
        mc.modeling_frame_schema().validate(flagged, lazy=False)


def test_invariant_3_7_job_size_independent_of_cost():
    df = _valid_base()
    flagged = mc.add_contract_flags(df, live_geo=False)
    # Shuffle the cost column; job_size (non-cost) must be unchanged.
    reshuffled = flagged.copy()
    reshuffled[mc.COST_COLUMN] = flagged[mc.COST_COLUMN].sample(frac=1, random_state=0).to_numpy()
    assert mc.derive_job_size(reshuffled).tolist() == mc.derive_job_size(flagged).tolist()


# ---------------------------------------------------------------------------
# Happy path on the real canonical frame.
# ---------------------------------------------------------------------------
@pytest.mark.skipif(not CANONICAL_CSV.exists(), reason="canonical frame not present")
def test_real_canonical_frame_validates():
    df = pd.read_csv(CANONICAL_CSV, dtype={mc.ZIP_COLUMN: str, mc.ASSET_COLUMN: str, mc.VENDOR_COLUMN: str})
    result = mc.validate_modeling_frame(df, live_geo=False)
    # §3.1 — every kept row has a positive canonical cost.
    assert (result.validated[mc.COST_COLUMN] > 0).all()
    # < 5% unresolved geography or sentinel timestamps after flagging (measured).
    n = len(result.validated)
    unresolved = int(result.validated[mc.UNRESOLVED_GEOGRAPHY_COLUMN].sum())
    sentinel = int((result.validated[mc.DATE_QUALITY_COLUMN] == mc.DATE_QUALITY_SENTINEL).sum())
    assert (unresolved + sentinel) / n < 0.05, (unresolved, sentinel, n)
