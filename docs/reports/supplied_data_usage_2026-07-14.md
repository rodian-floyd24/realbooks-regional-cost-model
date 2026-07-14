# Supplied Data Usage Audit — 2026-07-14

## Outcome

All 23 supplied artifacts were hash-inventoried and assigned an evidence role.
Every in-domain data row is now either represented in its governed lane or
reconciled to an existing canonical copy. Historical documents are retained as
decision evidence, and the unrelated source-code archive is explicitly
excluded rather than misrepresented as rehab-cost data.

“Used” does not mean “made into a training label.” External price ranges remain
benchmark priors, provider listings remain diagnostic-only context, historical
notes do not override accepted ADRs, and duplicated reference rows are not
appended twice.

## Data-bearing artifacts

| Artifact | SHA-256 | Result | Pricing/training role |
|---|---|---|---|
| `renovation_cost_sources_combined.xlsx` | `611daefd2557b06efd371f2ad097b47800d0eeda5884062fb3bacfa8d2a6b960` | 30 House Remodel ranges materialized; 14 Property Blueprint dimensions and 3 source-role rows materialized; 239 national projects and 50 state multipliers reconciled to canonical priors | Benchmark/reference only; never training truth |
| `cost_to_renovate_by_zip.xlsx` | `06ae2a75f0602ae81a70ded0d6726d720c2e9ea5c1b5227df6d4de6d17573431` | Exact match to the existing raw workbook; all four sheets inspected; 239 national priors and 50 state multipliers already derived | National benchmark plus state adjustment only |
| legacy state-multiplier CSV | `342c1878c9e9283febcfd7663de170dc2f05d25d518e562d428325ff0475cf55` | All 50 state values match the governed reference; older schema retained privately and not duplicated | Reconciled/superseded reference |
| Angi provider-listing PDF | `e98d4d40df14af5e1db179b41ce29059641c6c0efb5a738396af26c24013e814` | 50 listing instances normalized into 24 canonical providers and 36 provider-support rows | Provider diagnostic only; zero pricing columns |

The Cost To Renovate `All Data` sheet contains 119,500 ZIP-by-project rows, but
those rows are a Cartesian pricing surface. They are not counted as 119,500
local observations. The governed outputs use the 239 independent project priors
and 50 distinct state factors instead.

Materialized tracked outputs:

- `data/external/house_remodel_cost_benchmarks.csv`
- `data/reference/property_blueprint_calculator_schema.csv`
- `data/reference/external_cost_source_comparison.csv`
- `data/reference/renovation_cost_sources_reconciliation.json`
- `outputs/canonical_expenses/external_benchmarks.csv` (generated/private; now
  includes 30 `house_remodel_*` benchmark rows)

Materialized private provider outputs:

- `data/private/provider_listings/angi_listing_instances.csv`
- `data/private/provider_listings/angi_canonical_provider_entities.csv`
- `data/private/provider_listings/angi_provider_geo_support.csv`
- `data/private/provider_listings/angi_provider_ingestion_summary.json`

## Private expense reports

All 14 supplied PDFs are byte-for-byte matches to the copies already under
`data/raw/expense_reports/`. All 14 report IDs are present in the processed,
reconciliation, and canonical receipt inventories. Together they contribute 88
receipt/category lines; 77 are currently line-item-truth eligible and 11 remain
non-eligible under the reconciliation contract.

| Report ID prefix | Source SHA-256 prefix | Processed lines |
|---|---:|---:|
| `R003fcFrIuyy` | `f00109317aa9` | 2 |
| `R003g54KCewL` | `4156c2bfe97b` | 4 |
| `R0058rYSuo0w` | `a1d9dff8ea1a` | 17 |
| `R009kHpM1t0y` | `760ce76f9e61` | 17 |
| `R00HFRd0WuiJ` | `60304c5ed86f` | 5 |
| `R00JcAWTqN0a` | `b9c3d503e6d1` | 17 |
| `R00JgxUeXQT1` | `b0dc6a6a231e` | 2 |
| `R00Jwq73uelo` | `babc94444321` | 2 |
| `R00SHJPKyan8` | `f09233b55f25` | 6 |
| `R00VVBwYAjxk` | `b11f7b2ddb5a` | 3 |
| `R00X1EnJtJwE` | `4988c45683c9` | 1 |
| `R00Ynd4ozPzq` | `52fc1447a06c` | 4 |
| `R00dJ4wxvUYn` | `631025557f6c` | 5 |
| `R00f1IGpLU0y` | `12161322c823` | 3 |

The stale 10-file receipt expectation in `scripts/build_triage_dataset.py` was
expanded to all 14 supplied reports. Raw receipts and derived client data remain
gitignored.

## Historical and governance artifacts

| Artifact | SHA-256 | Use |
|---|---|---|
| 2026-06-21 weekly report | `88ed716eaecd3ddabfb479876dc6e14e77ffe827698ff9826d72c09d24442ce5` | Historical evidence for the original Cost To Renovate, labor, housing, and receipt lanes |
| 2026-07-01 Gemini meeting notes | `46f2be1b4e50968d85705ac0eb8a7690be884628ffdeea6f2e61203832db6b5e` | Meeting-decision provenance; its proposed synthetic-training language is superseded by the accepted scenario-prior-only contract |
| 2026-07-11 weekly report | `0ebbacd9b15c3b7fb1538a2870eb1317909cfe530b94af442eee63a75ea88b24` | Historical progress evidence; current repository state and accepted ADRs remain authoritative |
| reliability research markdown | `0df7cce570a1fb267e70847aa1372fa1a16a4eb803a7bf9a72b7e760164354dd` | Reliability, validation, provenance, and identifiability guidance; checked against current contracts before use |

Private copies live under `data/private/source_documents/` so the supplied
evidence remains available without publishing client or meeting material.

## Explicit non-data exclusion

`tn-proto-main.zip`
(`992ca160c418406e2fcbf41cb913809fb6905ebfa353bdfe955fee3bec6b04a0`)
is a third-party cryptographic logging/protocol source archive. It contains no
rehab-cost observations, benchmark prices, provider records, or project scope
data. It was inspected and classified, but it is not vendored into the estimator
and contributes zero model rows. That is the only role-honest treatment of this
artifact.

## Reproduction

```bash
python scripts/ingest_combined_reference_workbook.py
python scripts/extract_angi_provider_listings.py
python scripts/build_reliable_loop_inventory.py
pytest -q
```

The provider extraction command requires the optional `data-extraction`
dependency group. The two private source paths must exist for the first two
commands.
