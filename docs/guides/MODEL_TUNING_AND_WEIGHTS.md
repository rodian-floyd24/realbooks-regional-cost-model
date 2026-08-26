# Tuning the RealBooks Model and Changing Weights

## Plain-language operating guide

Tuning means changing a governed number or rule that affects training, evaluation, or calculator output. This guide shows how to make one controlled change without making the model look better by accident.

> KEY RULE: Never tune a number simply to make a failed test pass or a demo look better. Start with a written reason, compare against the same baseline, and require review before any production use.

## What can be tuned?

| Setting | Current governed value | Plain-language effect |
|---|---:|---|
| Contingency rate | 10% | Adds a planning cushion after line costs are totaled |
| Evaluation fraction | 20% | Holds back part of the data for an honest comparison |
| Minimum fit rows | 2 | Prevents fitting a cell with fewer than 2 rows |
| Minimum independent leakage groups | 2 | Prevents fitting from duplicates or one repeated group |
| Supervised-target mass | 1.00 | Full weight for the strongest outcome evidence |
| Calibration-target mass | 0.50 | Half mass for evidence useful for calibration but not final outcome truth |
| Prior-anchor mass | 0.25 | Quarter mass for planning priors |
| Internal-candidate training families | 100 | Minimum independent training families for head readiness |
| Internal-candidate holdout families | 30 | Minimum independent holdout families |
| Holdout leakage groups | 30 | Minimum independent holdout groups |
| Minimum identical holdout coverage | 80% | Minimum comparable holdout coverage |
| Maximum underestimation rate | 60% | Rejects a candidate that is too often below observed values |
| Important-segment minimum rows | 20 | Minimum rows before a segment comparison is used |
| Maximum important-scope MAE regression | 25% | Limits how much a key scope may get worse |

The state adjustment table is also governed, but it is a separately displayed benchmark. It is not a learned ZIP- or county-level effect and is currently unapplied to the estimate.

<!-- PAGE BREAK -->

## How weighting works today

The current rule is:

1. Normalize mass by source.
2. Give each independent family equal mass within its source.
3. Divide a family's mass across its repeated rows.

This stops a source with many duplicate or component rows from overpowering a source with fewer independent families.

### Simple example

If one supervised family has 10 repeated rows and its role factor is 1.00, the family receives a total mass of 1.00, not 10.00. Each repeated row receives about 0.10 before any further normalization. A prior family starts with only 0.25 total mass.

> DO NOT: Give every row the same weight across sources. That lets row volume replace evidence quality.

## 1. Decide whether tuning is justified

A tuning request should answer all four questions:

1. What problem was observed?
2. Which evidence shows the problem is repeatable?
3. Which one parameter is expected to address it?
4. What result would cause the change to be rejected?

Good reasons include stable underestimation in a sufficiently supported target, a documented policy change, or new independent evidence that changes the credibility balance.

Bad reasons include one surprising project, an unsupported market, a desire for a rounder number, or a failed gate that would pass if its threshold were weakened.

## 2. Freeze the baseline

Before editing anything, record:

- Git commit;
- release, model, evaluation, and policy versions;
- artifact SHA-256 values;
- data counts by source, family, target, and disposition;
- baseline metrics and important-segment metrics;
- the exact parameter values.

Keep the evaluation split unchanged. If the split changes, you are no longer comparing the same experiment.

<!-- PAGE BREAK -->

## 3. Change one thing at a time

Make a single parameter change. Do not change weights, the split, category mappings, and contingency in one experiment.

The procedural source of truth is `src/realbooks_cost_model/pricing/release_governance.py`, which must match `data/policies/unified_pricing_governance.v1.json`. Every listed parameter says `production_change_requires_review: true` and `automatic_change_allowed: false`.

Increase the affected policy or calculation version. Describe the reason and expected direction in the change record.

## 4. Rebuild and compare fairly

Rebuild the canonical evidence only if admission or mapping changed. Retrain the model, rebuild the evaluation, and compare candidate versus baseline on the same holdout groups.

For an internal candidate, the governed direction requires:

- MAE improves;
- weighted MAE improves;
- P90 and P95 absolute error do not get worse;
- identical holdout coverage is at least 80%;
- underestimation rate is no more than 60%;
- important scopes have at least 20 rows before comparison;
- no important scope's relative MAE gets more than 25% worse.

These are minimum gates, not proof of production accuracy.

## 5. Review the safety slices

Do not rely on one overall average. Check results by:

- pricing target and unit;
- source system and evidence role;
- category and important homeowner scope;
- fit versus holdout family;
- leakage group;
- market only where legitimate market evidence exists;
- underestimation, P90, and P95 tail error.

Stop if a gain comes from mixing units, leaking related rows across the split, treating priors as outcomes, or hiding an important segment that got worse.

## 6. Understand common changes

### Changing source-role weights

Use this only when the authority of an evidence role has changed. Keep the family-normalization rule. Record why supervised, calibration, or prior mass should move and test a small, predeclared range.

### Changing contingency

Contingency changes the project allowance after item costs. It does not retrain the model. Review calculator totals, exports, calculation-version changes, and stakeholder wording.

### Changing the evaluation split

This changes the experiment itself. Do not compare the new score directly with an old split as if only the model changed. Create a new split-policy version and rerun the baseline and candidate under the same new split.

### Changing state multipliers

The current table is a provisional benchmark displayed separately and not applied. A change requires source provenance, rebasing checks, all 50 states, a new version and hash, and explicit language that it is not validated local pricing.

## 7. Required checks

```text
ruff check .
python -m compileall -q src scripts tests
python scripts/build_unified_pricing_release.py --check
python scripts/check_artifact_governance.py
python scripts/check_source_archive.py
pytest -q
```

Use the private release lane in `docs/operations/UNIFIED_PRICING_RUNBOOK.md` when rebuilding model and evaluation artifacts. Never commit private evidence, dispositions, model files, or credentials.

## 8. Decision and rollback

No tuning change promotes itself. A qualified reviewer must approve a versioned, hash-bound decision for the exact model, evaluation, policy, and relevant artifacts.

If the candidate fails any predeclared gate:

1. Keep the baseline release unchanged.
2. Record the candidate as rejected or research-only.
3. Do not weaken the gate.
4. Preserve the evaluation so the result can be audited.

The system fails closed on a stale or mismatched release. Rollback also requires a reviewed, versioned, hash-bound record; it must not silently fall back.

<!-- PAGE BREAK -->

## Tuning worksheet

| Question | Record before running |
|---|---|
| Problem observed | What repeated behavior needs correction? |
| Evidence | Which independent families, properties, projects, and markets show it? |
| One parameter | What exact value will change, from what to what? |
| Expected direction | Which metrics should improve and which must not worsen? |
| Frozen baseline | Commit, versions, hashes, counts, and split policy |
| Rejection rule | What result means the candidate is rejected? |
| Reviewer | Who is authorized to approve or reject? |

## Final tuning checklist

- [ ] The request has a written, evidence-based reason.
- [ ] Baseline commit, hashes, counts, metrics, and split are frozen.
- [ ] Only one governed parameter changed.
- [ ] Policy and calculation versions were increased where required.
- [ ] Candidate and baseline used the same legitimate holdout groups.
- [ ] MAE, weighted MAE, P90/P95, coverage, and underestimation were reviewed.
- [ ] Important categories and units did not become materially worse.
- [ ] Private artifacts remain outside Git.
- [ ] The full clean-checkout suite passes.
- [ ] A qualified reviewer recorded a hash-bound decision.

Policy references: `data/policies/unified_pricing_governance.v1.json`, `src/realbooks_cost_model/pricing/release_governance.py`, `docs/methodology/unified_pricing_evidence_and_estimator.md`, and `docs/operations/UNIFIED_PRICING_RUNBOOK.md`.
