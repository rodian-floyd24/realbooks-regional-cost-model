# Service Subcategory Taxonomy (Additive Refinement Layer)

_Status: additive, non-canonical. No estimator, resolver, zone mapping, or demo
reads these labels. Existing service categories are never deleted or renamed._

## Why broad service categories weaken pricing accuracy

A median-based estimator can only be as sharp as its segments. The two largest
K5 2023 categories are internally heterogeneous:

| category | n | median | CV | IQR |
| --- | --- | --- | --- | --- |
| `repairs_maintenance` | 533 | ~$102 | ~2.3 | ~$320 |
| `contractor_labor` | 165 | ~$1,425 | ~1.2 | ~$1,624 |

`repairs_maintenance` mixes $15 hardware-store runs with $5k+ repair invoices;
`contractor_labor` mixes painting, tile, demolition, and multi-trade
general-contractor bills. One median per category forces all of these very
different jobs onto a single number, which:

1. inflates the baseline's irreducible error,
2. makes any *real* geographic signal harder to detect (geography gets compared
   against a noisy baseline, so both look weak), and
3. biases quote-sanity checks (a fair $3,000 tile job looks "expensive" against
   a $1,425 category median).

The working hypothesis for this phase: **service scope and job type explain
more cost variance than geography** in the current sparse, single-market
dataset. Splitting the broad categories is therefore the higher-value lever
before any pricing-zone promotion.

## Where the taxonomy lives

`src/realbooks_cost_model/taxonomy/service_taxonomy.py`

- `SERVICE_SUBCATEGORY_TAXONOMY` — controlled labels per parent category, each
  with a description, example keywords, and explicit ambiguity notes.
- `propose_subcategory(...)` / `propose_subcategories_for_frame(...)` — the
  deterministic assignment helper (below).

### Controlled labels

**`repairs_maintenance`**: `plumbing_repair`, `electrical_repair`,
`drywall_repair`, `hvac_repair`, `roof_repair`, `flooring_repair`,
`appliance_repair`, `general_handyman`, `turnover_repair`, `other_repair`.

**`contractor_labor`**: `painting_labor`, `flooring_labor`, `tile_labor`,
`carpentry_labor`, `demolition_labor`, `concrete_labor`, `landscaping_labor`,
`cleanout_labor`, `general_labor`, `other_contractor_labor`.

`other_repair` and `other_contractor_labor` are **manual-review buckets**: the
helper never auto-assigns them; reviewers place residual records there
explicitly.

## The assignment helper is a suggestion engine, not a classifier

`propose_subcategory(service_category, description=, vendor_name=, item_name=,
invoice_description=, notes=, existing_subcategory=)` returns a
`SubcategoryProposal` with:

- `proposed_subcategory` — a controlled label, or `None`,
- `assignment_method` — `keyword_rule_text`, `keyword_rule_vendor_only`,
  `no_rule_matched`, or `unsupported_parent_category`,
- `confidence` — `manual_rule_high` (≥2 keyword hits in strong text fields),
  `manual_rule_medium` (1 strong hit), `manual_rule_low` (vendor-name-only
  evidence), or `unassigned`,
- `matched_keywords` — exactly which keywords fired,
- `warning` — the limitation a reviewer should know.

Design rules:

- **Deterministic**: fixed rule order, fixed tie-breaking; same input, same
  output, every time.
- **Conservative**: when nothing matches, the record stays `unassigned` — the
  helper never guesses. K5's biggest buckets (`general_materials` retail
  purchases, multi-trade `general_contractor` invoices) intentionally stay
  unassigned, because no text evidence supports a trade label.
- **Vendor names are weak evidence**: a match found *only* in the vendor name
  is capped at `manual_rule_low` (a vendor can sell many services).
- **Human review is the truth source**: proposals exist to make manual labeling
  faster, not to replace it.

## Relationship to existing structures

- The existing `sub_category` column in the cleaned K5 data is consumed as
  evidence (e.g. `painting` → `painting_labor`) but never overwritten.
- The earlier `analysis/category_refinement.py` study refines categories from
  `service_category x sub_category` for evaluation; this taxonomy adds the
  *forward-looking controlled vocabulary* plus text-based proposals for new data.
- The canonical schema gains an optional `service_subcategory` field
  (see `docs/methodology/job_scope_fields.md`) so future ingestion can store a reviewed label.

## Reports

`python scripts/report_service_taxonomy_inventory.py` writes
`reports/service_taxonomy_inventory.md` plus CSVs: per-category dispersion
(n, median, IQR, CV), high-dispersion flags, split-first recommendations, and
proposal coverage/confidence distributions.
