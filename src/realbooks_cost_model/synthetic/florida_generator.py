"""Florida synthetic rehab dataset generator (v3, ADR 0010 lane).

Extends the v2 parametric core with three EXTERNALLY-sourced factors that
landed via the 2026-07 multi-metro pulls — the "new external information"
condition under which re-testing synthetic training arms is justified:

    synthetic_cost = national_scope_prior            (Cost To Renovate, tracked)
                   x FL_state_multiplier             (Cost To Renovate, tracked)
                   x metro_wage_factor               (BLS OEWS, tracked reference)
                   x ppi_temporal_factor             (BLS PPI published series)
                   x finish_tier x complexity x exp(noise)   (v2 mechanics)

with row COUNTS per metro x category weighted by permit scope-mix frequencies
(composition only — the 2026-07-11 cross-metro diagnostic showed permit
valuation LEVELS are unusable across jurisdictions, so they never touch
amounts here).

Deliberately K5-FREE: no real RealBooks row informs any parameter, so the
training-arms evaluation on real holdout stays a clean test of whether
external knowledge helps — and synthetic rows can never be a laundered copy
of the real book.

Everything else follows ADR 0010 verbatim: full label set, whole-dollar
amounts, category ratio bounds, deterministic seed, scenario-prior role only.
Training use requires the arms evaluation to clear the promotion bar; it is
never assumed.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from realbooks_cost_model.synthetic.generator import (
    CATEGORY_RATIO_BOUNDS,
    COMPLEXITY,
    DEFAULT_RATIO_BOUNDS,
    FINISH_TIERS,
    FLORIDA_PRIORITY_SCOPES,
    LOGNORMAL_SIGMA,
    MULTIPLIERS,
    PERMIT_SCOPES,
    REPO,
    build_category_priors,
)
from realbooks_cost_model.synthetic.schemas import (
    SyntheticReceiptLineRecord,
    SyntheticTransactionRecord,
    validate_reconciliation,
)

GENERATOR_VERSION = "v3_florida"
DEFAULT_SEED = 20260714
ID_BLOCK_START = 500001  # distinct block: v2 occupies 000001-001648
DATE_START, DATE_END = "2024-07-01", "2026-06-30"
PPI_BASE_YEAR = 2023

WAGE_INDEX_CSV = REPO / "data/reference/oews_fl_metro_wage_index.csv"
SCOPE_MIX_CSV = REPO / "data/reference/fl_metro_permit_scope_mix.csv"
PPI_CSV = REPO / "data/external/bls_ppi_construction_materials_provisional.csv"

# (metro_area label, state, representative ZIP, OEWS metro name)
FLORIDA_METROS = [
    ("North Port-Sarasota-Bradenton", "FL", "34236", "North Port-Sarasota-Bradenton, FL"),
    ("Tampa-St. Petersburg-Clearwater", "FL", "33602", "Tampa-St. Petersburg-Clearwater, FL"),
    ("Orlando-Kissimmee-Sanford", "FL", "32801", "Orlando-Kissimmee-Sanford, FL"),
    ("Miami-Fort Lauderdale-Pompano Beach", "FL", "33130", "Miami-Fort Lauderdale-West Palm Beach, FL"),
    ("Jacksonville", "FL", "32202", "Jacksonville, FL"),
]

# Labor share of total job cost per category — DOCUMENTED ASSUMPTIONS, not
# measurements. Used only to damp the wage index (materials do not vary with
# metro wages): metro_wage_factor = 1 + share x (trade_index - 1).
CATEGORY_LABOR_SHARE: dict[str, float] = {
    "plumbing": 0.60, "electrical": 0.60, "septic_sewer": 0.55, "hvac": 0.45,
    "roofing": 0.50, "water_heater": 0.40, "kitchen": 0.45, "bathroom": 0.50,
    "flooring": 0.40, "painting": 0.65, "drywall_plaster": 0.60,
    "windows_doors": 0.40, "cabinets_countertops": 0.40, "appliances_fixtures": 0.25,
}
DEFAULT_LABOR_SHARE = 0.50

# Category -> OEWS trade with an unambiguous mapping; others use the metro's
# all-trades median (same discipline as the cross-metro diagnostics).
CATEGORY_TRADE_MAP: dict[str, str] = {
    "roofing": "47-2181", "hvac": "49-9021",
    "electrical": "47-2111", "plumbing": "47-2152",
    "water_heater": "47-2152", "septic_sewer": "47-2152",
    "painting": "47-2141", "drywall_plaster": "47-2031",
}

# Permit scope-mix vocabulary -> generator taxonomy (composition only).
MIX_SCOPE_TO_CATEGORY: dict[str, str] = {
    "roofing": "roofing", "hvac": "hvac", "electrical": "electrical",
    "plumbing": "plumbing", "kitchen": "kitchen", "bathroom": "bathroom",
    "flooring": "flooring", "windows_doors": "windows_doors",
    "drywall": "drywall_plaster",
    # 'renovation' / 'general_rehab' are whole-project scopes with no single
    # category; excluded from the mix rather than guessed.
}

ROWS_PER_METRO = 220          # scaled by mix weights across categories
MIN_ROWS_PER_CELL = 4         # floor so no priced category is absent


def load_wage_factors() -> dict[tuple[str, str], float]:
    """(oews_metro, category) -> metro_wage_factor (Sarasota = 1.0)."""
    wage = pd.read_csv(WAGE_INDEX_CSV)
    factors: dict[tuple[str, str], float] = {}
    for metro, group in wage.groupby("metro"):
        per_trade = dict(zip(group["occupation_code"], group["relative_labor_cost_index"]))
        all_trades = float(group["relative_labor_cost_index"].median())
        for cat in FLORIDA_PRIORITY_SCOPES:
            trade = CATEGORY_TRADE_MAP.get(cat)
            index = float(per_trade.get(trade, all_trades)) if trade else all_trades
            share = CATEGORY_LABOR_SHARE.get(cat, DEFAULT_LABOR_SHARE)
            factors[(str(metro), cat)] = 1.0 + share * (index - 1.0)
    return factors


def load_ppi_factors() -> dict[int, float]:
    """year -> ppi(year)/ppi(base): published temporal material index."""
    ppi = pd.read_csv(PPI_CSV)
    table = {int(r["year"]): float(r["ppi_index"]) for _, r in ppi.iterrows()}
    base = table[PPI_BASE_YEAR]
    return {year: value / base for year, value in table.items()}


def load_mix_weights() -> dict[tuple[str, str], float]:
    """(oews_metro, category) -> composition weight from permit scope mix.

    Metros without permit coverage (Sarasota, Jacksonville) use the pooled
    FL mix. Categories absent from the mix get a uniform residual weight so
    the dataset still covers every priced scope.
    """
    mix = pd.read_csv(SCOPE_MIX_CSV)
    mix["category"] = mix["scope"].map(MIX_SCOPE_TO_CATEGORY)
    mapped = mix.dropna(subset=["category"])

    pooled = mapped.groupby("category")["qualifying_count"].sum()
    pooled_weights = (pooled / pooled.sum()).to_dict()

    weights: dict[tuple[str, str], float] = {}
    metros_with_mix = set(mapped["metro"])
    for _, _, _, oews_metro in FLORIDA_METROS:
        if oews_metro in metros_with_mix:
            metro_counts = mapped[mapped["metro"] == oews_metro].groupby("category")[
                "qualifying_count"
            ].sum()
            metro_weights = (metro_counts / metro_counts.sum()).to_dict()
        else:
            metro_weights = dict(pooled_weights)
        # Uniform residual for priced categories the mix never mentions.
        missing = [c for c in FLORIDA_PRIORITY_SCOPES if c not in metro_weights]
        residual_each = 0.02
        for cat in missing:
            metro_weights[cat] = residual_each
        total = sum(metro_weights.values())
        for cat, weight in metro_weights.items():
            weights[(oews_metro, cat)] = weight / total
    return weights


def generate_florida(seed: int = DEFAULT_SEED) -> tuple[
    list[SyntheticTransactionRecord], list[SyntheticReceiptLineRecord], dict
]:
    rng = np.random.default_rng(seed)
    cat_priors = build_category_priors()
    state_mult = float(
        pd.read_csv(MULTIPLIERS).set_index("state")["state_multiplier"]["FL"]
    )
    wage_factors = load_wage_factors()
    ppi_factors = load_ppi_factors()
    latest_ppi_year = max(ppi_factors)
    mix_weights = load_mix_weights()
    dates = pd.date_range(DATE_START, DATE_END, freq="D")
    tier_names = list(FINISH_TIERS)
    cx_names = list(COMPLEXITY)

    txns: list[SyntheticTransactionRecord] = []
    lines: list[SyntheticReceiptLineRecord] = []
    skipped: list[str] = []
    tid = ID_BLOCK_START
    for metro_area, state, zip_code, oews_metro in FLORIDA_METROS:
        for cat in FLORIDA_PRIORITY_SCOPES:
            prior = cat_priors.get(cat)
            if prior is None:
                skipped.append(f"{oews_metro}:{cat}")
                continue
            weight = mix_weights.get((oews_metro, cat), 0.0)
            n_rows = max(MIN_ROWS_PER_CELL, int(round(weight * ROWS_PER_METRO)))
            wage_factor = wage_factors[(oews_metro, cat)]
            lo, hi = CATEGORY_RATIO_BOUNDS.get(cat, DEFAULT_RATIO_BOUNDS)
            for _ in range(n_rows):
                finish = tier_names[rng.integers(0, 3)]
                cx = cx_names[rng.integers(0, 3)]
                noise = float(
                    np.exp(
                        np.clip(
                            rng.normal(0.0, LOGNORMAL_SIGMA),
                            -3 * LOGNORMAL_SIGMA,
                            3 * LOGNORMAL_SIGMA,
                        )
                    )
                )
                txn_date = dates[rng.integers(0, len(dates))]
                ppi_factor = ppi_factors.get(
                    int(txn_date.year), ppi_factors[latest_ppi_year]
                )
                # External factors live in the CENTRAL cost; the v2 ratio
                # bounds keep governing tier/complexity/noise dispersion.
                central = prior.median_cost * state_mult * wage_factor * ppi_factor
                ratio = FINISH_TIERS[finish] * COMPLEXITY[cx] * noise
                ratio = min(max(ratio, lo), hi)
                amount = float(round(central * ratio))
                if amount < central * lo:
                    amount = float(np.ceil(central * lo))
                elif amount > central * hi:
                    amount = float(np.floor(central * hi))
                txn_id = f"SYNTXN-{tid:06d}"
                common = dict(
                    synthetic_generator_version=GENERATOR_VERSION,
                    source_prior_ids=(
                        f"{prior.source_prior_ids};oews_fl_metro_wage_index;"
                        f"bls_ppi_{PPI_BASE_YEAR}_base;fl_metro_permit_scope_mix"
                    ),
                    synthetic_seed=seed,
                )
                txns.append(
                    SyntheticTransactionRecord(
                        canonical_transaction_id=txn_id,
                        amount=amount,
                        service_category=cat,
                        state=state,
                        zip_code=zip_code,
                        metro_area=metro_area,
                        transaction_date=txn_date.date().isoformat(),
                        finish_tier=finish,
                        property_complexity=cx,
                        generation_tier="florida_metro_scenario",
                        basis_prior_cost=round(prior.median_cost, 2),
                        state_multiplier=state_mult,
                        **common,
                    )
                )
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
        "generation_method": "parametric_rule_constrained_external_factors",
        "seed": seed,
        "adr": "docs/adr/0010-synthetic-data-scenario-prior.md",
        "model_role": "synthetic_scenario_prior",
        "eligible_as_training_observation": False,
        "k5_free": True,
        "cost_formula": (
            "national_scope_prior x FL_state_multiplier x metro_wage_factor "
            "x ppi_temporal_factor x finish_tier x complexity x exp(noise)"
        ),
        "metro_wage_factor": "1 + labor_share x (OEWS trade/all-trades index - 1); Sarasota = 1.0",
        "ppi_temporal_factor": f"published BLS annual average / {PPI_BASE_YEAR} base",
        "scope_mix_role": "row-count composition only; permit valuations never touch amounts",
        "category_labor_share_assumptions": dict(sorted(CATEGORY_LABOR_SHARE.items())),
        "id_block": [ID_BLOCK_START, tid - 1],
        "n_transactions": len(txns),
        "n_lines": len(lines),
        "skipped_cells_no_prior": sorted(set(skipped)),
        "inputs": {
            "priors": "data/reference/cost_to_renovate_national_project_priors.csv",
            "multipliers": "data/reference/cost_to_renovate_state_multiplier_priors.csv",
            "wage_index": str(WAGE_INDEX_CSV.relative_to(REPO)),
            "scope_mix": str(SCOPE_MIX_CSV.relative_to(REPO)),
            "ppi": str(PPI_CSV.relative_to(REPO)),
        },
    }
    return txns, lines, manifest
