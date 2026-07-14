# Public rehab benchmark collection — 2026-07-14

## Outcome

The compliant Camoufox lane rendered the official OEDI REMDB landing page,
rediscovered all four exact registry links, and normalized the complete
machine-readable release:

- 4 of 4 official resources accounted for.
- 133 of 133 machine-readable component/class rows retained.
- 44 distinct retrofit component families.
- 66 normalized fields per row, including all populated publisher cost,
  performance, labor, lifetime, source, confidence, and caveat fields.
- 133 rows marked `benchmark_prior`, `calculated_not_observed=True`,
  `eligible_for_training_truth=False`, and `eligible_for_geo_support=False`.
- 0 final-run skips.

The official host temporarily returned HTTP 429 during the first two binary
attempts. Both runs failed closed and wrote skip records. The successful run
used `--import-cache-dir` to adopt the exact official files downloaded during
the earlier source-verification step. Camoufox still had to rediscover every
registry URL, and the collector re-verified exact filenames, sizes, SHA-256
hashes, terms, license, and source URL before adopting them. No throttling or
access control was bypassed.

## Source and permission evidence

- Official dataset: <https://data.openei.org/submissions/8336>
- REMDB data-use notice: <https://remdb.nlr.gov/disclaimer>
- OEDI license link: <https://creativecommons.org/licenses/by/4.0/>
- Source registry: `data/reference/public_rehab_web_sources.csv`

The REMDB notice grants no-cost rights to use, copy, modify, enhance, and
distribute the data provided the notice remains with copies and
DOE/NLR/Alliance is credited in resulting publications. OEDI identifies the
submission as publicly accessible and links CC BY 4.0. This repository does not
claim DOE/NLR/Alliance endorsement.

The Browser verification and live collector both found no published
`robots.txt` at the OEDI or REMDB origins (HTTP 404). The collector recorded
that decision and applied its own two-second minimum delay.

## Resource accounting and hashes

| Official resource | Governed use | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| `REMDB_2024.12.23.xlsx` | Complete normalized benchmark table | 55,420 | `3b5485d4abd8c50b496306f2859c42bde05be566d0906600405712a2b3c24c81` |
| `Envelope_Measures_Active_7-12-24.xlsx` | Cached regression/source lineage | 1,303,746 | `e3125adb6c244cf9f7bd362755144347459cfb139ea43e92e5a95d183fc43a22` |
| `Non-Envelope_Measures_7-18-24.xlsx` | Cached regression/source lineage | 6,768,016 | `f7b9b9f44b5b6d295c6a4a61ce4ebcbc402c8417d4c546b015dcced6738424c9` |
| `Machine_Readable_Guidance_12-23.docx` | Calculation and field semantics | 40,865 | `b22c9a83e870c3a9363549b7a853ea89cf490f84a609d1cbded948d220b6f162` |

Raw resources and run receipts remain under ignored `.cache/` and `outputs/`
paths. The safe, public normalized output is
`data/external/remdb_retrofit_benchmarks.csv`.

## Coverage and quality audit

Output-unit coverage:

| Publisher output unit | Rows |
| --- | ---: |
| `2023$/sqft` | 88 |
| `2023$` | 43 |
| `2023$/ton` | 1 |
| `2023$/Watt` | 1 |

All calculated material and retrofit reference values are finite and positive.
The publisher's low/mid/high quantile order holds for 132 rows. One compact
electric clothes-dryer row has a crossed high/mid regression at the midpoint
scenario; its original values are preserved and
`reference_quantile_order_valid=False`. The combined reliable-loop inventory
keeps its midpoint but blanks the unordered low/high range rather than silently
reordering publisher outputs.

Taxonomy mapping marked 68 rows for manual review, mostly efficiency measures
outside the existing investor-rehab taxonomy. Raw REMDB labels remain intact,
so taxonomy can be refined later without recollection.

## Statistical boundary

Reference material prices evaluate the publisher's low/mid/high regressions at
the midpoint of each published performance bound. Reference retrofit prices
then apply the publisher's retrofit multiplier and adder. These are transparent
national 2023-dollar scenarios, not realized jobs.

The lane therefore adds broad, scope-resolved benchmark coverage without
changing the model's ground-truth boundary. REMDB may support cold-start ranges,
scope vocabulary, and sanity checks; it cannot establish ZIP/metro effects,
validate geography, or enter training targets.
