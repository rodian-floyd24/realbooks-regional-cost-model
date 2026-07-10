"""Guardrails: the seed layer is additive and changes nothing canonical.

These tests pin the governance constraints of the Tier 1 seed work:
- the canonical resolver's thresholds, versions, and fallback semantics are
  untouched;
- no canonical module imports the seed package (it is opt-in only);
- Candidate C stays experimental/non-canonical;
- seed records can never masquerade as live transactions;
- Angi-style external benchmarks stay decoupled from seed pricing.
"""

from pathlib import Path

from realbooks_cost_model.data.validators import SUPPORTED_SOURCE_TYPES
from realbooks_cost_model.pricing.geographic_pricing_resolution import (
    DEFAULT_MIN_SUPPORT_CONFIG,
    RESOLVER_VERSION,
)

SRC_ROOT = Path(__file__).resolve().parents[1] / "src" / "realbooks_cost_model"

# Packages that define canonical or stakeholder-facing behavior. None of them
# may import the seed layer; seed stays opt-in until a signed-off proposal
# wires it in (docs/methodology/seed_to_live_blending.md).
CANONICAL_PACKAGES = ("pricing", "geo", "models", "modeling", "evaluation", "regions")


class TestResolverUnchanged:
    def test_min_support_config_unchanged(self):
        assert DEFAULT_MIN_SUPPORT_CONFIG == {
            "zip": 10,
            "nearest_zip": 10,
            "zone": 15,
            "county": 20,
            "cbsa": 25,
            "state": 30,
            "max_distance_miles": 25.0,
        }

    def test_resolver_version_not_bumped_by_seed_work(self):
        # 1.2.0 = synthetic scenario-prior fallback tier (ADR 0010).
        # 1.3.0 = conservative-by-default zone gate (zone tier rejects when
        # zone_validation_results is not supplied) + broad-tier confidence cap.
        # Both are deliberate resolver changes. Seed work must never bump this.
        assert RESOLVER_VERSION == "1.3.0"


class TestSeedLayerIsAdditive:
    def test_no_canonical_module_imports_seed(self):
        offenders = []
        for package in CANONICAL_PACKAGES:
            for path in (SRC_ROOT / package).rglob("*.py"):
                if "realbooks_cost_model.seed" in path.read_text(encoding="utf-8"):
                    offenders.append(str(path))
        assert offenders == []

    def test_app_does_not_import_seed(self):
        app_dir = SRC_ROOT.parents[1] / "app"
        offenders = [
            str(path)
            for path in app_dir.rglob("*.py")
            if "realbooks_cost_model.seed" in path.read_text(encoding="utf-8")
        ]
        assert offenders == []


class TestCandidateCStaysExperimental:
    def test_zones_module_does_not_adopt_candidate_c(self):
        zones_source = (SRC_ROOT / "geo" / "zones.py").read_text(encoding="utf-8")
        assert "REVISED_MARKET_ZONE_CANDIDATE" not in zones_source
        assert "zone_design" not in zones_source


class TestSeedIsNotTransactionData:
    def test_source_taxonomy_keeps_seed_distinct(self):
        assert "seed" in SUPPORTED_SOURCE_TYPES
        assert "live_transaction" in SUPPORTED_SOURCE_TYPES

    def test_seed_record_rejects_live_transaction_source(self):
        import pytest
        from pydantic import ValidationError

        from realbooks_cost_model.seed import SeedPricingRecord

        with pytest.raises(ValidationError):
            SeedPricingRecord(
                seed_record_id="x",
                seed_source="BRRRS Calculator",
                seed_source_version="v1",
                source_type="live_transaction",
                parent_category="kitchen",
                seed_category="kitchen_remodel",
                scope_unit="job",
                base_seed_price=1000.0,
                adjusted_seed_price=1050.0,
                cpi_index_used="CPI-U",
                cpi_uplift_rate=0.03,
                formula_source_cell="B2",
                sheet_name="Rehab",
                workbook_source="BRRRS Calculator (1).xlsx",
            )


class TestAngiStaysContextOnly:
    def test_external_and_seed_packages_do_not_couple(self):
        external_dir = SRC_ROOT / "external"
        seed_dir = SRC_ROOT / "seed"
        for path in external_dir.rglob("*.py"):
            assert "realbooks_cost_model.seed" not in path.read_text(encoding="utf-8"), (
                f"{path} must not import seed pricing: Angi-style data is "
                "upper-bound/state-variance context, never seed truth."
            )
        for path in seed_dir.rglob("*.py"):
            assert "realbooks_cost_model.external" not in path.read_text(encoding="utf-8"), (
                f"{path} must not import external benchmarks: seed priors are "
                "not derived from Angi-style retail context."
            )
