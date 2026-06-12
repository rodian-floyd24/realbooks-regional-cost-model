# Seed Pricing Ingestion (Tier 1) — BRRRS Calculator Workbook

_Status: additive, non-canonical. Nothing here is consumed by the K5
grouped-median estimator, the canonical resolver, or the demo app. Seed
records are priors, not observations. See `docs/methodology/seed_pricing_assumptions.md`
and `docs/methodology/seed_to_live_blending.md`._

## Source workbook

`BRRRS Calculator (1).xlsx` — provided by Aaron (Sam Prim lineage). **Private:
never committed** (root `*.xlsx` is gitignored). File properties: created
2020-06-29, last modified 2021-10-11, last modified by "Shehzad Sadruddin".

> **Vintage discrepancy to confirm with Aaron:** file metadata says the
> workbook was last modified 2021-10 (~4.5 years before the 2026-06 intake),
> while Aaron described the prices as 12–18 months old. The schema records
> Aaron's stated 12–18-month window as the governing assumption; if the
> prices actually date to 2021, the CPI window (and therefore the uplift
> rate) must be revisited before any stakeholder-facing use.

## Workbook inventory (structure, no raw prices)

Five visible sheets, no hidden sheets:

| Sheet | Role |
| --- | --- |
| `Rehab` (A1:F106) | **The seed pricing source.** Line-item rules of thumb plus the rollup algorithm. |
| `Max Allowable Offer (MAO)` | Deal math: purchase = ARV x discount − `Rehab!B101`. Not pricing. |
| `Property Analyzer` | Rental/BRRRR deal analyzer (PMT, cash flow, ROI). Not pricing. |
| `Power of Compounding` | Multi-year equity/cash-flow projection. Not pricing. |
| `Freedom Calculator` | Portfolio-scale projection. Not pricing. |

`Rehab` sheet layout:

- **Column A** — line-item label; section headers (Kitchen, Bathroom 1/2,
  Basement/Foundation, Paint, Flooring, Mechanical, Plumbing, Electrical,
  Millwork and Trim, Garage, Exterior, Misc. Costs) appear as label-only rows.
- **Column B** — per-property user input (all 0 in the template).
- **Column C** — "Typical Costs": the rule-of-thumb seed price. Two forms:
  lump-sum numbers (whole-item jobs) and text with embedded units
  (`$X.XX/SF`, `$X/door`, `$X/window`, `$X/crack`). Two ambiguous forms exist:
  a price range (`$80 - $150`) and a non-standard unit
  (`$250/10 yards of trash`).
- **Rows 91–106 — the rollup algorithm** (metadata, not unit pricing):
  `B91 = SUM(B4:B89)` (Rehab Total), `B92 = B91*0.1` (10% misc contingency),
  `B93 = B91+B92` (REHAB TOTAL), holding costs = (insurance $/mo + utilities
  $/mo + row 100) x estimated project lifespan months (`B95`), and
  `B101 = holding + B93` (ALL IN TOTAL). Finance rows: short-term annual
  interest and points percentages.
- **No geography, vintage, finish-level, or labor/material-split metadata
  exists anywhere in the workbook.** Those assumptions come from Aaron
  (investor delivery, STL/Midwest, all-inclusive) and are recorded on every
  record by the schema, not parsed from the file.

Regenerate the full inventory anytime (gitignored output):

```bash
python scripts/inspect_seed_workbook.py   # -> reports/seed_workbook_inventory.md
```

## Pipeline (current state: candidates, not canon)

1. **Inspect** — `scripts/inspect_seed_workbook.py` writes the sheet/field
   inventory to `reports/` (gitignored).
2. **Extract candidates** — `scripts/extract_seed_pricing.py` reads the
   `Rehab` sheet item rows (4–89), parses lump-sum and `$/unit` prices,
   maps unit tokens to the controlled `scope_unit` vocabulary, and writes:
   - `reports/seed_pricing_candidates.csv` — one row per label+price with
     `sheet_name`/`source_cell` provenance and an `extraction_status`;
   - `reports/seed_pricing_ambiguities.md` — every row it refused to guess
     (ranges, unknown unit tokens), plus the rollup-algorithm metadata.
   Unparseable units are flagged `needs_review`, never guessed. Holding and
   finance costs are excluded from candidates by design (project finance, not
   unit service pricing).
3. **Manual mapping review** — candidates are confirmed row-by-row in
   `data/templates/seed_pricing_mapping_template.csv` (columns: sheet_name,
   source_cell, seed_category, seed_subcategory, description, scope_unit,
   base_seed_price, formula_or_static, include_in_seed_prior, review_status,
   review_notes). Ray/Aaron/Michael sign off before anything becomes a seed
   record.
4. **Validate into records** — confirmed rows become `SeedPricingRecord`s
   (`seed/seed_schema.py`) via `make_seed_record`, which computes the
   CPI-uplifted, $50-round-up `adjusted_seed_price` and stamps every record
   with pricing basis, market, cost inclusion, vintage window, CPI metadata,
   and workbook/sheet/cell provenance. `source_type` is locked to `"seed"` —
   a seed record cannot claim to be a live transaction.
5. **Crosswalk (proposed, review-gated)** — `seed/crosswalk.py` proposes
   seed-category -> service-taxonomy mappings with confidence and rationale.
   All entries are `review_required=True`; `reviewed_crosswalk_entries()`
   returns empty until sign-off, and the blend may only consume reviewed
   entries. Multi-trade sections (kitchen, bathroom, exterior,
   basement/foundation) are deliberately left without a forced subcategory.

## CPI adjustment

`seed/cpi.py`: `adjust_price_for_cpi(base, rate, rounding_increment=50)` —
`base * (1 + rate)`, ceiling-rounded to $50. The rate always travels with
`CpiAdjustment` metadata (index, observation date, source URL, notes); the
shipped default is a clearly labeled provisional placeholder. Tests inject
rates; nothing fetches live CPI.

## Governance guarantees (pinned by `tests/test_seed_guardrails.py`)

- No canonical package (`pricing/`, `geo/`, `models/`, `modeling/`,
  `evaluation/`, `regions/`) or the app imports the seed layer.
- Resolver fallback thresholds and version are unchanged.
- Candidate C remains experimental; `geo/zones.py` does not adopt it.
- Seed records reject `source_type="live_transaction"`.
- Angi-style external benchmarks and seed pricing stay decoupled in both
  directions (upper-bound/state-variance context only).

## What this is and is not

This layer is **MVP-grade and statistically honest, but not
production-ready**: an auditable path from a private workbook to validated,
assumption-labeled seed priors, with every ambiguity routed to human review.
It is not evidence that seed prices fit Sarasota, not a transaction dataset,
and not wired into any estimate a stakeholder sees.
