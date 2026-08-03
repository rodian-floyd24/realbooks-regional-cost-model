# ADR 0001 — Disposition of the `modeling/` package (Phase 2B)

> **Dated clarification - 2026-08-03:** The geographic resolver named below is
> canonical only for its retained legacy geographic-research concern. It is not
> the current application estimator. ADRs 0012-0014 govern the frozen billing
> pilot; ADRs 0018-0019 govern the default property planning surface.

- **Status:** Accepted
- **Decision date:** 2026-07-11
- **Implementation:** implemented
- **Promotion:** n/a
- **Evidence:** `modeling/` remains a documented noncanonical layer; its blend and grouped estimator still lack canonical replacements and still have direct demo callers.
- **Related:** `docs/archive/code-audit-and-refactor-plan.md`, `docs/archive/phase0-reconciliation.md` (local archive, not tracked), `docs/methodology/CREDIBILITY.md`, ADR 0002

## Context

The project standardized on one canonical, auditable estimation entry point:
`realbooks_cost_model.pricing.resolve_price_for_location`. That resolver owns the
**geographic** estimation concern (ZIP → nearest credible ZIP → zone → county →
CBSA → state → service-category baseline, with credibility weighting and a
fallback trace).

`modeling/` is a separate, self-labeled legacy/supporting package. It is **not**
a duplicate of the resolver — it provides two capabilities the resolver does not:

1. **The 3-tier seed → external → live blend** (`estimate_blended_cost`,
   `blend_seed_external_live`, `calculate_seed_external_prior`). This is the
   mechanism for the kickoff's Level 1/2/3 intelligence — i.e. *when does live
   transaction evidence override seed/benchmark priors* — using the
   `n / (n + k)` engineering-prior weight (k = 25). It is an engineering prior,
   not a learned actuarial credibility parameter.
2. **The grouped-median prototype estimator** (`GroupedMedianEstimator`,
   `GroupedCostEstimate`) with its own `item_category` + geographic fallback and
   a separate rule-based credibility score (`compute_mvp_credibility_score`,
   `n / (n + 15)` × penalties — legacy; see `docs/methodology/CREDIBILITY.md`).

Current consumers (from the Step 0 caller inventory):

- `examples/demo_mvp_cost_estimation.py` — `estimate_blended_cost`, `GroupedMedianEstimator`, `compute_mvp_credibility_score`
- `examples/demo_realbooks_mvp_estimator.py` — `GroupedMedianEstimator`
- `app/demo_streamlit_app.py` — `GroupedMedianEstimator`
- No `src/` production consumer other than `modeling/` itself.

Dependency note: `modeling/credibility.py` imports
`models.credibility.ENGINEERING_PRIOR_K` — `modeling/` depends on `models/`, not
the reverse. There is no `modeling/` re-export of that constant for other
modules to import "through" it.

Demo-safe framing for any outcome: this remains an **auditable MVP**; zones stay
**provisional**; credibility weights are **engineering priors**; nothing here is
**production-ready** or a **validated** estimator.

## Decision drivers

- Keep exactly one canonical estimation path; avoid "two canonical" ambiguity.
- Do not delete capability the canonical resolver does not yet replicate (the
  3-tier blend, the grouped-median estimator).
- Respect the test suite as the contract. `modeling/` behavior is pinned by
  tests; changing exports or values requires a deliberate recorded change.
- Minimize churn that yields no functional gain.

## Options

### Option A — Retire `modeling/` after migrating its callers
Build a canonical home for the 3-tier blend (e.g. inside `pricing/` or a new
`blending/` module), migrate the three demos onto it, then delete `modeling/`.

- **Pros:** one fewer overlapping stack; the "legacy" label disappears.
- **Cons:** large; requires first *relocating* real functionality (not just
  deleting it); rewrites several passing tests; no functional gain for the MVP;
  risks regressing the Level 1/2/3 story while it is still demo-relevant.

### Option B — Keep `modeling/` only as thin delegating compatibility shims
Reduce `modeling/` to shims that emit `DeprecationWarning` and delegate to a
canonical implementation elsewhere.

- **Pros:** signals deprecation while keeping imports alive for one release.
- **Cons:** **not currently feasible** — there is no canonical implementation of
  the 3-tier blend or grouped-median estimator to delegate *to*. Shims
  presuppose Option A's relocation work is already done. Until then, "shim"
  would mean delegating to itself.

### Option C — Keep `modeling/` as a documented supporting layer (no code collapse) — *recommended*
Leave the implementations in place; rely on the docstrings already added
(`modeling/__init__.py`, `models/baseline_estimators.py`) and the demo banners
(N3) that mark it non-canonical and point to the resolver. Defer any
retirement/shim decision until a canonical home for the 3-tier blend exists.

- **Pros:** zero behavioral change; suite stays green; preserves the Level 1/2/3
  demo capability; removes the *ambiguity* (the real audit concern) through
  documentation rather than risky surgery.
- **Cons:** three stacks still physically coexist; the "legacy" label persists.

## Recommendation

**Option C is accepted; revisit Option A only after its prerequisites exist.** The audit's actual problem was
*ambiguity about which path is canonical*, and that is resolved by the canonical
declaration + the non-canonical labels already in place. Physically collapsing
`modeling/` is not justified until the 3-tier seed/external/live blend has a
documented canonical home — relocating it is the prerequisite, and that is its
own scoped piece of work. Reopen retirement only when all of the following are
true: the 3-tier blend and grouped-median estimator have canonical replacements;
no production or demo caller imports `modeling/` directly; and every demo has
been migrated to the replacements.

## Consequences

- **Under C (accepted):** no import paths or values change; the contract tests stay green;
  `modeling/` is unambiguously documented as supporting/legacy. Follow-up to
  relocate the 3-tier blend can be scheduled independently.
- **If A:** new canonical blend module; `modeling/` removed; the pinning tests
  below are rewritten to target the new home; demos migrated; one deprecation
  release recommended before deletion.
- **If B:** blocked until A's relocation lands; do not attempt standalone.

## Affected tests (the contract that pins `modeling/`)

- `tests/test_modeling_exports.py` — asserts the public surface of
  `modeling/__init__.py` (`BlendedCostEstimate`, `GroupedCostEstimate`,
  `GroupedMedianEstimator`, `blend_seed_external_live`, `estimate_blended_cost`,
  `calculate_seed_external_prior`, `credibility_weight`,
  `effective_sample_size_weight`, `validate_nonnegative_cost`).
- `tests/test_cost_estimator.py` — pins `estimate_blended_cost` diagnostics and
  the scalar `blend_seed_external_live` wrapper (incl. `test_diagnostic_estimate_matches_scalar_compatibility_wrapper`).
- `tests/test_credibility.py` — pins `modeling.credibility` (incl.
  `compute_mvp_credibility_score`).
- `tests/test_grouped_estimator.py` — pins `GroupedMedianEstimator` behavior.

Under Option C none of these change. Under Option A each is rewritten to the new
canonical home in the same change that relocates the code.

## Migration / deprecation plan (only if Option A is chosen)

1. Land the canonical 3-tier blend + grouped estimator home (new module under
   `pricing/` or `blending/`); add tests there first (suite stays green).
2. Convert `modeling/` entry points to delegating shims that emit
   `DeprecationWarning` (this is Option B, now feasible). Add adapters where old
   output shapes (`BlendedCostEstimate`, `GroupedCostEstimate`) differ.
3. Migrate `examples/` and `app/` demos onto the canonical home (demos last).
4. Rewrite the four pinning test modules to assert the new contract.
5. Hold one deprecation release (window = open decision #4), then delete
   `modeling/` and its shims.

## Future decision notes

1. Is a canonical home for the 3-tier blend in scope now, or later?
2. Deprecation-window length before any legacy entry point is removed.
3. Should the legacy `compute_mvp_credibility_score` (k = 15) be retired with the
   grouped estimator, or preserved as a documented historical variant?
