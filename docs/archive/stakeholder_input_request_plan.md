# Stakeholder Input Request Plan — RealBooks Regional Cost Model (2026-06-10)

Prepared for Ray's sync with Aaron and Michael. Companion to
`decision_register.md` (S/D/G entries), `remaining_work_plan.md`, and
`demo_briefing_for_ray.md`. Demo-safe framing applies throughout: the repo is an
**auditable MVP** producing **directional estimates** on **provisional
geography** with **engineering priors** — not a production system, and
geography is **not** validated as a pricing factor.

---

## Executive summary

The repo has a working, test-pinned Tier 2 foundation: K5 ingestion and
validation, a transparent grouped-median estimator, a canonical geographic
resolver with credibility weighting and fallback tracing, grouped/holdout
validation, a service-subcategory taxonomy, and optional job-scope schema
fields. The Streamlit demo runs K5-only with no synthetic data.

**Tier 1 (seed pricing) is the gap.** The blending math exists
(`modeling/credibility.py`: `blend_seed_and_live`, `blend_seed_external_live`,
`calculate_seed_external_prior`) and the schema layer reserves
`source_type="seed"` — but there is **no seed dataset, no seed pricing schema
with unit semantics, and no ingestion path**. Everything needed to close that
gap is information only stakeholders hold: the Sam Prim rehab calculator
spreadsheet, its pricing assumptions, and permission to normalize it.

Without those inputs, any seed-ingestion engineering would be built on guessed
semantics and likely reworked. The asks below are ordered to prevent exactly
that waste.

## Current blocker summary (top three)

1. **Sam Prim rehab calculator spreadsheet not in hand** (decision register
   G7; Aaron's kickoff action item). Blocks the entire Tier 1 ingestion path:
   schema design, category mapping, unit normalization, and the seed→live blend
   demo.
2. **Seed pricing semantics unknown.** Even with the file, Tier 1 cannot be
   built correctly without knowing: unit basis per line (per sqft / door /
   room / job), investor vs retail pricing, geographic assumption (St. Louis
   origin?), finish-level assumption, and price vintage. Wrong assumptions here
   silently corrupt the blend.
3. **Gatekeeper password / dev-account access not confirmed** (Aaron's kickoff
   action item). Blocks seeing the in-app rehab calculator (the Tier 1
   consumer), creating test properties, and specifying the Tier 2 live-export
   contract against reality instead of guesswork.

---

## Prioritized ask-list

Legend per ask: **Owner** (best guess) · **Priority** (Blocker / High /
Medium / Later) · **Sensitive?** (private data involved) · **Approval?**
(legal/business sign-off needed beyond the owner).

### A. Must-have before Tier 1 seed pricing can be completed

**A1 — The Sam Prim rehab calculator spreadsheet (the actual file).**
- **Owner:** Aaron (committed at 2026-05-27 kickoff); original author Sam Prim.
- **Why:** Tier 1 of the aligned three-tier model (decision register S5) has no
  data source. The blend functions exist but take a scalar `seed_cost` —
  there is nothing to feed them.
- **Unlocks:** seed pricing schema (`SeedPricingRecord` alongside
  `ExternalBenchmarkCostRecord`), normalized seed CSV, loader + validation,
  seed→live blend wired through `modeling/`, and a Tier 1 demo path.
- **Minimum format:** the `.xlsx` as used in the Real Books app, unmodified.
- **Ideal format:** `.xlsx` plus a sheet-by-sheet note of which tabs/columns
  are authoritative vs derived.
- **Priority:** Blocker. **Sensitive?** Possibly (Sam Prim's IP). **Approval?**
  Likely — see A4.

**A2 — Seed pricing provenance and assumptions (one short Q&A, can be verbal).**
- **Owner:** Aaron, escalating to Sam Prim for anything Aaron can't answer.
- **Why:** the blend treats seed as a prior; a prior with unknown geography,
  vintage, and pricing basis cannot be weighted honestly. Specifically needed:
  (a) investor vs retail vs blended pricing; (b) geographic assumption (St.
  Louis? national average?); (c) finish-level assumption (maps to our
  `finish_level`: basic/standard/premium); (d) source and last-updated date of
  each price; (e) whether prices include labor + materials or are split.
- **Unlocks:** correct seed weighting and an honest `source_mix` in
  `PredictionResult`; prevents presenting St.-Louis-retail numbers as
  Sarasota-investor priors.
- **Minimum format:** answers captured in meeting notes.
- **Ideal format:** a column- or category-level annotation sheet.
- **Priority:** Blocker. **Sensitive?** No. **Approval?** No.

**A3 — Unit basis per seed category.**
- **Owner:** Aaron / Sam Prim.
- **Why:** the kickoff described per-sqft and per-door metrics; the schema's
  `scope_unit` controlled vocabulary (`each`, `sqft`, `linear_ft`, `hour`,
  `room`, `unit`, `job`, `day`) must map 1:1 to each seed line or
  unit-normalized pricing is impossible.
- **Unlocks:** unit-normalized Tier 1 estimates; later $/sqft comparisons
  against K5 once job-scope fields are populated.
- **Minimum format:** unit named per category (verbal acceptable if recorded).
- **Ideal format:** explicit `unit` column in the spreadsheet or annotation.
- **Priority:** Blocker. **Sensitive?** No. **Approval?** No.

**A4 — Written permission decisions for the spreadsheet.**
- **Owner:** Aaron (business), possibly Sam Prim (IP/licensing).
- **Why:** determines where engineering can go. Three separate decisions:
  (1) may the raw spreadsheet be committed to the repo, or must it stay in
  gitignored `data/raw/` like the K5 file; (2) may a small **sanitized**
  fixture (a few rows, perturbed prices) live in the repo for deterministic
  tests; (3) may Ray transform the spreadsheet into normalized seed CSV
  templates as a derived artifact.
- **Unlocks:** testable, CI-safe Tier 1 ingestion (mirrors the K5 pattern:
  private raw data, public code + tests).
- **Minimum format:** yes/no on each of the three, in Slack/email.
- **Ideal format:** a line added to the decision register.
- **Priority:** Blocker (for repo work; analysis can start locally without it).
  **Sensitive?** Yes. **Approval?** Yes — business/IP call.

**A5 — Authority for the seed-category ↔ service-taxonomy mapping.**
- **Owner:** Aaron (domain), Michael (review), per the S3 proposal protocol.
- **Why:** seed categories (kitchen, bathroom, basement, painting, mechanical)
  will not match K5 service categories or the new subcategory taxonomy 1:1.
  Someone with rehab domain knowledge must confirm the crosswalk, or Tier 1 and
  Tier 2 estimates will blend across mismatched concepts.
- **Unlocks:** a reviewed `seed_category → service_category/subcategory`
  crosswalk table; keeps the taxonomy additive and non-canonical.
- **Minimum format:** 30-minute review of a draft crosswalk Ray prepares.
- **Ideal format:** same, with sign-off recorded in the decision register.
- **Priority:** High (needed before the blend demo, after A1). **Sensitive?**
  No. **Approval?** Team review per S3.

### B. Needed to improve K5 MVP accuracy

**B1 — Job-scope enrichment for a sample of high-value K5 transactions.**
- **Owner:** Aaron (his transactions; he can read his own invoices).
- **Why:** `repairs_maintenance` (n=533, CV≈2.3) and `contractor_labor`
  (n=165, IQR≈$1.6k) are internally heterogeneous; the working hypothesis is
  that job scope explains more variance than geography. The optional job-scope
  fields exist in the schema but no rows populate them.
- **Unlocks:** subcategory-median and unit-normalized baselines in grouped
  validation; honest outlier explanations; the precondition for re-testing
  whether geography adds value over a sharper baseline.
- **Minimum format:** for the ~50 largest transactions: `scope_unit`,
  `scope_quantity`, `finish_level`, `repair_or_replace` filled into a CSV Ray
  provides (columns already defined in `docs/methodology/job_scope_fields.md`).
- **Ideal format:** same fields plus `labor_cost`/`material_cost` split for the
  top 100–200 rows.
- **Priority:** High. **Sensitive?** Yes (Aaron's financial records — keep in
  gitignored `data/`). **Approval?** No (Aaron's own data).

**B2 — Upstream curation log: 1,400-row raw CSV → 1,169-row K5 workbook.**
- **Owner:** whoever curated the workbook — Aaron or Michael (unknown).
- **Why:** `k5_historical_transactions_ingestion.md` documents the lineage gap
  explicitly (decision register G3). Without it, the MVP's audit story has a
  hole at its very first step.
- **Unlocks:** reproducible end-to-end lineage; defensible answer to "where did
  231 rows go?" in any stakeholder or diligence review.
- **Minimum format:** a short written description of the curation rules
  (dedupes, exclusions, merges).
- **Ideal format:** the intermediate file or script, committed as a lineage
  note.
- **Priority:** Medium. **Sensitive?** Mildly. **Approval?** No.

**B3 — Confirmation of authoritative K5 workbook columns.**
- **Owner:** Aaron.
- **Why:** ingestion validates what it receives, but only Aaron knows which
  columns were hand-maintained vs auto-filled during curation (e.g., are the
  ZIPs transaction locations or property mailing addresses?).
- **Unlocks:** correct geographic attribution — directly affects every
  ZIP-level support count and the candidate-zone evaluations.
- **Minimum format:** verbal confirmation per column, recorded.
- **Ideal format:** notes added to the workbook's `data_dictionary` sheet.
- **Priority:** High (cheap to ask, large downside if wrong). **Sensitive?**
  No. **Approval?** No.

### C. Needed for live transaction / Tier 2 readiness

**C1 — Live transaction export specification from the Real Books app.**
- **Owner:** Michael (assumed app-side owner; confirm).
- **Why:** Tier 2 ingestion should be designed against the real export shape,
  not guessed. `CanonicalTransaction` defines what the model needs
  (amount, category, zip, date, property/investor IDs, optional job-scope).
- **Unlocks:** a Tier 2 ingestion adapter with validation, designed once;
  the seed→live weighting transition (the kickoff's core technical question)
  becomes testable on real field names.
- **Minimum format:** field list + types + one anonymized sample row.
- **Ideal format:** a sample export file (CSV/JSON) from the dev account plus
  expected delivery cadence (API, export, webhook?).
- **Priority:** High. **Sensitive?** Yes if real user data — an anonymized or
  dev-account sample avoids this. **Approval?** Yes for any real-user data.

**C2 — Any 2024–2025 K5 transactions, same workbook schema.**
- **Owner:** Aaron.
- **Why:** the dataset is 2023-only. Newer rows enable genuine
  `time_held_out` validation ("predict next quarter"), strengthen
  underrepresented ZIPs, and are the stated re-run trigger for the
  experimental Candidate C zone study (which stays non-canonical regardless).
- **Unlocks:** time-based validation, support-gap closure, and the
  evidence-gathering ADR 0002 requires before any zone decision.
- **Minimum format:** same columns as the K5 workbook, any volume.
- **Ideal format:** same, with job-scope fields populated going forward.
- **Priority:** Medium. **Sensitive?** Yes (gitignored `data/` only).
  **Approval?** No (Aaron's own data).

**C3 — Decision on Expensify receipt access for OCR lineage (G3/G5).**
- **Owner:** Aaron (account owner).
- **Why:** the `receipt_ocr` source type is reserved in the schema but unused.
  Receipts carry SKU/store/unit-price detail that no transaction export has —
  the long-term basis for the kickoff's crowdsourced shopping-list idea.
- **Unlocks:** (later) SKU-level material pricing; not needed for the current
  MVP.
- **Minimum format:** a yes/no/not-yet decision — explicitly fine to defer.
- **Ideal format:** if yes: a 10-receipt sample PDF to scope OCR effort.
- **Priority:** Later. **Sensitive?** Yes (vendor/financial detail).
  **Approval?** Yes — Aaron's explicit authorization before any receipt
  leaves Expensify.

### D. Needed later for personalization / Tier 3

**D1 — Confirmation that live data will carry stable investor/account IDs.**
- **Owner:** Michael (app data model).
- **Why:** `investor_id` is reserved in the canonical schema; Tier 3 is
  impossible without a stable key per investor. Cheap to confirm now, expensive
  to retrofit.
- **Unlocks:** the schema contract Tier 3 will build on; nothing is built yet
  (the `personalization/` package is intentionally empty).
- **Minimum format:** verbal yes/no. **Ideal:** field name + uniqueness rules.
- **Priority:** Later (one question, ask opportunistically). **Sensitive?** No.
  **Approval?** No.

**D2 — Product definition session for personalization signals.**
- **Owner:** Aaron (vision), with Michael/Olga.
- **Why:** the kickoff sketched finish-preference personalization and
  overspend tooltips ("30% more on flooring than regional peers"). These need a
  product definition before any design doc.
- **Unlocks:** a Tier 3 design doc; the overspend-recommendation concept
  depends on Tiers 1–2 being credible first.
- **Minimum format:** 30 minutes at a future weekly sync. **Priority:** Later.
  **Sensitive?** No. **Approval?** No.

### E. Access / process items

**E1 — Gatekeeper password + developer account for the Real Books app.**
- **Owner:** Aaron (kickoff action item, 2026-05-27 — confirm whether sent).
- **Why:** Ray needs to see the in-app rehab calculator (the Tier 1 consumer),
  create test properties, and observe what live transactions actually look
  like.
- **Unlocks:** A1/A5 context, C1 verification, and demo realism.
- **Minimum format:** credentials via the team's approved secret channel —
  not Slack plain text, and never committed to the repo.
- **Priority:** Blocker-adjacent (blocks C1 and contextual work). **Sensitive?**
  Yes (credentials). **Approval?** No — already committed at kickoff.

**E2 — Scheduling sign-off review for ADR 0001 / ADR 0002 and register items D1–D6.**
- **Owner:** Aaron, Michael, Olga jointly (per S3 proposal protocol).
- **Why:** both ADRs are "Proposed (awaiting team sign-off)." The recommended
  options preserve current behavior, so this is a confirm-or-redirect meeting,
  not a build request.
- **Unlocks:** closes open architectural questions; D1's outcome decides the
  canonical home for the Tier 1 blend — sequencing it with A1 avoids building
  seed ingestion against a package that's later retired.
- **Minimum format:** 30 minutes on an upcoming sync agenda.
- **Priority:** High. **Sensitive?** No. **Approval?** This *is* the approval.

**E3 — Confirm the review path for the seed-ingestion proposal.**
- **Owner:** Aaron.
- **Why:** S3 requires a formal proposal before new strategic directions. Tier
  1 ingestion is aligned direction (S5), but the design (schema, crosswalk,
  blend wiring) should get a lightweight written proposal — confirm that a doc
  + sync walkthrough satisfies the protocol.
- **Priority:** Medium. **Sensitive?** No. **Approval?** Process question.

### F. Nice-to-have, not blocking

**F1 — Approval to extend the manual public-cost-guide benchmark CSV.**
- **Owner:** Aaron (approach already established).
- **Why:** `data/reference/angies_list_manual_benchmarks.csv` holds a handful
  of manually collected, public, national cost-guide ranges. A few more
  categories would widen upper-bound sanity coverage. **Upper-bound context
  only — never pricing truth, and no scraping or authenticated access without
  explicit approval.**
- **Minimum format:** verbal OK to continue manual collection from public
  pages. **Priority:** Later. **Sensitive?** No. **Approval?** Stay within the
  already-approved manual/public method.
**F2 — A Sarasota ZIP geo-reference with coordinates (or approval to adopt a public one).**
- **Owner:** unknown — Michael may know of an internal source; otherwise a
  public dataset choice needs a quick OK (open-source-first per S4).
- **Why:** the demo app runs the grouped-median estimator (register D3); the
  canonical resolver needs ZIP coordinates to enable its nearest-ZIP tier in
  the UI (`remaining_work_plan.md` item 8).
- **Priority:** Later. **Sensitive?** No. **Approval?** Only the dataset
  choice.
**F3 — A contact path to Sam Prim for category-semantics questions.**
- **Owner:** Aaron. **Why:** A2/A3 answers may exceed what Aaron knows about
  the spreadsheet's internals. **Priority:** Later. **Sensitive?** No.

---

## Seed spreadsheet ask — full detail (the G7 unblock)

What Ray needs, in order of necessity:

| # | Item | Necessity |
|---|------|-----------|
| 1 | The actual `.xlsx` file, unmodified | Required |
| 2 | Which sheets/columns are authoritative vs derived/display | Required |
| 3 | Unit basis per category (per sqft / door / room / linear ft / job / item) | Required |
| 4 | Investor vs retail vs blended pricing basis | Required |
| 5 | Geography assumption (St. Louis market? national?) | Required |
| 6 | Price vintage: source and last-updated date | Required |
| 7 | Finish/quality-level assumption per price (basic/standard/premium) | Required |
| 8 | Labor/materials: included together or split | Required |
| 9 | Formula definitions (how line items roll up to totals) | Strongly wanted |
| 10 | Full category/item list with descriptions | Strongly wanted (extractable from #1 if absent) |
| 11 | Data dictionary per sheet | Wanted (Ray can draft from #1 + #2 for confirmation) |
| 12 | Permission: commit raw file vs keep gitignored | Required before repo work |
| 13 | Permission: sanitized few-row fixture in repo for tests | Required before repo work |
| 14 | Permission: transform into normalized seed CSV templates | Required before repo work |
| 15 | Gatekeeper password / dev account (see E1) | Required for in-app context |

Items 3–8 are not pedantry: the existing blend (`blend_seed_external_live`)
weights the seed prior against live K5 evidence. If the seed turns out to be,
e.g., 2022 St.-Louis retail pricing at standard finish, it must enter the blend
labeled as exactly that — otherwise the model silently launders a stale
out-of-market retail number into a "Sarasota investor estimate."

## Privacy / legal notes

- **Sam Prim spreadsheet:** third-party IP shared for company use. Default
  stance until A4 is answered: treat like K5 data — gitignored `data/raw/`,
  derived sanitized artifacts only, nothing in git history that can't be
  un-committed.
- **K5 and any new transaction data:** Aaron's private financial records; stays
  in gitignored `data/`; only Aaron's own data appears on screen in demos
  (existing risk-register rule).
- **Credentials (E1):** approved secret channel only; never in repo or plain
  Slack.
- **Expensify receipts:** explicit authorization required before export; defer
  by default.
- **Angi/HomeAdvisor-style data:** manual collection from public pages only,
  used strictly as upper-bound sanity context (S6). No scraping and no
  authenticated/private data without explicit written approval.
- **Live app data (C1):** prefer dev-account or anonymized samples; real user
  data needs a business decision first.

## Questions for the next sync (verbal, in priority order)

1. "Can you send the Sam Prim rehab calculator spreadsheet this week, or tell
   me who owns the latest copy?"
2. "Are its prices investor pricing, retail pricing, or blended — and are they
   St. Louis-based, national, or something else?"
3. "What's the unit basis per category — per square foot, per door, per room,
   per item, or per job?"
4. "When were those prices last updated, and do they include labor and
   materials together?"
5. "Can I keep the raw file private in `data/raw/` and commit a small
   sanitized version for tests — and am I OK to transform it into a normalized
   seed-pricing CSV template?"
6. "Did the gatekeeper password and dev account get sent? I don't have them
   yet." *(skip if received)*
7. "Which K5 workbook columns should I treat as authoritative — and are the
   ZIPs job-site locations or property addresses?"
8. "Who curated the 1,400-row raw CSV down to the 1,169-row workbook, and can
   they give me the rules so lineage is reproducible?"
9. "For the ~50 largest 2023 transactions, could you fill in four scope fields
   (unit, quantity, finish level, repair-vs-replace) in a CSV I'll prepare?"
10. "Michael — what does a live transaction export from the app look like
    today, and does it carry a stable investor/account ID?"
11. "Can we put 30 minutes on an upcoming sync to sign off the two ADRs? Both
    recommendations keep current behavior, so it's confirm-or-redirect."

## Draft message to Aaron and Michael

> **Subject: Three inputs to unblock Tier 1 seed pricing**
>
> Aaron, Michael — quick status and three asks so I don't build the next phase
> on guesses.
>
> Where things stand: the K5 MVP is solid as an auditable, directional
> estimator — real transactions only, grouped validation, explicit fallbacks
> and confidence labels, provisional geography. The missing tier from our
> May 27 alignment is Tier 1 (seed pricing). The blending code already exists;
> it's the seed data and its semantics I don't have.
>
> **1. The Sam Prim rehab calculator spreadsheet** (Aaron — from the kickoff
> list). With it, a few quick answers: investor or retail pricing? what
> geography and date do the prices assume? and what's the unit basis per
> category (sqft / door / room / job)? Those determine how the seed gets
> weighted against live data, so I'd rather ask than assume.
>
> **2. Permission boundaries for that file:** I'd keep the raw spreadsheet
> private (gitignored, same as the K5 data) and commit only a small sanitized
> sample for tests plus a normalized template — OK?
>
> **3. Gatekeeper password / dev account** (Aaron — also from the kickoff
> list) so I can see the in-app calculator and, Michael, follow up with you on
> what a live transaction export looks like for Tier 2 planning.
>
> Smaller items I'll bring to the next sync: confirming which K5 columns are
> authoritative, a 30-minute ADR sign-off (both recommendations preserve
> current behavior), and a short scope-enrichment ask for the largest 2023
> transactions. None of these block item 1.
>
> If the spreadsheet lands this week, I can have a reviewed seed-ingestion
> proposal ready for the following sync per our review protocol.

## Recommended next repo action once files are received

In order, once A1–A4 are in hand:

1. **Inspect + document:** read the workbook, draft a per-sheet data
   dictionary, and circulate it for Aaron/Sam Prim confirmation (closes A2/A3
   in writing).
2. **Draft the crosswalk:** seed categories → service taxonomy
   (subcategory layer stays additive/non-canonical); review with Aaron per A5.
3. **Write the seed-ingestion proposal** (per S3): a `SeedPricingRecord`
   schema (category, unit basis, price, finish level, geography assumption,
   vintage, source), a normalized seed CSV under gitignored or committed path
   per A4, a loader + validators mirroring the K5 ingestion pattern, and
   sanitized test fixtures.
4. **Sequence with register D1:** wire the seed prior into the existing
   `modeling/` blend only after the ADR 0001 disposition is confirmed, so
   Tier 1 isn't built into a package slated for retirement.
5. **Demo additively:** a clearly labeled, non-canonical seed-blend view in
   the demo app — the canonical K5 resolver path stays untouched until the
   blend earns promotion through the same evidence standards as everything
   else (holdout improvement, sign-off, test rewrite in the same PR).
