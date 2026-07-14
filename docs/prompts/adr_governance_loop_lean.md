# Claude Code Loop — ADR Governance Cleanup (Lean, Single-Decider)

**Execution status:** EXECUTED and locally merged on 2026-07-14 from base `3d76daa284853b29655760dc801b3b0c4a983f52` on branch `loop/adr-governance-2026-07-11`; merge commit `3c206be99a8f7da94b13bfcf4688e06783bc8065`. The terminal verification record is `docs/reports/adr_governance_cleanup_2026-07-11.md`.

**Repo:** `realbooks-regional-cost-model`
**Intended path:** `docs/prompts/adr_governance_loop.md` (supersedes the v2 draft)
**Mode:** Fully autonomous. Dedicated branch → self-correct → diff-fenced self-merge on a green suite → dated report.
**Source:** ADR governance review (2026-07-11) + its v2 corrections, minus the multi-party governance layer.
**Decider:** Raymond, sole. No named reviewers, no sign-off gates, no authority ADR. Names go on nothing.
**Author intent:** Apply the per-ADR dispositions and unstick stale statuses in one pass. The only things that survive from the heavier draft are the invariants that keep the *record and the numbers* honest — those matter more solo, not less, since there's no second reviewer to catch a number you talked yourself into.

---

## 0. Scope & meaning

Touches **governance docs, ADR status blocks, threshold references, and read-only report generators** — nothing else. No product/estimator work, no intake changes, **no code moved, deleted, or refactored**. The fence is enforced mechanically at merge, not just stated.

"No gates" = no pausing, no self-approval theatre. It does **not** license gaming acceptance criteria, backdating, collapsing distinct gates, or claiming evidence/promotion status you don't have.

**Dropped from the prior draft (deliberately):** the `Operator accepted` vs `Accepted` split, named-reviewer fields, ADR 0012 authority framework, the prepare-only carve-out, disclosure handoffs. One decider, so `Accepted — <date>` is the whole story.

---

## 1. Invariants (data-honesty, not people-governance)

1. **Anti-gaming, strengthen-only.** Never weaken a criterion, threshold, or test to turn something green. A criterion changes only when a finding forces it.
2. **Honest nulls.** Report null/underpowered/`NOT COMPUTABLE` plainly. Not-measurable ≠ not-there.
3. **Don't claim status you lack.** Keep *architecture accepted*, *implementation landed*, *evidence passed*, and *promoted to a target* separate (§ status block). "Accepted" never silently means "approved for training."
4. **Gate honesty.** Classify before canonicalizing; recompute read-only from committed/reproducible inputs; fabricate nothing.
5. **Don't reopen settled results:** 0010 accepted, 0011 accepted, refined taxonomy ratified (single-market Sarasota), history scrub Option 2, zones not promoted. **ADR 0006 stays Deferred.**
6. **Language discipline.** `bias_adjusted` as a semantic contract (not a word-ban); no zone promotion; no "validated pricing"; ban list stays enforcing.
7. **No backdating.** Decision date = 2026-07-11 unless an earlier date is evidenced; don't imply architecture became operative on the cleanup date if it already governed code.
8. **Scope fence, enforced at merge (§ Terminal).**

**Status block** (compact; on every touched ADR, 0001–0011):
```markdown
- **Status:** Accepted        # Proposed | Accepted | Deferred | Superseded | Rejected
- **Decision date:** 2026-07-11
- **Implementation:** implemented | partial | not implemented
- **Promotion:** promoted | not promoted | n/a
- **Evidence:** <one line: what is / isn't established>
```

---

## 2. Autonomy

Branch `loop/adr-governance-2026-07-11` off the verified canonical `main`. Per item: `PLAN → EDIT → CONSISTENCY-SCAN → TEST → (self-correct ≤3) → commit → next`. Fail-after-3 → quarantine, log `BLOCKED`, continue; dependents `SKIPPED`. One blocked ADR never halts the run.
Tokens: `GROUNDING_OK` · `GROUNDING_MISMATCH: <id>` · `ADR_DONE: <id>` · `BLOCKED/SKIPPED: <id>` · `GATE_RECOMPUTED: <block>` · `DIFF_FENCE_OK` / `DIFF_FENCE_VIOLATION: <path>` · `OPEN_ITEM: <note>` · `LOOP_COMPLETE`.

---

## Phase 0 — Grounding

`GROUNDING_OK` only if core holds.
- **G1 (core):** `docs/adr/` exists; 0001–0011 present; record each current status verbatim. *Absent → hard halt.*
- **G2 (settled facts):** 0010/0011 Accepted; taxonomy ratified single-market; history scrub Option 2; zones not promoted. Mismatch → don't overwrite; `BLOCKED` that item.
- **G3 (predicates):** `modeling/` still carries the blend (0001); two named zone vocabularies exist (0002); 0006 trigger text + support-gate text captured (for Phase B classification); 0007 "full credibility" phrasing present; 0009 uses `bias_adjusted`. Missing → `SKIPPED` that ADR.
- **G4 (citations):** find every reference to each ADR's status/decision text across docs, tests, generators, model card, current-state. Note generated vs hand-maintained; Phase A must update/regenerate all of them.
- **G5 (repo state):** clean working tree (or refuse to absorb unrelated changes); fetch both remotes; record `main` SHA; verify the branch bases on canonical `main`.
- **G6 (0011 scope):** the 0011 context motivated **478 rows**; execution backfilled **761 of 1,169**. Confirm 761 was a legitimate scope expansion and all fell within the approved mapping + confidence rules. If the record can't confirm it, log `OPEN_ITEM: 0011 478-vs-761 scope unreconciled` — don't paper over it. (This may surface a real issue in already-merged data; that's fine.)

Only G1 halts.

---

## Phase A — Apply dispositions (autonomous)

Apply each disposition **faithfully, not verbatim** — adapt to the ADR's existing structure/tense, preserve scope/caveats/evidence limits, insert nothing that contradicts the rest of the doc. Attach the status block. **Run the consistency scan (G4 surfaces) after every edit.** Status → `Accepted` (or as noted); 0006 → `Deferred`; 0010/0011 → no status change.

- **0001 — Option C:** keep `modeling/` noncanonical. Reopen retirement only when canonical replacements exist for the blend + grouped estimator, **no** production/demo caller imports `modeling/` directly, and demos migrated.
- **0002 — Option A:** keep both zone vocabularies separate; no vocabulary is canonical pricing truth. Record (don't implement) the naming rec: `assign_static_fallback_zone`, `assign_provisional_candidate_zone`.
- **0003 — Accepted (experimental, inactive for estimation):** no constructed zone enters the default resolver without a separate evidence-backed promotion. Dormancy: if the volume trigger isn't met within 12 months, archive the execution path unless still diagnostically useful.
- **0004 — scope schema + leakage-safe residualization canonical.** Distinguish: vendor identity as an **estimator feature** (banned here + estimator firewall); vendor→`purchase_channel` **historical ETL backfill** (governed by 0011); **physical-scope derivation** from descriptions (governed here, leakage-safe). Don't write "governed exclusively by 0011."
- **0005 — Accepted with source-specific limits:** Property Blueprint = scope-structure prior; House Remodel Cost = occasional capture; Cost To Renovate = captured dataset + state multipliers, **no live scraper**; all benchmark priors, never training truth or geo-support. Scraper cleanup is **docs-only**: mark the duplicate deprecated, open a tracked cleanup item, **move no code**.
- **0007 — highest provenance class**, not "full credibility"; promotion ≠ error-free. Separate the four confidences: source credibility, extraction, reconciliation, modeling weight. Record (don't implement) the quantity-as-required-intake recommendation.
- **0008 — role/provenance govern admissibility;** dollar-bearing external records aren't automatic labels. Add: every new source needs a catalog entry **before** ingestion code lands.
- **0009 — Accepted (eligibility infra, not promoted).** `bias_adjusted` as a **semantic contract**: permitted flag is exactly `bias_adjusted`; no payload exposes `debiased=True`; no doc claims complete bias removal — but "not fully debiased" stays legal. Adjust the guard test to the semantic form. Evidence line, e.g.: `correction not estimable — no matched permit↔receipt pairs`.
- **0010 — no status change.** Define whether `verification_status=pending` synthetic rows are eligible for resolver fallback when passed explicitly (the real data-quality question). Drop the stale "pending group review" language — no review is pending.
- **0011 — no change;** record the G6 reconciliation (or the `OPEN_ITEM`); forward provenance trigger stays monitored.

---

## Phase B — Gate: classify, then recompute (read-only)

**Classify first.** Are these the *same* decision?
- **0006 identifiability trigger** — qualified labor-intensive **real-transaction** rows across metros; whether scope×geography is *estimable*.
- **Multi-metro support gate** — benchmark **depth** (permits × months × scopes × metros); whether enough multi-metro *benchmark* data exists.

> Same → canonicalize to the stricter 0006 rule, recompute, report.
> **Different** → keep **both**, distinct names/definitions/verdicts; strip any language implying equivalence. A support gate **MET** and an identifiability trigger **still unidentifiable** (transactions ~99.3% single-metro) then coexist with no conflict and nothing "flips."

**Recompute read-only.** Existing read-only eval/report commands only; no change to estimator/adapters/filters/data/thresholds/training. Not reproducible → `NOT_COMPUTABLE`. Report as a record:
```text
GATE_RECOMPUTED: gate=<name> criterion=<exact predicate> snapshot=<date/hash>
metro_counts=<per-metro num/denom> command=<read-only cmd> verdict=<MET|NOT_MET|NOT_COMPUTABLE>
```
Preserve the prior threshold as a historical note (previous criterion; why differently scoped; new criterion; whether prior conclusions hold). 0006 stays Deferred.

---

## Out of scope

Product/estimator work; intake changes (incl. mandatory quantity); zone promotion; "validated pricing"; **moving/deleting/refactoring code**; finalizing 0006.

---

## Terminal — diff-fence + rollback + auto-merge

1. **Diff fence** — fail (`DIFF_FENCE_VIOLATION`, quarantine) if any changed path is outside:
   ```
   docs/adr/**  docs/prompts/**  docs/reports/**  docs/CURRENT_STATE.md
   docs/MODEL_CARD.md  <approved read-only generators>  <governance guard tests>
   ```
2. **Merge conditions:** full suite green; no `BLOCKED` item affecting status truth; all G4 citations regenerated; both remotes consistent; fence clean.
3. **Rollback:** tag pre-merge `main` SHA `pre-adr-governance-2026-07-11` for atomic revert.
4. Merge, supersede this prompt (mark executed, dated), `LOOP_COMPLETE`.

---

## Completion report — dated, immutable

Write `docs/reports/adr_governance_cleanup_2026-07-11.md` (don't overwrite the prior `COMPLETION_REPORT.md`; update a top-level pointer). Include: branch/base/merge SHA, rollback tag, suite count; per-ADR table (old→new status, status block, files changed, manual vs generated, DONE/BLOCKED/SKIPPED); before/after status prose; `GATE_RECOMPUTED` block(s) with classification result and historical note; any `OPEN_ITEM` (incl. 0011 scope); contradictions found; diff-fence result; invariant confirmation (no threshold shopped, no backdating, 0006 Deferred, `bias_adjusted` intact, no code moved).

---

## How to invoke

```
cd realbooks-regional-cost-model
claude
```
```
Execute docs/prompts/adr_governance_loop.md fully autonomously from Phase 0.
Halt only on GROUNDING_MISMATCH: G1. Apply the per-ADR dispositions faithfully
with the compact status block; mark Accepted/Deferred as noted; consistency-scan
after each edit. In Phase B, CLASSIFY the 0006 identifiability trigger vs the
multi-metro support gate first — canonicalize only if they're the same decision,
else keep both and let each verdict stand. Recompute read-only; NOT_COMPUTABLE
over fabrication. Reconcile the 0011 478-vs-761 scope or log it as an OPEN_ITEM.
At terminal, enforce the diff-path fence, tag the pre-merge SHA, self-merge on
green. Write the dated report; don't overwrite COMPLETION_REPORT.md.
```
