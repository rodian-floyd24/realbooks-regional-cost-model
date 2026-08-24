# Seed → Live Blending (Tier 1 → Tier 2)

_Status: design note. The blend functions exist and are tested; **no canonical
path consumes seed records yet**. The K5 grouped-median estimator, the
canonical resolver, its fallback order, and the demo app are unchanged._

## The three-tier model (kickoff alignment, 2026-05-27)

1. **Tier 1 — seed pricing**: BRRRS-workbook rules of thumb
   (investor-delivery, STL/Midwest basis, CPI-uplifted, $50 round-up). A
   prior, not data.
2. **Tier 2 — live transactions**: K5 2023 today; Real Books app exports
   later. The only source of observed local truth.
3. **Tier 3 — personalization**: a governed same-account research design is
   implemented, but it is disabled by default, has zero qualifying real
   support, applies factor 1.0, and is not production personalization.

## Where the blend math already lives

`modeling/credibility.py` (legacy/seed-blend layer, kept per register D1 /
ADR 0001):

- `blend_seed_and_live(seed_cost, live_cost, live_sample_size, k)` —
  credibility-weighted blend, `w = n / (n + k)`. With zero live observations
  the seed prior is returned untouched; as local support grows, live evidence
  dominates.
- `calculate_seed_external_prior(...)` / `blend_seed_external_live(...)` —
  optionally tempers the seed prior with an external benchmark before
  blending with live data.

The new `seed/` package supplies what was missing: validated
`SeedPricingRecord` inputs with provenance, assumptions, CPI metadata, and a
controlled unit basis — so `seed_cost` stops being an unlabeled scalar.

## Weighting principles (the kickoff's core technical question)

When does live data outweigh seed? The same engineering prior used everywhere
else in the repo applies: `w = n / (n + k)` with **k = 25 as an engineering
prior, not a learned parameter** (see `docs/methodology/CREDIBILITY.md`,
`docs/archive/support_sensitivity_analysis.md`).

- `n = 0` → estimate equals the (CPI-adjusted) seed prior, labeled as such.
- `n = k` → 50/50 blend.
- `n >> k` → live evidence dominates; the seed prior fades to a sanity anchor.

Rules that keep the blend honest:

- **Seed never counts as support.** `support_count`, credibility labels, and
  fallback decisions are computed from live observations only. A seed-anchored
  estimate must surface as low/no-support, with the seed share visible in
  `source_mix`.
- **Unit compatibility is a precondition.** A seed price blends only with live
  evidence in the same category mapping (reviewed crosswalk) and a compatible
  unit basis. No reviewed crosswalk row → no blend.
- **Assumption mismatch is disclosed, not hidden.** Seed estimates shown
  anywhere must carry the STL/Midwest + vintage + CPI caveats (warnings field),
  exactly as the resolver discloses fallbacks today.

## What "eventually blending with live K5 data" requires (not done here)

1. Crosswalk sign-off (seed categories → service taxonomy) — review_required
   rows resolved by Aaron/Michael.
2. Register D1 / ADR 0001 disposition, so the blend has a confirmed canonical
   home before any wiring.
3. A proposal per the S3 review protocol before the blend touches any
   canonical output, including holdout evidence that a seed-anchored fallback
   beats the current category-baseline fallback for sparse cells.
4. Only then: an explicitly labeled, optional seed-prior view (demo or
   resolver), additive and reversible.

## Anti-goals

- Seed records will not be appended to transaction datasets.
- Seed records will not inflate support counts or credibility labels.
- Seed records will not be geographically assigned (no ZIP/zone/county).
- Angi-style benchmarks will not overwrite seed or live values; they remain
  upper-bound / state-variance context only.
- No resolver fallback reordering and no zone/Candidate-C promotion ride along
  with seed work.
