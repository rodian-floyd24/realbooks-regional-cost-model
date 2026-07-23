# Geography and External-Mechanism Experiment Protocol

Status: governed research protocol; no production activation

Decision: ADR 0015

Production coefficients: all geographic/external mechanism weights `0.0`

## Eligible question

A challenger may test whether a named, request-time mechanism improves the
positive-billing estimator beyond controlled category/subcategory. It may not
test an unnamed geography multiplier, free ZIP fixed effects, current external
values on historical rows, raw cross-jurisdiction permit valuation levels, or
outcome/completion information unavailable at request time.

Each feature must declare:

- mechanism and causal interpretation;
- source/series, unit, geography, reference period, release date, ingestion
  time, vintage, revision state, and source role;
- exact geographic identity/crosswalk/delineation vintages;
- as-of or restatement mode;
- missingness and training eligibility;
- artifact, feature, data, validation, and policy versions.

## Evaluation lanes

Historical prediction uses only `historical_as_of` features available by the
prediction timestamp. Current-dollar analysis uses separately named
`current_dollar_restatement` artifacts and cannot support an as-of claim.
Retrospective and prospective evidence remain separate under ADR 0014.

Candidate feature construction, support counts, geographic resolution, and
imputation are fit within each outer training partition. The serialized
point-fit pipeline must reproduce the offline transform at serving. Missing
indicators are permitted only as explicit candidates; report source-by-
missingness tables and leave-one-source performance so source availability
cannot masquerade as geography or scope.

## Required splits and diagnostics

At minimum, report property-held-out, future-time, ZIP-held-out diagnostic,
leave-one-metro-out, and leave-one-source-out results. Group at the highest
shared property, project, vendor, source, or permit-application identity.
Report MAE, median absolute error, log-MAE, signed bias, underestimation,
high-cost-tail misses, interval coverage/width, per-tier support, missingness,
and calibration. Include source-window and revision-vintage sensitivity.

Permit applications must be deduplicated at the application grain. A whole
application valuation repeated on trade sub-permits cannot be allocated to
each trade and cannot enter cross-jurisdiction level comparisons. Permits
remain benchmark/context unless matched to governed actuals and promoted by a
new decision.

## Promotion gate

The existing evaluation bar remains necessary and not sufficient: correct
request-time features; fold-safe construction and support; improvement on
property and future-time splits; no material tail-risk or calibration
regression; offline-to-service artifact equivalence; and explicit human
promotion. Geography additionally requires real RealBooks support in another
market. A feature depending on newly collected intake fields requires
prospective evidence. No result auto-promotes a challenger.

## Prioritized experiment backlog

1. Ingest BLS QCEW county × construction-industry wage, employment, and
   establishment snapshots into the bitemporal contract. Acceptance: pinned
   releases, disclosure suppression, stable county FIPS, as-of fixtures, and
   leave-one-county/source diagnostics.
2. Add Census CBP and Nonemployer Statistics contractor-supply measures.
   Acceptance: NAICS vintage, county/state codes, disclosure flags, housing-unit
   denominator, and no use as outcome truth.
3. Convert OEWS and PPI adapters to canonical bitemporal records. Acceptance:
   stable CBSA code plus delineation vintage, release dates, revision state,
   and no current release in 2023 backtests.
4. Replace broad Zillow/FHFA level features with named diagnostics only; prefer
   FEMA event timing, contractor supply, and permit throughput when their
   request-time and as-of semantics are supportable.
5. Build matched multi-market scope baskets and collect comparable RealBooks
   actuals. Acceptance: controlled scope, independent properties, at least a
   second market, future-time coverage, and prospective lineage.
