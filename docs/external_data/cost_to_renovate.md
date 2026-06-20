# Cost To Renovate Project Benchmarks

The Cost To Renovate collector reads the public project catalogue at:

`https://www.costtorenovate.com/projects/`

It extracts the project cards available on that page, including project name,
project category, national average cost text, low/high cost range, source URL,
collection date, and raw listing metadata. By default it writes:

`data/external/cost_to_renovate_projects.csv`

Run from the repository root:

```bash
python src/realbooks_cost_model/external/cost_to_renovate_scraper.py --overwrite
```

Optional flags include `--url`, `--output`, `--zip`, `--state`, `--limit`, and
`--overwrite`.

## Interpretation

This is benchmark / consumer cost-guide data. It should not be treated as real
receipt, invoice, contractor bid, or observed RealBooks transaction truth.

ZIP or state inputs on the script are recorded only as collection context. They
do not automatically create ZIP-level or state-level pricing signal, and the
script leaves state multipliers and state-adjusted costs blank unless the source
page provides those fields directly.

Valid uses:

- Project taxonomy and naming normalization.
- Rough national priors for cold-start ranges.
- Sanity-checking whether estimated ranges are directionally plausible.

Invalid uses:

- Model ground truth.
- Geographic-zone validation.
- Replacement for receipts, invoices, bids, or RealBooks transaction records.
