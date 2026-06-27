# Service Taxonomy

The historical accounting categories `repairs_maintenance` (≈530 rows) and
`contractor_labor` (≈165 rows) are too broad for geography — or anything — to be
informative: the first is almost entirely big-box **material** purchases (~$37–357),
the second almost entirely individual-contractor **labor** jobs (~$626–2,250), yet
the model saw each as one undifferentiated category.

`realbooks_cost_model.taxonomy` refines a transaction into a finer `service_type`
plus structured dimensions, deterministically, from the fields the data actually
carries — **category, subcategory, vendor, amount**. (Free-text notes are redacted
for privacy and are deliberately unused.) Only the two broad categories are
refined; every other category passes through unchanged.

## Dimensions

| Field | How it is derived |
|---|---|
| `trade` | Keyword match on subcategory then vendor → `flooring`, `roofing`, `electrical`, `plumbing`, `hvac`, `painting`, `kitchen_bath`, `landscaping`, `appliance`, else `general`. |
| `labor_or_material` | Vendor keywords (big-box → material; construction/contractor/LLC → labor), then subcategory, then a per-category default (`repairs_maintenance`→material, `contractor_labor`→labor). |
| `job_size` | Amount bands: `small` < $250, `medium` < $2,000, `large` ≥ $2,000. |
| `service_type` | For a broad category, `"{trade}_{labor|material|mixed}"` (e.g. `flooring_material`, `general_labor`); otherwise the original category name. |

Controlled vocabularies for dimensions the data does **not** yet carry — `unit`,
`urgency`, `room`/`system`, `scope` — live alongside these so estimate requests
([estimate_contract.md](estimate_contract.md)) and future ingestion share one
vocabulary, and become active inputs once the data supports them.

## Effect on the real dataset

Refining the 1,246-row canonical dataset splits the **698** broad-category rows:

| | rows |
|---|--:|
| `general_material` | 510 |
| `general_labor` | 153 |
| `flooring_material` | 18 |
| `kitchen_bath_material` | 4 |
| `roofing_labor` / `painting_*` / `electrical_labor` / `hvac_labor` / … | 1–3 each |

The dominant and most useful split is **labor (164) vs material (534)** — two cost
distributions that should never have shared a cohort.

## Using it

`refine_transactions(df)` adds the taxonomy columns to any canonical-schema frame.
The estimator can fit on the finer cohorts directly:

```python
from realbooks_cost_model.estimation.build import build_estimator_from_canonical
estimator = build_estimator_from_canonical(refine_categories=True)
```

With `refine_categories=True` the broad `category` is replaced by `service_type`
before fitting, so `repairs_maintenance`/`contractor_labor` become finer cohorts
while every other category is unchanged. It is **opt-in**: the default estimator
still groups on the raw categories so existing behavior is unaffected.
