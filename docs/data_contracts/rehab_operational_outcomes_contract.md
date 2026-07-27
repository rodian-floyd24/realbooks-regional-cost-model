# Rehab Operational Outcomes Contract

Status: **PROVISIONAL synthetic-preparation contract**
Version: `rehab-operational-outcomes.v1.1`
Date: 2026-07-27

## Purpose and scientific boundary

This contract defines the relational records RealBooks needs to learn from
completed rehab work. The immediate implementation is synthetic and exists to
exercise schemas, joins, reconciliation, tail sampling, and experimental model
training. It is not evidence that the simulated relationships occur in the
business.

Every simulated row is:

- `synthetic=true`;
- `observed_transaction=false`;
- `eligible_as_training_observation=false`;
- `eligible_for_production_training=false`;
- `eligible_for_prospective_gate=false`;
- `model_role=synthetic_operational_scenario`.

Synthetic outcomes never enter real validation or prospective gates. When live
records arrive, they must be ingested into a separate observed-data lane and
validated under their own source documents, access controls, and promotion
decision.

## Evidence acquisition order

1. Final-paid RealBooks outcomes with an invoice or receipt reference.
2. Final invoices when full payment is not yet available.
3. Partial payments retained as cash-flow state, not mislabeled as final cost.
4. Quotes and approved estimates retained as pre-work evidence only.
5. Public procurement, bid, permit, wage, and material records retained as
   benchmark or schema references.

No public source found in the 2026-07-27 source review provides all requested
fields at residential rehab line-item grain. The source map is
`data/reference/rehab_operational_source_catalog.csv`.

## Relational grains

| Table | Primary key | Parent keys | Purpose |
|---|---|---|---|
| `projects` | `synthetic_project_id` | `synthetic_property_id` | Project scope, dates, sampling design, and governed outcome precedence |
| `jobs` | `synthetic_job_id` | property + project | Trade/action grain with quantity, unit, room/system/scope, and component totals |
| `line_items` | `synthetic_line_item_id` | property + project + job | Labor, material, equipment, and permit quantities and quote/invoice/payment amounts |
| `scope_revisions` | `synthetic_scope_revision_id` | property + project + job | Approved or rejected change-order lineage and monetary/quantity deltas |
| `documents` | `synthetic_document_id` | property + project + job | Versioned quote/invoice families and additive payment events |

Identifiers are opaque, stable strings. A property may own multiple projects; a project
owns jobs; a job owns line items, revisions, and documents. Address matching,
amount similarity, date proximity, or vendor similarity must never create a
stable identity without explicit review.

## Outcome precedence

The primary accuracy outcome is:

1. `final_paid` when a final-payment document settles the final invoice;
2. `invoice_supported` when the final invoice exists but final payment does not;
3. no actual outcome for canceled or quote-only work.

`amount_paid_to_date` may be present for partially paid jobs, but
`final_paid_total` is null until the invoice is fully settled. A quote never
becomes an actual merely because later evidence is missing.

Payment documents are events. Their `document_amount` values add to
`amount_paid_to_date`; `cumulative_paid_amount` records the post-event balance.
Only the final settlement event has `document_type=final_payment` and
`primary_accuracy_outcome=true`.

For synthetic rows, `experimental_target_available=true` means a coherent
fully paid simulated target exists. It does not change the prohibition on
production training or prospective evidence.

## Quantity, action, scope, and components

Every job records:

- controlled `work_action`: `repair`, `replacement`, `installation`, or
  `maintenance`;
- positive `scope_quantity` and a governed `scope_unit`;
- room, building system, and physical scope;
- finish/quality tier: `budget`, `standard`, or `premium`;
- at least one labor line and one material line.

Line items retain both quoted and final quantities and unit prices. Equipment
and permit lines are optional. Unknowns in future live records must remain
explicitly unknown; they must not be imputed from final amount during intake.

## Change orders and revisions

Approved revision dollars reconcile exactly:

```text
initial_quote_total + approved_change_order_total = final_invoice_total
```

Rejected revisions carry zero approved delta. Requested and decision dates,
reasons, quantity deltas, and component deltas remain separate from the
original immutable quote.

Every revision also satisfies:

```text
approved_labor_delta
+ approved_material_delta
+ approved_equipment_delta
+ approved_permit_delta
= approved_total_delta
```

Revision type (`change_order` or `scope_revision`) and decision status
(`approved` or `rejected`) are separate fields; neither determines the other.

## Dates

For completed work:

```text
quote_date <= actual_start_date <= completion_date <= final_invoice_date
```

Final payment follows the invoice. Canceled work keeps the quote but has no
fabricated start, completion, invoice, or final-payment date.

Within each job:

```text
start <= request_1 <= decision_1 <= request_2 <= decision_2
      <= completion <= current_final_invoice
```

## Document lineage

`supersedes_document_id` is used only for a newer version in the same
`document_family_id` and `document_type`. An invoice never supersedes a quote.
`origin_quote_id` retains the initial quote, while
`references_document_id` expresses cross-type relationships such as an invoice
referencing its accepted quote or a payment referencing its current invoice.

## Intentional large-cost sampling

The generator uses the initial quoted project total to assign:

- `routine_quote`;
- `large_quote`;
- `jumbo_quote`.

Large and jumbo quotes receive higher inclusion probabilities. The selection
uses only request/quote-time information, never final paid cost.
`sampling_weight = 1 / sampling_selection_probability` is supplied so model
experiments can report both tail-focused and population-weighted results.

The manifest labels two different tail summaries:

- selected-sample final-invoice P95, which reflects the intentionally enriched
  sample;
- inverse-probability-weighted candidate final-invoice P95, which approximates
  the source candidate population.

RealBooks should use the same principle prospectively: set an explicit
quote-time sampling plan, preserve the probability, and follow large jobs to
completion. Do not retroactively select large jobs using observed final error.

## Generation

The default command creates 5,000 projects plus normalized child tables:

```bash
python scripts/generate_operational_rehab_synthetic_data.py
```

Outputs are written to the ignored local lane
`outputs/synthetic/rehab_operations_v1/`:

- `projects.csv.gz`
- `jobs.csv.gz`
- `line_items.csv.gz`
- `scope_revisions.csv.gz`
- `documents.csv.gz`
- `data_dictionary.csv`
- `manifest.json`

The generator is deterministic for a fixed seed. Its job-cost anchors are the
K5-free Florida v3 external scenario priors. Quantities, component shares,
actions, change orders, dates, and payment states are declared simulation
assumptions.

`manifest.json` records, for every emitted table, its relative path, SHA-256
hash, byte count, row count, column count, schema version, and dictionary
version. Verify a generated artifact before freezing:

```bash
python scripts/check_operational_rehab_synthetic_data.py
```

## Minimum acceptance checks

- unique primary keys and complete foreign keys;
- ZIP codes preserved as five-character strings;
- positive quantities with controlled units;
- labor and material on every job;
- `line_to_job_reconciliation`;
- `job_to_project_reconciliation`;
- `quantity_unit_price_reconciliation`;
- `revision_component_reconciliation`;
- `revision_to_job_change_reconciliation`;
- `project_lifecycle_ordering`;
- `revision_sequence_ordering`;
- `change_approval_before_invoice`;
- same-type document supersession and explicit cross-type references;
- additive payment events reconcile to job paid-to-date totals;
- final-paid totals appear only on fully paid records;
- synthetic governance labels are complete;
- selected large-job share exceeds the candidate large-job share and inverse
  sampling weights are present.
