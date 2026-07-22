# Data Contract — Estimate-Request Log (PROVISIONAL)

- **Status: PROVISIONAL — awaiting sign-off (Raymond; sole decision-maker,
  no separate data-contract owner exists).** Until signed, the
  schema may be extended additively only; no field may be removed or
  repurposed. Enforcement: Pydantic v2 record boundary
  (`data/estimate_requests.py::EstimateRequestRecord`) → Pandera frame
  schema (`estimate_requests_frame_schema`) → pytest
  (`tests/test_estimate_request_capture.py`).
- **Producer:** `serving.estimate_service.serve_and_capture` — every served
  estimate request appends exactly one record. Store:
  `outputs/estimate_requests/estimate_requests.csv` (private outputs lane).
- **Loop context:** Stage 4 of
  `docs/prompts/estimate_workflow_shipping_loop.md`; this is the data
  stream that lets the model outgrow the 2023 Sarasota book.

## Fields

| field | type | null | semantics |
|---|---|---|---|
| `estimate_request_id` | str | no | unique per request (`er_` + hex) |
| `ts_request` | datetime | capture sets it | **true event time** of the request — never the store-write time (batch-entry-timestamp defect class) |
| `request_date` | date | no | derived from `ts_request`, for grouping |
| `input_scope_fields` | JSON str | no | the full validated request payload (location as supplied — billing vs shipping never conflated; G2: actual request granularity only, no ZIP-grid joins) |
| `estimate_returned` / `estimate_low` / `estimate_high` | float | yes | the served point + range |
| `confidence` | enum str | no | served confidence level |
| `fallback_level` | str | yes | provenance of the serving tier |
| `manual_review_recommended` | bool | no | served review flag |
| `estimate_grain` / `service_category` / `sub_category` | str | category fields may be null | learning-ready request-time scope |
| `quantity` / `unit` / `room` / `building_system` / `property_type` | mixed | yes | user-declared context; never inferred from amount or completed outcome |
| `finish_quality_tier` / `work_action` / `cost_composition` | controlled str | yes | request-time scope intake; not a current model feature |
| `project_id` / `property_id` | str | yes | stable user-supplied linkage IDs; never inferred from text |
| `model_version` / `calibration_version` / `validation_version` | str | yes | exact served artifact lineage |
| `estimate_use_tier` | str | yes | governed product guidance at serve time |
| `decision_status` | controlled str | yes | later operational decision: pending/approved/declined/deferred/unknown |
| `output_payload` | JSON str | yes | the FULL served response, verbatim |
| `provenance` | JSON str | yes | serve-time `source_type × cost_role` split + baseline taxonomy (G4) |
| `purchase_channel` | enum str | no | as supplied (`unknown` when unanswered — never guessed) |
| `purchase_channel_source` | enum str | no | `operator_entered` forward; `vendor_class_backfill` only via the ADR 0011 ETL |
| `human_override` | float | yes | operator-corrected figure, if any |
| `actual_amount` | float | yes | canonical later amount; legacy `actual_invoice_amount` remains synchronized for compatibility |
| `actual_source` / `actual_amount_type` | controlled str | yes | distinguishes quote, approved estimate, invoice, receipt, final paid, user-entered, and other documented evidence |
| `receipt_link` / `project_id` / `property_id` | str | yes | join keys toward Receipt → Transaction → Project → Asset; `project_id` is currently unpopulated repo-wide (known blocker, Stage 5 stub) |
| `final_outcome_date` | date | yes | when the actual was realized (economic date) |
| `outcome_status` | enum str | no for new rows | `open`, `completed`, `canceled`, or `unknown`; existing blank legacy cells are not fabricated |
| `censoring_status` | enum str | no for new rows | synchronized open/completed/canceled/unknown state for later exposure analysis |
| `linked_transaction_id` / `linked_job_id` | str | yes | optional governed links to later canonical entities |
| `record_created_at` / `outcome_created_at` / `outcome_updated_at` | datetime | mixed | request-record creation and first/latest outcome update timestamps |
| `correction_reason` | str | yes | governed outcome note; never used to overwrite original prediction |

## Invariants

1. One served request → exactly one record (test-enforced).
2. Unique `estimate_request_id` (frame-level check).
3. No Cartesian ZIP expansion, ever (G2).
4. Unanswered `purchase_channel` stays `unknown`; unanswered rows are
   excluded from provenance-split strata (they are not operator answers).
5. Every documented amount requires controlled `actual_source` and a distinct
   amount type. Quotes and approved estimates may remain open and do not count
   as actual outcomes. Invoice, receipt, paid, or confirmed actual evidence
   requires `outcome_status=completed`; a quote is not a final paid amount.
6. Outcome updates replace exactly one row atomically by
   `estimate_request_id`; they never append a disconnected request.

## Outcome workflow

After the work is billed, find the saved request, review its immutable original
prediction and versions, record the decision/censoring state, enter a documented
amount when available, distinguish its evidence/amount type, enter the date and any
property/project/job/transaction linkage, then save. The application updates
the original request atomically. The CSV is a current-state store and does not
yet provide a multi-revision event ledger; `outcome_updated_at` records the
latest update. This lane can eventually support occurrence modeling only after
it also captures trustworthy exposure/non-event periods and censoring; today it
supports future conditional-cost learning, error correction, calibration
monitoring, and drift detection, none of which are claimed as trained models.

## Open questions for sign-off (Raymond)

- Retention/PII review of `input_scope_fields` free-text (`room_or_job_type`).
- Whether `actual_source` needs a controlled vocabulary before Stage 5.
- Whether the store should move from CSV to the canonical outputs pipeline.
