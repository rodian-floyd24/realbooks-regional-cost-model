---
title: "Day 3 Work Summary"
subtitle: "RealBooks Regional Rehab-Cost Model"
author: "Raymond Odian-Floyd"
date: "May 28, 2026"
geometry: margin=0.85in
fontsize: 10.5pt
mainfont: Helvetica
colorlinks: true
toc: true
toc-depth: 2
---

# Executive Summary

Day 3 focused on moving the RealBooks regional rehab-cost MVP from a working prototype toward a more professional, maintainable, and production-ready foundation. The main workstreams were documentation readability, data validation hardening, external benchmark governance, geographic and pricing-zone reliability, clustering safety, credibility-estimator robustness, and stricter test coverage.

The project stayed within the intended guardrails throughout the day. No scraping was added. No private RealBooks data was added. No contractor identities, credentials, copied web content, authenticated-source data, or real pricing data were introduced. All new test data remained synthetic and deterministic.

By the end of the day, the repository had moved beyond demo code that simply runs. It now has a stronger engineering base: clearer documentation, stricter canonical validation rules, safer CSV ingestion, compliant manual benchmark scaffolding, immutable provisional zone definitions, safer distance and sparse-ZIP fallback logic, more defensible clustering behavior, hardened credibility math, package-level modeling exports, and a full test suite at `244 passed`.

# Documentation Cleanup

The day started with improving the project documentation package. The existing `Code_Documentation.pdf` was revised from a raw function-dump style artifact into a more readable technical guide.

The updated documentation now includes:

- A quick summary of the RealBooks regional rehab-cost MVP.
- The MVP data and modeling flow.
- Plain-language explanations of the main project concepts.
- A repository map.
- Explanations of the core modules.
- Runnable demo instructions.
- Testing commands.
- Project guardrails.
- Next implementation tasks.
- A one-page mental model.

The editable source file `documentation.md` was updated, and `generate_docs.py` was rewritten so the PDF can be regenerated cleanly. The rendered PDF was checked through page-image layout review to confirm the output was readable.

Verification included:

```bash
python3 generate_docs.py
python3 -m compileall generate_docs.py
pytest tests/test_demo_mvp_cost_estimation.py -q
```

# Data Validation Hardening

The next major workstream was production-readiness hardening for the data validation layer.

Updated files included:

- `src/realbooks_cost_model/data/validators.py`
- `src/realbooks_cost_model/data/schemas.py`
- `src/realbooks_cost_model/data/loaders.py`
- `tests/test_validators.py`
- `tests/test_schemas.py`
- `tests/test_loaders.py`

ZIP-code validation was strengthened substantially. The system now accepts valid five-digit ZIP codes, preserves leading zeros, normalizes valid ZIP+4 values to the base five-digit ZIP, and rejects malformed inputs such as `abcde`, `3423`, `342321`, `34232.0`, `FL 34232`, and invalid ZIP+4 formats.

State validation was also tightened. The prior permissive two-letter check was replaced with validation against real U.S. state abbreviations plus DC.

Cost validation was made safer. Nonnegative cost validation now rejects negative values, `NaN`, positive infinity, and negative infinity. A controlled `cost_unit` taxonomy was added:

- `total_project`
- `per_sqft`
- `per_linear_ft`
- `per_item`
- `hourly`

Source-type handling was normalized through stripping and lowercase conversion.

The schema layer was updated to enforce stronger required-field constraints, benchmark price-range consistency, latitude and longitude bounds, and validation of canonical rehab-cost observation fields.

The CSV loader remained intentionally thin. It preserves text-like fields, avoids row-level business validation, and now supports optional raw-to-canonical column mapping:

| Raw Column | Canonical Column |
| --- | --- |
| `transaction_id` | `observation_id` |
| `category` | `service_category` |
| `subcategory` | `sub_category` |

This keeps the loader backward-compatible while giving the ingestion path a clean bridge into canonical schemas.

Targeted validation, schema, and loader tests passed:

```bash
pytest tests/test_validators.py tests/test_schemas.py tests/test_loaders.py -q
# 41 passed
```

The full suite then passed:

```bash
pytest -q
# 111 passed
```

# Angie Manual Benchmark Module

The third major workstream hardened the Angie-style manual external benchmark module while preserving the compliance boundary.

Updated files included:

- `src/realbooks_cost_model/external/angies_list_schema.py`
- `src/realbooks_cost_model/external/manual_collection_template.py`
- `src/realbooks_cost_model/external/__init__.py`
- `tests/test_angies_list_schema.py`
- `tests/test_manual_collection_template.py`

The ambiguous `STRING_COMPATIBLE_COLUMNS` constant was replaced with the clearer `TEXT_PRESERVE_COLUMNS`, reflecting that most non-price fields in the manual collection template are text fields.

Required fields such as `service_category` and `source_name` now reject blank strings. Optional text fields such as `sub_category`, `city`, `source_url`, and `notes` now normalize blank strings to `None`.

Price validation was hardened so manual benchmark rows are rejected when:

- All reported price fields are missing.
- Any reported price is negative.
- `reported_low_price > reported_median_price`.
- `reported_median_price > reported_high_price`.
- `reported_low_price > reported_high_price`.

The geography policy was clarified. A manual benchmark row must include at least one geographic signal among `city`, `state`, or `zip_code`. State and ZIP validation reuse the shared hardened validators.

The manual template generator remains header-only and creates parent directories automatically. It does not write sample rows or fake prices. The backward-compatible alias still works, and the external package initializer now exports the public API cleanly.

Targeted Angie/manual-template tests passed:

```bash
pytest tests/test_angies_list_schema.py tests/test_manual_collection_template.py -q
# 22 passed
```

The full suite then passed:

```bash
pytest -q
# 129 passed
```

# Geography And Pricing-Zone Hardening

The fourth major block hardened the geography and pricing-zone layer.

Updated files included:

- `src/realbooks_cost_model/geo/zones.py`
- `src/realbooks_cost_model/geo/zipcodes.py`
- `src/realbooks_cost_model/geo/distance.py`
- `src/realbooks_cost_model/geo/clustering.py`
- `tests/test_zones.py`
- `tests/test_zipcodes.py`
- `tests/test_distance.py`
- `tests/test_clustering.py`

ZIP normalization was centralized. `zones.py` previously had its own weaker private ZIP normalizer. That private normalizer was removed, and zone assignment now uses the canonical `normalize_zip_code()` from `zipcodes.py`.

Zone assignment now returns `None` for invalid ZIP inputs rather than leaking exceptions into higher-level code.

The `PricingZone` dataclass was made more genuinely immutable. The nested mutable list fields were replaced with tuples:

- `included_zip_codes`
- `assumptions`

Static zone construction and zone-map construction were cached with `lru_cache`.

ZIP normalization was made stricter. String ZIPs are no longer silently zero-padded. Only integer inputs may be padded. This prevents malformed strings like `123` or `3423` from becoming valid-looking ZIPs.

The ZIP fallback system gained a new `normalize_zone_assignments()` helper. It normalizes ZIP assignment keys, strips zone IDs, rejects blank zone IDs, and fails loudly for invalid assignment dictionaries.

Distance handling was hardened. The haversine function now rejects `NaN`, positive infinity, negative infinity, missing coordinates, nonnumeric coordinates, and out-of-bounds coordinates. The haversine intermediate value is clamped to `[0, 1]` to protect against floating-point roundoff near antipodal points.

Distance matrix construction was optimized by building a ZIP-indexed lookup once instead of repeatedly scanning the DataFrame inside nested loops.

The clustering layer was also improved. Numeric-looking string feature columns are now accepted, which matters because CSV-loaded feature data often arrives as strings. ZIP codes remain excluded from clustering matrices.

Hybrid geography/cost weighting was corrected so weights are applied after imputation and standardization. This means `geo_weight` and `cost_weight` now affect clustering geometry instead of being mostly neutralized by later scaling.

Targeted geography and clustering tests passed:

```bash
pytest tests/test_distance.py tests/test_zipcodes.py tests/test_zones.py tests/test_clustering.py -q
# 60 passed
```

The full suite then passed:

```bash
pytest -q
# 153 passed
```

# Modeling And Credibility Estimator

After the geography, clustering, and estimator-layer planning, the modeling and credibility updates were completed.

Updated files included:

- `src/realbooks_cost_model/modeling/credibility.py`
- `src/realbooks_cost_model/modeling/cost_estimator.py`
- `src/realbooks_cost_model/modeling/__init__.py`
- `tests/test_credibility.py`
- `tests/test_cost_estimator.py`
- `tests/test_modeling_exports.py`

The credibility-estimator layer was hardened so all numeric paths now reject booleans, `NaN`, positive infinity, and negative infinity. Optional cost fields still allow `None` only where mathematically intended, while required seed costs still reject missing values.

The credibility constant `k` remains strictly positive, observation counts remain nonnegative, and both `external_weight` and `reliability` are finite and bounded.

The core credibility formula was deliberately preserved:

```text
w = n / (n + k)
```

The interpretation remains straightforward:

- Seed cost provides the baseline.
- External benchmark data can adjust the seed into a prior.
- Live RealBooks transaction evidence increasingly overrides the prior as sample size grows.

Estimator documentation was improved. Docstrings now clarify that `n_live` and `n_observations` may represent either raw observation counts or effective sample sizes. They also clarify that `live_cost` should represent an aggregated live estimate for the same service/geographic segment, such as a mean, median, or other approved summary.

The diagnostic output structure was preserved. `BlendedCostEstimate` remains frozen and keeps:

- `estimated_cost`
- `prior_cost`
- `seed_cost`
- `external_cost`
- `live_cost`
- `n_live`
- `live_weight`
- `external_weight`
- `method`

The modeling package initializer now exposes the public modeling API directly:

- `BlendedCostEstimate`
- `blend_seed_external_live`
- `estimate_blended_cost`
- `calculate_seed_external_prior`
- `credibility_weight`
- `effective_sample_size_weight`
- `validate_nonnegative_cost`

Testing was expanded to prove that diagnostic estimates and scalar compatibility estimates agree across representative cases:

- Seed only.
- Seed plus external.
- Seed plus live.
- Seed plus external plus live.
- Live cost supplied with zero live credibility.
- Missing external cost with live cost supplied.
- External weight equal to `0`.
- External weight equal to `1`.

Targeted modeling tests passed:

```bash
pytest tests/test_credibility.py tests/test_cost_estimator.py tests/test_modeling_exports.py -q
# 60 passed
```

The full suite then passed:

```bash
pytest -q
# 198 passed
```

# Strict Test-Suite Hardening

The final Day 3 workstream was a strict professional-grade test-suite hardening pass.

Primary files affected included:

- `tests/test_zipcodes.py`
- `tests/test_distance.py`
- `tests/test_zones.py`
- `tests/test_clustering.py`
- `tests/test_credibility.py`
- `tests/test_cost_estimator.py`
- `tests/test_modeling_exports.py`
- `tests/test_schema.py`

One real implementation defect was exposed and fixed in:

- `src/realbooks_cost_model/geo/zipcodes.py`

The stricter ZIP tests caught that `12345-abc` was being accepted because the normalizer split on any hyphen before validating the ZIP+4 structure. That was incorrect. The implementation was fixed so only valid ZIP+4 strings such as `34232-1234` normalize to the base ZIP. Malformed hyphenated strings now raise errors.

The strengthened ZIP tests now enforce the distinction between integer padding and malformed string repair:

- Integer `1234` may normalize to `01234`.
- String `1234` must fail.
- Floats must fail.
- Float-like strings must fail.
- Booleans must fail.
- Blank strings must fail.
- Malformed ZIPs must fail.
- Non-ZIP strings must fail.

Zone-assignment normalization is now tested directly, including:

- ZIP key normalization.
- Stripped zone IDs.
- Duplicate normalized ZIP handling.
- Invalid ZIP assignment rejection.
- Blank zone ID rejection.

Sparse ZIP inheritance was tested more strictly. Direct zone assignments must take precedence over nearest-neighbor fallback, and invalid reference assignment dictionaries must fail loudly.

Distance tests now enforce finite-coordinate behavior. The strict haversine function rejects missing, nonnumeric, `NaN`, infinite, and out-of-bounds coordinates. The safe distance wrapper returns `None` for invalid coordinate input instead of raising.

Distance matrix tests enforce:

- Square shape.
- Normalized ZIP labels.
- Zero diagonal entries.
- Symmetry for valid coordinate pairs.
- `NaN` distances when coordinates are missing.

Zone tests now enforce immutability and integrity:

- Initial Sarasota zones must be a nonempty tuple.
- Every item must be a `PricingZone`.
- Zone IDs must be unique.
- ZIP assignments must be unique across zones.
- Every zone ZIP must already be normalized.
- Nested collections must be tuples, not lists.

Clustering tests now enforce that numeric-looking string columns are accepted when users pass feature DataFrames directly. ZIP code is explicitly excluded from numeric clustering features. The tests also verify post-standardization feature-group weighting behavior.

Credibility and estimator tests were tightened. The suite now rejects booleans and nonfinite values across costs, observation counts, `k`, reliability, and external weights. Diagnostic blended estimates must match scalar compatibility estimates across representative cases.

Method-label behavior was also strengthened. A live cost with zero live credibility must not be labeled as a live blend:

- With no external benchmark, the method remains `seed_only`.
- With an external benchmark, the method remains `seed_external_prior`.

Final verification for this strict pass:

```bash
pytest tests/test_zipcodes.py tests/test_distance.py tests/test_zones.py tests/test_clustering.py tests/test_credibility.py tests/test_cost_estimator.py tests/test_modeling_exports.py tests/test_schema.py -q
# 168 passed

python3 -m compileall src tests examples
# passed

pytest -q
# 244 passed
```

# Final Day 3 State

By the end of Day 3, the full project test suite had grown to:

```text
244 passed
```

The repository is now significantly more defensible:

- ZIP behavior is strict.
- Invalid geographic assignments fail loudly.
- Sparse-zone fallback is deterministic.
- Coordinate math rejects nonfinite values.
- Distance matrices are integrity-checked.
- Zone definitions are immutable.
- Clustering handles numeric-looking strings correctly.
- Clustering weights are applied after standardization.
- Credibility calculations reject unsafe numeric inputs.
- Estimator diagnostics agree with scalar wrappers.
- Modeling exports are tested.
- Documentation is easier to read.
- Compliance boundaries remain intact.

Day 3 was not just an increase in code volume. It was a real engineering hardening pass. The project moved from a promising MVP into a stronger technical foundation for reliable ingestion, explainable regional estimation, and future RealBooks integration.
