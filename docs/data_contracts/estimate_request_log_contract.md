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
| `output_payload` | JSON str | yes | the FULL served response, verbatim |
| `provenance` | JSON str | yes | serve-time `source_type × cost_role` split + baseline taxonomy (G4) |
| `purchase_channel` | enum str | no | as supplied (`unknown` when unanswered — never guessed) |
| `purchase_channel_source` | enum str | no | `operator_entered` forward; `vendor_class_backfill` only via the ADR 0011 ETL |
| `human_override` | float | yes | operator-corrected figure, if any |
| `actual_invoice_amount` | float | yes | realized cost (Stage 5 reconciliation) |
| `actual_source` | str | yes | how the actual was obtained (receipt, invoice, manual) |
| `receipt_link` / `project_id` / `property_id` | str | yes | join keys toward Receipt → Transaction → Project → Asset; `project_id` is currently unpopulated repo-wide (known blocker, Stage 5 stub) |
| `final_outcome_date` | date | yes | when the actual was realized (economic date) |

## Invariants

1. One served request → exactly one record (test-enforced).
2. Unique `estimate_request_id` (frame-level check).
3. No Cartesian ZIP expansion, ever (G2).
4. Unanswered `purchase_channel` stays `unknown`; unanswered rows are
   excluded from provenance-split strata (they are not operator answers).

## Open questions for sign-off (Raymond)

- Retention/PII review of `input_scope_fields` free-text (`room_or_job_type`).
- Whether `actual_source` needs a controlled vocabulary before Stage 5.
- Whether the store should move from CSV to the canonical outputs pipeline.
