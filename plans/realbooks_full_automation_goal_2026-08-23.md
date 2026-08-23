# Full automation goal — remaining RealBooks program

Use this only after Prompt 1 is independently accepted and locally committed and after restarting Codex with the project-scoped `realbooks_reviewer` agent installed.

```text
Execute the remaining RealBooks implementation program from beginning to final cross-stage audit using:

`plans/realbooks_codex_sequential_handoff_prompts_2026-08-23.md`

as the controlling specification.

Operate as the primary implementation and orchestration agent. After every stage, spawn the project-scoped `realbooks_reviewer` subagent as the independent read-only code-review lane. Wait for its verdict, correct all findings, and repeat review until the stage is accepted or a genuine stop condition is reached.

## Preconditions

1. Confirm repository root, branch, HEAD, applicable AGENTS.md, and complete working-tree status.
2. Confirm Prompt 1 has passed validation, received an independent `READY_FOR_CHECKPOINT` verdict, and is present in a local checkpoint commit.
3. Confirm `.codex/agents/realbooks-reviewer.toml` is loaded as the `realbooks_reviewer` custom agent with `sandbox_mode = "read-only"`.
4. Confirm subagents are enabled and at least one subagent thread is available.
5. Confirm the active main-agent permission boundary is workspace-only.
6. Confirm Auto-review for sandbox approvals is enabled when supported, but do not confuse approval Auto-review with code review.
7. If any precondition fails, stop before implementation with an exact `BLOCKED_PRECONDITION` report.

## Execution order

Run sequentially, never concurrently:

1. Stage 2 — Original Prompt 7
2. Stage 3 — Original Prompt 3
3. Stage 4 — Original Prompt 5
4. Stage 5 — Original Prompt 4
5. Stage 6 — Original Prompt 2
6. Stage 7 — Original Prompt 6
7. Stage 8 — Original Prompt 8
8. Final program-level review

## Per-stage implementation loop

For each stage:

1. Read the stage's complete implementation prompt and complete independent-review prompt from the controlling specification.
2. Record the stage base SHA, branch, tracked/untracked status, applicable contracts/artifacts, and focused test baseline.
3. Require a clean tracked tree at stage start. Preserve and record unrelated untracked files; never stage or alter them.
4. Revalidate all claimed defects at the current HEAD. Do not implement findings that no longer reproduce.
5. Add or identify focused regression tests before the correction. Demonstrate the expected failure reason.
6. Implement only the current stage.
7. Run focused tests first, followed by the stage matrix and practical full suite.
8. Separate new failures, pre-existing failures, environment limitations, and correctly blocked authorization/artifact checks.
9. Run `git diff --check` and audit the complete uncommitted diff.
10. Do not commit yet.

## Mandatory independent review loop

1. Spawn a new `realbooks_reviewer` subagent after implementation. Do not reuse a prior reviewer thread for a new review cycle.
2. Give the reviewer:
   - the stage name and base SHA;
   - the exact stage implementation prompt;
   - the exact stage-specific independent-review prompt;
   - the implementation's changed-file list and claimed test results;
   - instructions to inspect the actual uncommitted diff and affected unchanged code directly.
3. Wait for the reviewer to finish.
4. Verify the reviewer performed no writes and returned exactly one final verdict.
5. If `VERDICT: NOT_READY_FOR_CHECKPOINT`:
   - address every P0, P1, and P2 finding within the current stage;
   - add or strengthen regression coverage for the finding;
   - rerun the smallest decisive tests and stage validation;
   - run `git diff --check`;
   - spawn a fresh `realbooks_reviewer` for a new independent review.
6. Continue until `VERDICT: READY_FOR_CHECKPOINT` or a genuine stop condition occurs.
7. Do not reinterpret, summarize away, downgrade, or ignore a reviewer finding merely to advance.
8. If materially the same unresolved finding is returned twice after attempted corrections, stop with `BLOCKED_REVIEW_FINDING`, preserving the uncommitted diff and all evidence.

## Checkpoint and transition

After and only after `VERDICT: READY_FOR_CHECKPOINT`:

1. Re-run final status and diff checks.
2. Confirm unrelated untracked files are unchanged and excluded.
3. Stage only current-stage files. Never use a broad add command that captures pre-existing untracked files.
4. Create one local checkpoint commit with the stage-specific subject from the controlling specification.
5. Record the commit SHA, committed paths, tests, reviewer verdict, and remaining blockers in a program ledger under a nonprivate tracked documentation path if the stage specification permits it; otherwise keep the ledger in the final response.
6. Confirm the tracked tree is clean after the commit.
7. Proceed to the next stage from that exact SHA.

## Authorization boundaries

Authorized:
- read and inspect the repository;
- make current-stage workspace changes;
- create tests and local temporary fixtures;
- run non-destructive local validation;
- spawn read-only reviewer subagents;
- create one local checkpoint commit after independent acceptance.

Not authorized:
- push or force-push;
- deploy;
- publish, upload, or weaken a public bundle;
- open a pull request;
- write to a development or production database;
- use production credentials;
- fetch or import unauthorized private data;
- delete or rewrite unrelated work;
- rewrite historical decisions/evaluations;
- approve mappings, heads, market factors, personalization factors, or releases on behalf of a human;
- bypass a blocked prerequisite or fabricate evidence;
- use Full Access, `danger-full-access`, `approval_policy = "never"`, or `--yolo`.

Auto-review is not an authorization expansion. If an approval reviewer denies an action, use a materially safer in-scope alternative or stop. Never route around the denial.

## Stop conditions

Stop and preserve state when:
- a precondition is false;
- the dedicated reviewer is unavailable or not read-only;
- review returns an unresolved repeated finding;
- unrelated tracked work overlaps the stage;
- required private/authorized evidence is missing;
- a human governance decision is required;
- an external/destructive action is required;
- a check can pass only by weakening policy or fabricating an artifact;
- the current stage would need work owned by a later stage;
- tracked state cannot be safely checkpointed without capturing unrelated files.

Use one exact blocker label:
- `BLOCKED_PRECONDITION`
- `BLOCKED_REVIEW_FINDING`
- `BLOCKED_AUTHORIZATION`
- `BLOCKED_MISSING_ARTIFACT`
- `BLOCKED_UNRELATED_WORK`
- `BLOCKED_HUMAN_DECISION`

An accurate abstention, `NOT_READY`, or `BLOCKED` result is a successful governance outcome. It is not permission to weaken the gate.

## Final program review

After all seven stage checkpoints:

1. Spawn a fresh `realbooks_reviewer` with the final program-level review prompt from the controlling specification.
2. Review the complete commit range from the accepted Prompt 1 checkpoint through the final stage.
3. Correct cross-stage P0/P1/P2 findings through a final uncommitted correction, re-run affected tests, and repeat with a fresh reviewer.
4. If accepted, create one final local audit-fix checkpoint only when corrections were necessary; otherwise create no empty commit.
5. Do not convert the reviewer verdict into production authorization.

## Definition of complete

Complete only when:
- every stage has an accepted local checkpoint or the program stopped at a genuine labeled blocker;
- each completed stage has a separate read-only reviewer verdict;
- the final program-level review is accepted;
- final tests, release/local preflight, documentation truth, artifact governance, compileall, and `git diff --check` have been reported;
- public-bundle validation is passed only with authorized prerequisites or accurately reported blocked;
- all checkpoint SHAs and remaining production blockers are listed;
- no push, deployment, publication, database write, human decision fabrication, or pull request occurred.

Continue autonomously across stages and review corrections. Do not pause for routine in-scope workspace edits, tests, read-only reviewer spawning, or accepted local checkpoint commits. Pause only at the explicit stop conditions above.
```
