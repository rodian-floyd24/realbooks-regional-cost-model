# Seed Pricing Extraction — Ambiguity Report (generated, gitignored)

- workbook: `BRRRS Calculator (1).xlsx` (private; not committed)
- candidate rows: 60 (2 flagged needs_review)
- candidates are NOT validated seed records and NOT transactions; confirm each via `data/templates/seed_pricing_mapping_template.csv`.

## Rows needing manual review

- `Rehab!C87` (Misc. Costs / Junk Removal/Demo): unit token '10 yards of trash' not in controlled vocabulary; confirm manually
- `Rehab!C89` (Misc. Costs / Pro Pictures): price is a range ('$80 - $150'); choose a representative value during mapping review

## Workbook rollup algorithm (metadata, excluded from candidates)

- `Rehab!B91` (Rehab Total): '=SUM(B4:B89)' (cached 0)
- `Rehab!B92` (Misc. (10%)): '=B91*0.1' (cached 0)
- `Rehab!B93` (REHAB TOTAL): '=B91+B92' (cached 0)
- `Rehab!B95` (Estimated Project Life Span (Months)): 4 (cached 4)
- `Rehab!B98` (Insurance): '=B95*50' (cached 200)
- `Rehab!B99` (Utilities): '=B95*200' (cached 800)
- `Rehab!B101` (ALL IN TOTAL): '=SUM(B98:B100)+B93' (cached 1000)

Holding costs (insurance/utilities per month x project lifespan) and finance costs (interest/points) are project-finance parameters, not unit service pricing; they are intentionally not extracted as seed pricing candidates.