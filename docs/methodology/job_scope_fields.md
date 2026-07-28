# Job-Scope Fields (Optional, Additive)

_Status: additive schema fields. **Optional for all existing data** — historical
rows validate unchanged. They remain unused by the frozen positive-billing
pilot. The predefined scope-catalog planner now uses an explicit catalog scope,
quantity, and unit; the remaining fields are collected for catalog refinement
and operational feedback._

## Why job-scope fields matter

The K5 2023 dataset shows the core problem: the only structuring signal
available is `sub_category`. There is no scope size, no labor/materials split,
no urgency flag, no finish level. That means a $200 faucet swap and a $6,000
repipe can land in the same cell, and no amount of modeling can separate them
after the fact.

Job-scope fields are **optional today but critical for future accuracy**:

- They separate *what the job was* from *where it happened*, letting us test
  whether scope (not geography) drives cost — the central hypothesis of this
  phase.
- They enable unit-normalized pricing later (`$ / sqft`, `$ / hour`) instead of
  total-invoice medians.
- They make outlier detection explainable ("premium finish, emergency call-out"
  vs "data error").

## Fields added to `CanonicalTransaction`

Defined in `src/realbooks_cost_model/data/transaction_schema.py`; flat column
list extended in `src/realbooks_cost_model/schema.py` (`JOB_SCOPE_COLUMNS`,
appended after the original canonical columns).

| field | type | controlled values |
| --- | --- | --- |
| `service_subcategory` | str, optional | controlled by the taxonomy (`docs/methodology/service_taxonomy.md`); free label tolerated at schema level |
| `scope_unit` | str, optional | `each`, `sqft`, `linear_ft`, `hour`, `room`, `unit`, `job`, `day` |
| `scope_quantity` | float, optional | numeric, **must be >= 0** |
| `job_complexity` | str, optional | `low`, `medium`, `high`, `unknown` |
| `property_type` | str, optional | free label (normalized lowercase) |
| `finish_level` | str, optional | `basic`, `standard`, `premium`, `unknown` |
| `urgency` | str, optional | `routine`, `urgent`, `emergency`, `unknown` |
| `labor_hours` | float, optional | >= 0 |
| `material_cost` | float, optional | >= 0 |
| `labor_cost` | float, optional | >= 0 |
| `room_or_system` | str, optional | free label (normalized lowercase) |
| `repair_or_replace` | str, optional | `repair`, `replace`, `install`, `unknown` |
| `interior_or_exterior` | str, optional | `interior`, `exterior`, `both`, `unknown` |
| `occupied_status` | str, optional | `occupied`, `vacant`, `unknown` |

## Validation behavior

- All fields are optional; **old rows without them still pass** (backward
  compatible).
- Controlled fields are case-insensitive and whitespace-tolerant; blank values
  normalize to `None`.
- Out-of-vocabulary values are **rejected** (pydantic `ValidationError`) rather
  than silently stored — controlled vocabularies only stay controlled if the
  schema enforces them.
- `scope_quantity`, `labor_hours`, `material_cost`, `labor_cost` reject
  negative values.

## What these fields are NOT

- Not required. Do not block ingestion on them.
- Not frozen-pilot resolver inputs. `tests/test_job_scope_fields.py` asserts that adding
  them (along with `candidate_pricing_zone` and `vendor_base_zip`) leaves
  canonical resolver estimates byte-identical.
- Not retroactively inferable. Amount-derived "scope buckets" leak the target
  and are diagnostic-only (see `analysis/category_refinement.py`); genuine
  scope must be **collected at entry time**.

## Data-collection guidance

When a transaction is recorded, capture at minimum: `service_subcategory`
(reviewed, from the controlled taxonomy), `scope_unit` + `scope_quantity`,
`urgency`, and `repair_or_replace`. These four cost seconds at entry and are
the difference between "median of a noisy bucket" and an explainable estimate.
