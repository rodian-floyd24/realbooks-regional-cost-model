# Estimate Response Contract

Current schema: `5.0.0`.

ADR 0014 governs the evidence-tier presentation, global abstention, graduated
interval communication, historical compatibility, and pilot lineage below.

The response describes positive billing-event cost conditional on a recorded
event and controlled category/subcategory. It is not a customer-facing quote,
an occurrence prediction, a full-project total, a recurring-service
prediction, or a geographically adjusted price.

## Serving statuses

| Evidence tier | Product status | Validated numeric estimate |
|---|---|---|
| `supported_subcategory` | `PLANNING_ESTIMATE_AVAILABLE` | yes |
| `partially_pooled_subcategory` | `LOW_CONFIDENCE_PLANNING_ESTIMATE` | yes |
| `parent_category_fallback` | `CATEGORY_LEVEL_PLANNING_ESTIMATE` | yes |
| `global_fallback` | `ABSTAIN_INSUFFICIENT_EVIDENCE` | no |

For global fallback, `estimate_available=false`; `predicted_cost`,
`range.low`, and `range.high` are null; interval severity is `NOT_AVAILABLE`;
and the exact fallback reason and versions remain present. Optional global
history may appear only in `descriptive_reference`, labeled
`DESCRIPTIVE_REFERENCE_NOT_A_VALIDATED_ESTIMATE`.

Available intervals use `relative-width-severity-provisional.v2`:
`NORMAL` at width `<=2`, `BROAD` above 2 through 5, and `VERY_BROAD` above 5.
The policy changes communication only and never changes conformal endpoints.
Optional quantity/unit/room/system/finish/action/composition fields may not
change the current estimate because the model uses only category and
subcategory.

Every positive-billing response includes response, serving, evidence, feature,
interval, model, calibration, validation, artifact, and pilot-baseline
versions. Geography remains a separate diagnostic with production weight
exactly `0.0`.

## v4 migration

Stored schema `4.0.0` responses remain readable. During validation they are
upgraded in memory to `5.0.0` and retain `source_schema_version=4.0.0`. For an
old global response, the legacy numeric point/history is moved to the labeled
descriptive-reference object, while production point and bounds are cleared.
A legacy client therefore cannot mistake a global descriptive median for a
validated v5 prediction. Historical request rows and predictions are not
rewritten in the store, and migrated responses use
`pilot_baseline_id=legacy_not_pilot` rather than being retroactively assigned
to the frozen prospective cohort.
