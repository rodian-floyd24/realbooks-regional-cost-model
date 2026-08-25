# ADR 0023: governed calculator project workflow

- Status: Accepted
- Date: 2026-08-24

## Decision

The unified calculator defaults to one UI-neutral multi-scope `Project`
workflow. `Quick estimator` remains a thin single-scope view over the same
serving adapter. Governed recommendation remains the default; research output
requires an affirmative mode switch.

Project discovery is organized around homeowner intent, not costbook
structure. The primary selector offers small, ordered baskets for actual
projects such as kitchen and bathroom remodels, paint, flooring, roofing,
systems, windows and doors, exterior work, cleanout, and whole-home rehab.
Nothing is preselected. Users choose all applicable scopes and enter a quantity
for each before adding them. Known alternative or all-in/component pairs are
blocked to reduce likely double counting. The complete technical costbook is a
collapsed, explicitly enabled advanced path and remains searchable when the
curated baskets do not cover the work.

The project basket stores stable controlled IDs in insertion order. Display
labels come from the accepted presentation taxonomy and cannot change pricing
semantics. Model amounts are immutable. User overrides require a rationale and
are stored, displayed, totalled, and fingerprinted separately from model
amounts and deltas.

Every output-affecting input binds a UI-state signature. A mismatch hides the
old table, totals, immutable note, and downloads until recalculation. Notes,
CSV, wrapped/paginated PDF, and the table are deterministic views of the same
exact calculated response bytes. Every rendered total, evidence count, and
component field is fingerprint-bound and post-calculation mutation fails
closed. If any line abstains, the model project total is absent; an
export cannot turn abstention into zero or a prior.

Evidence fields distinguish raw records from selected-cell independent evidence
families, contributing sources, and independent property/project support when
available. Missing evaluated
intervals say exactly `Predictive interval unavailable`. Descriptive ranges
remain unavailable unless compatible source-specific bounds exist. Research
components are `Candidate allocation`; arithmetic remainder is `Derived
residual / unallocated` and is not accuracy evidence.

The calculator resolves ZIP through the accepted weighted identity contract.
The release pins the exact identity contract and crosswalk path/hash/version;
startup rejects a missing, malformed, or independently replaced pair without
disclosing a filesystem path.
Known ZIP/state conflicts block, ambiguity and vintage remain visible, and ZIP
stays text. Identity itself has no price effect in this stage.

## Safety boundary

Public/default mode has copy/download output only and no write-capable adapter.
No model, evaluation, factor, release, promotion, production database, or
external artifact is mutated by calculation or export.

## Responsive acceptance evidence

The hash-bound browser smoke record at
`reports/calculator_responsive_smoke.v1.json` exercises a calculated project
with a line override and all three exports at 390x844, plus a 640 CSS-pixel
viewport representing the effective layout width of a 1280-pixel desktop at
200% zoom. It records page-level overflow, stacked location/basket/override/
export controls, visible text reflow, accessible names, and keyboard-reachable
line-specific actions. The calculator test suite rejects the record whenever
the app bytes change, so responsive evidence cannot silently outlive the UI it
describes.
