# ADR 0002 — ZIP → zone vocabularies: keep separate or converge (Phase 2C)

- **Status:** Accepted
- **Decision date:** 2026-07-11
- **Implementation:** implemented
- **Promotion:** not promoted
- **Evidence:** both vocabularies remain separately named and test-pinned; no candidate zone has cleared the promotion criteria.
- **Related:** `docs/archive/code-audit-and-refactor-plan.md`, `docs/archive/phase0-reconciliation.md` (local archive, not tracked), `src/realbooks_cost_model/geo/zones.py`, `tests/test_zones.py`, ADR 0001

## Context

`geo/zones.py` currently exposes **two distinct ZIP → zone vocabularies**, by
design, and `tests/test_zones.py` **intentionally locks both**:

1. **Coarse "static" vocabulary** — used by `assign_regional_cost_zone()` via
   `STATIC_ZIP_TO_ZONE`, `COUNTY_TO_ZONE`, `STATE_TO_ZONE`. Zone IDs include
   `SRQ_CENTRAL_LWR_ADJACENT`, `SRQ_COASTAL_CORE`, `SRQ_CENTRAL_CORE`,
   `MANATEE_SOUTH`, `BRADENTON_CORE`, plus coarse buckets
   `SARASOTA_COUNTY_GENERAL`, `MANATEE_COUNTY_GENERAL`, `FL_GENERAL`.
   *Pinned by e.g.* `test_assign_zip_plus_four_to_static_zone` →
   `assign_regional_cost_zone("34236-1234") == "SRQ_COASTAL_CORE"`.

2. **Provisional four-zone hypothesis set** — used by
   `assign_zip_to_initial_zone()` / `get_initial_sarasota_zones()` /
   `assign_provisional_region_zone()`. Zone IDs are
   `SRQ_CENTRAL_LWR_ADJACENT`, `SRQ_COASTAL_PREMIUM_BARRIER`,
   `SRQ_VENICE_OSPREY_NOKOMIS`, `SRQ_NORTH_PORT_ENGLEWOOD_SOUTH` — the ~3–4
   Sarasota County zones from the project kickoff.
   *Pinned by e.g.* `test_known_provisional_zips_map_to_expected_zones` →
   `assign_zip_to_initial_zone("34239") == "SRQ_CENTRAL_LWR_ADJACENT"` and
   `"34236" → "SRQ_COASTAL_PREMIUM_BARRIER"`.

Because the two functions use different tables, **the same ZIP can return
different zone IDs depending on which function is called** (e.g. `34236` →
`SRQ_COASTAL_CORE` from the static path, `SRQ_COASTAL_PREMIUM_BARRIER` from the
provisional path). This is **intentional layering, not a runtime bug**, and the
test suite encodes it.

Important scope note: the **canonical** pricing resolver
(`resolve_price_for_location`) does **not** read either of these static maps for
its zone tier — it uses `zone_id` from the supplied geographic *reference* data.
So this decision is about the **provisional zone-assignment helpers and their
demos/diagnostics**, not about the canonical estimate path.

Demo-safe framing for any outcome: zones remain **provisional**; they are not
canonical pricing truth. Convergence must be justified by **support counts and
out-of-sample error** and recorded as a separate promotion decision — never
asserted from architecture acceptance alone.

## Decision drivers

- The test suite is the contract. **Any change to an asserted zone value is a
  value-changing decision requiring a recorded rationale and a
  `tests/test_zones.py` rewrite** — not a quiet edit. (An earlier attempt to "fix" the divergence was
  reverted precisely because it broke this contract.)
- Zones must stay provisional until validation data justifies a single set.
- The canonical estimate path is independent of this choice, lowering urgency.
- Avoid contributor confusion (the reason both layers are now commented).

## Options

### Option A — Keep both vocabularies separate, clearly documented — *recommended*
Treat the static vocabulary and the provisional four-zone set as two named
layers with explicit, documented purposes. No mapping values change; the
in-code comment added in Phase 1D stands; add a short `docs/` note describing
each layer and when to use which.

If the helpers are renamed later, prefer `assign_static_fallback_zone` for the
coarse layer and `assign_provisional_candidate_zone` for the experimental
four-zone layer. This ADR records the naming recommendation only; it does not
authorize an implementation change.

- **Pros:** zero behavioral change; suite stays green; preserves the kickoff's
  provisional four-zone story; honours "provisional until validated."
- **Cons:** two vocabularies persist; the divergence must be explained to every
  new contributor (mitigated by the comment + doc).

### Option B — Converge onto a single canonical zone vocabulary
Pick one vocabulary (most likely the provisional four-zone set, which matches the
kickoff) as the single source of truth; re-point the other function to it;
retire the divergent IDs.

- **Pros:** one zone vocabulary; no "same ZIP, two answers."
- **Cons:** **value-changing** — rewrites `tests/test_zones.py` assertions;
  requires a separate recorded decision and should be backed by support-count / holdout evidence so the
  chosen zones are defensible, not just tidier. Premature convergence would bake
  in an unvalidated zoning as if it were canonical.

## Recommendation

**Option A is accepted (keep separate + document); defer Option B to a
data-driven decision.** Rationale grounded in the current repo state:

- The two layers serve different purposes (coarse static buckets incl.
  county/state fallback vs. the provisional four-zone hypotheses), and the
  canonical estimate path does not depend on either.
- Convergence has **no functional driver today** and would require asserting a
  particular zoning as canonical before the support-count and out-of-sample
  error evidence exists to justify it — which conflicts with the provisional,
  auditable-MVP stance.
- The cost of Option A is documentation; the cost of premature Option B is an
  unvalidated zoning treated as truth plus a contract rewrite.

Trigger to reopen as Option B: *"zone support counts and holdout
error are available and point to one defensible zone set,"* at which point
convergence becomes a separately recorded, evidence-backed change.

## Consequences

- **Under A (accepted):** no mapping or test changes; the contract tests stay green; the
  two layers are documented; zones remain provisional.
- **If B:** `tests/test_zones.py` is rewritten under sign-off; one vocabulary is
  retired; an evidence appendix (support counts / holdout error) accompanies the
  PR; downstream diagnostics and demos that referenced retired IDs are updated.

## Affected tests (the contract that pins both vocabularies)

- `tests/test_zones.py` — pins **both** vocabularies, including
  `assign_regional_cost_zone` static values (`34232 → SRQ_CENTRAL_LWR_ADJACENT`,
  `34236 → SRQ_COASTAL_CORE`, county/state fallbacks) and
  `assign_zip_to_initial_zone` provisional values (`34239 →
  SRQ_CENTRAL_LWR_ADJACENT`, `34236 → SRQ_COASTAL_PREMIUM_BARRIER`, etc.), plus
  the "exactly four provisional zones" assertion.

Under Option A this file is untouched. Under Option B it must be rewritten
deliberately in the same change as the mapping update.

## Convergence plan (only if Option B is chosen)

1. Record the evidence: per-ZIP / per-zone support counts and out-of-sample
   error from `geo/zone_validation.py` (now using the public
   `build_validation_splits` / `compute_holdout_metrics` helpers).
2. Choose the single canonical vocabulary (default candidate: the provisional
   four-zone set) and document why, with the evidence appendix.
3. Re-point the divergent function to the canonical map; keep retired IDs as
   documented aliases for one release if any diagnostics reference them.
4. Rewrite `tests/test_zones.py` to assert the single vocabulary.
5. Update demos/diagnostics/docs; keep all language provisional.

## Future decision notes

1. Converge, or keep both layers? (This ADR's decision.)
2. If converging, which vocabulary is canonical, and what evidence threshold
   (support count, holdout error) justifies each zone?
3. How long to retain retired zone IDs as aliases before removal?
