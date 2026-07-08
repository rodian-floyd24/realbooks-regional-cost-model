# Preflight Delta — Promotion & Provenance Loop

Run started 2026-07-08 on branch `feat/promotion-provenance-loop`, base
`main@56d9303` (CI green on both remotes). Spec:
`docs/prompts/promotion_and_provenance_loop.md`. This file records every
place where the spec's remembered repo state, or the operator's launch
instructions, diverge from current truth. Nothing below was silently
adapted.

## 1. Spec identity

- The launch instruction referenced `docs/prompts/baseline_promotion_loop.md`.
  That file does not exist; the only loop spec present is
  `promotion_and_provenance_loop.md`, whose content matches the instruction's
  description (staged, self-correcting, vendor-backfill human gate). Treated
  as the authoritative spec. The spec file was untracked at run start; it is
  committed on this branch.
- The instruction says "Stage 0 … Stage 4"; the spec has a pre-phase
  **Grounding requirement** plus **Phases 1–7**. Mapping used: Stage 0 =
  Grounding, Stage N = Phase N.

## 2. Operator overrides (stricter than the spec; applied)

The spec's Phase 4 asks the agent to author `docs/adr/0004-vendor-class-
backfill.md` in `proposed` status, implement a flag-off backfill ETL, and
emit a decision packet. The launch instruction **forbids** authoring or
accepting ADR 0004 and forbids setting `enable_vendor_class_backfill`.
Phase 4 is therefore executed as: verify the backfill path is a structural
no-op (nothing writes `vendor_class_backfill`), add the estimator vendor-
firewall guardrail test, and record **`GATE_CLOSED`** (a token added by the
operator instruction; recorded alongside the spec's
`BACKFILL_GATED_PENDING_ADR`). The terminal-artifact requirement "ADR 0004
in one of {approved, rejected, proposed-pending}" is overridden to
"no ADR authored; human decision pending; gate closed".

## 3. ADR numbering drift (spec is stale here)

`docs/adr/0004-job-scope-residualization.md` already exists — ADR 0004 is
job-scope residualization, not vendor-class backfill. (Its text does contain
the vendor-identity sign-off gate the codebase cites.) Any future
vendor-class-backfill ADR would be **ADR 0011**. No such ADR is authored in
this run per §2.

## 4. Phase 1 partially satisfied before run start

CI (`.github/workflows/ci.yml`: install, compileall, pytest) was re-added
and pushed to both `RealBooks-Inc` and the fork at `main@56d9303`, with
green runs on both, before this loop started. Phase 1's remaining
obligation is the falsifiability check: each named guardrail must FAIL
under a deliberate violation.

## 5. The six loop invariants (as enforced every stage)

The instruction says "six loop invariants"; the spec lists four bullets
plus two contract-level rules. Enumeration used for enforcement:

1. Signal priority scope → property context → geography; geography never
   promoted until ≥2 metros × ≥100 real observed rows (synthetic/seed
   excluded).
2. No reconstruction of the ~119.5k ZIP-Cartesian expansion; no ZIP-level
   evidence claims from it. (Guardrail text confirmed intact in
   `data/reference/README.md`.)
3. Validation stack unchanged: Pydantic v2 at record boundaries → Pandera
   at frame level → pytest for cross-frame checks. New fields extend, never
   bypass.
4. `sourced-and-wired ≠ informative`: wiring a field is not evidence; only
   the protocol promotes.
5. Honest-null: any phase that cannot meet support emits its underpowered
   token plus the trigger that would clear it; fabricated passes are
   forbidden.
6. Human-gate inviolability: the agent never converts a pending human gate
   into an approval on its own authority.

## 6. Self-correction contract (from the launch instruction)

At most 3 diagnose→patch cycles per stage; then emit a structured BLOCKED
into `outputs/loop_status/promotion_provenance.json` and stop that stage.
Never relax an invariant to go green; never edit a test to hide a real
failure.

## 7. Current-truth confirmations (grounding commands, run at start)

- Working tree clean except the untracked spec file.
- Canonical entry point confirmed:
  `pricing/geographic_pricing_resolution.py::resolve_price_for_location`
  (fallback: real geo support → real category baseline → labeled synthetic
  scenario prior).
- `outputs/canonical_expenses/` present (transactions, receipt_lines,
  reconciliation_report, external_benchmarks).
- `refined_service_category` protocol pass is current as of 2026-07-08
  (`reports/repairs_maintenance_split_summary.md`) but is re-run in
  Phase 2 per the spec — the remembered pass is not trusted.
