"""Parametric, rule-constrained synthetic scenario-prior generator (ADR 0010).

Cost formula per synthetic transaction::

    synthetic_cost = national_scope_prior
                   x state_multiplier
                   x category_factor            (1.0 in v2; reserved hook)
                   x finish_tier_factor          (budget 0.80 / standard 1.00 / premium 1.35)
                   x quantity_factor             (1.0 in v2, job grain; reserved hook)
                   x property_complexity_factor  (simple 0.90 / typical 1.00 / complex 1.20)
                   x exp(noise)                  (lognormal, sigma=0.25)

Numeric values come only from priors, multipliers, and seeded sampled
distributions — never from an LLM.

Gap targeting (generate for gaps, not everywhere):

* Tier 1 ``gap_fill_florida``: Florida focus metros (Sarasota/Venice/Bradenton
  home market + major FL metros) x priority rehab scopes, SKIPPING any
  (category, FL) cell where the real modeling dataset already has support
  >= REAL_SUPPORT_THRESHOLD rows.
* Tier 2 ``national_scenario_coverage``: remaining top-50 metros x the seven
  core scopes (kitchen/bath/flooring/roofing/hvac/plumbing/electrical),
  sparse rows per cell — coverage and cold-start testing, not volume.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from realbooks_cost_model.synthetic.schemas import (
    SyntheticReceiptLineRecord,
    SyntheticTransactionRecord,
    validate_reconciliation,
)

REPO = Path(__file__).resolve().parents[3]
PRIORS = REPO / "data/reference/cost_to_renovate_national_project_priors.csv"
MULTIPLIERS = REPO / "data/reference/cost_to_renovate_state_multiplier_priors.csv"
CROSSWALK = REPO / "data/reference/rehab_category_crosswalk.csv"
REAL_MODELING = REPO / "data/processed/modeling_dataset.csv"

GENERATOR_VERSION = "v2"
DEFAULT_SEED = 20260707
LOGNORMAL_SIGMA = 0.25
DATE_START, DATE_END = "2023-01-01", "2025-12-31"
REAL_SUPPORT_THRESHOLD = 50  # real rows per (category, state) above which we skip

FINISH_TIERS = {"budget": 0.80, "standard": 1.00, "premium": 1.35}
COMPLEXITY = {"simple": 0.90, "typical": 1.00, "complex": 1.20}
CATEGORY_FACTOR = 1.0  # reserved hook
QUANTITY_FACTOR = 1.0  # reserved hook (job grain)

# Map modeling-dataset item_category -> controlled taxonomy, for gap detection.
REAL_CATEGORY_MAP = {
    "hvac_replacement": "hvac",
    "plumbing_repair": "plumbing",
    "drywall_install": "drywall_plaster",
    "painting": "painting",
    "flooring_install": "flooring",
}

CORE_SCOPES = ["kitchen", "bathroom", "flooring", "roofing", "hvac", "plumbing", "electrical"]
FLORIDA_PRIORITY_SCOPES = CORE_SCOPES + [
    "painting", "windows_doors", "water_heater", "drywall_plaster",
    "cabinets_countertops", "appliances_fixtures", "septic_sewer",
]

# (metro, state, representative principal-city ZIP)
FLORIDA_FOCUS_METROS = [
    ("North Port-Sarasota-Bradenton", "FL", "34236"),
    ("Tampa-St. Petersburg-Clearwater", "FL", "33602"),
    ("Orlando-Kissimmee-Sanford", "FL", "32801"),
    ("Miami-Fort Lauderdale-Pompano Beach", "FL", "33130"),
    ("Jacksonville", "FL", "32202"),
]
NATIONAL_METROS = [
    ("New York-Newark-Jersey City", "NY", "10001"),
    ("Los Angeles-Long Beach-Anaheim", "CA", "90012"),
    ("Chicago-Naperville-Elgin", "IL", "60601"),
    ("Dallas-Fort Worth-Arlington", "TX", "75201"),
    ("Houston-The Woodlands-Sugar Land", "TX", "77002"),
    ("Atlanta-Sandy Springs-Alpharetta", "GA", "30303"),
    ("Washington-Arlington-Alexandria", "MD", "20001"),
    ("Philadelphia-Camden-Wilmington", "PA", "19103"),
    ("Phoenix-Mesa-Chandler", "AZ", "85004"),
    ("Boston-Cambridge-Newton", "MA", "02108"),
    ("Riverside-San Bernardino-Ontario", "CA", "92501"),
    ("San Francisco-Oakland-Berkeley", "CA", "94103"),
    ("Detroit-Warren-Dearborn", "MI", "48226"),
    ("Seattle-Tacoma-Bellevue", "WA", "98104"),
    ("Minneapolis-St. Paul-Bloomington", "MN", "55401"),
    ("San Diego-Chula Vista-Carlsbad", "CA", "92101"),
    ("Denver-Aurora-Lakewood", "CO", "80202"),
    ("St. Louis", "MO", "63101"),
    ("Baltimore-Columbia-Towson", "MD", "21201"),
    ("Charlotte-Concord-Gastonia", "NC", "28202"),
    ("San Antonio-New Braunfels", "TX", "78205"),
    ("Portland-Vancouver-Hillsboro", "OR", "97204"),
    ("Sacramento-Roseville-Folsom", "CA", "95814"),
    ("Pittsburgh", "PA", "15222"),
    ("Las Vegas-Henderson-Paradise", "NV", "89101"),
    ("Austin-Round Rock-Georgetown", "TX", "78701"),
    ("Cincinnati", "OH", "45202"),
    ("Kansas City", "MO", "64106"),
    ("Columbus", "OH", "43215"),
    ("Indianapolis-Carmel-Anderson", "IN", "46204"),
    ("Cleveland-Elyria", "OH", "44113"),
    ("San Jose-Sunnyvale-Santa Clara", "CA", "95113"),
    ("Nashville-Davidson-Murfreesboro", "TN", "37203"),
    ("Virginia Beach-Norfolk-Newport News", "VA", "23451"),
    ("Providence-Warwick", "RI", "02903"),
    ("Milwaukee-Waukesha", "WI", "53202"),
    ("Oklahoma City", "OK", "73102"),
    ("Raleigh-Cary", "NC", "27601"),
    ("Memphis", "TN", "38103"),
    ("Richmond", "VA", "23219"),
    ("Louisville/Jefferson County", "KY", "40202"),
    ("New Orleans-Metairie", "LA", "70112"),
    ("Salt Lake City", "UT", "84101"),
    ("Hartford-East Hartford-Middletown", "CT", "06103"),
    ("Buffalo-Cheektowaga", "NY", "14202"),
    ("Birmingham-Hoover", "AL", "35203"),
]
# Categories where a permit-fee line is plausible.
PERMIT_SCOPES = {"roofing", "hvac", "electrical", "plumbing", "septic_sewer", "kitchen", "bathroom"}


@dataclass
class CategoryPrior:
    category: str
    median_cost: float
    source_prior_ids: str  # semicolon-joined project slugs


def build_category_priors() -> dict[str, CategoryPrior]:
    priors = pd.read_csv(PRIORS)
    crosswalk = pd.read_csv(CROSSWALK)
    merged = priors.merge(
        crosswalk[["source_project_name", "source_project_slug", "controlled_category"]]
        .drop_duplicates("source_project_name"),
        left_on="project_name",
        right_on="source_project_name",
        how="inner",
    ).dropna(subset=["controlled_category"])
    out: dict[str, CategoryPrior] = {}
    for cat, grp in merged.groupby("controlled_category"):
        out[str(cat)] = CategoryPrior(
            category=str(cat),
            median_cost=float(grp["national_average_cost"].median()),
            source_prior_ids=";".join(sorted(grp["source_project_slug"])),
        )
    return out


def real_support_by_category_state() -> dict[tuple[str, str], int]:
    real = pd.read_csv(REAL_MODELING)
    real["controlled"] = real["item_category"].map(REAL_CATEGORY_MAP)
    counts = real.dropna(subset=["controlled"]).groupby(["controlled", "state"]).size()
    return {(str(c), str(s)): int(n) for (c, s), n in counts.items()}


def _plan_cells() -> list[tuple[str, str, str, str, str, int]]:
    """(metro, state, zip, category, tier, rows) — gap-targeted plan."""
    support = real_support_by_category_state()
    cells = []
    for metro, state, zip_code in FLORIDA_FOCUS_METROS:
        for cat in FLORIDA_PRIORITY_SCOPES:
            if support.get((cat, state), 0) >= REAL_SUPPORT_THRESHOLD:
                continue  # real data already covers this (category, state)
            cells.append((metro, state, zip_code, cat, "gap_fill_florida", 8))
    for metro, state, zip_code in NATIONAL_METROS:
        for cat in CORE_SCOPES:
            cells.append((metro, state, zip_code, cat, "national_scenario_coverage", 4))
    return cells


def generate(seed: int = DEFAULT_SEED) -> tuple[
    list[SyntheticTransactionRecord], list[SyntheticReceiptLineRecord], dict
]:
    rng = np.random.default_rng(seed)
    cat_priors = build_category_priors()
    multipliers = dict(
        zip(*(lambda m: (m["state"], m["state_multiplier"]))(pd.read_csv(MULTIPLIERS)))
    )
    dates = pd.date_range(DATE_START, DATE_END, freq="D")
    tier_names = list(FINISH_TIERS)
    cx_names = list(COMPLEXITY)

    txns: list[SyntheticTransactionRecord] = []
    lines: list[SyntheticReceiptLineRecord] = []
    skipped = []
    tid = 1
    plan = _plan_cells()
    for metro, state, zip_code, cat, tier, n_rows in plan:
        prior = cat_priors.get(cat)
        if prior is None:
            skipped.append(cat)
            continue
        state_mult = float(multipliers[state])
        for _ in range(n_rows):
            finish = tier_names[rng.integers(0, 3)]
            cx = cx_names[rng.integers(0, 3)]
            amount = round(
                prior.median_cost
                * state_mult
                * CATEGORY_FACTOR
                * FINISH_TIERS[finish]
                * QUANTITY_FACTOR
                * COMPLEXITY[cx]
                * float(rng.lognormal(0.0, LOGNORMAL_SIGMA)),
                2,
            )
            txn_id = f"SYNTXN-{tid:06d}"
            common = dict(
                synthetic_generator_version=GENERATOR_VERSION,
                source_prior_ids=prior.source_prior_ids,
                synthetic_seed=seed,
            )
            txns.append(
                SyntheticTransactionRecord(
                    canonical_transaction_id=txn_id,
                    amount=amount,
                    service_category=cat,
                    state=state,
                    zip_code=zip_code,
                    metro_area=metro,
                    transaction_date=dates[rng.integers(0, len(dates))].date().isoformat(),
                    finish_tier=finish,
                    property_complexity=cx,
                    generation_tier=tier,
                    basis_prior_cost=round(prior.median_cost, 2),
                    state_multiplier=state_mult,
                    **common,
                )
            )
            # Split into lines that reconcile exactly to the cent.
            material_share = float(rng.beta(5, 3))
            permit = cat in PERMIT_SCOPES and rng.random() < 0.15
            permit_amt = round(min(350.0, amount * 0.04), 2) if permit else 0.0
            material_amt = round((amount - permit_amt) * material_share, 2)
            labor_amt = round(amount - permit_amt - material_amt, 2)
            parts = [("materials", material_amt), ("labor", labor_amt)]
            if permit:
                parts.append(("permit_fee", permit_amt))
            for i, (kind, amt) in enumerate(p for p in parts if p[1] > 0):
                lines.append(
                    SyntheticReceiptLineRecord(
                        receipt_line_id=f"SYNLINE-{tid:06d}-{i}",
                        canonical_transaction_id=txn_id,
                        line_kind=kind,  # type: ignore[arg-type]
                        amount=amt,
                        service_category=cat,
                        **common,
                    )
                )
            tid += 1

    validate_reconciliation(txns, lines)
    manifest = {
        "generator_version": GENERATOR_VERSION,
        "generation_method": "parametric_rule_constrained",
        "seed": seed,
        "adr": "docs/adr/0010-synthetic-data-scenario-prior.md",
        "model_role": "synthetic_scenario_prior",
        "eligible_as_training_observation": False,
        "cost_formula": (
            "national_scope_prior x state_multiplier x category_factor x "
            "finish_tier_factor x quantity_factor x property_complexity_factor x exp(noise)"
        ),
        "lognormal_sigma": LOGNORMAL_SIGMA,
        "real_support_threshold": REAL_SUPPORT_THRESHOLD,
        "n_transactions": len(txns),
        "n_receipt_lines": len(lines),
        "tiers": {
            t: int(sum(1 for x in txns if x.generation_tier == t))
            for t in ("gap_fill_florida", "national_scenario_coverage")
        },
        "categories_skipped_no_prior": sorted(set(skipped)),
        "inputs": [str(p.relative_to(REPO)) for p in (PRIORS, MULTIPLIERS, CROSSWALK, REAL_MODELING)],
    }
    return txns, lines, manifest
