# RealBooks sequential Codex handoff prompts

Prepared 2026-08-23 for the repository `realbooks-regional-cost-model`.

This pack turns the remaining audit work into one-stage-at-a-time prompts that can be pasted into Codex after Prompt 1 is corrected and independently accepted. It preserves Prompt 1's corrected serving contract: governed mode fails closed without a reviewer-approved, versioned, hash-bound production-promotion record; research results use evidence-appropriate trust labels; rejected components never participate in governed totals; and public lineage is restricted to an explicit privacy-safe allowlist.

## Correct execution order

| Sequence | Original prompt | Outcome | May begin only after |
|---:|---:|---|---|
| 1 | 1 | Serving policy and trust labels | Current correction passes independent review |
| 2 | 7 | Operator handoff, release reproducibility, CI, and bundle path | Prompt 1 checkpoint is committed locally |
| 3 | 3 | Auditable time and market normalization v2 | Prompt 7 checkpoint is committed locally |
| 4 | 5 | Governed scope-mapping review and extensible taxonomy | Prompt 3 checkpoint is committed locally |
| 5 | 4 | Operational estimates-to-outcomes feedback lifecycle | Prompt 5 checkpoint is committed locally |
| 6 | 2 | Calculator project workflow, evidence, ranges, and notes | Prompt 4 checkpoint is committed locally |
| 7 | 6 | Geography identity and market-effect challenger | Prompt 2 checkpoint is committed locally |
| 8 | 8 | Governed personalization research design | Prompt 6 checkpoint is committed locally |

Do not run stages in parallel. Prompt 7 is intentionally next because the later modeling and product work should build on a reproducible release, current documentation, known artifact provenance, and a working operator path.

## Evidence and design anchors

These prompts use primary sources for the pricing and execution rules:

- OpenAI recommends giving Codex a clear goal, relevant context, constraints, and a concrete definition of done, then using plans, tests, and review for complex work: [Codex best practices](https://learn.chatgpt.com/guides/best-practices).
- Worktrees isolate independent Codex tasks. This pack instead uses sequential checkpoint commits because the stages deliberately depend on one another; an independent worktree remains useful for read-only review: [Git worktrees](https://learn.chatgpt.com/docs/environments/git-worktrees).
- Incremental checkpoints, the smallest useful validation command, and diff review reduce migration risk: [Using Codex for code migrations](https://learn.chatgpt.com/use-cases/code-migrations).
- BLS Inputs to Industry series measure industry input costs excluding labor and are more compatible with construction nonlabor normalization than a consumer all-items index: [BLS Inputs to Industry](https://www.bls.gov/respondents/ppi/bls-satellite-input-to-industry-series.htm).
- BLS explains index-ratio price adjustment and the need to define the series, base/reference period, and revision policy: [BLS price-adjustment guide](https://www.bls.gov/ppi/publications/price-adjustment-guide-for-contracting-parties.htm).
- QCEW supplies industry employment and wage data at county, MSA, state, and national levels and is a candidate labor-market input; it is not itself final-paid rehab truth: [BLS QCEW](https://www.bls.gov/cew/).
- OEWS estimates are pooled across three years, so they should not be treated as a clean year-over-year construction inflation series: [BLS OEWS FAQ](https://www.bls.gov/oes/oes_ques.htm).
- HUD-USPS crosswalks are quarterly and preserve allocation ratios because ZIP Codes can cross counties, CBSAs, and states: [HUD-USPS ZIP crosswalk](https://www.huduser.gov/portal/datasets/usps_crosswalk.html).
- GAO's cost-estimating guidance calls for documented normalization of inflation, quantity, learning, and accounting differences and for an auditable estimate: [GAO Cost Estimating and Assessment Guide](https://www.gao.gov/assets/gao-14-333.pdf).

External series are candidate inputs, not ground truth. Promotion still requires repository-defined, held-out evidence and an explicit human decision.

## Stage-control protocol

Use this protocol after each implementation prompt.

1. Keep the implementation diff uncommitted. Do not push, deploy, publish a bundle, write to a production database, or open a pull request.
2. Run the stage's focused tests first. Run broader tests only after focused failures are understood. Separate newly introduced failures from documented pre-existing or prerequisite-blocked checks.
3. Start an independent Codex review of the uncommitted diff. The review prompt is provided immediately after each implementation prompt.
4. If the verdict is not `READY FOR CHECKPOINT`, paste the review findings into the implementation chat with the correction message below. Fix all P0/P1/P2 correctness, governance, privacy, and test findings; then repeat the independent review.
5. Only after an independent `READY FOR CHECKPOINT` verdict, use the checkpoint-commit prompt. Record the resulting commit SHA in the next stage's handoff.
6. Start the next implementation in a fresh Codex chat from that checkpoint. Confirm the branch, HEAD, applicable `AGENTS.md`, and working-tree state before editing.

### Generic correction message

```text
The independent review did not approve this stage. Address every finding below within the current stage's scope, including all P0, P1, and P2 correctness, governance, privacy, reproducibility, and test issues. Do not dismiss a finding merely because a focused test passes; reproduce it or provide file-and-line evidence that it is inapplicable.

Preserve unrelated user changes and untracked files. Do not broaden scope into a later prompt. Re-run the smallest relevant regression tests first, then the stage matrix and practical full suite. Keep missing authorized artifacts or promotion evidence as explicit blocked/not-ready states; do not weaken a gate or fabricate an artifact to obtain a passing check.

Do not commit, push, deploy, publish, write to a production database, or open a pull request. Return the corrected diff summary, exact command results, remaining blockers, and any review finding you believe remains unresolved.

Independent review findings:
<PASTE REVIEW HERE>
```

### Generic checkpoint-commit prompt

Replace the commit subject with the stage-specific subject listed after each review prompt.

```text
The implementation and independent review for this stage are accepted. Perform a final read-only status and diff audit. Confirm that the diff contains only the accepted stage changes and preserves unrelated tracked and untracked work. Re-run `git diff --check` and the smallest decisive stage check if it has not run on the final bytes.

Create one local checkpoint commit with subject:

<STAGE-SPECIFIC SUBJECT>

Do not amend or rewrite earlier commits. Do not push, deploy, publish a bundle, write to a database, or open a pull request. Return the new commit SHA, committed file list, final status, and any intentionally remaining untracked files or blocked external checks.
```

---

## Stage 2 — Original Prompt 7: operator handoff and release/CI hardening

### Implementation prompt to paste into Codex

```text
Implement original Prompt 7 only: produce Aaron's operator handoff and harden the RealBooks unified-pricing release, documentation, deployment artifact path, and CI checks.

Starting contract and preflight

- Start from the locally accepted Prompt 1 checkpoint. Report the repository root, branch, HEAD, applicable AGENTS.md files, and concise `git status --short` before editing.
- Read the accepted Prompt 1 serving-policy implementation, release manifest, public-bundle contract, release builder/checks, current documentation, CI/workflow configuration, packaging files, and existing tests before proposing changes.
- Revalidate every claimed defect at the current HEAD. In particular, do not add `pypdf`, alter Git-sensitive tests, or refresh dependency locks merely because the earlier audit mentioned them; reproduce the issue first.
- Preserve the accepted governed/research serving policy, trust labels, privacy-safe lineage allowlist, component eligibility rule, and hash-bound decision validation.
- Inspect first, update the task plan, add focused regressions where behavior is changing, then implement. Pause only for a material ambiguity, missing authority, or destructive/external action.

Primary deliverable

Create `docs/operations/UNIFIED_PRICING_RUNBOOK.md` as the single operator path for updating, executing, evaluating, reviewing, and releasing the model. Commands must be copy/paste executable from a normal clone and must state prerequisites, inputs, expected outputs, approval stops, and safe failure behavior.

The runbook must cover:

1. Public versus private inputs, access boundaries, and the privacy-safe lineage allowlist.
2. Source ingestion, contract validation, hashes, bitemporal/as-of handling, and source drift detection.
3. Scope/category mapping review and the current limitations that Prompt 5 will later address.
4. Canonical evidence construction and synthetic/private evidence firewalls.
5. Current normalization checks and the explicit handoff to normalization v2 in Prompt 3; do not claim v2 already exists.
6. Training and identical holdout evaluation by compatibility head.
7. Reviewer-approved, versioned, hash-bound head-promotion packets and deterministic fail-closed serving.
8. Privacy-safe public-bundle construction, validation, authorization, retrieval, and startup behavior.
9. Streamlit smoke testing for a supported internal-research result and the current governed abstention.
10. Outcome monitoring, rollback, incident response, and the actions that never happen automatically.

Machine-readable policy and release truth

- Add or complete a versioned machine-readable governance policy for category quorum, head promotion, tunable parameters, reviewer roles, decision binding, rollback, and the boundary between ordinary CI and an authorized release lane.
- Do not create a second source of truth. Generate or validate README, CURRENT_STATE, model card, runbook facts, calculator/output versions, served-head statements, trust labels, and evaluation decisions from the trusted release artifacts.
- CI must fail on semantic drift, not merely textual snapshot drift. A document cannot claim a head is recommended/promoted when the release says rejected, prior-only, diagnostic, internal-candidate, or unpromoted.
- Continue to describe promotion records as reviewer-approved, versioned, and hash-bound. Document that repository hash validation detects missing, stale, inconsistent, and dependency-tampered records but cannot authenticate a coherent rewrite of both a trusted manifest and its hashes without external signature or attestation.

Dependency and portability work

- Reproduce the PDF-export dependency path in the environment used by its tests. Add `pypdf` only if the currently supported test/runtime dependency set actually lacks it. If a generated requirements file is in scope, regenerate it only through the repository's documented generator and prove the diff is intentional.
- Make Git-sensitive tests portable. In a documented source archive without `.git`, either skip only the truly Git-dependent assertion with an explicit reason or construct an isolated temporary Git fixture. Do not turn repository-integrity checks into unconditional passes.
- Test a normal clone and a Git-less source archive or equivalent fixture. Record which checks are expected in each environment.

Public-bundle and deployment path

- Define a deterministic authorized path to build or retrieve the exact privacy-safe public bundle used at deployment. Its manifest must be hash-bound to the accepted serving policy, contracts, model/evaluation artifacts, and release version.
- A clean deployment checkout must contain or retrieve the exact authorized bundle before application startup. A missing, stale, mismatched, private, or unauthorized bundle must fail during build/preflight with an actionable reason.
- Do not regenerate, publish, upload, or weaken the public bundle merely to make a check pass. Local regeneration is allowed only when every required source artifact is present and authorized and the action is within this prompt. If not, report the exact blocked prerequisite.
- Ensure public/private loaders cannot disagree about eligibility or bypass the accepted serving gate. Public outputs must not expose filesystem paths, private artifact names, raw source codes, source-row identifiers, tenant/property IDs, or reviewer contact details.

Smoke test

- Add a headless Streamlit or UI-neutral startup smoke path using the same bundle/configuration selected for deployment.
- Exercise one currently supported internal-research estimate with its exact trust label and one governed-recommendation abstention with blockers.
- Prove stale-result invalidation and that governed mode cannot select an unpromoted pricing head or produce a recommended monetary result.

Focused regression-first requirements

Before changing implementation, add or identify focused regressions that reproduce the specific policy/documentation/bundle/portability defect being corrected. Capture the expected failing reason. After implementation, make those tests pass without weakening assertions.

Run, adapting only to repository-discovered canonical commands:

- focused release, serving, public-bundle, documentation, dependency, archive-portability, and app-smoke tests;
- release `--check` and `--local-preflight` paths;
- public-bundle validation/check only when its authorized prerequisites exist, otherwise record `BLOCKED` with the exact missing/stale/unauthorized prerequisite;
- documentation link and semantic-truth checks;
- artifact-governance, authoritative-lineage, and data-snapshot checks that apply;
- `python -m compileall -q src tests app scripts`;
- the full test suite if practical;
- `git diff --check` and a final status/diff audit.

Acceptance criteria

- A new operator can follow the runbook from a clean clone without guessing paths, approval points, expected outputs, or failure meaning.
- The runbook and user-facing documentation derive head status and serving claims from current release truth.
- Missing private inputs yield actionable abstentions. A missing deployment bundle fails before users open the app.
- Normal-clone and source-archive behavior are intentional and tested.
- The smoke path uses the deployment-selected artifact and demonstrates both research labeling and governed abstention.
- No production promotion is created, no historical evaluation/decision is rewritten, and no later normalization, mapping, feedback, UX, geography, or personalization feature is implemented.

Final handoff

Return changed files, exact before/after operational behavior, focused regression fail-then-pass evidence, all command results, ordinary-CI versus release-lane distinctions, remaining prerequisites/blockers, and audit claims that did not reproduce. Keep the diff uncommitted. Do not push, deploy, publish/upload a bundle, write to a production database, or open a pull request.
```

### Independent review prompt to paste into a fresh Codex review

```text
Perform a read-only independent review of the uncommitted Original Prompt 7 diff. Do not edit files, run formatters that write, create artifacts, commit, push, publish, deploy, or open a pull request.

Establish the accepted Prompt 1 checkpoint as the review base, inspect the complete diff and applicable AGENTS.md, and verify implementation claims from code and tests rather than the handoff summary. Prioritize findings by P0/P1/P2 with file-and-line evidence and a concrete reproduction or failure mode.

Review especially:

1. Whether any documentation or UI path still calls an unpromoted head recommended, promoted, validated, final, observed, or authoritative in an unsupported pricing sense.
2. Whether machine-readable policy is authoritative and versioned or creates a conflicting second truth source.
3. Whether a public/private loader, local fallback, test fixture, environment flag, or legacy allowlist can bypass governed eligibility or the privacy-safe lineage allowlist.
4. Whether hash validation is overstated as authentication or signing.
5. Whether the bundle path distinguishes local construction, authorization, validation, publication, and retrieval and fails before startup when prerequisites are absent.
6. Whether any check was made green by generating an unauthorized/stale bundle, weakening assertions, silently skipping, or excluding a real failure.
7. Whether source-archive and Git-worktree tests genuinely exercise different environments and preserve meaningful integrity checks.
8. Whether dependency changes are reproduced, minimal, generated through the supported path, and present in the environment that executes PDF tests.
9. Whether docs derive semantic claims from current release truth and fail on wrong head decisions, not just byte snapshots.
10. Whether the smoke test uses the deployment-selected artifact, shows the exact internal-research trust label, and proves a governed abstention without exposing an unpromoted monetary result.
11. Privacy leaks in manifests, exceptions, logs, fixtures, public lineage, docs, or reports.
12. Scope creep into Prompts 3, 5, 4, 2, 6, or 8; unauthorized production promotion; historical decision edits; or production/external writes.

Run the smallest decisive read-only checks needed to validate findings. Clearly separate new failures, pre-existing failures, environment limitations, and correctly blocked authorized-release checks.

End with exactly one verdict: `READY FOR CHECKPOINT` or `NOT READY FOR CHECKPOINT`. A ready verdict requires no unresolved P0/P1/P2 correctness, governance, privacy, reproducibility, or test findings.
```

Checkpoint commit subject: `build: harden unified pricing release and operator handoff`

---

## Stage 3 — Original Prompt 3: auditable time and market normalization v2

### Implementation prompt to paste into Codex

```text
Implement original Prompt 3 only: add canonical, auditable time and market normalization v2 without changing raw evidence, confusing market identity with a price effect, or production-promoting any factor.

Starting contract and preflight

- Start from the accepted Prompt 7 checkpoint. Report repository root, branch, HEAD, applicable AGENTS.md files, concise status, release/calculator contract versions, and existing normalization artifacts before editing.
- Read the accepted serving policy and runbook plus the current canonical-evidence, temporal-normalization, bitemporal, external-source, training/evaluation, contract, manifest, and test code.
- Revalidate each original audit finding at current HEAD. Preserve unrelated user changes and all accepted privacy, serving, unit, grain, namespace, synthetic-data, and promotion firewalls.
- Inspect and plan first. Add focused regression tests that fail for the exact normalization defect before changing the implementation, then implement. Pause for missing source authority or a material contract ambiguity; never substitute fabricated values.

Grounding paths to locate and revalidate

- `src/realbooks_cost_model/pricing/canonical_evidence.py`
- `src/realbooks_cost_model/external/temporal_normalization.py`
- `src/realbooks_cost_model/external/bitemporal.py`
- `scripts/build_faster_freedom_cpi_catalog.py`
- `data/contracts/training/canonical_pricing_evidence.v1.json`
- `reports/temporal_normalization_experiment.md`
- `data/reference/florida_rebased_state_multipliers.v1.csv`
- all builders, manifests, schemas, evaluation code, and tests reached from those paths

Canonical record contract

Introduce a versioned normalization-v2 record that preserves the untouched nominal evidence and makes every transformation independently auditable. Use repository naming conventions, but represent at least:

- raw nominal value and ISO currency;
- amount basis and component kind: labor, material, equipment, all-in, or unknown;
- source price effective timestamp or effective-from/effective-to interval, distinct from ingestion, export, observation, and publication timestamps;
- source market ID, market level, resolution method, geography confidence, cross-boundary allocation where applicable, and source geography vintage;
- normalization anchor market and anchor period;
- temporal index series ID, component/price basis, source publisher, publication vintage/as-of timestamp, source period/value, target period/value, factor, and revision policy;
- market series ID/version, component/price basis, source and target factors, market factor, and evidence status;
- time-normalized value and market-time-normalized value as new values, never overwriting the raw nominal amount;
- method/contract versions, calculation precision, status, and explicit ineligibility or abstention reason;
- lineage to the exact input record and artifacts through privacy-appropriate identifiers.

Normalization method

1. Apply a price index as `target_period_index / source_period_index` to an unrounded compatible source amount. Round only the final display currency; persist calculation precision sufficient for reproducibility, preferably `Decimal` under repository conventions.
2. Enforce component and price-basis compatibility. A labor series cannot normalize a material-only price, a nonlabor input series cannot stand in for labor, and an all-in record cannot be decomposed without evidence.
3. Verify the actual Faster Freedom price-effective date from its source evidence. An export or catalog-build date must not be treated as the price date. Replace CPI-U All Items only where a construction-compatible series and compatible basis are actually available.
4. Treat the Insurance Q2 2026 baseline as factor 1 only inside its documented effective interval. Outside that interval, apply an explicitly authorized compatible normalization or abstain/stale; do not silently extend the reference window.
5. Keep K5 nominal until a vintage-safe, compatible series exists. Do not turn transaction totals into unit costs without quantity and unit evidence.
6. Require an allowance-effective timestamp for RealBooks allowance records. `snapshot_as_of`, export time, created time, or ingestion time cannot masquerade as price-effective time.
7. Use QCEW only as a governed labor trend/market candidate where industry, geography, period, vintage, and wage basis are compatible. Do not label it rehab final-paid truth.
8. Use construction PPI or Inputs-to-Industry candidates for compatible nonlabor/all-in input costs. Do not use a consumer all-items index merely because it is convenient.
9. Do not treat OEWS pooled estimates as a clean year-over-year escalation series.
10. Prevent double application when the source value is already normalized or when a benchmark embeds the same time/market difference. Record adjustment dependencies explicitly.
11. Preserve bitemporal publication lineage. An as-of evaluation may use only index/geography vintages available at that as-of time.
12. Market identity resolution remains informational unless a separately evaluated market factor is applied. This stage may create candidates and evaluation artifacts but may not production-promote geography; Original Prompt 6 owns the governed geography challenger.

Source and missing-data dispositions

- Encode deterministic per-source eligibility/disposition rules rather than burying exceptions in a report.
- Missing or ambiguous effective time, component kind, price basis, market identity, vintage, source index value, or target value must return a reason-coded not-applicable/ineligible state, not factor 1 unless factor 1 is the documented same-period/no-adjustment result.
- Keep required, optional, and not-applicable lineage/hash fields explicit so irrelevant artifacts do not cause false abstention and required artifacts cannot be omitted.
- Never infer quantity, unit, source date, county, component split, or market factor from row order, filename, current date, or UI defaults.

Evaluation experiment

On the identical eligible evidence universe and identical split assignments, compare:

- nominal baseline;
- time-only candidate;
- market-only candidate;
- time-plus-market candidate.

Use leakage-resistant property/family grouping and rolling/future-time holdouts. Where data permits, also report account/vendor/market support without allowing the same project or duplicated evidence family to cross train/test boundaries.

Report at minimum MAE, weighted MAE, signed error/bias, underestimation rate, p90 and p95 absolute error, interval coverage if a genuine calibrated interval exists, scope/market support, missingness, abstention, and central-versus-tail effects. Count independent properties/families/markets separately from rows.

No normalization factor, challenger, head, or release is promoted by this prompt. If evidence is insufficient or the candidate loses, publish a deterministic null/not-ready conclusion and keep production behavior unchanged. Promotion requires the existing reviewer-approved, versioned, hash-bound decision workflow.

Regression and acceptance tests

Cover at least:

- ratio direction for inflation and deflation;
- source-period equals target-period factor 1 with complete lineage;
- exact Decimal behavior and final-only rounding;
- missing, future, stale, revised, and unavailable publication vintages;
- component/price-basis mismatch;
- missing or interval-based source effective dates;
- RealBooks snapshot date rejected as a substitute for allowance-effective time;
- Insurance reference-window boundary;
- K5 no-safe-index disposition;
- no unit-cost derivation without quantity/unit;
- bitemporal as-of behavior and no future-vintage leakage;
- already-normalized/no-double-adjustment behavior;
- market-identity-only resolution has no price effect;
- deterministic source-specific reasons and artifact hashes;
- identical holdout membership for all four experiment arms;
- current governed serving behavior is unchanged.

Run focused normalization, canonical-evidence, bitemporal, contract, release, and evaluation tests first; relevant build/check commands; compileall; practical full suite; `git diff --check`; and a final status/diff audit. If a required private/vintage source is unavailable, retain the source as ineligible and report the exact blocker rather than inventing a fixture for a release artifact.

Final handoff

Return changed files; record-contract before/after; formulas with a small synthetic unit-test example; per-source dispositions; fail-then-pass regression evidence; experiment membership and metrics; explicit non-promotion outcome; command results; remaining data blockers; and any original audit claim that did not reproduce. Keep the diff uncommitted. Do not push, deploy, publish a bundle, change historical decisions, write to a production database, retrain/promote a released model, or open a pull request.
```

### Independent review prompt to paste into a fresh Codex review

```text
Perform a read-only independent review of the uncommitted normalization-v2 diff for Original Prompt 3. Do not edit, regenerate artifacts, format, commit, push, publish, deploy, or write to a database.

Compare against the accepted Prompt 7 checkpoint and inspect all changed and transitively affected code, schemas, manifests, builders, reports, and tests. Verify numerical and temporal claims directly. Report P0/P1/P2 findings with file-and-line evidence and a concrete counterexample or reproduction.

Review especially:

1. Raw nominal evidence is immutable and normalized values are separate, versioned fields.
2. `target/source` ratio direction, exact precision, negative/zero/missing value behavior, currency handling, and final-only rounding.
3. Component and price-basis compatibility; no labor/nonlabor/all-in interchange without evidence.
4. Price-effective time is distinct from snapshot, ingestion, export, review, and publication time for every source.
5. Publication-vintage/as-of logic prevents future information and handles revisions deterministically.
6. Insurance, Faster Freedom, K5, and RealBooks dispositions match actual source evidence rather than filenames or convenient defaults.
7. No unknown/missing field silently becomes factor 1; factor 1 has an auditable same-period or documented-reference reason.
8. No double adjustment through embedded state benchmarks, already-normalized values, component aggregation, or repeated pipeline passes.
9. Market identity alone has zero price effect; geography promotion has not leaked in from future Prompt 6.
10. QCEW, construction PPI/Input-to-Industry, CPI, and OEWS are described and applied only within compatible published meanings.
11. All four evaluation arms use exactly the same eligible rows and leakage-resistant splits; no project/family/vendor/property duplication crosses holdouts.
12. Metrics reveal signed and tail error, missingness, abstention, and independent support rather than only average row-level fit.
13. Failure/insufficient evidence leaves serving and promotion unchanged; no historical release/evaluation decision was rewritten.
14. Contract-version migration, backward compatibility, public lineage privacy, and stale downstream artifact invalidation are complete.

Run small read-only counterexample tests for ratio direction, vintage leakage, double application, rounding, and snapshot-date misuse, plus the repository's decisive focused checks. Distinguish implementation failures from unavailable private evidence and correctly not-ready candidates.

End with exactly `READY FOR CHECKPOINT` or `NOT READY FOR CHECKPOINT`. A ready verdict requires no unresolved P0/P1/P2 numerical, lineage, leakage, governance, privacy, contract, or test findings.
```

Checkpoint commit subject: `feat: add auditable time and market normalization v2`

---

## Stage 4 — Original Prompt 5: governed scope mapping and extensible taxonomy

### Implementation prompt to paste into Codex

```text
Implement original Prompt 5 only: turn the existing Insurance-to-Faster-Freedom mapping framework into a reviewer-usable, deterministic scope-governance workflow and make calculator presentation taxonomy configuration-driven.

Starting contract and preflight

- Start from the accepted normalization-v2 checkpoint. Report root, branch, HEAD, applicable AGENTS.md, concise status, relevant mapping artifact versions/hashes, and the current exact/pending/unreviewed counts before editing.
- Read the accepted serving, runbook, and normalization contracts. Locate and inspect the mapping generator/compiler/reviewer, scope catalogs and crosswalks, source-input manifest, calculator taxonomy/order code, downstream builders, rollback/invalidation logic, and tests.
- Recompute counts from current artifacts; do not copy “3 exact” or “110 pending” into code or docs unless they still reproduce.
- Preserve raw/generated source records, accepted normalization fields, unit/grain/namespace firewalls, privacy boundaries, and current promotion state.
- Add focused regressions that demonstrate the current fail-open, nondeterministic, or code-coupled behavior before implementation.

Grounding paths to locate and revalidate

- `scripts/build_insurance_scope_mapping.py`
- `scripts/compile_insurance_scope_decisions.py`
- `src/realbooks_cost_model/pricing/insurance_scope_mapping.py`
- `src/realbooks_cost_model/pricing/insurance_scope_review.py`
- `src/realbooks_cost_model/pricing/insurance_scope_decision_compiler.py`
- `data/crosswalks/realbooks_scope_to_rehab_property_crosswalk.v1.csv`
- `data/manifests/unified_pricing_source_inputs.v1.json`
- calculator presentation category/order mappings and all affected contracts/tests

Reviewer workflow

Provide a local, non-production reviewer CLI or interface that presents one source family at a time with:

- immutable source namespace/family/label and privacy-safe sample descriptors;
- unit, action, component/grain, source effective window, and normalization eligibility;
- proposed controlled target and competing candidates;
- deterministic match features and reason codes;
- source artifact/version/hash and prior decision lineage;
- the downstream scopes, evidence, training/evaluation artifacts, and app presentation affected by approval.

Support exactly these governed dispositions, extending only if an existing contract requires an equivalent explicit state:

- `approve`
- `reject`
- `component_of`
- `assembly_candidate`
- `defer`
- `create_new_controlled_scope`

Every final decision must record a stable decision ID, source family key, chosen disposition/target, reviewer identifier appropriate to the private governance boundary, review timestamp, rationale/reason codes, unit/grain/action compatibility result, effective-from/effective-to window, source hashes/versions, supersedes/rollback lineage, and status. Public artifacts may expose only allowlisted nonpersonal decision metadata.

Fail-closed mapping rules

1. An unseen family, variant, action, unit, source version, or conflicting active decision enters a reason-coded review queue. It must never silently map to `Other`, the closest label, an older version, or the first candidate.
2. Generated queue/template/source records are immutable build outputs. Reviewer decisions live in a separate append-only or versioned input; compiling must not overwrite evidence or prior decisions.
3. Approval affects only the exact governed family/effective window/source binding. No substring, prefix, presentation-category, or row-order spillover.
4. `component_of` and `assembly_candidate` are relationships, not permission to change grain or sum components into an all-in truth without a separate compatible rule.
5. Expired, duplicated, contradictory, stale-hash, incompatible-unit/grain/action, or future-effective decisions fail closed with deterministic reason codes.
6. Rollback/supersession is explicit and preserves complete history. Never mutate a historical decision in place.
7. A decision change invalidates every hash-bound downstream mapping/canonical-evidence/evaluation/release artifact that depends on it. It does not silently rebuild or production-promote them.

Configuration-driven taxonomy

- Move the unified calculator's presentation category, label, order, controlled scopes, variants, and safe metadata-field definitions into a versioned validated reference artifact.
- Estimator/serving semantics remain keyed by stable controlled scope IDs, not display text.
- A governed new controlled category or display-only metadata field should appear after configuration validation and artifact rebuild without estimator or UI source-code edits.
- Reject duplicate IDs/order slots, cycles, missing parents, unsafe labels, unknown fields, invalid units/actions, and presentation configuration that changes pricing semantics.
- Preserve accessibility-friendly labels and the privacy-safe public subset.

Versioned quorum policy

Create or extend one machine-readable quorum policy for these distinct uses:

- display-only;
- planning prior;
- internal candidate;
- production-promotion review.

Define evidence units and thresholds through repository governance rather than hard-coded UI logic. Count independent source families, properties/projects, and markets separately from duplicated rows; do not treat row count, repeated snapshots, or component children as independent support. A quorum is necessary evidence for the specified use, not automatic approval or promotion.

Progress and audit outputs

- Generate deterministic aggregate progress from current source hashes: exact/approved, pending signoff, deferred, rejected, assembly/component relationships, unreviewed families, unit/action/grain blockers, expired/stale decisions, and affected priority scopes.
- Keep private row examples and reviewer personal data out of public reports/bundles.
- Clearly separate a proposed/generated mapping, a human-reviewed decision, a compiled active crosswalk, and a production release dependency.

Regression and acceptance tests

Cover at least:

- deterministic queue and compiler bytes for fixed inputs;
- unseen family/variant/action/unit/source version fails to review;
- no implicit `Other` or fuzzy auto-approval;
- reviewer decisions cannot overwrite generated inputs or history;
- exact-family blast radius only;
- incompatible unit, grain, action, component, and assembly cases;
- duplicate/conflicting/expired/future/stale-source decisions;
- source drift and downstream artifact invalidation;
- explicit supersession and rollback;
- independent-support quorum counting versus duplicated rows;
- new controlled category and safe metadata field appear from configuration without estimator/UI edits;
- invalid/malicious presentation configuration fails closed;
- accepted serving/normalization behavior and promotion state are unchanged.

Run focused mapping, compiler, catalog, configuration, artifact-invalidation, calculator-contract, release, privacy, and rollback tests first; deterministic rebuild checks; relevant artifact governance; compileall; practical full suite; `git diff --check`; and final status/diff audit.

Final handoff

Return changed files; recomputed current counts; reviewer workflow and decision schema; before/after unseen-family behavior; configuration migration; fail-then-pass regressions; downstream invalidation behavior; all command results; remaining manual review backlog; and audit mismatches. Keep the diff uncommitted. Do not approve mappings on Aaron's or any reviewer's behalf, production-promote any head/factor, rewrite historical decisions, push, deploy, publish, write to production data, or open a pull request.
```

### Independent review prompt to paste into a fresh Codex review

```text
Perform a read-only independent review of the uncommitted Original Prompt 5 mapping/taxonomy diff. Do not edit, compile decisions in a way that writes tracked outputs, format, commit, push, deploy, publish, write to a database, or approve any mapping.

Compare against the accepted normalization-v2 checkpoint. Inspect generated versus reviewer-owned inputs, compilers, schemas, reference configuration, invalidation graph, reports, calculator integration, public outputs, and tests. Report P0/P1/P2 findings with file-and-line evidence and a reproducible family/decision example.

Review especially:

1. Every unseen/unknown/ambiguous family, variant, action, unit, version, or conflict fails closed to review; no `Other`, fuzzy best match, prefix collision, or row-order fallback remains.
2. Generated templates/source records and historical decisions are immutable; reviewer decisions have separate ownership and explicit supersession/rollback.
3. Decision binding includes exact family, effective window, source version/hash, unit/grain/action compatibility, and stable target.
4. `component_of` and `assembly_candidate` cannot alter grain or create all-in evidence by implication.
5. A decision changes only its intended family and invalidates all and only dependent downstream artifacts.
6. Presentation taxonomy configuration cannot change estimator semantics, bypass controlled IDs, inject unsafe/private fields, or require UI code changes for a valid governed category.
7. Quorum counts independent families/properties/markets rather than rows and never auto-promotes.
8. Progress counts are computed from current artifacts and distinguish proposed, reviewed, active, stale, and released states.
9. Public artifacts omit private examples, paths, row IDs, tenant/property data, and personal reviewer details.
10. Accepted serving and normalization policies remain intact; no mapping was approved or release/promotion record rewritten by implementation or tests.
11. Deterministic bytes are not achieved by discarding timestamps/decision identity needed for audit, and nondeterministic iteration/time defaults do not remain.
12. Rollback, source drift, effective-window boundaries, duplicate decisions, and malicious/invalid configuration have meaningful tests.

Run minimal read-only checks and counterexamples, including an unseen family resembling a known family, duplicate rows that should not increase quorum, and a one-family decision blast-radius test.

End with exactly `READY FOR CHECKPOINT` or `NOT READY FOR CHECKPOINT`. Ready requires no unresolved P0/P1/P2 mapping, audit-history, configuration, privacy, invalidation, governance, or test finding.
```

Checkpoint commit subject: `feat: add governed scope mapping review workflow`

---

## Stage 5 — Original Prompt 4: operational feedback lifecycle

### Implementation prompt to paste into Codex

```text
Implement original Prompt 4 only: connect estimates, user overrides, contractor evidence, approved scope changes, invoices, final-paid outcomes, and anomaly review through a UI-neutral governed feedback interface. Do not authorize production database writes or automatic learning.

Starting contract and preflight

- Start from the accepted mapping/taxonomy checkpoint. Report root, branch, HEAD, applicable AGENTS.md, concise status, existing feedback/readiness artifacts, and current reviewed-outcome count before editing.
- Read the accepted serving, runbook, normalization, and scope-mapping contracts. Reuse the repository's existing request, operations, catalog, gold-set intake, anomaly, readiness, and ADR architecture rather than adding a parallel event model.
- Revalidate whether any adapter or lifecycle stage already exists at current HEAD. Preserve existing identifiers and migrations when compatible.
- Add focused tests that expose the disconnected lifecycle and unsafe edge cases before implementing.

Grounding paths to locate and revalidate

- `src/realbooks_cost_model/data/estimate_requests.py`
- `src/realbooks_cost_model/evaluation/property_operations.py`
- `src/realbooks_cost_model/pricing/scope_catalog.py`
- `docs/adr/0019-frozen-product-contract-and-operational-learning.md`
- `data/templates/reviewed_rehab_gold_set_intake.v1.csv`
- existing anomaly, outcome-readiness, privacy, tenant, document, and audit-log modules/tests

Architecture and adapters

- Define a UI-neutral `OperationalFeedbackAdapter` protocol/interface whose operations and failure semantics can be used by Streamlit, CLI, tests, and a future private service without importing UI code.
- Provide a local/private research adapter backed only by an authorized local fixture or repository-approved private store. Default public/demo behavior remains read-only or download-only.
- Inject adapters explicitly. No environment-variable accident, import side effect, localhost assumption, or “adapter unavailable” fallback may convert public mode into a write-capable mode.
- Make writes idempotent where appropriate using stable event/document IDs and optimistic version checks. Preserve an append-only audit trail; corrections/supersessions do not mutate immutable estimate snapshots or historical financial evidence.

Immutable estimate snapshot

Capture and preserve:

- estimate/request/calculation/project/line IDs and optional account/property IDs within the tenant boundary;
- exact request inputs, controlled scope/variant/action/quantity/unit, market identity input, serving mode, and result/abstention;
- immutable model amount separately from any user-entered amount;
- model, policy, release, evaluation, mapping, normalization, geography, output-contract, and source artifact versions/hashes required by the accepted contracts;
- trust label, head role/class/decision/blockers, component eligibility, assumptions, fingerprint, creation time, and privacy classification.

The serialized immutable estimate bytes/fingerprint may never change. Later lifecycle events refer to it by ID and version.

Separate operational and financial stages

Represent, without conflation:

- optional user override and rationale;
- contractor quote;
- accepted bid;
- approved contract;
- approved change order with original-scope price change separated from scope/quantity growth;
- invoice;
- receipt or payment evidence;
- final paid;
- project/outcome status.

For every event capture an event ID/type/version, linked estimate/project/line/scope, monetary amount/currency and amount basis, quantity/unit when relevant, source/evidence effective date, recorded/reviewed times, document reference and content hash, reviewer decision, tenant/account boundary, and supersession lineage. Preserve raw evidence privately; public/aggregate outputs use allowlisted fields only.

Censoring and compatibility

- Explicitly represent open, canceled, not performed, rejected bid, partially performed, disputed, lost to follow-up, and unknown outcomes.
- Only finalized, linked, reviewed, nonsynthetic, compatible original-scope outcomes may enter credibility or model evaluation.
- Compatibility must include tenant, project/property, controlled scope/variant/action, unit/grain, component/amount basis, currency, time/market normalization basis, and evidence stage.
- Scope or quantity growth is reported separately and cannot masquerade as price error on the original scope.
- Manual overrides are low-weight preference/feedback evidence only. They are never final-paid truth and cannot alone tune a model, geography, or personalization factor.
- Contractor quotes, accepted bids, invoices, and final paid remain separate truth tiers; do not collapse “latest amount” into outcome.

Anomaly and review workflow

- Reuse the existing ratio/robust anomaly gates and reason codes. Apply them to compatible comparisons only.
- Flagged records have exactly zero learning/evaluation weight pending an explicit verify/reject/correct/defer decision.
- Review records include stable decision ID, reviewer identity within the private boundary, timestamp, rationale, evidence hashes/versions, and supersession lineage.
- Duplicate documents/events, hash conflicts, amount/version changes under the same ID, cross-tenant links, and incompatible scope or financial-stage transitions fail closed.
- A verified event does not automatically retrain, tune, promote, mutate a release, or change a live estimate. It only becomes eligible evidence for a later explicit build/evaluation.

Readiness and aggregate reporting

- Update existing audit, readiness, and follow-up reports from eligible lifecycle events without exposing private rows.
- Report counts by truth stage, censoring state, compatibility, review state, anomaly disposition, independent project/property/scope/market support, and date coverage.
- Preserve the current `NOT_READY` result if no genuine qualifying reviewed outcomes exist. Do not use demo, synthetic, manual-override, benchmark, or administrative records to make readiness pass.

End-to-end acceptance scenario

Test a complete lifecycle:

`estimate -> user override -> contractor quote -> accepted bid -> approved contract -> approved change order -> invoice -> final payment -> anomaly review/readiness`

Prove:

- immutable estimate bytes and fingerprint never change;
- original-scope variance is separate from approved scope/quantity growth;
- financial stages remain distinct;
- idempotent retries do not duplicate events;
- duplicate/conflicting document hashes and illegal transitions fail;
- cross-tenant/property/project/line/version mismatches fail closed;
- anomaly-flagged evidence contributes zero before verification;
- canceled/open/lost outcomes are censored;
- public/demo mode cannot write;
- aggregate reports update without private row leakage;
- no training, tuning, release mutation, or production promotion occurs.

Run focused adapter, lifecycle, immutability, anomaly, tenant/privacy, readiness, report, contract, and release regressions first; relevant build/check commands; compileall; practical full suite; `git diff --check`; and final status/diff audit. Tests must use temporary/local fixtures and perform no network or production database writes.

Final handoff

Return changed files; adapter contract; event/state diagram in concise text; truth-tier and compatibility rules; fail-then-pass regression evidence; end-to-end scenario result; current qualifying outcome/readiness result; all commands; remaining integration blockers; and audit mismatches. Keep the diff uncommitted. Do not connect production credentials, import private evidence into tracked/public artifacts, automatically retrain/promote, push, deploy, publish, write to production data, or open a pull request.
```

### Independent review prompt to paste into a fresh Codex review

```text
Perform a read-only independent review of the uncommitted Original Prompt 4 operational-feedback diff. Do not edit, write lifecycle fixtures outside temporary locations, format, commit, push, deploy, publish, connect to production data, or trigger training.

Compare against the accepted mapping/taxonomy checkpoint. Trace the complete event lifecycle, adapter selection, tenant checks, immutability rules, anomaly eligibility, aggregate reporting, and tests. Report P0/P1/P2 findings with file-and-line evidence and a concrete event sequence.

Review especially:

1. Public/demo mode is structurally read-only; configuration failure cannot select a write-capable adapter.
2. Estimate bytes/fingerprint and bound model/policy/artifact versions are immutable under every later event and retry.
3. Override, quote, bid, contract, change order, invoice, receipt/payment, and final paid are distinct typed stages; “latest” cannot silently become truth.
4. Original-scope price variance is separated from scope/quantity growth and compatible units/grains/bases are enforced.
5. Tenant/account/property/project/calculation/line boundaries prevent cross-linking and cross-account leakage.
6. Document/event idempotency rejects same-ID/different-bytes conflicts while allowing exact safe retries.
7. Canceled, open, not-performed, partial, disputed, and lost outcomes are censored correctly.
8. Manual overrides, synthetic data, benchmarks, quotes, and unreviewed anomalies cannot become final-paid or qualifying learning truth.
9. Flagged anomalies have zero weight until an explicit hash/version-bound review decision; review history is append-only.
10. No adapter call, report build, UI action, or test automatically retrains, tunes, promotes, mutates release artifacts, or writes externally.
11. Readiness counts independent compatible reviewed outcomes and remains NOT_READY when they do not exist.
12. Public/aggregate reports and errors cannot expose private rows, document references, tenant/property IDs, reviewer contacts, or paths.
13. Accepted normalization/mapping versions are bound to the estimate and compatibility checks; later artifacts cannot reinterpret an old estimate silently.
14. Illegal state transitions, out-of-order events, corrections/supersessions, currency mismatches, and concurrent version conflicts are tested.

Run minimal read-only checks and temporary-fixture counterexamples, including cross-tenant linking, same ID with a changed hash, a scope-growth invoice, an unreviewed anomaly, and an adapter-selection failure.

End with exactly `READY FOR CHECKPOINT` or `NOT READY FOR CHECKPOINT`. Ready requires no unresolved P0/P1/P2 immutability, tenant, truth-stage, anomaly, privacy, side-effect, compatibility, or test finding.
```

Checkpoint commit subject: `feat: connect governed operational feedback lifecycle`

---

## Stage 6 — Original Prompt 2: calculator project workflow, evidence, ranges, and notes

### Implementation prompt to paste into Codex

```text
Implement original Prompt 2 only: improve the unified calculator's project workflow, evidence presentation, ranges, immutable notes, exports, accessibility, and stale-state behavior on top of the accepted governed contracts.

Starting contract and preflight

- Start from the accepted operational-feedback checkpoint. Report root, branch, HEAD, applicable AGENTS.md, concise status, current app/output contract versions, selected public/private artifact path, and existing calculator test baseline before editing.
- Read the accepted serving, runbook, normalization, mapping/taxonomy, and feedback contracts plus the current Streamlit app, UI-neutral estimator/adapter, component breakdown, export builders, docs, and tests.
- Revalidate the July 27–August 19 requirements against current HEAD. Preserve current governed default and explicit research-mode opt-in.
- Add focused interaction/contract regressions that fail for the exact UX, evidence-semantic, or stale-state issue before implementation. Keep pricing/model logic out of Streamlit widgets.

Project and quick-estimator workflows

1. Make `Project` the default workflow for assembling multiple scopes. Keep the existing single-scope path as a clearly labeled quick estimator.
2. Replace the long multiselect with a configuration-driven add-item flow:

   `category -> searchable controlled scope -> variant/action -> quantity + unit -> Add item`

3. Use stable controlled IDs internally and accepted presentation configuration for labels/order. Changing a label must not change estimator semantics or fingerprints unexpectedly.
4. Provide an editable basket with quantity updates, item removal, and optional user override. Preserve the original model result as an immutable field and show the override and delta separately.
5. Every pricing-affecting input change—including scope, variant/action, quantity/unit, category, geography, mode, head choice where allowed, project items, and relevant assumptions—must invalidate prior results, project totals, notes, and downloads until recalculation. Presentation-only expansion/collapse must not.

Governed serving behavior

- Default to `governed_recommendation`. It may retain scope, quantity, category, and geography inputs, but it must not expose an unpromoted pricing-head selection or return a recommended monetary amount when no head is eligible.
- Show an explicit abstention with applicable evaluation decision, reason codes, versions, required hashes/status, and production blockers through the privacy-safe response contract.
- Require an affirmative user switch to `internal_research` before candidate, descriptive, or prior-only choices appear.
- Use the centralized exact labels: `Recommended allowance` only for a valid production-promoted result; otherwise `Candidate estimate`, `Descriptive benchmark`, or `Planning prior` as dictated by policy.
- Rejected research components may appear only as `Candidate allocation`. In governed mode, rejected/unpromoted components contribute zero. If a promoted all-in result someday exists, compute `unallocated = promoted all-in total - sum(eligible named components)` and label it `Derived residual / unallocated`; arithmetic reconciliation is not evidence of component accuracy.
- Do not introduce unsupported pricing claims such as `Final allowance`, `Validated estimate`, `Promoted estimate`, `Authoritative all-in`, `Observed price` for a prior, or `Recommended allowance` for an unpromoted head. Legitimate terms such as `final_paid`, final handoff, observed transaction records, and validated schemas remain valid in their actual contexts.

Result and evidence presentation

- Keep the main project table compact: controlled scope/display label, quantity/unit, governed status/trust label, model amount when policy permits showing one, user override or bid amount, and variance/delta.
- Place component allocations, model/evaluation lineage, normalization, source support, blockers, assumptions, and detailed diagnostics in expandable sections.
- Show support as separate, accurately named fields:
  - raw eligible records;
  - independent evidence families/properties/projects as available;
  - contributing source families/sources;
  - relevant market/time coverage.
- Never relabel raw row count as independent evidence, and do not sum overlapping counts.
- Use source-specific descriptive low/high values only if the source artifact truly contains compatible ranges for the selected scope/unit/grain/market/time basis. Label the source and basis.
- Keep descriptive ranges structurally and visually separate from a calibrated predictive interval. If no evaluated interval exists for the selected head/context, display exactly `Predictive interval unavailable`; do not manufacture bounds from min/max, standard deviation, component spread, source disagreement, or a percentage heuristic.
- Make absent, insufficient, stale, incompatible, candidate, and not-applicable evidence states distinguishable without color alone.

Geography identity in this stage

- Use only the currently governed identity-resolution contract. Validate entered state against eligible ZIP-state allocations and block an impossible conflict with a clear error summary.
- Preserve ZIP as text, including leading zeros. Surface ambiguity/cross-boundary warnings and the identity vintage.
- Identity resolution itself must not change price. Do not implement or promote the market-effect challenger owned by Original Prompt 6.

Immutable note and exports

- Generate an immutable, plain-language project-note payload from the exact calculated response bytes. Include project/calculation ID, scope/action/quantity/unit, model amount and trust label when displayable, user override separately, exclusions, assumptions, evidence status, component/residual meaning, geography identity, versions, hashes/status as allowed, and fingerprint.
- Provide copy and file-download output only in public/demo mode. If an explicitly injected authorized private feedback adapter exists, any save action must use the accepted Prompt 4 interface and remain visibly separate; no direct RealBooks production-table writes.
- CSV/PDF/note/project table must reconcile exactly to one another and to line/project totals. Preserve currency precision and deterministic ordering.
- An abstention export must remain an abstention and must not substitute zero or a prior as the recommended total.
- Public outputs follow the privacy-safe allowlist and exclude private paths, artifact names, source codes/row IDs, tenant/property identifiers, document references, and reviewer contact data.

Accessibility and responsive behavior

- Use explicit accessible labels and instructions; logical heading and focus order; keyboard-operable add/edit/remove/mode controls; a concise error summary linked to fields where practical; non-color status cues; and no meaning conveyed only by icons/tooltips.
- Confirm zoom/reflow and mobile-width behavior for the basket and results. Prefer responsive table/card behavior to horizontal loss of critical labels or amounts.
- Preserve user-entered basket data after a validation error while invalidating stale calculations.

Regression and acceptance tests

Add Streamlit interaction tests or the repository's established UI-neutral equivalents for:

- default project mode and retained quick estimator;
- configuration-driven category/scope search and add;
- add/edit quantity/remove and deterministic order;
- immutable model amount, override, and delta;
- state/ZIP conflict, leading-zero ZIP, and ambiguity warning;
- governed no-head-selection plus explicit abstention/no monetary recommendation;
- affirmative research-mode switch and exact trust labels;
- component eligibility and derived residual semantics;
- raw records versus independent families/sources;
- real descriptive range versus unavailable predictive interval;
- stale-result/note/export invalidation after every pricing input change;
- exact note/CSV/PDF/table reconciliation and fingerprint;
- public privacy allowlist and public write prohibition;
- keyboard/labels/focus/error/non-color semantics where testable;
- mobile/responsive rendering smoke.

Run focused calculator, estimator, serving, component, contract, export, feedback-adapter, geography-identity, release/bundle, accessibility, and smoke tests first; canonical app smoke path; compileall; practical full suite; `git diff --check`; and final status/diff audit. Do not regenerate or publish an unauthorized public bundle to satisfy a test; report the exact block.

Final handoff

Return changed files; workflow before/after; precise serving/label/range semantics; stale-state dependency list; export reconciliation proof; fail-then-pass interaction evidence; accessibility checks and limitations; all command results; remaining production blockers; and audit mismatches. Keep the diff uncommitted. Do not change model weights/evaluation/promotion, implement Prompt 6 geography price effects or Prompt 8 personalization, push, deploy, publish, write to production tables, or open a pull request.
```

### Independent review prompt to paste into a fresh Codex review

```text
Perform a read-only independent review of the uncommitted Original Prompt 2 calculator-UX diff. Do not edit, render/write tracked exports, format, commit, push, publish, deploy, or write to a database.

Compare against the accepted operational-feedback checkpoint. Exercise the UI or UI-neutral state model and inspect the serving adapter, widgets, state keys, exports, configuration, public bundle boundary, and tests. Report P0/P1/P2 findings with file-and-line evidence and a reproducible interaction sequence.

Review especially:

1. Governed mode is the default, does not expose unpromoted head selection, and cannot produce a recommended monetary result for the current release.
2. Research mode requires affirmative selection and exact policy trust labels flow through table, metrics, note, CSV/PDF, assumptions, and errors.
3. Unsupported pricing claims do not reappear; legitimate operational/schema terminology was not mechanically removed.
4. Rejected/unpromoted components contribute zero in governed calculations; research components are candidate allocations; derived residual arithmetic is not presented as component accuracy.
5. Every pricing-affecting state change invalidates the old result, note, totals, and downloads, including editing/removing an earlier basket line or changing mode/geography.
6. The immutable model result cannot be overwritten by an override, widget state, bid, export round-trip, or private-adapter save.
7. Descriptive source ranges require compatible source evidence and cannot be confused with a predictive interval; missing intervals say exactly `Predictive interval unavailable`.
8. Raw rows, independent evidence families/properties/projects, sources, and market/time coverage are distinct and not double counted.
9. State/ZIP conflicts block; ZIP stays a string; identity ambiguity is visible; identity alone has no price effect.
10. Table, project total, note, CSV, and PDF reconcile at full calculation precision and abstentions never become zero recommendations.
11. Public outputs/errors/state exclude private paths, artifact/source-row identifiers, tenant/property/document data, and reviewer contacts; default public mode cannot write.
12. Category/scope presentation is configuration-driven using stable IDs and cannot bypass unit/grain/policy checks.
13. Keyboard, labels, focus/error handling, non-color cues, zoom/reflow, and mobile behavior are materially usable rather than asserted only in prose.
14. Quick estimator remains available without becoming a separate policy or calculation implementation.
15. No hidden geography effect, personalization, retraining, decision rewrite, or production integration entered the diff.

Run minimal read-only interaction sequences, including calculate-then-edit-first-line, governed-to-research switch, invalid state/ZIP, unavailable interval, override/save, and abstention export. Validate the final generated bytes only in temporary output if needed.

End with exactly `READY FOR CHECKPOINT` or `NOT READY FOR CHECKPOINT`. Ready requires no unresolved P0/P1/P2 serving, stale-state, amount integrity, range semantics, export, privacy, accessibility, or test finding.
```

Checkpoint commit subject: `feat: improve governed calculator project workflow`

---

## Stage 7 — Original Prompt 6: geography identity and market-effect challenger

### Implementation prompt to paste into Codex

```text
Implement original Prompt 6 only: repair auditable geography identity resolution and build a separate governed market-adjustment challenger that remains zero-weight/not-ready unless held-out reviewed evidence supports promotion.

Starting contract and preflight

- Start from the accepted calculator-UX checkpoint. Report root, branch, HEAD, applicable AGENTS.md, concise status, current geography reference versions, current factor dispositions, and the count/coverage of qualifying reviewed outcomes before editing.
- Read the accepted serving, runbook, normalization-v2, scope mapping, operational feedback, and calculator contracts. Inspect identity/crosswalk, regional adjustment, state/county references, source-ingestion, evaluation split, readiness, report, UI/response, and test paths.
- Revalidate every audit claim at current HEAD and every external source snapshot against its tracked metadata. Do not fetch or update a HUD/BLS/reference snapshot without explicit authorization; implement against an existing authorized snapshot or leave acquisition as a precise blocker.
- Add focused regressions for identity/price conflation, conflict handling, allocation loss, or evaluation leakage before implementation.

Grounding paths to locate and revalidate

- `src/realbooks_cost_model/pricing/regional_adjustment.py`
- `src/realbooks_cost_model/geo/identity.py`
- `src/realbooks_cost_model/geo/geo_crosswalks.py`
- `data/reference/florida_county_pricing_zones.v1.csv`
- `data/reference/florida_rebased_state_multipliers.v1.csv`
- `reports/geographic_pricing_resolution_validation.md`
- `reports/grouped_validation_summary.md`
- normalization-v2, operational-outcome, evaluation, release, and calculator response paths

Geographic identity contract

1. Use a dated, versioned, hash-bound authorized HUD-USPS ZIP-to-county/CBSA/state snapshot or the repository's governed equivalent. Record quarter/vintage, source, retrieval/build metadata, and crosswalk method.
2. Treat ZIP as a validated string; preserve leading zeros and reject malformed values without integer coercion.
3. Retain all eligible cross-boundary rows and allocation ratios. Do not collapse a ZIP to the first/highest county, CBSA, or state without recording the selected method and losing ambiguity.
4. Verify entered state against every eligible ZIP-state allocation under a documented threshold/method. Block an impossible conflict. Return reason-coded ambiguity for multi-state or low-confidence cases instead of guessing.
5. Return resolved/eligible state, county, CBSA, precision, allocation values/method, vintage, confidence, and warnings through privacy-appropriate lineage.
6. Identity resolution alone has factor 1 and must not alter price, choose a pricing head, or turn a benchmark into a learned effect.
7. Public responses may expose only allowlisted region descriptors needed by the product. Do not expose private property/tenant IDs, source rows, local paths, or sensitive reviewer metadata.

Keep three concepts structurally separate

- `geographic_identity`: where the ZIP/state resolves; never a price change.
- `provisional_benchmark_overlay`: an explicitly labeled external/administrative comparison factor not learned from final-paid outcomes and not a recommendation.
- `learned_market_effect`: a versioned candidate estimated from eligible reviewed outcomes and applied only after evaluation and promotion.

The serving response, lineage, reports, and UI must not reuse one generic `regional_factor` field that hides these distinctions.

Current benchmark dispositions

- Keep current county-zone pricing factors at exactly 1.0 until compatible reviewed outcome evidence validates a difference.
- Keep the current undated/rebased state multiplier, if still present, labeled provisional benchmark only with source/version/blockers. It may support research comparison but cannot masquerade as observed market truth or a production adjustment.
- Synthetic rows, permit/administrative data, provider addresses, crosswalk allocations, source row counts, and mapping agreement are not rehab price outcomes.

Governed market challenger

1. Estimate time-normalized geographic residuals only from finalized, linked, reviewed, nonsynthetic, anomaly-cleared, compatible operational outcomes defined by Prompt 4.
2. Normalize time first under normalization v2. Do not let calendar composition become a market effect.
3. Compare against the accepted scope/category/finish/unit/component baseline and preserve amount basis. Do not learn geography from mapping errors or scope mix.
4. Construct separate labor and nonlabor candidates only where compatible evidence and external series exist. Never multiply one state/ZIP factor across labor, material, equipment, and all-in costs by default.
5. Where QCEW or construction PPI/Input-to-Industry data are used, bind geography, industry/component basis, effective period, publication vintage, and source version. Treat them as candidate covariates/benchmarks, not final-paid labels.
6. Shrink sparse effects toward factor 1.0 and expose independent support, date coverage, uncertainty, caps, and missingness. Do not fill unsupported ZIP/county factors from neighbors without an evaluated, explicit method.
7. Keep market identity and market-effect versions independently replaceable and hash-bound.

Leakage-resistant evaluation

- Compare the governed no-geography baseline against challenger variants on identical eligible observations and identical splits.
- Hold out by property/project, contractor/vendor, market/ZIP or higher geography, and future time as data supports. A repeated project/document/family may not cross partitions.
- Report overall and per-scope/market support, MAE, weighted MAE, signed error, underestimation, p90/p95 error, missingness/abstention, direction stability, and effect distribution/caps.
- Require minimum independent projects/properties/vendors/markets and date coverage from machine-readable governance, plus improved central and tail behavior and stable direction.
- Administrative consistency or in-sample fit is insufficient.

Promotion and null behavior

- This prompt builds/evaluates a challenger and a reviewer-ready promotion packet only. It must not fill in or approve a production-promotion record.
- If no qualifying outcomes exist or the challenger does not clear every governed criterion, record a deterministic `NOT_READY`/rejected/null result, keep learned geography weight zero/factor 1.0, and preserve the current governed serving result.
- Do not use a provisional benchmark to bypass insufficient outcomes.
- A future promotion would still require a reviewer-approved, versioned, hash-bound decision matching the trusted release/evaluation artifacts.

Regression and acceptance tests

Cover at least:

- leading-zero ZIP, invalid ZIP, unknown ZIP, state conflict, multi-state ZIP, cross-county/CBSA allocations, ratio totals/ties, and vintage/as-of selection;
- identity-only resolution produces no price change;
- identity, provisional benchmark, and learned effect are distinct in schemas/responses/exports;
- county factors remain 1.0 absent qualifying evidence;
- provisional state benchmark cannot become a recommended/learned factor;
- synthetic/permit/provider/crosswalk/row-count evidence is excluded from outcomes;
- time normalization precedes residual estimation and cannot double-adjust;
- labor/nonlabor incompatibility and no blanket factor application;
- property/vendor/market/ZIP/future split leakage prevention;
- insufficient support, unstable direction, worse tail error, missing vintage, and stale source all yield null/not-ready;
- a synthetic test fixture can demonstrate a valid promotion packet without modifying the real release decision;
- current governed release remains unpromoted unless a separately authorized real decision already exists.

Run focused identity, crosswalk, normalization, feedback-eligibility, regional-adjustment, grouped/future evaluation, serving/response, calculator/export, release, and privacy tests first; deterministic artifact/report checks; compileall; practical full suite; `git diff --check`; and final status/diff audit.

Final handoff

Return changed files; identity schema and snapshot/vintage used; benchmark versus learned-effect semantics; qualifying outcome/support counts; split design; baseline/challenger metrics; null or promotion-packet result; fail-then-pass regressions; all command results; source/acquisition blockers; and audit mismatches. Keep the diff uncommitted. Do not fetch/publish unauthorized data, approve a promotion, change real production factors/decisions, implement personalization, push, deploy, write to production data, or open a pull request.
```

### Independent review prompt to paste into a fresh Codex review

```text
Perform a read-only independent review of the uncommitted Original Prompt 6 geography diff. Do not edit, download/update external snapshots, regenerate release artifacts, format, commit, push, publish, deploy, write to a database, or approve a challenger.

Compare against the accepted calculator-UX checkpoint. Inspect identity/crosswalk schemas, factor types, normalization ordering, outcome eligibility, split construction, metrics, response/export integration, promotion packet, and tests. Report P0/P1/P2 findings with file-and-line evidence and a concrete ZIP or outcome counterexample.

Review especially:

1. ZIP is a string; leading zeros survive; all eligible cross-boundary allocations and vintage metadata are preserved.
2. State validation considers all eligible allocations under an explicit rule; impossible conflicts block; ambiguous/multi-state cases do not guess silently.
3. Identity resolution cannot change price through a default factor, hidden selection, benchmark fallback, cached state, or UI/export path.
4. Identity, provisional benchmark overlay, and learned market effect have distinct types, fields, lineage, labels, and serving behavior.
5. County factors stay 1.0 and undated/rebased state multipliers remain provisional unless real governed promotion evidence already exists.
6. Synthetic, permit, provider-address, crosswalk, mapping, administrative, and raw row-count records cannot act as market price truth.
7. Only compatible reviewed final outcomes enter residual learning; anomaly, censoring, tenant, unit/grain, amount-basis, and scope-growth rules from Prompt 4 hold.
8. Time normalization happens before geographic residual learning with correct vintage/as-of behavior and no double adjustment.
9. Labor and nonlabor sources/effects are compatible and no generic factor is spread across every component.
10. Split membership prevents property/project/document/family, contractor/vendor, market/ZIP, and future-time leakage on identical baseline/challenger rows.
11. Support counts independent entities, reports central and tail performance/direction/missingness, and cannot be inflated by duplicates.
12. Missing/weak/unstable/worse challenger evidence yields factor 1.0 or zero learned weight and a reason-coded NOT_READY result.
13. Test fixtures demonstrating promotion do not alter real manifests, decisions, reports, or public bundles.
14. Public lineage contains no private source rows, property/tenant IDs, paths, or personal reviewer data.

Run minimal read-only counterexamples for a leading-zero ZIP, multi-state ZIP, identity-only price invariance, duplicate outcome leakage, and insufficient-support challenger.

End with exactly `READY FOR CHECKPOINT` or `NOT READY FOR CHECKPOINT`. Ready requires no unresolved P0/P1/P2 identity, price-effect separation, leakage, outcome-eligibility, metric, privacy, promotion, or test finding.
```

Checkpoint commit subject: `feat: separate geography identity and market challenger`

---

## Stage 8 — Original Prompt 8: governed personalization research design

### Implementation prompt to paste into Codex

```text
Implement original Prompt 8 only: design and, where useful, prototype a disabled-by-default governed RealBooks account-spending personalization research layer. Do not production-promote or silently apply personalization.

Starting contract and preflight

- Start from the accepted geography checkpoint. Report root, branch, HEAD, applicable AGENTS.md, concise status, current baseline/market serving contracts, qualifying same-account reviewed-outcome support, and existing personalization-related code or configuration before editing.
- Read every accepted stage contract: serving/trust labels, runbook/release, normalization, mapping, operational outcomes, calculator UX, and geography identity/effect.
- Revalidate whether enough qualifying outcomes exist. If not, implement the design, eligibility/readiness logic, research-only interfaces, synthetic unit fixtures, and disabled UI/response behavior; do not invent a factor from sparse/manual/demo data.
- Add focused tests that prove the proposed 1.2 shortcut or a cross-account/sparse-history path is currently unsafe before implementing the corrected layer.

Core separation

Preserve these immutable, separately visible amounts:

1. `governed_baseline`: the eligible national/anchor estimate under accepted serving policy.
2. `market_adjusted_baseline`: the separately governed geography result, only if a learned market effect is itself eligible; otherwise the unchanged governed baseline with explicit geography status.
3. `personalized_candidate`: an optional same-account research comparison derived from eligible reviewed history.

Personalization can never mutate the baseline bytes, model prediction, market factor, training evidence, release artifact, or historical estimate. Turning it off must reproduce the exact accepted baseline response and fingerprint, not a rounded approximation.

Eligibility contract

An account-specific factor may use only outcomes that are:

- inside the same authenticated tenant/account boundary;
- linked to immutable estimates and the same governed controlled scope/variant/action or an explicitly compatible governed grouping;
- finalized/final-paid, reviewed, nonsynthetic, anomaly-cleared, and not censored;
- original-scope price outcomes with scope/quantity growth removed;
- compatible in unit, grain, amount/component basis, currency, finish/quality tier, market identity/effect, normalization method, and effective time;
- inside configured recency/date-coverage rules and bound to the exact source/model/policy/mapping/normalization/geography versions.

Exclude synthetic/demo records, manual overrides without outcomes, open projects, bids/quotes without qualifying outcomes, canceled/not-performed/lost work, unreviewed or rejected anomalies, duplicate documents, provisional benchmarks, unrelated markets/scopes, scope growth, and cross-account records.

Manual overrides may be shown as user preference evidence but are never sufficient to estimate, tune, unlock, or validate an account factor.

Factor method and sparse-data behavior

- Estimate a transparent ratio/residual under an auditable robust method. Document numerator, denominator, weights, caps, and compatibility basis. Do not hard-code Aaron's example 1.2.
- Count independent completed projects/properties/scopes and date/market coverage, not rows, repeated invoices, or multiple lifecycle stages of one outcome.
- Apply hierarchical/empirical shrinkage toward factor 1.0 so sparse accounts remain close to the governed baseline. Make the prior, effective sample support, cap/floor, and uncertainty visible and versioned.
- Set machine-readable minimum independent support and recency/date-coverage requirements. Do not choose thresholds to make current data pass; bind changes to normal governance review.
- Cap extreme factors and abstain on unstable direction, excessive uncertainty, source/version incompatibility, anomalous concentration, stale history, or material evaluation degradation.
- If insufficient, return factor 1.0 only as a no-personalization identity result with a reason-coded disabled/insufficient status. Do not label it a learned factor or personalized improvement.
- Keep account-level factor artifacts private and access-controlled. Public bundles, logs, reports, and tests may contain only synthetic/nonidentifying aggregate fixtures.

Research output and user experience

- Keep the feature disabled by default and unavailable in governed production behavior without a separate authorized promotion/feature decision.
- When an explicitly authorized research mode and qualifying factor exist, display the governed/market baseline and personalized candidate side by side. Show exact factor, method/version, support, time coverage, uncertainty/status, caps, exclusions, and reason.
- Never replace the baseline amount or apply personalization silently in table totals, notes, CSV/PDF, cached state, or adapter payloads.
- Notes/exports must identify personalization as a separate candidate and preserve the baseline fingerprint. A project can opt out and reproduce baseline exactly.
- A proposed 1.2 factor cannot appear unless the qualifying history and calculated/shrunk result actually produce 1.2 under the governed method.

Evaluation and promotion readiness

- Evaluate on future projects from the same account that were unavailable when the factor was estimated. Prevent the same property/project/document/outcome from entering both history and evaluation.
- Compare unpersonalized governed/market baseline versus personalized candidate on identical eligible future observations.
- Report MAE, weighted MAE, signed error, underestimation, p90/p95 error, missingness/abstention, factor stability, cap frequency, and performance by support band. Report account counts and independent projects, not private account identities.
- Require improved central and tail behavior, stable results across future periods/support bands, acceptable coverage/underestimation, and no cross-account leakage.
- Produce a reviewer-ready research packet only. No factor or feature becomes active without an explicit reviewer-approved, versioned, hash-bound decision and a separate authorized release. Hashes do not substitute for external authentication.
- If the real repository has insufficient qualifying accounts/outcomes, the correct result is `NOT_READY`, disabled behavior, and a documented evidence gap.

Regression and acceptance tests

Cover at least:

- a proposed hard-coded 1.2 factor is rejected;
- cross-account/tenant history cannot be read or joined;
- manual overrides, synthetic, quotes/open/canceled/scope-growth/unreviewed anomaly records are excluded;
- duplicate lifecycle/document rows do not increase support;
- scope/unit/grain/component/currency/market/time/version incompatibility abstains;
- sparse, stale, concentrated, unstable, and overly uncertain history returns disabled factor 1.0 with reasons;
- deterministic robust estimate, shrinkage toward 1.0, cap/floor, and support calculation on synthetic fixtures;
- personalization off reproduces exact baseline bytes/fingerprint;
- side-by-side research display/export never replaces the baseline or contaminates project totals;
- future-account split prevents temporal and entity leakage;
- insufficient real evidence produces NOT_READY and no real account artifact in tracked/public files;
- no automatic retraining, model mutation, geography mutation, promotion, or production write.

Run focused eligibility, tenant/privacy, operational-outcome, normalization/geography compatibility, robust-factor, calculator/export, evaluation split, serving/release, and readiness tests first; compileall; practical full suite; `git diff --check`; and final status/diff audit. All factor tests must use nonidentifying synthetic fixtures unless an authorized private test environment is already part of the repository workflow.

Final handoff

Return changed files; design/contract; current qualifying support and readiness verdict; eligibility exclusions; factor/shrinkage formula with a synthetic example; baseline byte-equivalence proof; future-evaluation design/results if real eligible data exists; fail-then-pass regressions; privacy analysis; all commands; remaining evidence/promotion blockers; and audit mismatches. Keep the diff uncommitted. Do not enable production personalization, use real account data in tracked/public artifacts, approve a factor, alter baseline/model/geography decisions, push, deploy, publish, write to production data, or open a pull request.
```

### Independent review prompt to paste into a fresh Codex review

```text
Perform a read-only independent review of the uncommitted Original Prompt 8 personalization diff. Do not edit, calculate/write real account artifacts, format, commit, push, publish, deploy, write to a database, or approve/enable personalization.

Compare against the accepted geography checkpoint. Trace eligibility, tenant access, outcome joins, compatibility, support counting, factor math, shrinkage/caps, UI/export behavior, future evaluation, readiness/promotion controls, and tests. Report P0/P1/P2 findings with file-and-line evidence and a concrete synthetic counterexample.

Review especially:

1. Governed and market-adjusted baselines remain immutable and separately visible; personalization off reproduces exact bytes/fingerprint.
2. No hard-coded 1.2 or manual-override shortcut can create/unlock/tune a factor.
3. Tenant/account isolation is enforced before queries/joins/caches; cross-account leakage is impossible in computation, reports, errors, and tests.
4. Only linked, final-paid, reviewed, nonsynthetic, anomaly-cleared, uncensored, original-scope compatible outcomes qualify.
5. Scope/quantity growth, quotes/bids, open/canceled/lost work, duplicates, provisional benchmarks, and incompatible time/market/unit/grain/component/currency/version data are excluded.
6. Support counts independent projects/properties/scopes and date coverage, not multiple invoices/events/rows from one outcome.
7. Sparse factors shrink toward 1.0 under a documented deterministic method; thresholds, caps, floors, uncertainty, and reasons are versioned and visible.
8. Insufficient/stale/unstable/concentrated history returns disabled/no-personalization factor 1.0 without claiming a learned improvement.
9. UI, project totals, notes, CSV/PDF, caches, and adapter payloads never silently replace the baseline with the candidate.
10. Future-account evaluation is truly forward-looking and keeps properties/projects/documents/outcomes out of both history and test; baseline and candidate rows are identical.
11. Metrics include bias/tails/missingness/support bands and do not cherry-pick accounts where personalization happens to work.
12. No real tenant/account factors or identifiers enter tracked/public artifacts, fixtures, logs, reports, or bundles.
13. Current evidence insufficiency remains NOT_READY; a synthetic passing fixture cannot change the real release/feature decision.
14. No automatic retraining, baseline/geography mutation, reviewer decision fabrication, production enablement, or external write exists.

Run minimal read-only synthetic counterexamples for cross-account leakage, duplicate-event support inflation, sparse shrinkage, baseline byte equivalence, and future-split leakage.

End with exactly `READY FOR CHECKPOINT` or `NOT READY FOR CHECKPOINT`. Ready requires no unresolved P0/P1/P2 tenant, eligibility, baseline-integrity, mathematical, leakage, privacy, UI/export, promotion, or test finding.
```

Checkpoint commit subject: `feat: add governed personalization research design`

---

## Final program-level review after Stage 8

After all stage checkpoints exist, use this optional final read-only audit before any push or pull request:

```text
Perform a read-only program-level audit of all checkpoint commits from the accepted Prompt 1 base through Original Prompt 8. Do not edit, commit, push, deploy, publish, write to a database, or open a pull request.

Verify cross-stage contract coherence, not just each isolated diff:

- one centralized serving/promotion policy and exact trust labels across private/public loaders, UI, notes, CSV/PDF, reports, and bundle;
- governed fail-closed behavior for every unpromoted head/component/factor/personalization layer;
- raw nominal evidence preservation and compatible bitemporal normalization without leakage or double adjustment;
- scope decisions, taxonomy, and downstream invalidation are deterministic and historical review is immutable;
- operational outcome stages, tenant boundaries, anomaly review, and zero-automatic-learning rules remain intact;
- calculator state invalidation, evidence/range semantics, reconciliation, privacy, and accessibility are coherent;
- geography identity, benchmark, and learned effect remain distinct;
- personalization remains separate, private, visible, optional, and NOT_READY when evidence is insufficient;
- documentation/runbook/release/public bundle accurately represent the final contracts;
- no test or fixture silently rewrote real decisions/artifacts or bypassed an authorized prerequisite.

Run the final documented focused matrix, full suite if practical, release/local preflight, authorized bundle check or exact BLOCKED result, documentation semantics, artifact governance, compileall, and `git diff --check`. Review the commit range and final status for unrelated files, private data, generated drift, and secrets.

Report P0/P1/P2 findings with file-and-line evidence, cross-stage invariant results, exact commands, blocked prerequisites, and one verdict: `READY FOR HUMAN RELEASE REVIEW` or `NOT READY FOR HUMAN RELEASE REVIEW`. This verdict does not itself authorize a push, bundle publication, deployment, production database write, promotion decision, or pull request.
```

## Stop conditions

Do not advance to the next stage when any of these is true:

- independent review says `NOT READY FOR CHECKPOINT`;
- the current diff is not understood or overlaps unrelated user work;
- a focused regression fails for a newly introduced reason;
- a production-promotion, publication, deployment, external download, or database write would be required without explicit authority;
- private inputs or authorized artifacts are missing and implementation has replaced the block with fabricated or synthetic release evidence;
- current release truth and docs/public bundle disagree;
- the stage has silently implemented a later prompt.

The safe outcome is often an explicit abstention, `NOT_READY`, or `BLOCKED` result with exact prerequisites. That is a successful governance outcome, not a test failure to route around.
