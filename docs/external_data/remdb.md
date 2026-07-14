# DOE/NLR REMDB retrofit benchmarks

The National Residential Efficiency Measures Database (REMDB) is an official,
public U.S. Department of Energy / National Laboratory of the Rockies dataset of
residential efficiency retrofit measures and price ranges. The integrated
release is REMDB 4.0.0, published April 3, 2025.

Official source and terms:

- Dataset: <https://data.openei.org/submissions/8336>
- Data-use notice: <https://remdb.nlr.gov/disclaimer>
- OEDI license link: <https://creativecommons.org/licenses/by/4.0/>

The data-use notice grants no-cost rights to use, copy, modify, enhance, and
distribute the data provided the notice remains with copies and DOE/NLR/Alliance
is credited in resulting publications. The source does not endorse RealBooks or
this model.

## Collection

Run from the repository root after installing the optional dependency and
fetching the browser binary:

```bash
python -m pip install -e '.[web-collection]'
camoufox fetch
python scripts/collect_public_rehab_benchmarks.py
```

The collector is allowlist-first and uses Camoufox only to render the public
OEDI landing page and verify that every expected official download link is
present. It then downloads those links sequentially with a transparent user
agent, robots checks, a minimum two-second delay, bounded retries, a 25 MB
per-resource cap, caching, and SHA-256 receipts.

It never rotates proxies, supplies credentials, solves challenges, ignores
robots decisions, or follows an unexpected cross-domain landing redirect.
Authentication pages, CAPTCHAs, access challenges, denied robots policies, and
unapproved terms are written as `skipped_without_bypass` records.

If the official host throttles binary requests after successful Camoufox link
verification, `--import-cache-dir PATH` may adopt prior official downloads. The
collector accepts only exact registry filenames and records new SHA-256, size,
URL, terms, and license receipts; it never treats arbitrary local files as a
source.

The optional dependency pins Playwright 1.49.1 because stable Camoufox 0.4.11
leaves Playwright unbounded while its bundled Firefox protocol is incompatible
with the viewport schema in newer Playwright releases.

The source registry is `data/reference/public_rehab_web_sources.csv`. Raw files,
landing HTML, receipts, and run logs are cached/ignored. The normalized public
table is `data/external/remdb_retrofit_benchmarks.csv`.

## Complete-use accounting

The four official resources have distinct governed uses:

| Resource | Use |
| --- | --- |
| Machine-readable workbook | All 133 populated component/class rows and every populated publisher field are normalized. |
| Envelope raw workbook | Cached lineage support for envelope regressions; not duplicated as target rows. |
| Non-envelope raw workbook | Cached lineage support for non-envelope regressions; not duplicated as target rows. |
| Machine-readable guidance | Defines coefficient, bound, multiplier, adder, lifetime, confidence, and caveat semantics. |

For each machine-readable record, the collector preserves the two sets of
low/mid/high regression coefficients, bounds, intercepts, new-construction and
retrofit multipliers/adders, lifetime, variation considerations, publisher data
source IDs, qualitative rank, and notes.

For a comparable reference scenario, each publisher regression is evaluated at
the midpoint of its published performance bounds:

`material = coefficient_1 × metric_1 + coefficient_2 × metric_2 + intercept`

`retrofit = material × retrofit_multiplier + retrofit_adder`

These calculated values are 2023-dollar national reference scenarios. They are
not bids, invoices, receipts, contractor quotes, realized project totals, or
location-specific estimates. Quantile outputs are not reordered; a field records
whether the publisher's low/mid/high ordering holds at the reference point.

## Modeling role

Every record is pinned to:

- `cost_role=benchmark_prior`
- `evidence_role=external_seed_prior`
- `calculated_not_observed=True`
- `eligible_for_training_truth=False`
- `eligible_for_geo_support=False`

REMDB may inform cold-start ranges, controlled scope coverage, and sanity
checks. It cannot validate geographic pricing or become RealBooks transaction
truth.
