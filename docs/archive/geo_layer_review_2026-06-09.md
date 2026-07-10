# Geo Layer — Senior Engineering Review (2026-06-09)

Scope: the `geo/` modules listed in the brief plus their integration with the
resolver, estimators, validation framework, and the (newly extended) canonical
transaction schema. Review only — **no code was changed**. Language is
audit-/stakeholder-safe: zones are **provisional**, estimates are **directional**,
credibility weights are **engineering priors**, nothing here is "validated".

Bottom line: the geo layer is **unusually disciplined for an MVP** — train-only
medians, seeded splits, paired bootstrap, provider geo fenced from pricing,
explicit provisional/experimental framing. The real risks are not crashes; they
are **terminology and proliferation**: the word "validated" is used for
*administrative* crosswalk checks, there are now **four+ zone vocabularies** with
no single registry, and the schema just gained `candidate_pricing_zone` /
`vendor_base_zip` fields that need explicit guards so experimental/provider
geography cannot leak into canonical estimates.

---

## Deliverable 1 — Code-review findings table

Severity: P0 (must fix before demo / correctness-or-trust breaking), P1 (high),
P2 (medium), P3 (low/polish). "Safe now" = additive/no-approval; "Approval" =
touches a contract (tests/scripts/public names) and needs sign-off.

| # | Sev | File | Problem | Why it matters | Recommended fix | Safe now? |
|---|-----|------|---------|----------------|-----------------|-----------|
| 1 | **P1** | `validated_zones.py`, `zone_validation.py` | Status strings `validated_exact` / `validated_with_armning`... `validated_with_warning` describe **administrative crosswalk consistency**, not pricing validation, but the literal token "validated" reads as pricing-validated to a stakeholder. | Directly conflicts with the rule "do not label any zone as validated." A reviewer skimming a CSV could believe a zone is statistically validated. | Rename to `crosswalk_consistent` / `crosswalk_consistent_with_warning`, or keep strings but add a prominent "administrative, not pricing" column + report banner. | **Approval** (tests `test_zone_validation.py`/`test_validated_zones.py` assert these strings). |
| 2 | **P1** | schema `transaction_schema.py` + resolver | New fields `candidate_pricing_zone` and `vendor_base_zip` exist on the canonical transaction. Nothing yet guarantees the resolver/estimators **ignore** them. | A future populated `candidate_pricing_zone` (Candidate C output) or `vendor_base_zip` (provider HQ) could silently enter the canonical estimate, making experimental/provider geography look canonical. | Add tests asserting `resolve_price_for_location` output is identical with/without those fields set; document them as "non-pricing inputs". | **Safe now** (additive tests/docs). |
| 3 | **P1** | `zones.py`, `zone_design.py`, `validated_zones.py`, crosswalk | **Four+ coexisting zone vocabularies** (provisional four-zone, coarse static, Candidate C revised, diagnostic clusters) + administrative county/CBSA, with **no single registry / status manifest**. | Ownership and "which is canonical" are implicit. This is the top architectural risk; it invites accidental promotion. | Add an additive **zone registry/manifest** (status: canonical/provisional/experimental/deprecated; source; vintage; owner; intended_use). No mapping changes. | **Safe now** (additive). |
| 4 | **P2** | `geo_crosswalks.py:49-50` + `zone_validation.py` | ZIP **34243** crosswalk `primary_county = Manatee` (allocation 0.70) but K5 **observed county = Sarasota**. `validate_k5_zips` passes it (`validated_with_warning`) because observed ⊆ {Manatee,Sarasota}, but the authoritative *primary* disagrees with observed. | County-tier fallback/labels could use a different primary county than the data implies; the mismatch is only surfaced as a generic multi-county warning. | Add an explicit `observed_vs_authoritative_primary_mismatch` flag in `validate_k5_zips`. | **Safe now** (additive diagnostic). |
| 5 | **P2** | `clustering.py:22-30` | `DEFAULT_COST_NUMERIC_COLUMNS` includes cost indices; clusters can be built from **cost features**. If such clusters were ever used as a pricing-zone vocabulary, predicting cost from cost-derived zones is **target leakage**. | Today it is exploratory only, but there is no guard preventing a cost-feature cluster from becoming a candidate pricing zone. | Restrict pricing-zone candidate clustering to **geo-only** features; document cost-feature clusters as diagnostic-only. | Safe now (docs/test); restricting inputs = small change. |
| 6 | **P2** | `zone_design.py` (Candidate D), `clustering.py` | Diagnostic clusters / Candidate D are **defined on the full dataset** then evaluated for holdout lift → mild optimism (in-sample taxonomy). Disclosed in the summary, but not enforced. | Slightly inflates Candidate D/cluster performance; could be over-read. | Keep the disclosure; optionally define clusters on train folds only in a future hardening pass. | Safe now (already disclosed). |
| 7 | **P2** | `zone_design.py`, `statistical_validation.py` | Credibility prior **k=25** and tier acceptance **min_support=5** are fixed engineering priors with **no sensitivity analysis**. min_support=5 accepts very noisy local cells. | Conclusions ("geography inconclusive") could be sensitive to k / min_support; defensibility requires showing they are not. | Add a k- and min_support-sweep (e.g. k∈{10,25,50}, min_support∈{5,10,25}) reported as a sensitivity table. | **Safe now** (additive). |
| 8 | **P2** | `zone_validation.py:101-103` | `category_adjusted_residual` uses **full-dataset** service medians (`transform("median")`), not train-only. | Fine as a *descriptive* dispersion diagnostic, but if read as performance it is in-sample. | Label the column explicitly "descriptive/in-sample"; keep holdout claims to `evaluate_geographic_groupings`. | Safe now (doc/label). |
| 9 | **P3** | `zone_validation.py` (`evaluate_geographic_groupings`) | Reports `random_80_20` and `kfold` splits alongside `group_property_id`; only the grouped split avoids same-property train/test leakage. Recommendations correctly use grouped only, but the report shows all. | A reader could quote the optimistic non-grouped MAE. | Annotate non-grouped splits as "optimistic (property leakage possible)" in the report. | Safe now (doc). |
| 10 | **P3** | `geo_crosswalks.py:161-167` | `normalize_county_name` raises on blank and naively strips the substring " county" (would mangle a hypothetical county containing that word). | Low risk for FL; fail-fast on blank is acceptable. | Leave as-is; note FL-only assumption. | Safe now. |
| 11 | **P3** | `geo/__init__.py` | Bare package docstring; no curated exports despite a large, mixed (canonical/experimental) surface. | Discoverability; nothing signals which submodules are experimental. | Add a docstring index marking experimental modules (`zone_design`, `clustering`). | Safe now (additive). |

**What is genuinely solid (do not "fix"):** `distance.py` (clamped haversine,
bounded coordinate validation); `zipcodes.normalize_zip_code` (string-safe,
leading-zero preserving); `proximity` nearest-credible-ZIP (distance- and
support-constrained); seeded `make_repeated_splits` and seeded bootstrap
(reproducible); `entity_resolution` (deterministic union-find, exact blocking
keys, listings not collapsed in place); `provider_geo_support` (forbidden pricing
columns actively rejected, `support_signal_only`); train-only medians in the
predictive paths; honest conservative statuses in `zone_design`.

---

## Deliverable 2 — Repo-state assessment

### Current architecture in plain English
A query (service category + location) is answered by the **canonical resolver**
`pricing.resolve_price_for_location`, which walks a documented fallback hierarchy
(ZIP → nearest credible ZIP → zone → county → CBSA → state → service-category
baseline), credibility-weights local medians against the category baseline, and
returns a full audit trail. Around it sit **support modules**: ZIP normalization
and distance (`zipcodes`, `distance`, `proximity`); **administrative** geography
(`geo_crosswalks`, `authoritative_sources`, `zone_validation`, `validated_zones`)
that checks observed K5 ZIP/county/CBSA against a documented crosswalk subset;
**zone vocabularies** in `zones.py` (two of them) plus **experimental** study code
in `zone_design.py` (Candidates A–D) and `clustering.py`; and a **provider/listing
geolocation** lane (`provider_schema`, `entity_resolution`, `location_flags`,
`location_enums`, `provider_geo_support`) that is diagnostic-only.

### What is production/demo-facing
`pricing.resolve_price_for_location` (canonical), the K5 grouped-median estimator
behind the Streamlit demo, `zipcodes`/`distance`/`proximity`, and the
service-category baseline. These are the only paths that should produce numbers
shown to anyone.

### What is experimental
`zone_design.py` (all candidate vocabularies incl. Candidate C), `clustering.py`,
diagnostic clusters (Candidate D), and the category-refinement study. Additive,
not imported by the resolver or demo.

### What is validated
**Nothing, in the pricing sense.** Only *administrative* consistency is checked
(observed ZIP/county vs documented crosswalk). No pricing zone has passed
out-of-sample promotion criteria.

### What is provisional
Both zone vocabularies in `zones.py`, the Sarasota four-zone set, Candidate C, and
all county/CBSA groupings as *pricing* signals. The crosswalk subset itself
(8 ZIPs) is provisional reference data pending full HUD-USPS/Census ingestion.

### What is known NOT to be validated
Geography as a pricing improvement: repeated holdout shows the service-category
median remains the strongest conservative baseline; geographic and
credibility-weighted zone models are within noise (CI includes zero); no
candidate (incl. C) met promotion criteria even after category refinement.

### Main technical risks
1. **Terminology**: "validated" used for administrative checks (P1 #1).
2. **Vocabulary proliferation** without a registry (P1 #3).
3. **New schema fields** (`candidate_pricing_zone`, `vendor_base_zip`) lack guards (P1 #2).
4. **Leakage vectors** if cost-feature clusters or full-data taxonomies are promoted (P2 #5/#6).
5. **Untuned priors** (k, min_support) without sensitivity (P2 #7).

### Main business/stakeholder risks
- A stakeholder reading a CSV/report could believe a zone is "validated" when it is only administratively consistent.
- Showing Candidate C's marginal lead without the "fails promotion / within noise" caveat would overclaim.
- The 8-ZIP crosswalk and single-market/single-year data could be mistaken for production-ready geography.

### Immediate cleanup needed before demo (all additive)
1. Add guard tests #2 (resolver ignores `candidate_pricing_zone`/`vendor_base_zip`).
2. Add a report/README banner clarifying "validated" = administrative, not pricing (pair with #1 doc fix).
3. Add the zone registry/manifest (#3) so the demo can point to "one table of statuses".
4. Confirm (test) no resolver/demo import path references Candidate C.

### Deferred cleanup after demo (needs approval / larger)
- Rename administrative `validated_*` statuses (#1, contract change).
- k/min_support sensitivity analysis (#7).
- Full HUD-USPS/Census crosswalk ingestion (replace 8-ZIP subset).
- Decide zone-vocabulary disposition via ADR 0002 (stays Option A today).

---

## Deliverable 3 — Prioritized refactor plan

### Phase 0 — Safety & presentation readiness *(do first; all additive)*
- **Objective:** prevent overclaiming; ensure experimental/provider geography cannot look canonical.
- **Tasks:** (a) tests that `resolve_price_for_location` output is invariant to `candidate_pricing_zone`/`vendor_base_zip`/provider fields; (b) test that no module under `pricing/`, `app/`, or `models/` imports `geo.zone_design` or Candidate C constants; (c) test that no pricing-zone object is emitted with a `validated`-type status unless evidence gates pass; (d) README/report banner: "validated_* = administrative crosswalk consistency, not pricing validation"; (e) confirm CLI/report language uses provisional/experimental/directional.
- **Files:** new `tests/test_geo_safety_guards.py`; docs (`README`, `repo_architecture_map.md`, this file). No behavioral code.
- **Acceptance:** guard tests pass; grep shows no canonical/demo import of zone_design; banner present.
- **Tests:** the guard tests above.
- **Risks:** minimal (additive).
- **Order:** 1.

### Phase 1 — Zone vocabulary consolidation *(additive registry; no mapping edits)*
- **Objective:** make the multiple vocabularies explicit and auditable.
- **Tasks:** add `geo/zone_registry.py` (or `docs/zone_registry.md` + a small module) enumerating each vocabulary with `status` (canonical/provisional/experimental/deprecated), `source`, `vintage`, `owner`, `approval_status`, `intended_use`, and an explicit **administrative-vs-pricing** axis. Recommend ADR update.
- **Files:** new `geo/zone_registry.py`, `docs/adr/0002-*` update; references in `zones.py` docstring (comment only).
- **Acceptance:** every vocabulary appears once with a status; tests assert Candidate C status == `experimental` and four-zone/static == `provisional`; nothing == `canonical` except "service-category baseline / resolver path".
- **Tests:** `test_zone_registry.py` (statuses, no zone marked canonical/validated).
- **Risks:** low; do **not** edit `zones.py` mappings or `test_zones.py`.
- **Order:** 2.

### Phase 2 — Validation hardening
- **Objective:** make zone validation statistically defensible.
- **Tasks:** reuse `statistical_validation` + `zone_design`; add **k and min_support sensitivity sweeps**; ensure MAE primary, RMSE/median-AE secondary, MAPE only where actual>0; paired bootstrap CIs (already present) extended per-zone/per-category; explicit **leakage review doc** (train-only medians; clusters/taxonomy defined on train folds in a "strict" mode); category-mix imbalance already flagged — surface it in the candidate study too.
- **Files:** `geo/zone_design.py` (additive sensitivity functions), new `scripts/zone_sensitivity_analysis.py`, reports.
- **Acceptance:** sensitivity table shows conclusion stability across k/min_support; no promotion unless gates pass at default *and* neighboring settings.
- **Tests:** synthetic determinism + "promotion requires all gates" tests.
- **Risks:** compute time; keep additive.
- **Order:** 3.

### Phase 3 — Geography / reference-data hardening
- **Objective:** replace the 8-ZIP seed with official, broader reference data.
- **Tasks:** HUD-USPS ZIP-county crosswalk ingestion (with allocation ratios), Census/ZCTA caveat handling (already worded), CBSA/county/state normalization (mostly present), an explicit **multi-county ZIP policy** (primary selection + observed-vs-authoritative mismatch flag, finding #4), source-vintage tracking (present via `GeographySource`).
- **Files:** `geo/geo_crosswalks.py`, `geo/authoritative_sources.py`, `data/reference/`, reference-data validation tests.
- **Acceptance:** crosswalk loads/validates full file; allocation ratios sum to 1.0 per ZIP; mismatch flag emitted; tests cover multi-county and unassigned ZIPs.
- **Tests:** crosswalk validation, multi-county (34243/34224), unassigned ZIP, vintage present.
- **Risks:** large data; keep the built-in subset as a fallback for package users.
- **Order:** 4.

### Phase 4 — Provider/listing geography pipeline
- **Objective:** use provider data as market-supply context, never job-cost truth.
- **Tasks:** validate `entity_resolution` determinism (golden tests), address-confidence audit via `location_flags`, service-area-only and out-of-metro-HQ handling, deterministic duplicate handling, and a hard **separation test**: provider fields (`vendor_base_zip`, provider HQ) never enter support counts or final price (extends `provider_geo_support`'s forbidden-column guard).
- **Files:** `geo/provider_schema.py`, `geo/entity_resolution.py`, `geo/location_flags.py`, `pricing/provider_geo_support.py` (guards already exist).
- **Acceptance:** provider geo changes never alter `final_estimate`/`support_count` (test); forbidden pricing columns rejected (present); HQ vs job-location kept distinct.
- **Tests:** provider-does-not-price (exists) extended to schema-level `vendor_base_zip`.
- **Risks:** low; mostly additive guards.
- **Order:** 5.

### Phase 5 — Reporting & stakeholder artifacts
- **Objective:** make the project explainable and audit-safe.
- **Tasks:** generated architecture report (exists: `repo_architecture_map.md`), validation report (exists: `statistical_validation_summary.md`), zone candidate comparison (exists: `zone_candidate_evaluation_summary.md`), limitations sections (present), demo talking points (below + `demo_briefing_for_ray.md`), decision log/ADRs (0001/0002 exist; add ADR for "validated" terminology and zone registry).
- **Files:** `docs/`, `reports/`.
- **Acceptance:** a stakeholder can read one page and state what's validated vs provisional.
- **Tests:** n/a (docs); link-check optional.
- **Order:** 6 (continuous).

---

## Deliverable 4 — Recommended tests

1. **Resolver invariance** to `candidate_pricing_zone`, `vendor_base_zip`, and provider geo fields (output identical). *(Phase 0)*
2. **No canonical/demo import of `geo.zone_design`** or Candidate C constants (static import scan). *(Phase 0)*
3. **No pricing-zone "validated" status** unless evidence gates pass; assert administrative statuses are clearly namespaced. *(Phase 0/1)*
4. **Zone registry** statuses: Candidate C == experimental; four-zone/static == provisional; none == canonical/validated. *(Phase 1)*
5. **Multi-county ZIP** 34243/34224: `is_multi_county_zip` true; observed-vs-authoritative-primary mismatch flag for 34243. *(Phase 3)*
6. **Unassigned/invalid ZIP** through `assign_candidate_*`, crosswalk lookup, and resolver fallback trace (graceful, recorded). *(Phase 0/3)*
7. **k / min_support sensitivity**: conclusion (no promotion) stable across settings. *(Phase 2)*
8. **Leakage guards**: refined labels invariant to shuffled amount (exists); strict-mode clusters defined on train only. *(Phase 2)*
9. **Provider-does-not-price** extended to schema `vendor_base_zip`. *(Phase 4)*
10. **Crosswalk validation**: allocation sums to 1.0; missing source metadata rejected; ZCTA caveat present in report. *(Phase 3)*
11. **Brittleness note:** keep `test_zones.py` as the intentional contract lock, but add a comment that it pins *provisional* values, not validated ones.

---

## Deliverable 5 — Documentation / ADR updates

- **ADR (new): "validated" terminology** — separate *administrative consistency* from *pricing validation*; decide whether to rename `validated_*` statuses (contract change, needs sign-off).
- **ADR (new): zone registry & experimental-module status** — codify status labels and that `zone_design`/`clustering`/Candidate C are experimental.
- **ADR 0002 update** — record that, after the zone-candidate and category-refinement studies, convergence remains unjustified (stays Option A).
- **README** — add a "validated vs provisional vs experimental" banner; correct any stale wording.
- **`repo_architecture_map.md`** — mark `zone_design`/`clustering` experimental; note new schema geo fields and their non-pricing intent.
- **`docs/methodology/candidate_c_tracking.md`** (exists) — keep as the single source for Candidate C status + promotion gates.
- **Limitations** — ensure every generated report keeps the 8-ZIP / single-market / engineering-prior caveats (mostly present).

---

## Deliverable 6 — Demo-safe explanation (for Aaron / Michael / Olga)

> "This is an auditable MVP for regional rehab-cost estimation on Aaron's K5 2023
> Sarasota data. Today it gives a **directional** estimate from service category
> and location, and — importantly — it shows its evidence: how many comparable
> transactions it found, which geography it used, how much it trusted local data
> versus the category baseline, and warnings when data is thin.
>
> We did the honest statistical work before claiming geography matters. Across
> 100 repeated out-of-sample tests, the **service-category median is still the
> strongest conservative baseline**; geographic zones do **not** yet beat it
> within statistical noise. So **all zones remain provisional** — none is
> 'validated'. We built an experimental study (Candidate vocabularies A–D,
> including a revised 'Candidate C') purely to *evaluate* zone ideas; Candidate C
> is the directional leader but **fails the promotion bar**, is **not used by the
> live estimator or the demo**, and stays experimental.
>
> We also found the higher-value lever: splitting broad categories like
> contractor-labor and repairs by sub-type **does** reduce error ~7% — so the next
> step is better job-type/scope data and more transactions in under-covered ZIPs,
> not promoting a zone map. Where we say 'validated' in the geography reports, we
> mean the ZIP/county lines up with documented crosswalk data — an
> **administrative** check, not a pricing claim. Nothing here is production-ready;
> it's a transparent, auditable foundation we can harden as data grows."

**Avoid saying:** "validated zones", "the model learned market prices",
"production-ready", "accurate to the dollar", or any phrasing that treats
Candidate C as a pricing map.
**Do say:** "provisional", "directional", "out-of-sample", "service-category
baseline", "engineering prior", "experimental candidate".
