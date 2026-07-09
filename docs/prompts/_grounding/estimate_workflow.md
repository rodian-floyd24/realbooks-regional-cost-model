# Grounding Report — Estimate-Request Workflow Shipping Loop

Run: 2026-07-09, `main@9728b1b` (clean tree). Spec:
`docs/prompts/estimate_workflow_shipping_loop.md`, Phase 0. Assertions
verified against live repo state with file/line evidence; nothing assumed.

## Verdict

**`GROUNDING_MISMATCH: assertion 1` — HALT.** Six of seven assertions pass;
assertion 1 fails on evidence. Per G1, no code, schema, or ADR text has
been generated. Details and the unblock path are below.

| # | Assertion | Verdict |
|---|---|---|
| 1 | Resolver is the single serving entry point, no live callers via models//modeling/ | **FAIL** |
| 2 | Refined baseline active + suite green on clean checkout | PASS |
| 3 | purchase_channel exists, values enumerable | PASS |
| 4 | source_type × cost_role provenance + readable fallback level | PASS |
| 5 | Backfill gate closed, state recorded verbatim | PASS (mechanism differs from spec assumption; see note) |
| 6 | Next available ADR number confirmed | PASS — 0011 (spec's 0004/0005 labels inaccurate; see note) |
| 7 | Receipt→Transaction→Project→Asset join resolved or open | PASS (determined: **still open** — Stage 5 must stub) |

## Assertion 1 — FAIL (the specific mismatch)

`pricing.resolve_price_for_location` exists
(`src/realbooks_cost_model/pricing/geographic_pricing_resolution.py:57`)
and is documented as the one auditable estimation path (README §3). But
live callers route around it:

- `app/demo_streamlit_app.py:38` imports
  `realbooks_cost_model.modeling.grouped_estimator.GroupedMedianEstimator`,
  and the demo's estimate path instantiates it directly
  (`app/demo_streamlit_app.py:161-164`, `estimate_k5_query`). The module
  docstring admits it (`app/demo_streamlit_app.py:9`): the demo runs on a
  "supporting layer, not the canonical `pricing.resolve_price_for_location`
  path".
- `scripts/estimate_k5_cost.py` (the K5 CLI) serves estimates via the
  `models/` baseline layer (README §3: "`models/` … powers the K5 CLI and
  demo").

There is no API service in the repo (no fastapi/flask/route code), so the
Streamlit demo and the K5 CLI **are** the live serving surfaces — and both
bypass the canonical resolver. The spec's Stage 3 premise ("Target remains
the established Streamlit demo showcasing calibrated intervals via
`pricing.resolve_price_for_location()`") does not match repo reality.

**Unblock options (human decision; both are out of Phase-0 scope to
self-select):**
(a) amend the spec's assertion 1 to accept the demo/CLI as documented
non-canonical support layers (they self-declare; ADR 0001 records the
disposition), i.e. read "serving entry point" as scoped to the new Stage-2
service; or
(b) treat the demo's bypass as the defect assertion 1 says it is, and
re-point the demo at the resolver **before** re-running Phase 0.
Option (b) changes Stage-3 scope; option (a) is a spec edit. Either is a
one-line decision; the loop holds until one is made.

## Passing assertions — evidence

**2.** Refined-category baseline is active: the resolver imports and routes
through it (`geographic_pricing_resolution.py:31` import of
`refined_baseline_for_request`; baseline override in `_resolve_price_core`);
protocol record `outputs/loop_status/refined_category_protocol.json` has
`clears_promotion_bar: true` (fresh run 2026-07-08). Suite green on clean
checkout: CI run 29003931021 on `main@9728b1b`, completed **success**,
2026-07-09 (RealBooks-Inc; fork run also green). Local full suite:
1115 passed / 8 skipped.

**3.** `purchase_channel` intake exists with enumerable values:
`src/realbooks_cost_model/data/transaction_schema.py:108`
`class PurchaseChannel(str, Enum)` = `retail_materials`,
`contracted_service`, `unknown`; provenance enum
`PurchaseChannelSource` (`:122`) = `operator_entered`,
`vendor_class_backfill`. Frame-level vocabulary pinned in
`data/modeling_contract.py` (`VALID_PURCHASE_CHANNELS`), consistency
test-enforced (`tests/test_purchase_channel_intake.py`).

**4.** Provenance machinery present: `CostRole` / `cost_role` in
`src/realbooks_cost_model/ingestion/provenance.py:74-104` (source_type ×
cost_role split; benchmark vs observed roles), observed-source exclusion in
`pricing/geographic_support.py:33-41`. The serving path already reads a
fallback level: `pricing/product_contract.py` returns `fallback_level`
explicitly, and the resolver payload carries `selected_geo_level` +
`fallback_trace` + `estimate_source`.

**5.** Backfill gate closed. Verbatim record
(`outputs/loop_status/promotion_provenance.json:25`):
`"phase4_backfill_gate": {"status": "GATE_CLOSED", "spec_token":
"BACKFILL_GATED_PENDING_ADR", ...}`. **Mechanism note:** there is no
config flag — by prior operator instruction the flag must not exist; its
absence is itself test-enforced
(`tests/test_vendor_backfill_gate.py::test_no_backfill_feature_flag_exists`),
and an AST guardrail blocks any producer of `vendor_class_backfill`
provenance. The gate is closed in the strongest available sense: the
path is a verified structural no-op.

**6.** Next available ADR number: `docs/adr/` holds 0001–0010, so the next
is **0011** — matching the strategic brief's provisional suggestion.
Correction to the spec's parenthetical: ADR 0004 is *job-scope
residualization* (not "vendor backfill gate") and ADR 0005 is *external
renovation cost seed ingestion* (not "modeling thesis"). The numbers are
occupied either way; the conclusion (0011) stands.

**7.** Join path: **still the open blocker.** `project_id` is missing on
1169/1169 cleaned K5 rows; Receipt→Transaction exists (reconciliation
pipeline → `outputs/canonical_expenses/transactions.csv`, receipt-promoted
rows) and Transaction→Property exists (`property_id` is the asset key,
Stage-0 decision of the reliability loop), but the **Project** tier has no
data anywhere in the book. Stage 5 reconciliation must be stubbed behind a
documented gap naming Sasha/Alexander's join-path work as the dependency.

## Status token

`GROUNDING_MISMATCH: assertion 1`
