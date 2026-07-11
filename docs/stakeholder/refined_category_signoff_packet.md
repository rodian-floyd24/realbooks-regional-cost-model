# Sign-off packet — `refined_service_category` promotion

Status: **OPERATOR-RATIFIED (Raymond, 2026-07-11) — single-market scope;
named-reviewer sign-off (Aaron / Michael / Olga) remains outstanding.**
Prepared 2026-07-10 by the next-steps execution loop (prepare-only; the
review is a people process — nothing here fabricates a sign-off, and this
ratification is Raymond's alone, not attributed to the named reviewers).

## What you are being asked to review

The `refined_service_category` vocabulary — sub-category-based splits of the
three broadest accounting buckets (`repairs_maintenance`, `contractor_labor`,
`utilities`) — is **already live** in the canonical resolver behind the
`sub_category` request parameter, promoted by the promotion & provenance
loop's AUTO_GATE (Decision A) on 2026-07-08. Per `docs/EVALUATION_PROTOCOL.md`,
statistical criteria alone earn `meets_statistical_criteria_pending_review`;
**human review is the remaining step** to either ratify or revert the
promotion.

## The evidence (from `outputs/loop_status/refined_category_protocol.json`)

Protocol: 100 stratified 80/20 splits, seed 42, MAE primary, paired against
the service-category median baseline (`docs/EVALUATION_PROTOCOL.md`).

| Criterion | Bar | Measured | Pass |
|---|---|---|---|
| Held-out n per split (min) | ≥ 25 | 233 | ✅ |
| MAE improvement vs baseline | ≥ 5% | **7.13%** | ✅ |
| Splits improved | ≥ 70% | 95% | ✅ |
| Bootstrap 95% CI on improvement | > 0 | [$28.11, $34.73] (mean $31.48) | ✅ |

- Grouped validation: survives **every** held-out mode (property, vendor,
  time, ZIP) — see `reports/repairs_maintenance_split_summary.md` and
  `reports/grouped_validation_summary.md`.
- Vocabulary: 21 refined labels, deterministic mapping from
  prediction-time-safe fields only (`service_category` × `sub_category`);
  sparse labels (< 30 rows) collapse back to the broad category.

## How it behaves in production terms

- Callers that supply `sub_category` get the refined-category median as the
  baseline when the refined label has ≥ 30 real observed rows; otherwise the
  broad category median, with the fallback reason recorded in
  `metadata.baseline_taxonomy` (honest fallback, never silent).
- Callers that do not supply `sub_category` see **unchanged** output.
- Geography remains an adjustment around this baseline (ADR 0006);
  the promotion changes the *taxonomy*, not the geographic policy.
- Synthetic/seed rows are structurally excluded from refined support counts.

## Decision context / what could give you pause

1. **Same-book validation.** All evidence is from the K5 2023 Sarasota book;
   grouped validation controls property/vendor/time/ZIP leakage but cannot
   manufacture a second market. (A second metro's benchmark lane is now
   active — Orlando permits + 5-metro wage/demand/material indexes — but has
   zero training rows by design.)
2. **Label semantics.** `sub_category` is operator-entered; the refined
   vocabulary is only as good as intake discipline. The capture lane logs
   `sub_category` on every estimate request, so drift is measurable.
3. **Effect size.** ~$31/line-item MAE improvement on a median-$138 book is
   material in relative terms (7.13%) but modest in dollars; reverting costs
   little if intake quality degrades.

## The ask

- [x] **Ratify** — promotion stands; model card's "pending human review" note
  is cleared.
- [ ] **Revert** — resolver's refined baseline is switched off (single flag;
  callers see broad-category behavior again).
- Reviewer(s): Raymond · Date: 2026-07-11 · Notes: Ratification scope is the
  `refined_service_category` split **on the K5 2023 Sarasota book only** —
  this ratifies the taxonomy, not any cross-market or geographic validity
  (consistent with the D14 null: geography remains non-promoted). Promotion
  stays live; no flag change. Named-reviewer sign-off (Aaron/Michael/Olga)
  remains outstanding and is NOT asserted here.
