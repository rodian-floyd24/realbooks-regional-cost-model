# Codex Prompt: Make Geography and External Data Scientifically Usable in RealBooks

You are working in the `realbooks-regional-cost-model` repository for RealBooks. Treat the repository, its tests, its ADRs, and its generated artifacts as the source of truth. The analysis below gives the scientific direction, but you must verify the current implementation before changing anything.

## Central conclusion

Geography will not improve RealBooks merely by adding more ZIP, county, or metro labels. It becomes useful only when decomposed into measurable mechanisms—trade-specific labor costs, material costs, contractor supply, demand shocks, property condition, site access, and permit friction—and when RealBooks obtains comparable actual outcomes across multiple markets.

The current production decision to assign zero predictive weight to geography remains correct. Preserve it. The immediate objective is to improve the external-data and evaluation architecture while RealBooks collects the multi-market actual outcomes required to identify and validate geographic effects.

Do not turn this work into a cosmetic geographic multiplier. Do not claim that geography improves predictions unless a challenger passes the repository’s promotion gates on leakage-resistant validation.

## Repository-access caveat

An earlier review could not read `RealBooks-Inc/realbooks-regional-cost-model` and instead inspected the accessible July 14 personal fork plus later audit and remediation results. Therefore:

1. Inspect the actual checked-out repository before accepting any path, module, count, test result, or deficiency stated in this prompt.
2. Prefer the current corporate repository state if it is available.
3. Treat newer repository evidence as authoritative when it conflicts with the older review.
4. Record every material discrepancy between this prompt and the current repository.
5. Do not reimplement functionality that already exists.

## Required working method

Work autonomously through inspection, implementation, validation, and documentation, but stay within the following boundaries:

- Begin with `git status`, current branch, recent log, repository structure, active ADRs, model card, relevant reports, and test configuration.
- Read repository-specific instructions such as `AGENTS.md`, `CONTRIBUTING.md`, `README.md`, and relevant ADRs before editing.
- Preserve unrelated user changes in a dirty worktree.
- Establish a green targeted-test baseline before implementation. Run the full suite before final completion when practical.
- Use the project’s existing environment, conventions, schemas, artifact formats, and dependency-management approach.
- Prefer small, reviewable commits or clearly separated implementation phases.
- Never fabricate external observations, release dates, geography codes, benchmark values, test results, or evaluation gains.
- If network access, credentials, licensing, source availability, or repository access prevents real ingestion, implement the schema, interfaces, validation, deterministic fixtures, and documentation without inventing production data.
- Do not weaken an existing governance, leakage, calibration, abstention, identifiability, or promotion guard to make a test pass.
- Do not push, merge, open a pull request, or change a remote unless explicitly authorized.
- If a scientific or product choice is genuinely ambiguous, document the alternatives and choose the most conservative reversible default.

## Primary objective

Build the minimum governed foundation that makes external geography mechanisms temporally valid, explicitly missing, reproducible, and safe for future challenger experiments, while keeping all production geography coefficients at zero.

The finished work should make these distinctions explicit:

1. Geographic identity versus geographic predictive signal.
2. Observed external values versus missing or unresolved values.
3. Reference time versus availability time.
4. Historical as-of evaluation versus current-dollar restatement.
5. Mechanism features versus labels or direct repair-cost targets.
6. Diagnostic features versus training-eligible features.
7. Public or licensed benchmark priors versus RealBooks actual outcomes.
8. Research challengers versus production-serving behavior.

## Scientific invariants

These are non-negotiable unless an existing accepted ADR explicitly requires a stricter rule:

1. **Production geography remains inactive.**
   All production coefficients or weights corresponding to labor geography, material geography, demand, contractor supply, permit friction, and market residuals remain zero until formal promotion.

2. **Missing is not neutral.**
   An unresolved OEWS, QCEW, CBP, Nonemployer, permit, parcel, FEMA, or other external feature must not silently become `1.0`, `0.0`, a national average, or any other apparently observed value.

3. **Imputation is learned inside the training fold.**
   If an experiment requires imputation, the imputer must be fitted only on the training portion and serialized with the trained artifact. Serving must use the serialized transformation and expose missingness metadata.

4. **Historical joins are release-safe.**
   For historical as-of evaluation:

   ```text
   external.release_date <= prediction_timestamp
   ```

   No future vintage may leak into a historical prediction.

5. **Current-dollar restatement is not an as-of backtest.**
   Latest revised indexes may be used to restate old outcomes for a model trained today, but the mode and vintage must be explicit and its artifacts must be separate from historical as-of evaluation.

6. **Stable geographic identifiers replace names as keys.**
   Use parcel ID or coordinates when available, tract GEOID, county FIPS, CBSA code plus delineation vintage, and state FIPS. ZIP may remain an intake/display value but must not be treated as a stable administrative geography.

7. **External mechanisms are not transaction truth.**
   External data may normalize time, describe mechanisms, establish priors, or provide plausibility bounds. It must not be silently pooled with RealBooks actual billing outcomes as an equal-weight target.

8. **No raw permit valuation as a cross-jurisdiction price feature.**
   Permit valuation is not unit-comparable across jurisdictions. Application-level process and demand features may be used after entity resolution and deduplication.

9. **No free ZIP fixed effects.**
   Sparse ZIP-level coefficients are prohibited. Future market residuals must use strong hierarchical shrinkage and must be justified by multi-market comparable outcomes.

10. **Random-split wins do not justify promotion.**
    Geographic candidates must pass property-held-out, future-time, leave-one-metro-out, source-held-out, high-cost-tail, and calibration checks.

## Known problems to verify

Inspect whether each problem still exists. For every item, classify it as `confirmed`, `already remediated`, `partially remediated`, `not applicable`, or `unable to verify`, with file and line evidence:

1. Missing OEWS matches silently fall back to `1.0`.
2. Metro resolution relies on normalized strings rather than stable CBSA identifiers and an OMB delineation vintage.
3. Current external observations—such as 2025 OEWS or 2026 Zillow—are joined to predominantly 2023 outcomes in an alleged historical backtest.
4. Zillow ZHVI is used as if it directly measured construction inputs.
5. Cross-jurisdiction permit valuations are treated as comparable.
6. St. Petersburg trade sub-permits repeat whole-application valuation and may be double-counted.
7. The current actual-outcome distribution remains too concentrated in one metro to identify a geographic coefficient.
8. External feature artifacts do not distinguish reference time, release time, ingestion time, vintage, revision state, source role, eligibility, or missing reason.
9. Offline evaluation and serving may not use the same serialized artifact and transformation logic.
10. Missingness patterns could identify a source, jurisdiction, or cohort and thereby leak outcome or provenance information.

Inspect at least:

- `src/realbooks_cost_model/features/geography_mechanisms.py`, if present.
- Geographic crosswalk and resolver code.
- External-data ingestion code and raw/reference data manifests.
- Model-training and serving paths.
- Evaluation and promotion-gate code.
- Permit ingestion and deduplication logic.
- Model card, MVP documentation, active ADRs, and cross-metro diagnostics.
- Tests governing geography, external features, time, missingness, artifacts, and serving.

## Implementation plan

Execute in the order below. If the repository already has a correct implementation, test and document it instead of duplicating it.

### Phase 0 — Repository and evidence audit

Produce a concise audit table containing:

```text
requirement
current_state
evidence
risk
required_change
status
```

Also record:

- Current branch and commit.
- Dirty-worktree state.
- Relevant existing ADR decisions.
- Current production geography behavior.
- Latest actual geographic concentration metrics.
- Existing external sources and their vintages.
- Existing test baseline.
- Any discrepancy between the live repository and this prompt.

Do not use stale row counts from documentation when a canonical generated artifact exists.

### Phase 1 — Stable geographic identity

Implement or strengthen a canonical geography identity layer.

Preferred identity fields:

```text
input_zip
normalized_zip
parcel_id
latitude
longitude
tract_geoid
county_fips
cbsa_code
cbsa_delineation_vintage
state_fips
resolution_method
resolution_confidence
crosswalk_source
crosswalk_vintage
```

Requirements:

- Use stable codes as join keys; retain names only as human-readable labels.
- Make crosswalk vintage explicit.
- Prefer exact property geocoding when already available and governed.
- For ZIP-only requests, support weighted membership using an authoritative ZIP crosswalk such as HUD-USPS.
- Preserve ambiguity rather than forcing a single county or CBSA when ZIP membership is split.
- Store weights and the weight basis, such as residential-address ratio.
- Validate that weights are nonnegative and sum to approximately one within a documented tolerance.
- Make resolution provenance available to downstream artifacts and serving responses where appropriate.
- Do not make live network resolution a hidden requirement at request time.

For a ZIP-only feature:

```text
x_zip = sum_g(weight_zip_g * x_g)
```

Add tests for cross-county ZIPs, cross-CBSA ZIPs, missing crosswalks, invalid codes, vintage mismatch, deterministic resolution, and weight normalization.

### Phase 2 — Bitemporal external-feature store

Create or strengthen a canonical bitemporal external-feature schema. Reuse the repository’s established validation library and artifact conventions.

Minimum fields:

```text
source_id
series_id
mechanism
geo_type
geo_id
scope_or_trade_id
reference_start
reference_end
release_date
ingested_at
vintage
revision_status
value
unit
base_period
source_role
training_eligible
missing_reason
```

Add fields only when they clarify provenance, licensing, transformation, or quality.

Define controlled vocabularies for at least:

- `mechanism`: labor_price, material_price, contractor_supply, demand_shock, permit_friction, property_context, broad_price_level, benchmark_prior.
- `source_role`: observed_mechanism, temporal_index, diagnostic, benchmark_prior, plausibility_bound, outcome_label_prohibited.
- `revision_status`: preliminary, revised, final, unknown.
- `missing_reason`: unresolved_geography, unpublished, disclosure_suppressed, unavailable_as_of, unsupported_scope, source_error, invalid_observation, not_applicable, unknown.

Schema behavior:

- A missing observation must have a missing reason.
- A present observation must have a valid unit and required provenance.
- `reference_start <= reference_end`.
- `release_date` must be logically consistent with the source and may not be replaced by `ingested_at`.
- `training_eligible` must be false for prohibited roles and unresolved values.
- Duplicate natural keys must be rejected or deterministically versioned.
- Conflicting revisions must be resolved by an explicit selection policy.
- Licensing or redistribution restrictions must be preserved in metadata when applicable.

Create deterministic fixtures that cover valid, missing, revised, unavailable-as-of, suppressed, ineligible, and conflicting observations.

### Phase 3 — Explicit join modes

Implement two separately named and separately artifacted join modes.

#### Mode A: historical as-of

Select only observations satisfying:

```text
release_date <= prediction_timestamp
```

Among eligible observations, select the latest permissible release according to an explicit deterministic rule. Preserve selected source, release, reference period, vintage, and missing reason.

#### Mode B: current-dollar restatement

Allow latest approved revised indexes to transform historical costs to a declared base period. Record:

```text
restatement_base_period
index_vintage
restatement_generated_at
labor_share_assumption
material_share_assumption
transformation_formula_version
```

Never label a Mode B artifact as historical as-of performance.

Tests must prove:

- Future releases cannot enter Mode A.
- The same input and artifact produce deterministic joins.
- Mode A and Mode B artifacts cannot be confused by filename, schema, metadata, or API.
- Revision selection is deterministic.
- Missing values remain missing.
- Time-zone or date-boundary behavior is explicit.

### Phase 4 — Remove silent neutral defaults

Find every external-feature fallback that converts unresolved data to a neutral-looking numeric value.

Replace it with:

- Nullable feature value.
- Structured missing reason.
- Resolution metadata.
- Optional missingness indicator for experiments.
- Fold-safe imputation owned by a fitted pipeline when an estimator requires a number.

Do not allow the serving layer to recompute support or imputation from the entire live dataset. Read such behavior from the serialized point-fit artifact.

Add regression tests proving:

- Unresolved external data do not become `1.0` or `0.0`.
- Genuine reference-level observations can still equal `1.0` and remain distinguishable from missingness.
- Training-fold statistics are not learned from validation or test data.
- Serialized artifacts reproduce the fitted transformation at serving time.

### Phase 5 — Governed external-source adapters

Implement adapters only to the extent supported by repository scope, credentials, data access, and licensing. Prefer source-specific raw snapshots plus normalized canonical tables. Every source must include provenance, retrieval instructions, checksum or equivalent integrity metadata, vintage, coverage, unit, and known limitations.

Prioritize in this order:

1. BLS QCEW county-by-industry wages, employment, and establishments.
2. BLS OEWS metro-by-occupation wages.
3. BLS PPI construction material or nonlabor input indexes.
4. BLS ECI labor-cost movement.
5. Census CBP employer establishments, employment, and payroll.
6. Census Nonemployer Statistics establishments and receipts.
7. Housing-unit denominators from an appropriate Census source.
8. Parcel or assessor property context where legally and operationally available.
9. Permit application/process data after application-level deduplication.
10. FEMA disaster-demand indicators.
11. BEA RPP only as a weak diagnostic or sensitivity control.
12. RSMeans only as an explicitly licensed benchmark integration.

Suggested QCEW industries:

```text
236115  New single-family housing construction
236118  Residential remodelers
238160  Roofing contractors
238210  Electrical contractors
238220  Plumbing and HVAC contractors
238310  Drywall and insulation
238320  Painting and wall covering
238330  Flooring contractors
238350  Finish carpentry
238990  Other specialty trades
```

For OEWS, define an explicit governed crosswalk from controlled RealBooks scopes or trades to SOC occupations. Do not apply one generic all-trades wage index to every scope.

For contractor capacity, support features such as:

```text
contractor_density_gk =
    (employer_establishments_gk + nonemployer_establishments_gk)
    / (housing_units_g / 1000)
```

Treat this as a supply-pressure mechanism, not a direct repair-cost label.

If disclosure suppression or sparse coverage prevents a detailed observation, preserve suppression as missingness. Do not silently fill it with a broader aggregate unless the fallback level and provenance are explicit.

### Phase 6 — Temporal cost normalization research lane

Implement a research-only transformation interface for constant-dollar outcomes:

```text
C_i_base =
    C_i /
    ((L_ti / L_base) ** s_c
     * (M_ti / M_base) ** (1 - s_c))
```

Where:

- `L_t` is an approved labor index.
- `M_t` is an approved material-input index.
- `s_c` is a category-specific labor share.

Do not treat an assumed labor share as truth. Until RealBooks records cost composition or licenses a defensible benchmark:

- Define explicit sensitivity arms.
- Keep assumptions versioned.
- Report results across plausible labor-share grids.
- Do not promote a result that depends on one convenient assumed share.
- Keep original nominal costs immutable.

Compare at least:

1. Current partially pooled estimator.
2. PPI-only restatement.
3. ECI/PPI decomposition.
4. QCEW/PPI decomposition.
5. Labor-share sensitivity arms.

Use a future-time holdout when the data support it. If the repository lacks sufficient multi-year outcomes, implement the experiment and mark it underpowered rather than drawing a conclusion.

### Phase 7 — Mechanism feature preparation

Build research-ready feature tables for:

- Trade-specific labor price.
- Material-price time movement.
- Contractor-supply density.
- Construction or repair demand pressure.
- Disaster-driven demand shock.
- Permit friction and jurisdiction workload.
- Request-time parcel/property context.

Do not use Zillow ZHVI as a primary construction-cost mechanism. If retained, classify it as a weak housing-market diagnostic and test whether removing it changes any result.

Permit requirements:

- Resolve permit entity identity.
- Collapse repeated trade permits to one application-level observation where required.
- Retain trade sub-permits as scope indicators only.
- Do not attribute repeated whole-project valuation to individual trades.
- Derive process features such as issuance duration, revision count, inspection count, failure count, owner-builder status, application backlog, recent permit activity, or permits per contractor.
- Do not use raw declared valuation as a comparable cross-jurisdiction price label.

FEMA requirements:

- Use declarations and aggregated assistance only as demand-shock indicators.
- Include event and county dates.
- Avoid using disaster aid amounts as direct repair-cost labels.

Property-context requirements:

- Prefer parcel/appraiser attributes over tract aggregates.
- Use only fields available at request time.
- Record source and effective date.
- Prevent leakage from completed billing or future renovation history.
- Possible fields include year built, living area, stories, use, construction type, roof type/age, pool, HVAC, flood/wind exposure, renovation history known at request time, and site-access constraints.

### Phase 8 — Challenger model interface, without production activation

Prepare a research-only challenger consistent with:

```text
log(C_i) =
    log(m_scope_i)
    + lambda_L_scope_i * log(W_geo_i_trade_i_time_i)
    + lambda_M_scope_i * log(P_time_i)
    + beta.T * D_geo_i_time_i
    + u_geo_i
    + epsilon_i
```

Where:

- `m_scope` is the incumbent partially pooled scope estimate.
- `W` is a local trade-wage index.
- `P` is a material-input index.
- `D` contains contractor supply, demand shock, property context, and permit friction.
- `u_geo` is a strongly shrunk market residual.

For current production behavior:

```text
lambda_L = 0
lambda_M = 0
beta = 0
u_geo = 0
```

These values must remain zero.

If current data remain geographically concentrated, the challenger may be constructed and tested for contract correctness but must be marked non-identifiable and ineligible for promotion. Do not report a geographic coefficient as learned when market, scope, source, property, time, and vendor effects cannot be separated.

When data eventually support estimation, use hierarchical partial pooling:

- Shared Florida or broader coefficient.
- Category-specific deviations.
- Strongly shrunk metro residuals.
- Explicit uncertainty for sparse markets.
- No unconstrained ZIP effects.

### Phase 9 — Near-term non-geographic prediction improvements

Assess repository readiness and create an implementation/data-readiness report for the features most likely to improve predictions before geography:

1. Quantity and unit:

   ```text
   total_cost = mobilization_cost + quantity * unit_price
   ```

2. Repair versus replacement.
3. Labor/material/fee/equipment/overhead cost composition.
4. Request-time property and system condition.
5. Stable project and property identity.
6. Project, room, building-system, and line-item aggregation.
7. Adaptive uncertainty after explanatory features exist.

Do not force these fields into the current model merely because intake fields exist. Distinguish:

- Collected but not modeled.
- Sufficiently populated for retrospective evaluation.
- Eligible for a challenger.
- Promoted into the canonical estimator.

If implementing a small, clearly safe readiness change is within the current repository plan, do so with tests. Otherwise produce a prioritized backlog with acceptance criteria.

## Required experiments

Implement experiment contracts, data-readiness checks, and reproducible configurations for the following. Run only experiments supported by actual data; mark unsupported experiments honestly.

### Experiment A — Temporal normalization

Compare the incumbent with PPI-only, ECI/PPI, QCEW/PPI, and labor-share sensitivity arms on a future-time holdout.

### Experiment B — Contractor-supply mechanisms

Build county-by-trade features from QCEW, CBP, Nonemployer Statistics, housing units, and permit volume. Keep them diagnostic until comparable multi-market actuals exist.

### Experiment C — Property-context challenger

Add request-time parcel attributes to the scope hierarchy. Evaluate with property-held-out and future-time splits. Treat this as a higher near-term priority than geographic residuals.

### Experiment D — Permit-friction mechanisms

Deduplicate permits at application level and derive process features. Exclude declared valuation as a direct cross-market target.

### Experiment E — Licensed benchmark trial

If a valid RSMeans license and data are available, map 20–30 high-volume controlled RealBooks scopes to assemblies and compare:

1. Current estimator.
2. RSMeans-only benchmark.
3. Credibility-weighted benchmark prior.
4. RealBooks estimator with defensible RSMeans-derived labor/material shares.

Keep license and redistribution restrictions explicit. If licensed data are unavailable, create only the interface and evaluation specification—never synthetic RSMeans values.

### Experiment F — Matched multi-market scope basket

Create a governed collection specification for Sarasota, Tampa, Orlando, Miami, and Jacksonville using:

- Identical scope definition.
- Identical quantity and unit.
- Identical quality tier.
- Identical repair/replacement status.
- Identical labor/material composition.
- Separate provenance for quote, invoice, and final paid amount.
- Stable property, project, contractor, and market identities where permitted.

This is a data-collection design, not permission to invent observations.

## Promotion gates

Preserve existing promotion gates and add or verify the following:

- At least four meaningfully represented metros for coefficient estimation.
- Comparable scope cells across markets.
- Multiple independent properties within each market.
- Historical release-date-safe feature joins.
- Leave-one-property-out validation.
- Future-time validation.
- Leave-one-metro-out validation.
- Source-held-out sensitivity.
- No source-identifying missingness.
- No high-cost-tail deterioration.
- No interval-calibration deterioration.
- Stable coefficient direction or performance under removal of any one jurisdiction.
- The same serialized artifact evaluated offline and used in serving/demo.
- Explicit human promotion decision.

Do not invent arbitrary sample thresholds if an accepted repository policy already defines them. Reuse existing effect-size, uncertainty, and hard-split thresholds where available. If thresholds are absent, propose them in documentation and tests as pending governance decisions rather than silently activating them.

A candidate must beat the scope-only incumbent under the repository’s required effect threshold on every important hard split. A random-split improvement has zero promotion weight.

## Evaluation requirements

For every executed challenger, report at least:

- Sample count overall and by market, property, scope, source, and time period.
- Effective number of independent properties and projects.
- Missingness and fallback rates by source and cohort.
- MAE and the repository’s other canonical point metrics.
- Underestimation rate.
- High-cost-tail error.
- Interval coverage and width, overall and by important segment.
- Calibration or abstention changes.
- Comparison against the frozen incumbent.
- Confidence interval or paired resampling result when supported.
- Hard-split results.
- Whether the candidate is identifiable.
- Whether the candidate is eligible for promotion.
- Exact artifact, feature, data, evaluation, and policy versions.

Prevent leakage by grouping at the highest relevant shared identity, including property, project, vendor, source, or permit application as appropriate.

## Test requirements

Add focused unit, contract, integration, and regression tests for:

- Stable geographic identifiers and vintages.
- ZIP weighted membership and ambiguity.
- Bitemporal schema validity.
- Release-date-safe as-of joins.
- Separate restatement artifacts.
- Explicit missingness and missing reasons.
- Fold-safe imputation.
- Deterministic revision selection.
- Source-role and training-eligibility enforcement.
- Permit application deduplication.
- Prevention of repeated valuation allocation to trade sub-permits.
- External-source provenance and coverage reporting.
- Offline/serving artifact parity.
- Zero production geography weights.
- Geography promotion-gate blocking under current concentration.
- Source-identifying missingness diagnostics.
- No use of future outcomes or completed billing history in request-time features.

Run targeted tests throughout. At completion, run the full suite and any repository-standard lint, type, schema, artifact, or documentation checks. Report exact results; do not say “all green” without counts and commands.

## Documentation and governance deliverables

Update only the documents justified by the current repository state. Likely deliverables include:

1. An ADR for the bitemporal external-feature architecture and evaluation-mode separation, unless an existing ADR already governs it.
2. A data dictionary for the canonical external-feature schema.
3. Source cards or manifests for each implemented source.
4. An updated model card describing:
   - Why production geography remains inactive.
   - What mechanisms exist.
   - What external features are diagnostic or research-only.
   - What evidence is still missing.
5. A geography/external-data experiment protocol.
6. A matched multi-market scope-basket collection specification.
7. A completion report containing the audit, changes, tests, limitations, and deferred work.

Do not rewrite accepted ADR history. Create a superseding ADR when a decision genuinely changes.

## Recommended source references

Use primary documentation and pin exact accessed vintages in source metadata:

- BLS OEWS documentation: https://www.bls.gov/oes/oes_doc.htm
- BLS North Port–Sarasota OEWS release: https://www.bls.gov/regions/southeast/news-release/occupationalemploymentandwages_northport.htm
- BLS QCEW overview: https://www.bls.gov/cew/overview.htm
- BLS QCEW downloadable files: https://www.bls.gov/cew/downloadable-data-files.htm
- Census CBP API: https://www.census.gov/data/developers/data-sets/cbp-zbp/cbp-api.html
- Census Nonemployer Statistics API: https://www.census.gov/data/developers/data-sets/nonemp-api.html
- BLS construction-input PPI documentation: https://www.bls.gov/ppi/notices/2015/updated-inputs-to-industry-producer-price-indexes.htm
- BLS ECI: https://www.bls.gov/eci/
- Census ACS API: https://www.census.gov/programs-surveys/acs/data/data-via-api.html
- Census Building Permits Survey: https://www.census.gov/construction/bps/index.html
- OpenFEMA disaster declarations: https://www.fema.gov/about/openfema/disaster-declarations-summaries
- OpenFEMA IHP data: https://www.fema.gov/es/node/696709
- BEA Regional Price Parities: https://www.bea.gov/data/prices-inflation/regional-price-parities-state-and-metro-area
- HUD-USPS ZIP crosswalk: https://www.huduser.gov/portal/datasets/usps_crosswalk.html
- RSMeans City Cost Index: https://www.rsmeans.com/rsmeans-city-cost-index
- RSMeans Data Online: https://estimates.gordiancloud.com/
- Census hierarchical spatial-model research: https://www.census.gov/library/working-papers/2020/adrm/RRS2020-07.html
- Conformalized Quantile Regression: https://arxiv.org/abs/1905.03222
- Conformal prediction under covariate shift: https://papers.neurips.cc/paper_files/paper/2019/hash/8fb21ee7a2207526da55a679f0332de2-Abstract.html

Do not rely on a secondary summary when a primary source defines the field, unit, vintage, release schedule, geography, revision policy, or licensing restriction.

## Priority order

Unless the current repository proves that a later item is already complete or an earlier item is blocked, use this order:

1. Stable FIPS/CBSA identities and weighted ZIP crosswalks.
2. Bitemporal external-feature store.
3. Removal of silent numeric defaults for unresolved features.
4. Separation of historical as-of evaluation from current-dollar restatement.
5. QCEW county-by-industry wage and establishment data.
6. CBP and Nonemployer contractor-supply features.
7. Replacement of broad Zillow demand pressure with mechanism-specific diagnostics.
8. Application-level permit deduplication and friction/activity features.
9. Request-time assessor or parcel context.
10. Matched multi-market scope-collection program.
11. Licensed RSMeans benchmark pilot if financially and legally reasonable.
12. Geographic challenger evaluation only after adequate actual outcomes exist.
13. Production activation only after all promotion gates and an explicit human decision.

## Scope and stopping rules

This is a large program. Do not create a sprawling half-implemented system.

Complete the highest-priority coherent vertical slice that the current repository and available data support. At minimum, the preferred first implementation slice is:

1. Evidence audit.
2. Stable geography identity contract.
3. Bitemporal external-feature schema.
4. Historical as-of and current-dollar-restatement mode separation.
5. Removal of silent `1.0` or equivalent missing-value fallbacks.
6. Regression tests.
7. ADR/model-card/protocol updates.
8. A precise backlog for source adapters and experiments not completed.

Continue into QCEW, CBP, Nonemployer, permit, parcel, FEMA, or model-challenger work only when the foundation is green and the required real source data or credentials are legitimately available.

Stop and report rather than guessing when:

- The checked-out repository is not the intended repository.
- A required protected source or license is unavailable.
- A schema choice would contradict an accepted ADR.
- Current data cannot support an identification or evaluation claim.
- Completion would require weakening a governance invariant.
- A human product or promotion decision is required.

## Definition of done

The work is complete only when:

- Current repository state has been audited with evidence.
- Production geography still has zero predictive weight.
- Geographic joins use stable identifiers or explicitly governed weighted ZIP membership.
- External observations distinguish reference, release, and ingestion time.
- Historical as-of evaluation rejects future releases.
- Current-dollar restatement is a separate named mode with separate artifacts.
- Missing external observations remain explicit and distinguishable from genuine neutral values.
- Any numeric imputation is fold-safe and serialized.
- Training eligibility and source roles are enforced.
- Tests cover leakage, missingness, temporal validity, identity, artifacts, and serving parity.
- Documentation explains what was implemented, what remains research-only, and why geography remains inactive.
- Targeted and full validation results are recorded exactly.
- No unsupported accuracy or geographic-effect claim appears in code, reports, demo text, or documentation.

## Final response format

Return a concise but evidence-dense completion report with these sections:

1. **Outcome**
   - What coherent slice was completed.
   - Whether production behavior changed.

2. **Repository audit**
   - Confirmed issues.
   - Already-remediated issues.
   - Discrepancies from this prompt.

3. **Changes**
   - Files changed and why.
   - Schemas, policies, and artifacts introduced.

4. **Validation**
   - Exact commands.
   - Exact pass/fail/skip counts.
   - Artifact or schema verification.

5. **Scientific status**
   - What is now valid.
   - What remains non-identifiable or underpowered.
   - Whether any challenger is promotion-eligible.

6. **Deferred work**
   - Prioritized backlog with blockers and acceptance criteria.

7. **Decisions required**
   - Only genuine human, licensing, policy, or product decisions.

8. **Git status**
   - Branch, commits created, remaining changes, and confirmation that nothing was pushed or merged unless authorized.

## Final scientific position

External data can improve RealBooks in three defensible ways:

1. Normalize time through labor and material inflation.
2. Explain mechanisms through contractor supply, demand shocks, property condition, site access, and permit friction.
3. Provide governed priors and plausibility bounds for cold-start scopes.

External data cannot substitute for comparable actual billing outcomes across markets.

The most likely route to materially better near-term predictions is:

```text
scope quantity
+ repair/replacement status
+ labor/material composition
+ request-time property context
+ stable project identity
+ actual linked outcomes
```

Only after that foundation exists should RealBooks expect additional gains from:

```text
trade-specific local labor
+ temporal material indexes
+ contractor supply
+ demand shocks
+ validated, strongly shrunk multi-market residuals
```

Keep geography diagnostic until the second-stage evidence exists.
