# Decision memo — git-history scrub of `reports/seed_workbook_inventory.md`

Status: **RESOLVED — Option 2 (accept exposure), Raymond, 2026-07-11.**
Prepared 2026-07-10 by the next-steps execution loop (prepare-only per its
§1 carve-out; no rewrite was executed, and none will be).

## What happened

`reports/seed_workbook_inventory.md` — a 486-line cell-by-cell dump of the
private `BRRRS Calculator (1).xlsx` workbook — was accidentally tracked via
the `!reports/*.md` gitignore re-include, despite its own header claiming it
was gitignored. It was untracked on 2026-07-10 (commit `1e82558`) and is now
explicitly ignored, **but it remains in git history** on both remotes
(`origin` = RealBooks-Inc, `personal-origin` = rodian-floyd24), from commit
`ce760aa` ("Snapshot working tree before 8AM demo stabilization") onward.

## Exposure assessment

- Content: a generic rehab cost-guide template ("123 Main Street", typical
  kitchen/bath/roof costs) — **no client transactions, no amounts from
  Aaron's book, no addresses**.
- PII: workbook metadata names a third party (`lastModifiedBy='Shehzad
  Sadruddin'`, `creator='dell'`) — the workbook's original author, not a
  RealBooks client.
- Both repos are private (organization + personal). The exposure is
  therefore: private-workbook *structure* + one third-party name, visible to
  anyone with read access to either repo's history.

## Option 1 — rewrite history (`git filter-repo`)

Removes the file from every commit. **Irreversible and disruptive.**

Exact invocation (run in a fresh clone, never the working repo):

```bash
pip install git-filter-repo
git clone --mirror git@github.com:RealBooks-Inc/realbooks-regional-cost-model.git scrub.git
cd scrub.git
git filter-repo --invert-paths --path reports/seed_workbook_inventory.md
git push --force --mirror git@github.com:RealBooks-Inc/realbooks-regional-cost-model.git
# repeat both steps for git@github.com:rodian-floyd24/realbooks-regional-cost-model.git
```

Blast radius — read before choosing this:

- **Every commit SHA after `ce760aa` changes** on both remotes. All local
  clones (Raymond's, Aaron's, CI caches) must be re-cloned or hard-reset;
  any open PR/branch based on old SHAs must be rebased.
- GitHub may retain cached views until Support is asked to run garbage
  collection; forks (none known) would keep the old history.
- The decision-attribution records in ADRs/loop logs that cite commit SHAs
  (e.g. `docs/adr/0011*`, loop status JSONs) will reference SHAs that no
  longer exist — the *documents* stay accurate as history, but `git show`
  on cited SHAs will fail. An addendum noting the rewrite date is advised.

## Option 2 — accept the exposure

Keep history as is. Rationale: content is a template with no client data;
both repos are private; the third-party name is workbook metadata of the
template's original author. Cost: the name and template structure stay in
history permanently.

## Recommendation (non-binding)

Option 2, unless RealBooks policy or the workbook's provenance (was it
shared under NDA?) says otherwise — the disruption of a two-remote rewrite
outweighs the low sensitivity of a template dump. If Option 1 is chosen,
coordinate a freeze window: no pushes between the mirror clone and the
force-push, then everyone re-clones.

## Decision

- [ ] Option 1 — rewrite both remotes (owner: ______, date: ______)
- [x] Option 2 — accept exposure (owner: Raymond, date: 2026-07-11)

**Decision recorded:** Option 2 accepted on the basis that the file is a
generic rehab template in two private repos with no client data; the decision
assumes no NDA/provenance obligation on the source workbook. No history
rewrite (`git filter-repo`) was or will be run under this decision. The file
stays untracked and explicitly gitignored (done 2026-07-10). If an
NDA/provenance obligation on the source workbook later surfaces, this
decision must be revisited via Option 1.
