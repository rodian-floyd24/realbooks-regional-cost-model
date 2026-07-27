# Geography and External-Feature Foundation Audit

Date: 2026-07-23

Audit baseline: `main` at `5a08878e65060231a6957ee2dbdd7a710891be0e`

Authoritative remote: `RealBooks-Inc/realbooks-regional-cost-model`

## Evidence audit

| Requirement | Current state at audit | Evidence | Risk | Required change | Status |
| --- | --- | --- | --- | --- | --- |
| Production geography weight | Category/subcategory-only estimator; geography is metadata with weight `0.0`. | `docs/MODEL_CARD.md`; ADR 0012; `pricing/positive_billing_estimator.py` | Drift toward cosmetic multiplier. | Preserve zero weights and promotion gate. | Preserved |
| Real outcome geography | 1,202 rows, 28 properties; 1,194 rows (99.33%) in Sarasota County and 8 (0.67%) in Charlotte; seven ZIPs; top ZIP 34293 has 633 rows (52.66%); top property has 220 rows (18.30%). | `outputs/canonical_expenses/transactions.csv`; `data/DATA_SNAPSHOT.md` | Metro effect is non-identifiable and concentration can overstate validation. | Acquire independent properties and another real market. | Blocking promotion |
| Stable geography identity | Legacy crosswalk retains one-to-many rows and ratios, but downstream resolution can select a first row and has no typed CBSA delineation vintage. Current table is a documented prototype subset, not a full HUD-USPS snapshot. | `geo/geo_crosswalks.py`; `geo/official_geography.py`; `data/reference/k5_zip_county_cbsa_crosswalk.csv` | Split ZIPs can be forced to one county/CBSA; names/vintages can drift. | Typed identity, stable codes, explicit vintages, weighted aggregation. | Implemented |
| OEWS missingness | Unresolved metro/trade path became numeric `1.0`. | Former `features/geography_mechanisms.py` fallback | Missing geography looked like a real national/reference observation. | Nullable value plus missing reason; fit-time imputation only. | Implemented |
| PPI missingness | Missing/off-series year became numeric `1.0`. | Former `features/geography_mechanisms.py` fallback | Unavailable period looked like a real base-period observation. | Nullable value plus `unavailable_as_of`. | Implemented |
| External time semantics | Source-specific schemas do not share reference, release, ingestion, vintage, and revision fields. | `external/florida_multi_metro/schemas.py` | Current releases can leak into historical evaluation. | Canonical bitemporal contract and deterministic revision selection. | Implemented foundation |
| Historical evaluation | The live repo already excludes 2025 OEWS and 2026 Zillow values from 2023 positive-billing backtests. | `docs/EVALUATION_PROTOCOL.md`; positive-billing remediation | Prompt's current-value historical-join concern was partly already remediated, but no reusable join contract existed. | Make exclusion structural and testable. | Implemented |
| Restatement | Existing cross-metro report uses a PPI 2023-dollar diagnostic, with limitations stated, but no incompatible mode artifact. | `reports/cross_metro_benchmark_diagnostics.md` | A restated analysis could be mislabeled as as-of performance. | Separate restatement schema/API/filename. | Implemented |
| Zillow/FHFA interpretation | Housing-price indexes were labeled demand pressure and had entered old challenger work; production excludes them. | `features/geography_mechanisms.py`; `external/florida_multi_metro/schemas.py`; model card | Broad housing levels can be mistaken for a construction mechanism. | Reclassify in current docs/code as broad diagnostic only. | Implemented |
| Permit comparability | Permit valuations are benchmark-only. Cross-metro diagnostics already exclude St. Petersburg trade cells because one whole-application value is repeated on sub-permits. | ADR 0009; `external/florida_multi_metro/cross_metro_diagnostics.py`; report | Raw levels mainly measure jurisdiction/application conventions. | Keep application-grain dedup and prohibit level use. | Already remediated |
| External source coverage | Live report: Orlando permits 12,000; Miami 12,000; St. Petersburg 3,398; BPS 10; parcels 0; OEWS 50; PPI 7; FHFA 87. Permit gate has 11,296 qualifying benchmarks across three metros, but none are transaction truth. | `reports/florida_multi_metro_support_report.md` generated 2026-07-11 | Benchmark volume can be misread as real geographic outcome support. | Preserve roles and training prohibition. | Enforced |
| Artifact parity | Positive-billing production artifact is frozen and parity-governed; external transforms had no serialized fit contract. | ADR 0014; `governance/pilot_baseline.py`; `external/feature_transform.py` | Offline imputation/support could differ from serving. | Serialize fold-fitted transforms; no serving recomputation. | Implemented foundation |
| Source-identifying missingness | No shared missing-reason vocabulary or leave-one-source requirement. | Source-specific schemas and reports | Availability patterns may identify source/market rather than mechanism. | Controlled reasons, explicit indicators, leave-one-source diagnostics. | Implemented protocol; empirical test deferred |

## Repository and baseline

At task start, `main` matched `origin/main` at `5a08878`; the personal fork was
secondary. The worktree contained unrelated untracked prompt/reference/PDF/ZIP
files, which were preserved. The focused pre-change baseline was 35 passed:

```text
pytest -q tests/test_stage5_geography_mechanisms.py \
  tests/test_geo_crosswalks.py \
  tests/test_florida_multi_metro_schemas.py \
  tests/test_florida_multi_metro_bls_oews.py \
  tests/test_florida_multi_metro_bls_ppi.py \
  tests/test_florida_multi_metro_miami_stpete_permits.py \
  tests/test_geography_promotion_policy.py
```

Relevant accepted decisions remain ADR 0006 (geography not primary), ADR 0008
(scope-first external strategy), ADR 0009 (permit debiasing/roles), ADR 0012
(positive-billing target and zero-weight geography), and ADR 0014 (pilot
governance). ADR 0015 adds architecture without reopening those decisions.

## Implemented coherent slice

- `geo/identity.py`: stable, provenance-bearing, weighted ZIP identities and
  full-coverage aggregation.
- `external/bitemporal.py`: role-safe observations, store snapshot ID,
  release-safe selection, incompatible as-of/restatement artifacts, and
  declared restatement formula.
- `external/feature_transform.py`: training-fold median artifact with missing
  indicators and deterministic save/load.
- Stage 5: unresolved labor/PPI values stay null with structured reasons;
  Zillow is explicitly diagnostic.
- Contract/regression tests, ADR, data dictionary, model card, and experiment
  protocol.

No production estimator feature contract, frozen pilot artifact, point
estimate, interval, or response behavior changed.

## Scientific status and limitations

The repository can now represent and test external features without confusing
reference time, release time, ingestion time, revisions, missingness, or
geographic ambiguity. This makes future challenger experiments reproducible;
it does not make the current data geographically identifying.

No geography/external challenger is promotion-eligible. RealBooks outcomes
remain overwhelmingly one county and one 2023 market; permit valuations are
administrative benchmarks; PPI is national/temporal; OEWS omits self-employed
contractors; Zillow/FHFA is broad housing-market context. Conditional
geographic lift therefore remains unknown, not zero.

## Deferred backlog

1. **Official crosswalk snapshot** — ingest a pinned HUD-USPS ZIP-to-county and
   ZIP-to-CBSA vintage, record ratio basis and checksum, map to the applicable
   OMB CBSA delineation, and add national coverage fixtures.
2. **QCEW** — county × construction NAICS wages/employment/establishments with
   releases, revisions, suppression, and as-of tests.
3. **CBP + Nonemployer Statistics** — contractor supply with NAICS vintage,
   county codes, suppression, and housing-unit denominators.
4. **OEWS/PPI migration** — emit canonical bitemporal rows from current
   adapters and freeze their raw checksums.
5. **Source-missingness diagnostic** — run leave-one-source/metro experiments
   once multi-source real outcomes exist; block features whose missingness is a
   source proxy.
6. **Matched scope baskets and prospective actuals** — collect comparable
   scopes across at least one additional market before geographic promotion.

Implementation and promotion of these items requires green hard-split
validation and, where applicable, source/licensing review and an explicit
human decision.

## Validation

Final verification on the completed implementation:

```text
git diff --check
python -m compileall -q src tests
pytest -q tests/test_bitemporal_external_features.py \
  tests/test_geography_identity_contract.py \
  tests/test_external_feature_transform.py \
  tests/test_geography_mechanism_missingness.py \
  tests/test_stage5_geography_mechanisms.py \
  tests/test_geo_crosswalks.py \
  tests/test_geography_promotion_policy.py \
  tests/test_florida_multi_metro_schemas.py \
  tests/test_florida_multi_metro_miami_stpete_permits.py \
  tests/test_adr_0014_governance.py
# 54 passed

pytest -q
# 1,316 passed, 8 skipped, 66 warnings in 285.11s
```

All 66 warnings are the existing scikit-learn warning that the Stage 4
LightGBM test matrix lacks feature names after the regressor was fit with
feature names. There were no failures. The mode-separation tests write and
rehydrate deterministic temporary artifacts; the imputer test proves
save/load transformation equivalence and training-fold-only medians.
