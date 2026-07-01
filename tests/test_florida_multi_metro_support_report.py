from datetime import date

from realbooks_cost_model.external.florida_multi_metro.census_bps import normalize_bps_row
from realbooks_cost_model.external.florida_multi_metro.build_support_report import (
    _minimum_support_met,
    build_support_report,
)
from realbooks_cost_model.external.florida_multi_metro.schemas import (
    PermitBenchmarkObservation,
    SupportStatus,
)


def _permit(index: int, metro: str, scope: str) -> PermitBenchmarkObservation:
    return PermitBenchmarkObservation(
        source_id="orlando_permits",
        jurisdiction="Fixture City",
        metro=metro,
        county="Fixture",
        permit_number=f"P-{metro}-{index}",
        issued_date=date(2025, index % 12 + 1, 1),
        declared_valuation=10000 + index,
        normalized_scope_category=scope,
        residential_flag=True,
        geographic_precision="address",
        limitations=("Applicant-declared valuation; not invoice truth.",),
    )


def test_support_report_does_not_promote_sparse_permit_data() -> None:
    report = build_support_report({"orlando_permits": [_permit(0, "Orlando", "roofing")]})
    permit_row = report.loc[report["source_id"] == "orlando_permits"].iloc[0]

    assert permit_row["support_status"] == SupportStatus.BENCHMARK_ONLY
    assert permit_row["training_observation_eligible_count"] == 0
    assert permit_row["benchmark_observation_count"] == 1


def test_minimum_support_gate_requires_multi_metro_depth() -> None:
    metros = ["Orlando", "Tampa", "Jacksonville"]
    scopes = ["roofing", "hvac", "electrical", "plumbing", "kitchen"]
    records = [_permit(index, metros[index % 3], scopes[index % 5]) for index in range(150)]

    assert _minimum_support_met(records) is True

    report = build_support_report({"orlando_permits": records})
    permit_statuses = set(report.loc[report["source_id"] == "orlando_permits", "support_status"])
    assert permit_statuses == {SupportStatus.MEETS_MINIMUM_SUPPORT}


def test_context_sources_are_context_only_when_rows_exist() -> None:
    bps_record = normalize_bps_row(
        {
            "year": "2025",
            "state": "FL",
            "county": "Orange",
            "units_authorized": "100",
            "construction_valuation": "50000000",
        }
    )
    report = build_support_report({"orlando_permits": [], "census_bps": [bps_record]})

    statuses = dict(zip(report["source_id"], report["support_status"], strict=False))
    assert statuses["orlando_permits"] == SupportStatus.NOT_STARTED
    assert statuses["census_bps"] == SupportStatus.CONTEXT_ONLY
