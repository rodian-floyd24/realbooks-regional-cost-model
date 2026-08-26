# Adding a New Category to RealBooks

## Plain-language operating guide

This guide explains how to add a category without accidentally presenting weak data as a reliable price. You do not need a data-science degree to use it.

> KEY RULE: A large row count is not enough. RealBooks counts independent source families, properties, projects, and markets. Repeated rows from the same family do not create new support.

## The quick answer

1. Define exactly what the category means.
2. Give it one stable ID, one controlled unit, and a clear boundary.
3. Map or quarantine every source family that might belong to it.
4. Choose the intended use: display, planning prior, internal candidate, or production review.
5. Count independent evidence against the quorum table below.
6. Rebuild the governed evidence, model, evaluation, release, and snapshot.
7. Run the required checks.
8. Obtain the required human review. Passing quorum never approves a category automatically.

## 1. Choose the intended use first

| Intended use | What users may see | Minimum independent source families | Minimum properties | Minimum projects | Minimum markets |
|---|---|---:|---:|---:|---:|
| Display only | A category name or choice, without a price claim | 1 | 0 | 0 | 0 |
| Planning prior | A clearly labeled planning prior | 2 | 0 | 0 | 1 |
| Internal candidate | An internal candidate estimate for research | 3 | 3 | 3 | 2 |
| Production promotion review | Enough support to request a production review | 5 | 30 | 20 | 3 |

These are minimums from `data/reference/pricing_evidence_quorum_policy.v1.json`. Every use has `automatic_approval: false`.

> IMPORTANT: Category quorum and model-head readiness are different gates. An internal model head also requires at least 100 training families, 30 holdout families, and 30 holdout leakage groups. A category can pass its own quorum while the overall model remains not ready.

## 2. Define the category clearly

Write a short definition that a contractor, homeowner, and reviewer would interpret the same way.

- Stable category ID: does not change when the display label changes.
- Display label: plain language, such as `Exterior painting`.
- Action: install, repair, replace, remove, or another controlled action.
- Unit: one controlled unit, such as square foot, linear foot, each, or job.
- Included work: the components the category covers.
- Excluded work: nearby work that must be selected separately.
- Overlap rule: whether it conflicts with an assembly or component already in the basket.
- Evidence target: unit cost, job cost, labor rate, material cost, or another governed head.

Do not create one category that mixes incompatible units or targets. Split it into separate categories instead.

## 3. Prepare and govern the evidence

For every source record, preserve:

- source name and authority;
- retrieval or effective date;
- native category and unit;
- target amount and financial stage;
- family ID and leakage-group ID;
- property, project, and market identity when legitimately available;
- admission or quarantine reason.

All in-scope families require a deterministic disposition. Unknown or unreviewed mappings fail closed. Rule-approved mappings are not the same as human-approved mappings.

### What counts as independent support?

- A different source family can count once.
- A different real property can count once.
- A different real project can count once.
- A different supported market can count once.
- Component children from the same assembly do not become independent support.
- Repeated snapshots or duplicated rows do not become independent support.

## 4. Update the controlled files

Use the repository's versioned sources of truth. Do not hard-code a new category only in the Streamlit screen.

| Purpose | Controlled location |
|---|---|
| Homeowner labels, project baskets, and known conflict pairs | `data/reference/calculator_presentation_taxonomy.v2.json` |
| Independent-evidence quorum | `data/reference/pricing_evidence_quorum_policy.v1.json` |
| Mapping and reviewer decisions | `data/contracts/governance/` and `data/manifests/scope_mapping_governance_state.v2.json` |
| Canonical evidence rules | `data/contracts/training/canonical_pricing_evidence.v1.json` |
| Pricing and approval procedure | `data/policies/unified_pricing_governance.v1.json` |

Increase the relevant version when semantics change. A label-only change must not silently change pricing identity.

## 5. Rebuild in the correct order

1. Rebuild or validate the category mapping and disposition records.
2. Rebuild canonical pricing evidence from authorized inputs.
3. Retrain the estimator only if the admitted evidence changed.
4. Rebuild the evaluation using the unchanged governed split.
5. Rebuild the privacy-safe release record.
6. Rebuild the data snapshot last, after every tracked file is final.

Use `--help` on the repository builders and follow `docs/operations/UNIFIED_PRICING_RUNBOOK.md`. Private inputs stay outside Git.

## 6. Run the acceptance checks

```text
ruff check .
python -m compileall -q src scripts tests
python scripts/check_artifact_governance.py
python scripts/check_source_archive.py
pytest -q
```

Also test the category in Project mode and Quick estimator mode. Confirm the unit, quantity behavior, conflict protection, trust label, source disclosure, contingency, and exports.

<!-- PAGE BREAK -->

## 7. Example: does a category pass?

Suppose `Exterior painting` has 4 independent source families, 5 properties, 4 projects, and 2 markets.

| Proposed use | Result | Why |
|---|---|---|
| Display only | Passes quorum | More than 1 family |
| Planning prior | Passes quorum | At least 2 families and 1 market |
| Internal candidate | Passes quorum | At least 3 families, 3 properties, 3 projects, and 2 markets |
| Production review | Does not pass | Needs 5 families, 30 properties, 20 projects, and 3 markets |

Passing the internal-candidate quorum means the category may enter governed internal review. It does not make the estimate production-ready.

## Final category checklist

- [ ] Stable ID, label, action, unit, inclusions, and exclusions are defined.
- [ ] Component and assembly overlap has a documented disposition.
- [ ] Every in-scope source family is approved, rejected, or quarantined.
- [ ] Independent counts meet the intended-use quorum.
- [ ] The category does not mix incompatible pricing targets.
- [ ] Versioned taxonomy and contracts are updated.
- [ ] Evidence, model, evaluation, release, and snapshot are current.
- [ ] All automated checks pass in a clean checkout.
- [ ] At least one qualified human reviewer records the decision.
- [ ] Production use has a separate versioned, hash-bound promotion record.

## Stop and ask for review when

- the unit is unclear or changes by source;
- component and assembly overlap is unresolved;
- property, project, or market IDs were inferred rather than observed;
- rows were duplicated to reach a threshold;
- the category passes quorum but fails accuracy or tail-risk checks;
- a change would turn a planning prior into a recommendation.

Policy references: `data/reference/pricing_evidence_quorum_policy.v1.json`, `data/policies/unified_pricing_governance.v1.json`, and `docs/operations/UNIFIED_PRICING_RUNBOOK.md`.
