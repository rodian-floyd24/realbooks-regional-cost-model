# Resolver Hardening — 2026-06-09

Targeted, mostly-additive hardening of the canonical geographic pricing resolver
`pricing.resolve_price_for_location`. The entry point, existing payload fields,
and existing behavior are preserved; new fields are additive. Demo-safe framing:
directional estimates, auditable MVP, provisional zones, engineering priors.

> **Testing note (read first).** This resolver requires `pydantic` + `scikit-learn`
> + the geo taxonomy stack. My build environment could not install those (no
> network), so I could **not** run `pytest` against the resolver here. I verified
> by `py_compile` on every changed file and by executing the pure new logic
> (credibility breakdown, prediction intervals) on synthetic payloads. **Please
> run `python -m pytest -q` to confirm.** The additive changes are written
> defensively so they should not affect existing assertions; the two
> behavior-changing items are intentionally **not applied** (spec below).

## What changed and why

### 1. Audit-trace completeness (bug fix) — `geographic_pricing_resolution.py`
A `fallback_trace.append(...)` recording a failed nearest-ZIP inheritance sat
**after a `return`** and was unreachable, so rejected nearest-ZIP steps were
silently dropped from the audit trace. Moved it to execute when
`find_nearest_zip_with_credible_support(...)` returns `None`. Now every major
fallback decision (including "no credible nearby ZIP") appears in `fallback_trace`.

### 2. Explainable credibility breakdown (task 6) — `credibility.py`
Added `compute_credibility_breakdown(...)` (additive; `compute_credibility_weight`
unchanged). It exposes `support_score = n/(n+k)`, the multiplicative
`variance_penalty` and `recency_penalty`, and the `final_credibility_weight`.
Verified: `support_score * variance_penalty * recency_penalty` (clamped) equals
`compute_credibility_weight` for the same inputs. Surfaced on the payload as
`credibility_breakdown` so callers can see *why* an estimate earned its weight.

### 3. Version metadata (task 4) — additive payload fields
Every payload now carries deterministic `resolver_version`,
`pricing_schema_version`, `geo_taxonomy_version`, `support_threshold_version`,
and `data_snapshot_date`. No date is invented: `data_snapshot_date` is `None`
until a cleaned-data manifest is plumbed through (documented in code).

### 4. Structured warning codes (task 3) — additive payload fields
Human-readable `warnings` are unchanged. Added `structured_warnings` (list of
`{code, severity, message, geo_level, support_count, required_support}`) and a
flat `warning_codes` list. Codes include `INVALID_ZIP`,
`ZIP_NOT_FOUND_IN_REFERENCE`, `ZIP_SUPPORT_BELOW_THRESHOLD`,
`NEAREST_ZIP_NOT_FOUND`, `ZONE_NOT_PRICING_ELIGIBLE`,
`ZONE_VALIDATION_NOT_SUPPLIED`, `COUNTY/CBSA/STATE_FALLBACK_USED`,
`SERVICE_BASELINE_USED`, `HIGH_COST_VARIANCE`, `STALE_TRANSACTION_SUPPORT`,
`MISSING_REQUIRED_FIELD`, `LOW_GEOCODE_PRECISION`, `NO_BASELINE_AVAILABLE`.

### 5. Conservative prediction intervals (task 5) — additive payload fields
Added `prediction_interval_low/high/method/warning`. The band starts from an
empirical IQR (or std, or relative-dispersion) half-width and **widens** for low
support (<10 ×2, <25 ×1.5), high cost CV (>1), broad fallback (county/CBSA ×1.5,
state ×2), stale data (>365d ×1.25, >730d ×1.25 again), and baseline-only
estimates (×1.75). Bounds are clamped nonnegative. The warning text states
plainly this is an **empirical conservative band, not a formal confidence
interval** — it does not overclaim statistical confidence. When unresolved, the
method is `no_estimate` and bounds are `None`.

### 6. Estimate-use tier (task 9) — additive payload field
Added `estimate_use_tier` ∈ {`pricing_grade`, `directional`, `planning_only`,
`insufficient_evidence`}. Criteria: `pricing_grade` requires a ZIP/nearest-ZIP
level with support ≥25, weight ≥0.65, no high variance, not stale;
`directional` requires weight ≥0.35 and support ≥10; baseline-only is
`planning_only`; unresolved/no-estimate is `insufficient_evidence`.

### 7. Light input validation (task 7) — additive warnings
`validate_resolver_inputs(transactions, geo_reference)` emits human warnings for
genuinely missing **required** fields (`service_category`, a cost column,
`zip_code`/`normalized_zip`; geo `zip_code`, `state`). These map to
`MISSING_REQUIRED_FIELD` structured codes. It only fires on malformed inputs, so
well-formed callers are unaffected, and it avoids silent pandas failures.

### Safety of the additive changes
`_augment_payload` is wrapped in `try/except` and degrades to attaching an
`augmentation_error` marker rather than breaking the canonical payload. Support
diagnostics are threaded via additive `metadata["support_diagnostics"]` keys
(existing metadata keys untouched). No existing payload field or behavior was
modified, and all new warnings only appear on malformed/edge inputs — so existing
membership-style assertions should remain green.

## Files modified
- `src/realbooks_cost_model/pricing/geographic_pricing_resolution.py` — trace fix; version/structured-warning/interval/tier helpers; input validation; support-diagnostics threading; `_augment_payload` call.
- `src/realbooks_cost_model/pricing/credibility.py` — added `compute_credibility_breakdown`.

## Tests added
- `tests/test_resolver_hardening.py` — version metadata present/deterministic; structured codes (invalid ZIP, baseline, missing field); intervals present + nonnegative + `None` when unresolved + baseline wider than strong ZIP; estimate-use tiers; credibility breakdown consistent with weight; failed nearest-ZIP rejection recorded; input-validation warnings.

---

## Deliberately NOT applied (needs your test run / sign-off)

I did **not** apply these two because they invert deliberate existing test
contracts and I could not run the suite to confirm the consequent test updates.
Each is specified precisely so you can apply + run in one pass.

### Task 2 — conservative-by-default candidate zones (BEHAVIOR CHANGE)
Today, when `zone_validation_results` is **not** supplied, `_zone_pricing_decision`
returns `{"allowed": True, "reason": "legacy_zone_behavior"}` — i.e. an
experimental zone *is* used for pricing (with a "not canonical" warning). Two
tests assert exactly that: `test_geographic_pricing_resolver.py::test_nearest_zip_uses_explicit_nearest_threshold_before_zone_fallback`
and `test_multi_resolution_geolocation.py` (the experimental-zone-used-with-warning
test). When validation **is** supplied, experimental zones are already correctly
rejected (`test_resolver_zone_validation_behavior.py`).

**Proposed change** (`_zone_pricing_decision`, the `lookup is None` branch):
```python
if lookup is None:
    return {
        "allowed": False,
        "reason": "zone_validation_not_supplied",
        "warning": (
            "Candidate pricing zone skipped: no zone-validation results were "
            "supplied, so the zone is diagnostic only and not used for pricing."
        ),
    }
```
**Required test updates (same PR):**
- `test_nearest_zip_uses_explicit_nearest_threshold_before_zone_fallback`: either supply `zone_validation_results=[{"zone_id":"ZONE_A","service_category":"painting","validation_status":"canonical_validated", ...}]` to keep testing the zone path, or change the expectation to the new fall-through level.
- `test_multi_resolution_geolocation.py` experimental-zone test: assert the zone is now **diagnostic only** (falls through to baseline) with a `ZONE_VALIDATION_NOT_SUPPLIED` warning, instead of being used.
- Add the matrix the brief lists: blocked-when-missing, blocked-when-experimental (exists), allowed-when-canonical, allowed-when-provisional+opt-in (exists).

**Why deferred:** this is the only change that flips a documented behavior and a
deliberate test assertion; doing it blind (no `pytest`) risks an inconsistent
contract. It is a ~6-line change plus test edits and directly serves the "no
silent experimental zone pricing" goal — recommended as the next step once you
can run the suite.

### Task 8 — extended support diagnostics + IQR outlier detection
`geographic_support.build_geographic_support_table` already emits support count,
median, mean, std, IQR, min/max, cost CV, recency days, and credibility reason.
**Not yet present:** `outlier_count` and `outlier_share` (IQR fence
`[Q1-1.5·IQR, Q3+1.5·IQR]`). Adding columns risks breaking any test that asserts
the exact column set of the support table, so it needs a check against
`test_geographic_support.py` / `test_support_diagnostics.py` first. The
prediction-interval feature already uses the existing IQR, so this is an
enhancement, not a blocker.

---

## Is the resolver MVP-grade, production-ready, or in between?

**Still an auditable MVP — closer to "hardened MVP," not production-ready.** The
resolver is now more honest about uncertainty (conservative intervals, use
tiers, structured warnings, version stamps, complete audit trace, explainable
credibility). But: candidate zones are still permissive-by-default until task 2
lands; intervals are empirical bands, not calibrated; geography has not beaten
the service-category baseline out-of-sample; and the reference geography is a
small seed crosswalk. Treat outputs as **directional estimates with explicit
uncertainty**, suitable for planning and review — not as production pricing.
