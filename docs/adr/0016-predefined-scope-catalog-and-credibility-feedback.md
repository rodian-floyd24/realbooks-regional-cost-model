# ADR 0016: Predefined scope catalog and credibility-weighted feedback

- Status: Accepted
- Date: 2026-07-27
- Decision owners: Aaron Weikle and Raymond Odian-Floyd

## Context

The July 27 project review established that the initial planning product should
start from the core scopes in the Faster Freedom rehab workbook. Detailed
components, materials, labor trade, and work action are more useful than
fine-grained nearby geography or whole-property square footage.

The source workbook contains transparent typical prices for reusable scopes.
It does not contain observed RealBooks outcomes or labor/material splits.
Accordingly, its prices are seed assumptions, not transaction truth.

ADRs 0012–0014 remain binding for the frozen positive-billing pilot. This
decision creates a separate scope-catalog planning lane and does not rewrite,
retrain, or automatically replace that pilot.

## Decision

### Predefined, extensible scope catalog

The curated reference
`data/reference/faster_freedom_scope_catalog.csv` is the initial scope catalog.
Each row has a stable `scope_id`, component, operation, controlled work action,
labor trade, material class, physical scope, quantity basis, unit, static
price, source role, workbook cell lineage, snapshot hash, and metadata.

The source role is always `static_catalog_prior`. The private workbook remains
ignored. The checked-in reference contains only the reusable planning catalog.
Component labels and prices are extracted from the workbook. Work action,
labor trade, material class, and physical-scope values are transparent
rule-based classifications of those labels and are marked as such in metadata;
they are not represented as workbook-authored fields.

Adding a category or metadata column must not require an estimator rewrite.
Stable identifiers and required core fields are validated; extra columns are
preserved as metadata.

### Scope precedes square footage

The estimator selects one explicit scope before accepting quantity. Square
footage is used only when that catalog row is directly priced per square foot.
Whole-property square footage does not adjust fixed bathroom, kitchen,
mechanical, plumbing, electrical, or other job scopes.

### Transparent credibility feedback

For each scope, eligible feedback is normalized to the catalog quantity basis.
Its observed-data credibility is:

```text
w_observed = n_eff / (n_eff + 25)
estimate = (1 - w_observed) * static_prior
         + w_observed * weighted_observed_average
```

Evidence weights are explicit:

| Evidence | Base effective count |
|---|---:|
| Final paid amount | 1.00 |
| Invoice | 1.00 |
| Receipt | 0.90 |
| User-entered finalized actual | 0.50 |
| Other documented finalized actual | 0.50 |
| Contractor quote | 0.25 |
| Approved estimate | 0.25 |
| Manual adjustment | 0.10 |

Manual-adjustment effective count is capped at the larger of `0.5` or 25% of
documented effective count. Synthetic, fixture, backfilled, canceled,
nonpositive, unit-mismatched, and unlinked finalized records receive zero
weight.

The formula is an engineering policy, not a fitted actuarial parameter.
Catalog feedback metrics remain distinct from ADR 0014 prospective pilot
accuracy metrics.

### Anomaly detection and human review

Feedback is flagged when its normalized unit cost is below 0.25× or above 4×
the static prior, or when its robust within-scope log-cost score exceeds 3.5
after at least five peers exist. Invalid quantities, unit mismatches, and
missing stable project/property linkage also require review.

Flagged evidence has zero influence until a human records `verified` or
`rejected` in the existing audited outcome-update ledger. Review does not
rewrite the original estimate. Missing stable project/property linkage remains
a hard exclusion until the linkage itself is supplied; review status alone
cannot override that data-integrity gate.

### Geography

Nearby ZIP, city, and adjacent-market differences have multiplier `1.0`.
A non-1.0 multiplier is accepted only for a broad region with status
`validated_broad_region` and a named validation record. Version 1 of the
Streamlit catalog lane applies no geography multiplier.

**Dated clarification — 2026-07-28:** ADR 0017 supersedes this version-1
catalog-lane geography behavior with static state and broad Florida-market
benchmark priors plus same-market dynamic feedback. ADR 0016 remains Accepted;
its scope catalog, weighting, and anomaly-review decisions are unchanged.

### Product and accuracy boundary

The Streamlit interface opens on the predefined scope catalog and retains the
frozen observed-billing pilot as a separate comparison mode. Catalog outputs
are internal planning allowances, not customer quotes, calibrated predictive
intervals, or claims of observed RealBooks accuracy.

## Consequences

- The system is useful before additional operational outcomes arrive.
- Scope, action, labor trade, material class, quantity, and unit are visible
  product concepts rather than hidden model features.
- Finalized evidence can gradually earn influence without automatic ML
  retraining.
- Manual edits cannot silently become equal-weight truth.
- Unusual evidence becomes a review task instead of immediate model input.
- The frozen positive-billing pilot and its prospective evaluation remain
  scientifically separate.

## Implementation

- Catalog extraction:
  `scripts/build_faster_freedom_scope_catalog.py`
- Catalog and feedback engine:
  `pricing.scope_catalog`
- Offline estimator:
  `scripts/estimate_scope_catalog.py`
- Default interface:
  `app/demo_streamlit_app.py`
- Architecture:
  `docs/architecture/scope_catalog_feedback_architecture.md`
- Deterministic tests:
  `tests/test_faster_freedom_scope_catalog.py`
