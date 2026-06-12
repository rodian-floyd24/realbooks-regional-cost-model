# Seed Pricing Assumptions (Tier 1)

_Status: additive, non-canonical. Seed pricing is a **prior**, not observed
truth. Nothing here changes the K5 MVP estimator, the canonical resolver, its
fallback order, zone vocabularies, or Candidate C's experimental status._

## Source

The Tier 1 seed-pricing source is the **BRRRS Calculator workbook** (Sam Prim
lineage, provided by Aaron, intake 2026-06). The raw workbook is **private**:
it lives outside git (root `*.xlsx` is gitignored) and only sanitized,
synthetic-valued fixtures appear in the repo.

## Stated assumptions (per Aaron, 2026-06)

These are recorded on every `SeedPricingRecord` as explicit fields so no
downstream consumer can forget them:

| Assumption | Field | Value |
| --- | --- | --- |
| Pricing basis | `pricing_basis` | `investor_delivery` — rule-of-thumb prices at investor delivery, not retail/homeowner quotes |
| Historical market | `historical_market` | `stl_midwest` — St. Louis / Midwest foundation. **Not Sarasota-observed pricing.** |
| Cost inclusion | `cost_inclusion` | `all_inclusive` — labor + materials together; no split available |
| Price vintage | `vintage_age_months_min/max` | 12–18 months old at intake |
| Uplift rule | `cpi_index_used`, `cpi_uplift_rate` | CPI uplift, configurable and auditable (below) |
| Rounding rule | `rounding_rule` | `round_up_nearest_50` — adjusted prices round UP to the nearest $50 |

## CPI uplift policy

- Index assumption: **CPI-U All Items, U.S. City Average (not seasonally
  adjusted)**, 12-month change, unless a more precise workbook date emerges.
- The rate is **never hard-coded as truth**. `seed/cpi.py` ships a
  `PROVISIONAL_CPI_ADJUSTMENT` whose notes label it a placeholder; the real
  rate must be filled in with its observation date and BLS source URL before
  any stakeholder-facing seed estimate is shown.
- Tests inject explicit rates; nothing fetches live CPI at test time.
- Adjustment math: `adjusted = base * (1 + rate)`, ceiling-rounded to $50
  (`adjust_price_for_cpi`). Negative uplift requires an explicit opt-in flag.

## Why seed pricing is a prior, not observed truth

- The prices are **rules of thumb**, not transactions: no dates, no vendors,
  no invoices, no support counts.
- The market basis is **St. Louis / Midwest** — applying them in Florida
  assumes cross-market transferability that has not been validated.
- The vintage is 12–18 months; CPI uplift is a blunt corrector (national
  all-items CPI is not a construction-cost index).
- Therefore: seed values may **anchor** an estimate where live data is absent,
  but live K5/transaction evidence must dominate as soon as local support
  exists (see `docs/methodology/seed_to_live_blending.md`). Seed rows never contribute to
  geographic support counts and never appear as observations in validation.

## Geography and the seed layer

Seed prices carry **no geography** other than the `historical_market` label.
They must not be assigned to ZIPs, zones, counties, or any geographic cell of
the resolver. The resolver's fallback order and the provisional zone
vocabularies are unchanged; Candidate C remains experimental and non-canonical.

## Angi / public cost-guide data: context only

The existing manual public-cost-guide benchmarks
(`data/reference/angies_list_manual_benchmarks.csv`,
`external/angies_list_schema.py`) remain exactly what they were:

- retail/homeowner **upper-bound sanity context**, optionally state-level
  variance context;
- **never** pricing truth, never a direct overwrite of investor seed prices,
- **never** observed-transaction evidence, and
- **never** a contributor to support counts.

A seed price that exceeds an Angi-style retail benchmark is a flag for human
review (investor pricing above retail is suspicious), not an automatic
correction.

## Open items requiring stakeholder confirmation

- Exact CPI rate + observation date (replace the provisional placeholder).
- Per-line unit basis where the workbook is ambiguous (manual mapping
  template: `data/templates/seed_pricing_mapping_template.csv`).
- Crosswalk sign-off: seed categories → service taxonomy
  (`seed/crosswalk.py`; every row carries confidence + review flags).
- Whether any seed line should be excluded from the prior
  (`include_in_seed_prior=no` in the mapping template).
