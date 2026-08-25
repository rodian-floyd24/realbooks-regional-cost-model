# Unified Pricing Operator Runbook

<!-- BEGIN GENERATED UNIFIED PRICING RELEASE TRUTH -->
## Unified pricing release truth (generated)

- Release: `unified-pricing-release.2026-08-19.v2` (effective `2026-08-19`).
- Governance policy: `unified-pricing-governance.2026-08-23.v2`; current release facts remain authoritative in the hash-bound release manifest.
- Model: `unified-source-aware-pricing-hierarchy.v2`; canonical evidence contract `canonical-pricing-evidence.v1`; evaluation `unified-pricing-head-evaluation.v1`.
- Private-local required assets: model `artifacts/unified_pricing_estimator.v1.json` via `REALBOOKS_UNIFIED_PRICING_MODEL`; evidence `data/processed/pricing/canonical_pricing_evidence.v1.csv` via `REALBOOKS_CANONICAL_PRICING_EVIDENCE`; dispositions `data/processed/pricing/unified_pricing_dispositions.v1.csv` via `REALBOOKS_UNIFIED_PRICING_DISPOSITIONS`; evaluation `data/processed/pricing/unified_pricing_evaluation.v1.json` via `REALBOOKS_UNIFIED_PRICING_EVALUATION`; release `data/manifests/unified_pricing_release.v2.json` via `REALBOOKS_UNIFIED_PRICING_RELEASE` with digest `REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256`; state multipliers `data/reference/florida_rebased_state_multipliers.v1.csv` via `REALBOOKS_STATE_MULTIPLIERS`; governance policy `data/policies/unified_pricing_governance.v1.json`.
- Population: 13,520 source records, 53,191 target-aware evidence records, 19,552 estimator-admitted, and 33,639 excluded.
- Source populations (source/evidence): Insurance 11,649/51,208; Faster Freedom 56/168; K5 1,202/1,202; RealBooks 613/613.
- Insurance mapping status: All Insurance families were deterministically reconciled and governed; three are currently approved for pricing and the remaining 11,515 are safely quarantined pending review. Current review evidence records 0 human-reviewed decisions; 0 human-reviewed approvals.
- Calculator: `unified-pricing-calculator.v8`; allowance calculation `unified-pricing-allowance.v6`; contingency `0.10`; default trust mode `governed_recommendation`.
- Public lookup disclosure: `public-pricing-lookup-disclosure.v1`; minimum 3 rows and 3 independent families; singleton cells `forbidden`; published levels `namespace_action_unit`; complementary suppression `single_non_overlapping_hierarchy_level_only`.
- Public choice disclosure: `public-pricing-choice-disclosure.v1`; minimum 3 rows and 3 independent families on the exact sanitized projection; singleton projections `forbidden`; descriptions `omit_row_descriptions`; identifiers `sha256_of_sanitized_public_projection`.
- Public value coarsening: `public-pricing-value-coarsening.v1`; monetary bucket `5.00`; labor-productivity bucket `0.25`; private-target reproduction `forbidden`.
- `base_unit_cost`: class `rejected`, evaluation `not_promoted`, production promotion `absent`; internal-research label `Candidate estimate`.
- `scope_job_cost`: class `prior_only`, evaluation `not_promoted`, production promotion `absent`; internal-research label `Planning prior`.
- Production-promoted heads: none.
- Governed recommendation mode fails closed for the current product heads; it returns no recommended monetary result without a valid reviewer-approved, versioned, hash-bound promotion record.
<!-- END GENERATED UNIFIED PRICING RELEASE TRUTH -->

This is Aaron's single operator path for the unified RealBooks pricing
candidate. Run every command from the repository root in a Python 3.11+
environment. This workflow grants no automatic authority to promote a product
head. Current status comes only from
the generated release-truth block and hash-bound release manifest. A successful
check is evidence of integrity, not approval to publish, promote, deploy, or
write to a database.

## 1. Install and identify the release

Prerequisites are a normal Git clone, Python 3.11+, and dependencies installed
from the project source of truth:

```bash
python -m pip install -e ".[dev]"
git status --short
python scripts/build_unified_pricing_release.py --check
python scripts/check_unified_pricing_documentation.py
```

Expected output says the release is current without private inputs and that the
generated documentation truth blocks validate. Stop if tracked files are
unexpectedly modified, the release/report differs, or documentation contradicts
the release. Ordinary CI runs these non-publishing checks. It is not an
authorized release lane.

The procedural source of truth is
`data/policies/unified_pricing_governance.v1.json`. Current counts, head
classifications, evaluation decisions, and promotion state come only from
`data/manifests/unified_pricing_release.v2.json`. The release binds the policy
hash so neither file silently replaces the other.

## 2. Respect public and private boundaries

Tracked contracts, aggregate manifests/reports, the 50-state benchmark table,
and this runbook are public-safe repository inputs. Canonical row evidence,
disposition rows, the serialized estimator, detailed evaluation artifacts,
source workbooks/exports, human review ledgers, and publication-authorization
records are private or locally authorized inputs. Keep them in their documented
ignored locations; never copy them into reports, fixtures, logs, or a public
bundle.

Public bundle lineage is an explicit allowlist: versions and SHA-256 digests for
the model, evaluation, canonical evidence, dispositions, release manifest,
state table, governance policy, bundle contract, scope bridges/catalogs, and
source artifacts. It excludes filesystem paths, private artifact names, raw
source codes and locators, source-row IDs, tenant/account/project/property/vendor
IDs, addresses, credentials, and reviewer contact details.

The generated release-truth block lists the exact public lookup disclosure and
value-coarsening policy versions, minimum support, and bucket widths. Lower-
support cells and choices with no remaining disclosed fallback are omitted.
The builder reconstructs the entire private model and disposition core from the
retained canonical evidence bytes before using any aggregate, support count, or
choice. Only governed interior bucket points that differ from every admitted
private target value may be serialized; if all candidates collide, the cell is
omitted. The builder, closed contract, release, manifest, and loader enforce
these controls; publication authorization cannot waive them.

SHA-256 checks detect missing, stale, inconsistent, and dependency-tampered
records. They do not authenticate a coherent rewrite of both a manifest and its
hashes. Production authenticity needs an external signature or attestation.

## 3. Validate ingestion, time, lineage, and drift

Before using private data, confirm access is authorized and read-only where
applicable. Never substitute synthetic data for a missing governed source.
Validate source contracts and current artifacts without writing:

```bash
set -euo pipefail
export REALBOOKS_REHAB_EXPORT="$PWD/data/private/realbooks_rehab_development_reconstructed_613_2026-08-18.v2.json"
: "${REALBOOKS_REHAB_EXPORT:?Set the authorized hash-pinned RealBooks export path}"
test -f "$REALBOOKS_REHAB_EXPORT"
python scripts/build_insurance_scope_mapping.py --check
python scripts/build_canonical_pricing_evidence.py --check \
  --realbooks-export "$REALBOOKS_REHAB_EXPORT" \
  --require-source insurance_2026_q2 \
  --require-source faster_freedom \
  --require-source k5 \
  --require-source realbooks
python scripts/build_data_snapshot.py --check
```

Expected results reconcile source counts and hashes with
`data/manifests/unified_pricing_source_inputs.v1.json`; every row receives a
deterministic admission/exclusion disposition. Missing required input, schema or
hash drift, invalid as-of lineage, or synthetic substitution is a hard stop.

The current canonical contract preserves effective-period, publication-vintage,
and source lineage, and the normalization-v2 evaluation contract is implemented.
The current four-source population has zero rows eligible for an identical
nominal/time-only/market-only/time-plus-market comparison, so the governed
conclusion is `NOT_READY_NO_IDENTICAL_FOUR_ARM_ELIGIBLE_EVIDENCE`; no temporal
or market factor is promoted or applied. Faster Freedom retains its governed
CPI restatement, Insurance Q2 2026 is current-costbook evidence, K5 remains
nominal, and RealBooks allowance snapshots are not price-effective dates. Never
infer missing dates or factors to make the normalization report pass.

## 4. Review scope mapping without inventing approval

The generated release-truth block lists the deterministic base-mapping family,
rule-approval, quarantine, human-decision, and human-approval counts. Recompute
them from the release; do not copy them into a decision ledger as evidence of
review.

```bash
set -euo pipefail
export REALBOOKS_INSURANCE_SCOPE_DECISIONS="$PWD/data/private/insurance_costbook/insurance_mapping_reviewed_decisions.xlsx"
: "${REALBOOKS_INSURANCE_SCOPE_DECISIONS:?Set the authorized reviewed decision workbook path}"
python scripts/build_insurance_scope_mapping.py --check
python scripts/compile_insurance_scope_decisions.py \
  --decisions "$REALBOOKS_INSURANCE_SCOPE_DECISIONS" \
  --check
```

The second check may correctly report that no accepted human-decision artifact
exists. The expanded v2 reviewer workflow and configuration-driven presentation
taxonomy are implemented, but a reviewer must still edit a distinct private
decision input; automation must not fill reviewer identity, rationale, or
approval. Unknown or unreviewed mappings fail closed, and the three historical
rule approvals are not human approvals.

For the additive v2 append-only decision ledger, the operator must obtain the
current decision-set SHA-256 from an independent authorized control and export
it as `REALBOOKS_SCOPE_DECISION_SET_SHA256` before inspection, governance-state
generation, canonical rebuild, or release validation. Do not derive this value
from the ledger or its tracked aggregate state in the same run. When the
variable is absent, the tools trust only the canonical empty decision set; a
non-empty ledger, or a missing ledger for a trusted non-empty set, fails closed.

## 5. Build canonical evidence only in an authorized local lane

The no-write check above is the default. A deliberate local rebuild is allowed
only when every required source is present, authorized, contract-valid, and
hash-matched. The operator must explicitly supply private RealBooks inputs when
they are intended; their absence must remain visible. The write form is:

```bash
set -euo pipefail
: "${REALBOOKS_REHAB_EXPORT:?Set the authorized hash-pinned RealBooks export path}"
test -f "$REALBOOKS_REHAB_EXPORT"
python scripts/build_canonical_pricing_evidence.py \
  --realbooks-export "$REALBOOKS_REHAB_EXPORT" \
  --require-source insurance_2026_q2 \
  --require-source faster_freedom \
  --require-source k5 \
  --require-source realbooks \
  --overwrite
```

Expected outputs are the ignored canonical evidence CSV and aggregate summary
under `data/processed/pricing/`. Stop on any missing source, hash/count/schema
drift, unit/grain/namespace incompatibility, or privacy-boundary failure.
`--allow-partial` is diagnostic-only with `--check`; it cannot write a release
artifact.

## 6. Train and evaluate identical compatibility-head holdouts

Training and evaluation are one deterministic command so candidate and baseline
see the identical leakage-group holdout. To verify existing artifacts:

```bash
python scripts/train_unified_pricing_estimator.py \
  --input data/processed/pricing/canonical_pricing_evidence.v1.csv \
  --model-output artifacts/unified_pricing_estimator.v1.json \
  --evaluation-output data/processed/pricing/unified_pricing_evaluation.v1.json \
  --dispositions-output data/processed/pricing/unified_pricing_dispositions.v1.csv \
  --head-summary-output data/processed/pricing/unified_pricing_head_evaluation.v1.csv \
  --head-report-output reports/unified_pricing_head_evaluation.v1.md \
  --check
```

Expected output verifies deterministic model, evaluation, disposition, summary,
and report bytes. Current head classifications and decisions appear only in the
generated release-truth block and release manifest. A candidate classification,
favorable metric, or passing check is never a production promotion.

## 7. Review and promote only through a separate decision

A production head needs a reviewer-approved, versioned promotion record bound
to the exact compatibility partition, release/evaluation versions, and every
required artifact hash. The release operator cannot create that approval. The
record must clear all production blockers and use the governed reviewer role.
Without a validated record ingested through a supported path, governed mode
must abstain with no recommended monetary result.

This repository does not currently implement production-promotion packet
ingestion. `--from-local` always rebuilds candidate policies without a
production-promotion record, and the tracked release validator rejects a
manually inserted current-product promotion. Therefore an approved packet is a
hard operator stop: do not claim that `--from-local` consumed it, do not edit a
promotion into the manifest, and do not proceed to public construction. A
separate controlled change must first implement an independently anchored,
versioned, hash-bound promotion-record input and its negative tests.

The following commands rebuild and verify only the unpromoted aggregate
candidate from exact local artifacts:

```bash
python scripts/build_unified_pricing_release.py --from-local
python scripts/build_unified_pricing_release.py --check
python scripts/build_unified_pricing_release.py --local-preflight
```

`--from-local` writes the tracked aggregate manifest/report; it cannot ingest or
create a promotion. Review their diff. `--local-preflight` additionally hashes
and reconciles all private local inputs. Missing private inputs are an
actionable local-preflight block, not permission to weaken the clean-clone
check.

## 8. Construct, authorize, validate, and retrieve a public bundle

These are distinct gates:

1. Construction derives the allowlisted bundle from validated private bytes.
2. Authorization is an independently supplied, versioned, hash-bound human
   record for the exact release and artifact hashes.
3. Validation recomputes the authorized bundle/manifest bytes and compares them.
4. Publication/upload is an external action and is never automatic.
5. Retrieval places the exact published bundle/manifest into the deployment
   checkout and supplies the independently distributed manifest digest.

The authorized release operator uses a mounted, access-controlled artifact
store at a concrete release directory. The authorization SHA-256 and later
deployment-manifest SHA-256 must arrive through an independent trusted channel,
not from the files beside them. The authorization trust anchor is the ordinary
SHA-256 of the authorization record's exact file bytes; there is no JSON
canonicalization, whitespace normalization, or newline rewriting. Verify the
independently received digest against those exact bytes before construction:

```bash
set -euo pipefail
export REALBOOKS_AUTHORIZED_ARTIFACT_STORE=/srv/realbooks/authorized-pricing/unified-pricing-release.2026-08-19.v2
export REALBOOKS_PUBLICATION_AUTHORIZATION_RECORD=/srv/realbooks/private-approvals/public-pricing-publication.v2.json
: "${REALBOOKS_PUBLICATION_AUTHORIZATION_SHA256:?Supply the independently distributed authorization SHA-256}"
python scripts/build_public_pricing_calculator_bundle.py \
  --verify-authorization-only \
  --authorization-record "$REALBOOKS_PUBLICATION_AUTHORIZATION_RECORD" \
  --authorization-record-sha256 "$REALBOOKS_PUBLICATION_AUTHORIZATION_SHA256"
mkdir -p "$REALBOOKS_AUTHORIZED_ARTIFACT_STORE"
python scripts/build_public_pricing_calculator_bundle.py \
  --bundle "$REALBOOKS_AUTHORIZED_ARTIFACT_STORE/unified_pricing_calculator_bundle.v2.json" \
  --manifest "$REALBOOKS_AUTHORIZED_ARTIFACT_STORE/unified_pricing_calculator_bundle.v2.manifest.json" \
  --authorization-record "$REALBOOKS_PUBLICATION_AUTHORIZATION_RECORD" \
  --authorization-record-sha256 "$REALBOOKS_PUBLICATION_AUTHORIZATION_SHA256"
python scripts/build_public_pricing_calculator_bundle.py --check \
  --bundle "$REALBOOKS_AUTHORIZED_ARTIFACT_STORE/unified_pricing_calculator_bundle.v2.json" \
  --manifest "$REALBOOKS_AUTHORIZED_ARTIFACT_STORE/unified_pricing_calculator_bundle.v2.manifest.json" \
  --authorization-record "$REALBOOKS_PUBLICATION_AUTHORIZATION_RECORD" \
  --authorization-record-sha256 "$REALBOOKS_PUBLICATION_AUTHORIZATION_SHA256"
```

If the record or exact authorized bundle is absent, the expected result is
`public bundle BLOCKED`. Do not generate, overwrite, publish, upload, or weaken a
bundle merely to turn that result green. This repository currently has no
authorized v2 publication record, so public-bundle construction/check and
deployment smoke are blocked pending that artifact.

## 9. Preflight and smoke the exact application asset lane

Public deployment is the default and cannot fall back to private artifacts.
The staging command copies bytes from the mounted authorized store, validates
the independent manifest trust anchor and every bundle binding, and only then
installs them in the deployment checkout. The application must be started only
through the fail-closed entrypoint, which runs the exact configured-lane smoke
before replacing itself with Streamlit:

```bash
set -euo pipefail
export REALBOOKS_AUTHORIZED_ARTIFACT_STORE=/srv/realbooks/authorized-pricing/unified-pricing-release.2026-08-19.v2
export REALBOOKS_DEPLOYMENT_ASSET_DIR="$PWD/artifacts/public"
: "${REALBOOKS_PUBLIC_PRICING_BUNDLE_MANIFEST_SHA256:?Supply the independently distributed deployment-manifest SHA-256}"
python scripts/stage_public_pricing_deployment.py \
  --source-bundle "$REALBOOKS_AUTHORIZED_ARTIFACT_STORE/unified_pricing_calculator_bundle.v2.json" \
  --source-manifest "$REALBOOKS_AUTHORIZED_ARTIFACT_STORE/unified_pricing_calculator_bundle.v2.manifest.json" \
  --expected-manifest-sha256 "$REALBOOKS_PUBLIC_PRICING_BUNDLE_MANIFEST_SHA256" \
  --destination-dir "$REALBOOKS_DEPLOYMENT_ASSET_DIR"
export REALBOOKS_PRICING_ASSET_MODE=public_deployment
export REALBOOKS_PUBLIC_PRICING_BUNDLE="$REALBOOKS_DEPLOYMENT_ASSET_DIR/unified_pricing_calculator_bundle.v2.json"
export REALBOOKS_PUBLIC_PRICING_BUNDLE_MANIFEST="$REALBOOKS_DEPLOYMENT_ASSET_DIR/unified_pricing_calculator_bundle.v2.manifest.json"
export REALBOOKS_STATE_MULTIPLIERS=data/reference/florida_rebased_state_multipliers.v1.csv
python scripts/run_unified_pricing_app.py -- --server.headless true
```

Preflight uses the same configuration as the app. It validates the bundle,
manifest, publication authorization, release/model/evaluation/evidence/
disposition/state/policy/contract bindings, and privacy allowlist before users
can open the app. Smoke must find one internal-research result with the exact
release-derived trust label, one governed abstention with blockers and no
monetary result, and a changed fingerprint after quantity changes. Missing,
stale, mismatched, private, or unauthorized input exits nonzero with a
path-free actionable reason. Only after those checks pass does the launcher
create a one-process, inherited preflight attestation and replace itself with
Streamlit. Direct Streamlit execution has no such descriptor and stops before
rendering the application; setting an environment variable alone cannot forge
the launcher proof.

Authorized local research uses a different explicit lane:

```bash
set -euo pipefail
export REALBOOKS_PRICING_ASSET_MODE=private_local
python scripts/build_unified_pricing_release.py --local-preflight
python scripts/run_unified_pricing_app.py -- --server.headless true
```

Public variables are rejected in private mode and private model/evidence/
disposition/release overrides are rejected in public mode. There is no legacy,
synthetic, or cross-lane fallback.

## 10. CI, source archives, and release-lane checks

Ordinary CI runs compile, artifact governance, data-snapshot provenance,
release truth, documentation, and the test suite from a normal clone. A
documented Git-less archive runs:

```bash
python scripts/check_source_archive.py
```

Archive validation skips only Git ancestry and tracked-file enumeration because
`.git` is absent; it still checks a portable pytest matrix, release
inputs/report, documentation truth and links, artifact governance, snapshot
declarations/hashes/shapes, and compiled Python. A direct `pytest -q` from the
documented archive also passes, with explicitly reasoned skips for the tests
that construct or assert a normal Git worktree. It must never convert an
integrity check into an unconditional pass.

An authorized release lane adds private local preflight, authorized public
bundle validation, and public deployment smoke. A correctly blocked release
lane does not fail ordinary CI when its private authorization artifact is
intentionally absent.

## 11. Monitor, roll back, and respond to incidents

Monitor abstention rate/reasons, head and fallback selection, source/hash drift,
missingness, support, signed and tail errors when qualified outcomes exist, and
privacy-safe startup failures. Keep quotes, approved estimates, invoices,
receipts, original-scope final-paid outcomes, and scope growth as distinct
stages. Current operational data never retrains or promotes a model
automatically.

On stale bytes, policy mismatch, privacy concern, unsupported head selection,
or surprising monetary output:

1. Stop application startup or withdraw traffic through the deployment system.
2. Preserve logs that contain only allowlisted aggregate codes and hashes.
3. Keep the failing artifacts immutable for investigation.
4. Re-run release, documentation, privacy, and focused serving checks.
5. Require a separate reviewer-approved, versioned, hash-bound rollback record
   before selecting an earlier release.

Rollback never silently falls back to a previous manifest, legacy estimator,
private loader, or synthetic fixture. Incident response never rewrites a
historical evaluation, mapping, promotion, or authorization record. Nothing in
this runbook automatically pushes, publishes, deploys, opens a pull request,
writes to a database, changes a head/factor/mapping, or creates a human decision.

## 12. Account personalization research

The accepted account-personalization contract and public-safe report must both
remain hash-bound release inputs. Their current state is `NOT_READY`, disabled
by default, zero qualifying reviewed final-paid outcomes, and applied identity
factor 1.0. Operators must not create a real account factor artifact, load
private history into the public calculator, infer a factor from manual
overrides, or substitute a caller-proposed 1.2 value.

Any future authorized research run must query storage with the authenticated
tenant predicate before a read, join, or cache; retain no mixed-tenant frame;
bind every qualification input and re-run eligibility before fit or future
metrics; use normalized original-scope final-paid outcomes; and bind the exact serving,
normalization, mapping, geography, market-effect, and release identities. Its
future evaluation must be entity-disjoint and must report only privacy-safe
aggregates. The private complete-cohort registry must be minted from one
authoritative as-of enumeration, bind its source version/hash/query assertion
with a reader receipt, reject altered subsets or duplicate tenant,
membership, or evaluation bindings, and derive counts and account-weighted,
row-weighted, and support-band metrics rather than accepting caller totals.
Research display requires a dated, tenant-and-result-bound assertion from the
authenticated application access-control boundary; a Boolean or hash alone is
not authorization. Even a passing packet cannot apply, retrain, promote, publish, or
write a factor without a separate reviewer-approved hash-bound decision.

When personalization is off or insufficient, compare the response bytes and
fingerprint to the accepted baseline before serving. Any difference is a
blocking incident. The current calculator has no personalization field in its
estimate payload, note, CSV, or PDF and presents only the disabled-state
disclosure. Any side-by-side research view must parse both displayed amounts
from that fingerprinted response envelope, verify its model, release, market
effect, and arithmetic, and reject parallel caller-supplied amounts.
