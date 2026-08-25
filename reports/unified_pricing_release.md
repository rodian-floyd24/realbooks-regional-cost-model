# Unified Pricing Release Evidence

This report is generated from `data/manifests/unified_pricing_release.v2.json`. It describes one canonical, source-aware pricing table and one governed estimator artifact with target-aware heads. Source systems are provenance and financial semantics—not competing applications.

Governed model identity: `unified-source-aware-pricing-hierarchy.v2`; canonical evidence contract: `canonical-pricing-evidence.v1`; evaluation: `unified-pricing-head-evaluation.v1`.

## Candidate verdict

The pipeline and local Streamlit calculator are internal candidates. They are not production-promoted, do not authorize database writes, and make no contractor-bid, final-paid, local-geographic, or production-accuracy claim.

The calculator defaults to governed recommendation mode. The current `base_unit_cost` head is rejected and `scope_job_cost` is prior-only, so neither can return a recommended allowance. Explicit internal research mode labels them `Candidate estimate` and `Planning prior` respectively.

Head evaluation decisions are automated governance evidence, not human production approvals. The current release has no production-promotion record for any head. A future production promotion must be separately reviewer-approved, versioned, and hash-bound. Hash validation detects missing, stale, inconsistent, or dependency-tampered artifacts, but cannot prove authenticity against a coherent rewrite of both a trusted manifest and its hashes without an external signature or attestation.

Procedural release rules are versioned in `data/policies/unified_pricing_governance.v1.json` and hash-bound here as `unified-pricing-governance.2026-08-23.v2`. Current counts and head decisions remain authoritative only in this release manifest.

## Population

- Source records: **13,520**.
- Target-aware evidence records: **53,191**.
- Estimator-admitted evidence records: **19,552**.
- Synthetic records admitted: **0**.

| Source | Source records | Evidence records | Estimator-admitted | Role / compatible grain |
|---|---:|---:|---:|---|
| `faster_freedom` | 56 | 168 | 168 | CPI-adjusted native-namespace planning prior |
| `insurance_2026_q2` | 11,649 | 51,208 | 18,182 | Authorized costbook unit/component/crew targets |
| `k5` | 1,202 | 1,202 | 1,202 | Historical transaction/line-item totals |
| `realbooks` | 613 | 613 | 0 | System-allowance calibration only |

The 613 RealBooks rows reproduce the 116-calculation count gate from an authorized development-database reconstruction. They are not a verified production point-in-time snapshot, and all 613 currently remain outside estimator fit because no row passes the complete source-graph, reviewed mapping, unit, and quantity gates.

Faster Freedom prices use BLS series `CUURS24BSA0`: June 2025 `293.580` to June 2026 `302.095`, factor `1.029004019347367`. Fixed/item/range values round upward to $50 and square-foot rates upward to $0.05. These are native-namespace prior anchors, not geographic observations or Insurance scope identities.

## Estimator heads and evidence holdout

The artifact contains **9** trained target-aware heads. The table below reports governed evidence-holdout diagnostics only; it is not a production-accuracy scorecard.

| Head | Training status | Decision | Fit rows | Holdout rows | MAE | Baseline MAE | MAE improvement | P95 AE | Coverage |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `adjustment_unit_cost` | `insufficient_support` | `not_promoted` | 1 | 1 | — | — | — | — | — |
| `base_unit_cost` | `trained` | `not_promoted` | 3,958 | 793 | 222.6383 | 319.1772 | +30.25% | 964.0400 | 1.0000 |
| `crew_hourly_rate` | `trained` | `internal_candidate` | 3,900 | 783 | 0.6436 | 4.8319 | +86.68% | 1.4900 | 1.0000 |
| `crew_manhours_per_unit` | `trained` | `not_promoted` | 3,900 | 783 | 0.7150 | 0.6537 | -9.37% | 2.9180 | 1.0000 |
| `equipment_unit_cost` | `trained` | `not_promoted` | 208 | 40 | 2.2927 | 8.4113 | +72.74% | 9.0000 | 1.0000 |
| `historical_line_item_total` | `trained` | `not_promoted` | 33 | 0 | — | — | — | — | — |
| `historical_transaction_total` | `trained` | `not_promoted` | 1,169 | 185 | 547.3251 | 405.5084 | -34.97% | 1442.9020 | 1.0000 |
| `labor_unit_cost` | `trained` | `not_promoted` | 3,956 | 783 | 59.4440 | 55.4627 | -7.18% | 203.9600 | 1.0000 |
| `material_unit_cost` | `trained` | `not_promoted` | 2,389 | 464 | 292.7181 | 259.2265 | -12.92% | 1176.1000 | 1.0000 |
| `scope_job_cost` | `trained_prior_only` | `not_promoted` | 38 | 0 | — | — | — | — | — |
| `system_allowance_calibration` | `not_trained` | `not_promoted` | 0 | 0 | — | — | — | — | — |

Controls: leakage-group hashing plus source-specific overlap audits prevent declared duplicate/assembly leakage; evidence-family weighting prevents row-volume domination without becoming a blanket split key; raw source metadata and geography are excluded as unconstrained predictors; governed namespace remains a scope-identity/compatibility fallback firewall; preserved crew code/trade condition only the crew-rate head before its unchanged broader fallbacks; units and financial grains never fall back across compatibility heads; priors and calibration targets are not scored as outcomes.
K5 or RealBooks weighting-family labels may appear in both partitions when their records belong to distinct source-native leakage groups. That condition is explicitly audited and allowed; every source must still have zero `leakage_group_id` overlap. Insurance and Faster Freedom must also have zero weighting-family overlap.

## Run the internal calculator through the fail-closed entrypoint

The local model, canonical table, precomputed disposition ledger, and evaluation artifact are required and are intentionally not bundled in a clean clone:

```bash
export REALBOOKS_PRICING_ASSET_MODE=private_local
python scripts/run_unified_pricing_app.py -- --server.headless true
```

The calculator exposes controlled-scope and state selectors, governed unit and quantity inputs, and a single Calculate action. It displays the provisional state benchmark separately after the geography-neutral model lookup without applying it, applies the versioned 10% contingency to the governed geography-neutral amount, shows only contributing lookup-cell sources plus matching hierarchy, and hides a result immediately when any input becomes stale.
The 50-state table is version `florida-rebased-state-multipliers.v1`, rebased to Florida/Sarasota at 1.0000. It is a Cost To Renovate benchmark prior, not a learned state effect, contractor outcome, or county/ZIP precision claim.

Private-local defaults are `artifacts/unified_pricing_estimator.v1.json` (`REALBOOKS_UNIFIED_PRICING_MODEL`), `data/processed/pricing/canonical_pricing_evidence.v1.csv` (`REALBOOKS_CANONICAL_PRICING_EVIDENCE`), `data/processed/pricing/unified_pricing_dispositions.v1.csv` (`REALBOOKS_UNIFIED_PRICING_DISPOSITIONS`), and `data/processed/pricing/unified_pricing_evaluation.v1.json` (`REALBOOKS_UNIFIED_PRICING_EVALUATION`). The required release manifest defaults to `data/manifests/unified_pricing_release.v2.json` and may be overridden with `REALBOOKS_UNIFIED_PRICING_RELEASE` only when its independent expected digest is supplied in `REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256`. The app verifies the model, table, disposition, evaluation, and state-multiplier hashes against their records in that release and fails closed on stale hashes, missing artifacts, unsupported targets, or synthetic evidence. The state table defaults to `data/reference/florida_rebased_state_multipliers.v1.csv` and may be overridden with `REALBOOKS_STATE_MULTIPLIERS`; unapproved geography still cannot enter model prediction features, and the state benchmark remains an unapplied post-model metadata layer.
The local serialized model is private-derived. Singleton-support lookup cells may reproduce exact source values, so the model remains ignored and is not a privacy-safe artifact to publish. The authorized public derivation must first reconstruct the model exactly from retained admitted evidence, suppress cells below three rows or families, and apply the versioned bucket policy so no serialized lookup value equals any admitted private target.

## Reproducibility

```bash
python scripts/build_unified_pricing_release.py --check
python scripts/build_unified_pricing_release.py --local-preflight
```

The first command validates tracked contracts, fingerprints, and this report without private files. The second additionally hashes and reconciles every local canonical/model/evaluation/disposition artifact.
