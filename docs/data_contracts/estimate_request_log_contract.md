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
- **Governance:** ADR 0014 defines global-abstention capture, immutable
  prospective lineage, primary outcome precedence, and minimum review gates.

## Fields

| field | type | null | semantics |
|---|---|---|---|
| `estimate_request_id` | str | no | unique per request (`er_` + hex) |
| `ts_request` | datetime | capture sets it | **true event time** of the request — never the store-write time (batch-entry-timestamp defect class) |
| `request_date` | date | no | derived from `ts_request`, for grouping |
| `input_scope_fields` | JSON str | no | the full validated request payload (location as supplied — billing vs shipping never conflated; G2: actual request granularity only, no ZIP-grid joins) |
| `estimate_returned` / `estimate_low` / `estimate_high` | float | yes | immutable served point + predictive range; all null for governed abstention |
| `confidence` | enum str | no | served confidence level |
| `fallback_level` | str | yes | provenance of the serving tier |
| `evidence_tier` / `estimate_available` / `product_status` | mixed | yes for legacy rows | artifact-derived tier and explicit availability/status; global abstention stays identifiable |
| `interval_severity` | controlled str | yes for legacy rows | `NORMAL`, `BROAD`, `VERY_BROAD`, or `NOT_AVAILABLE` |
| `manual_review_recommended` | bool | no | served review flag |
| `estimate_grain` / `service_category` / `sub_category` | str | category fields may be null | learning-ready request-time scope |
| `quantity` / `unit` / `quantity_status` | mixed | yes | paired positive normalized request-time quantity/unit with explicit unknown/not-applicable state |
| `quantity_raw` / `unit_raw` / conversion method/version | mixed | yes | preserved declaration and deterministic normalization lineage; no incompatible conversion is inferred |
| `room` / `building_system` / `property_type` | mixed | yes | user-declared context; never inferred from amount or completed outcome |
| `finish_quality_tier` / `work_action` / `cost_composition` | controlled str | yes | request-time scope intake; not a current model feature |
| `model_version` / `calibration_version` / `validation_version` | str | yes | exact served artifact lineage |
| `response_schema_version` / `serving_policy_version` / `evidence_policy_version` / `feature_contract_version` / `interval_policy_version` | str | yes for legacy rows | versioned response and decision contracts |
| `pilot_baseline_id` / `artifact_id` | str | yes for legacy rows | immutable pilot/model lineage captured when served |
| `estimate_use_tier` | str | yes | governed product guidance at serve time |
| `decision_status` | controlled str | yes | later operational decision: pending/approved/declined/deferred/unknown |
| `output_payload` | JSON str | yes | the FULL served response, verbatim |
| `provenance` | JSON str | yes | serve-time `source_type × cost_role` split + baseline taxonomy (G4) |
| `purchase_channel` | enum str | no | as supplied (`unknown` when unanswered — never guessed) |
| `purchase_channel_source` | enum str | no | `operator_entered` forward; `vendor_class_backfill` only via the ADR 0011 ETL |
| `human_override` | float | yes | operator-corrected figure, if any |
| `actual_amount` | float | yes | canonical later amount; legacy `actual_invoice_amount` remains synchronized for compatibility |
| `actual_source` / `actual_amount_type` | controlled str | yes | distinguishes quote, approved estimate, invoice, receipt, final paid, user-entered, and other documented evidence |
| `request_project_id` / `request_property_id` | str | yes | immutable request-time identity declarations |
| `project_id` / `property_id` plus linkage metadata | str | yes | current governed stable linkage; address/date/category/vendor heuristics are not identity |
| `outcome_provenance` / `outcome_source_reference` | str | yes | normalized evidence provenance and source reference, distinct from status |
| `final_outcome_date` | date | yes | when the actual was realized (economic date) |
| lifecycle timestamps | datetime | yes | work start/completion, expected completion, and outcome finalization |
| `outcome_status` | enum str | no for new rows | `open`, `completed`, `canceled`, `not_performed`, `lost_to_follow_up`, or `unknown`; existing blank legacy cells are not fabricated |
| `censoring_status` / `censoring_reason` | enum str | no for new rows | explicit terminal/nonterminal exposure state and reason |
| review fields | mixed | yes | recorder, review state/time, and private notes |
| `outcome_id` / update ID/version | mixed | yes | stable outcome identity and idempotent append-only correction lineage |
| later-confirmed `outcome_*` scope | mixed | yes | deliberately separate from immutable request-time fields |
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
   `estimate_request_id`; they never append a disconnected request. A private
   append-only correction ledger retains update versions and before/after
   outcome state. Repeating the same update ID/payload is idempotent.
7. A global abstention is logged with `estimate_available=false` and null
   point/bounds. A later actual enriches that row but cannot create or backfill
   a historical prediction.
8. Prospective scoring requires request time before finalized outcome time,
   immutable numeric prediction fields, all required versions, explicit
   censoring/status, valid controlled provenance, and linkage to the original
   request. Historical rows lacking these fields remain readable but are not
   silently declared prospective.

## Outcome workflow

After the work is billed, find the saved request, review its immutable original
prediction and versions, record the decision/censoring state, enter a documented
amount when available, distinguish its evidence/amount type, enter the date and any
property/project/job/transaction linkage, then save. The application updates
the original request atomically. The CSV is a current-state projection and its
private companion `*_outcome_updates.csv` retains the multi-revision audit
history. This lane can eventually support occurrence modeling only after
it also captures trustworthy exposure/non-event periods and censoring; today it
supports future conditional-cost learning, error correction, calibration
monitoring, and drift detection, none of which are claimed as trained models.

The read-only outcome backlog reports request ID/date, scope, evidence tier,
estimate availability, model version, decision/censoring state, provenance,
days waiting, and follow-up need. Prospective reports live in a separate
evaluation path. With zero genuine live requests and zero actuals after
app-test traffic was quarantined, the governed status is
`NO_PROSPECTIVE_OUTCOMES_AVAILABLE`.

## Open questions for sign-off (Raymond)

- Retention/PII review of `input_scope_fields` free-text (`room_or_job_type`).
- Whether `actual_source` needs a controlled vocabulary before Stage 5.
- Whether the store should move from CSV to the canonical outputs pipeline.
