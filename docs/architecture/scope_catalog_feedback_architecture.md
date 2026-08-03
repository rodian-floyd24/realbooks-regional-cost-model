# Scope Catalog and Feedback Architecture

Date: 2026-07-28

This is the focused architecture for the July 27 meeting direction. It is
deliberately smaller than the full research architecture.

## Decision flow

```mermaid
flowchart LR
  SOURCE["Faster Freedom workbook<br/>private source"]
  CATALOG["Versioned scope catalog v2<br/>56 predefined scopes<br/>static_catalog_prior"]
  PUBLIC["Public state renovation +<br/>Florida metro labor indices"]
  GEOPROFILE["55 broad geography profiles<br/>static benchmark priors"]
  INTAKE["Scope-first intake<br/>component · action · labor trade<br/>material · quantity · unit"]
  STATIC["Static geographic allowance<br/>catalog × state × damped labor"]
  HISTORY["Canonical RealBooks history<br/>old accounting taxonomy"]
  PROXY["Per-scope proxy aggregates<br/>count · total · distribution<br/>dynamic weight 0"]
  SYNTH["Exact-schema synthetic rows<br/>scope × 55 profiles"]
  SYNTHAGG["Synthetic scenario aggregates<br/>dynamic weight 0"]
  OUTCOMES["Private request/outcome store<br/>paid · invoice · receipt<br/>quote · manual adjustment"]
  GATE{"Anomaly and lineage gate"}
  REVIEW["Human review<br/>verify or reject"]
  MARKET["Exact scope + same<br/>broad market only"]
  WEIGHT["Dynamic credibility update<br/>n_eff / (n_eff + 25)"]
  RESULT["Internal planning allowance<br/>weights · reasons · lineage"]

  SOURCE -->|"curated extraction"| CATALOG
  PUBLIC --> GEOPROFILE
  CATALOG --> INTAKE --> STATIC
  GEOPROFILE --> STATIC
  HISTORY --> PROXY -->|"display only"| RESULT
  CATALOG --> SYNTH --> SYNTHAGG -->|"display only"| RESULT
  OUTCOMES --> GATE
  GATE -->|"normal eligible evidence"| MARKET --> WEIGHT
  GATE -->|"unusual or unlinked"| REVIEW
  REVIEW -->|"verified"| MARKET
  REVIEW -->|"rejected"| OUTCOMES
  STATIC --> WEIGHT --> RESULT
  RESULT -->|"immutable request ID"| OUTCOMES
```

Key boundary: the catalog and broad-geography profile initialize the static
side. Only direct same-scope, same-market operational evidence earns weight.
Historical proxies, synthetic rows, and fixtures never enter `n_eff`.

## Technology stack

```mermaid
flowchart TB
  UI["Streamlit<br/>internal scope planner"]
  CONTRACTS["Pydantic<br/>request, catalog, estimate,<br/>and outcome validation"]
  LOGIC["Python + pandas + NumPy<br/>normalization, anomaly checks,<br/>weighted averages"]
  REFERENCE["Tracked CSV references<br/>catalog + geography profiles<br/>synthetic scenarios + lineage"]
  LOCALAGG["Local private aggregate<br/>RealBooks proxy totals"]
  PRIVATE["Private CSV store<br/>immutable requests + audited updates"]
  TESTS["pytest<br/>determinism, weighting,<br/>anomaly and UI regression"]
  GOVERNANCE["Git + ADRs<br/>versions, decisions,<br/>reviewable changes"]

  UI --> CONTRACTS --> LOGIC
  REFERENCE --> LOGIC
  LOCALAGG --> LOGIC
  PRIVATE <--> LOGIC
  TESTS --> CONTRACTS
  TESTS --> LOGIC
  GOVERNANCE --> REFERENCE
  GOVERNANCE --> TESTS
```

## Evidence precedence

```text
final paid / invoice
  > receipt
  > other finalized actual
  > quote / approved estimate
  > manual adjustment
```

Only completed, operational, correctly normalized evidence with stable
project/property linkage may influence the catalog automatically. Anomalies
remain excluded until human review is recorded.

Catalog prices and component labels come from the workbook. Work action,
labor trade, material class, and physical scope are versioned, rule-based
classifications of those labels, retained as metadata so they can be revised
without changing estimator code.

The old RealBooks accounting taxonomy is mapped to each new scope only for a
descriptive aggregate. Because one old bucket can support several new scopes,
those totals must not be added across scopes and receive dynamic weight zero.
The exact-schema synthetic product likewise receives dynamic weight zero.

The initial location policy uses state profiles and five tracked Florida metro
profiles. ZIP is diagnostic within the chosen broad profile. As eligible direct
outcomes accumulate, the formula replaces only the static side with observed
same-market cost; it does not geographically scale observed outcomes.

## Separation from the frozen pilot

The scope catalog is the default planning workflow. The accepted
positive-billing estimator remains frozen as a separate observed-data pilot
with its own target, conformal interval, evidence tiers, and ADR 0014
prospective evaluation. Catalog feedback does not mutate that artifact.

ADR 0017 supersedes ADR 0016 only for scope-catalog geography initialization
and the scope evidence products. It does not change the frozen pilot.

The multi-scope composition layer is documented in
`docs/architecture/property_estimator.md`. It consumes scope estimates and
does not change this feedback or frozen-pilot boundary.
