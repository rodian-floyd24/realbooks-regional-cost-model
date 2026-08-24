# Decision Register — RealBooks Regional Cost Model (2026-06-09, updated 2026-06-10)

Two sections: **S-entries** are strategic decisions already aligned with
stakeholders at the 2026-05-27 kickoff (source: "Raymond Assignment Walk-thru"
Gemini notes); **D-entries** are architectural decisions that need team
sign-off. Each D-entry: context, options, recommendation, consequences, tests
affected, files affected. Detailed ADRs exist for D1 and D2 (`adr/0001-...`,
`adr/0002-...`). Demo-safe framing applies: auditable MVP, provisional zones,
engineering priors.

Rules of engagement:
- **The test suite is the contract.** Any decision that changes an asserted
  value/export/output shape requires rewriting the corresponding tests under
  sign-off — never a quiet edit.
- **Proposal review protocol (S3):** any new strategic direction requires a
  formal proposal presented to Aaron, Michael, and Olga before execution.

---

## Strategic decisions — aligned at 2026-05-27 kickoff

## S1 — Florida-first market expansion  *(ALIGNED 2026-05-27)*
- **Decision:** Go-to-market geography starts in Florida (Sarasota County prototype), with subsequent expansion into Georgia and Texas. The app is available nationwide; marketing and modeling focus are Florida-first.
- **Status in repo:** Reflected — Sarasota-centric zone work (`docs/archive/sarasota_pricing_zones.md`, `geo/zones.py`). Georgia/Texas expansion has no repo work yet (expected; sequenced after Florida).

## S2 — Static ZIP pricing first, dynamic clustering later  *(ALIGNED 2026-05-27)*
- **Decision:** Start with static ZIP-code-based pricing zones; transition to dynamic clustering only once sufficient live transaction data is acquired. Data-poor ZIPs inherit pricing from nearest data-rich neighbors (Aaron's "seed collapse" model). Aaron's prior: Sarasota County needs ~3–4 zones, not 56 per-ZIP prices.
- **Status in repo:** Reflected — provisional four-zone Sarasota set, BallTree nearest-ZIP inheritance with sparse-ZIP guardrails, clustering deferred pending holdout evidence (see D2).

## S3 — Mandatory proposal review protocol  *(ALIGNED 2026-05-27)*
- **Decision:** Formal review and proposal presentation to Aaron, Michael, and Olga before moving forward with any new strategic direction. Cadence: daily sync with Michael and Olga, weekly sync with Aaron.
- **Status in repo:** Process decision — recorded here as a rule of engagement. The D-entries below are the queue of items awaiting this review.

## S4 — Open-source-first technology procurement  *(ALIGNED 2026-05-27)*
- **Decision:** Prioritize open-source solutions over paid platforms to preserve financial runway (~12 months to profitability). PySpark/Databricks evaluated and rejected for MVP scale.
- **Status in repo:** Reflected — `docs/stakeholder/technology_evaluation.md`; current stack is pandas/scikit-learn/Streamlit.

## S5 — Three-tier model: seed → live transactions → personalization  *(ALIGNED 2026-05-27)*
- **Decision:** Estimator intelligence layers in three tiers: Level 1 = Sam Prim seed data; Level 2 = live transaction data; Level 3 = per-investor personalization. The weighting transition (when a geolocation has enough live data to outweigh seed) is the core technical problem.
- **Status in repo:** Tiers 1–2 reflected — 3-tier blend in `modeling/` (canonical home undecided, see D1) and credibility weighting (`models/credibility.py`, `docs/methodology/CREDIBILITY.md`). Tier 3 now has a disabled-by-default governed research design; real support is zero, factor application remains 1.0, and production use is blocked — see gap G1.

## S6 — Angie's List data is a high-side boundary, not pricing truth  *(ALIGNED 2026-05-27)*
- **Decision:** Scraped/collected Angie's List-style data represents retail/homeowner pricing (often above investor pricing, e.g. $10k retail vs $7k investor HVAC) and is used only as an upper-bound sanity signal, never as a direct pricing factor.
- **Status in repo:** Reflected — `external/angies_list_schema.py`, `docs/stakeholder/angies_list_research.md`; provider/Angi-style signals documented as diagnostics only. No scraped dataset ingested yet — see gap G2.

---

## Architectural decisions — need sign-off (per S3)

## D1 — Keep or retire `modeling/`? (see ADR 0001)
- **Context:** `modeling/` is self-labeled legacy but uniquely provides the 3-tier seed→external→live blend and the grouped-median estimator. It is used by the example demos and the app, and pinned by tests.
- **Options:** (A) retire after migrating callers; (B) thin delegating compat shims; (C) keep as a documented supporting layer.
- **Recommendation:** **C now, revisit A later.** B isn't feasible until a canonical home for the 3-tier blend exists (nothing to delegate to).
- **Consequences:** C = zero behavioral change, suite stays green. A = new blend home + caller migration + test rewrites + deprecation release.
- **Tests affected:** `test_modeling_exports.py`, `test_cost_estimator.py`, `test_credibility.py`, `test_grouped_estimator.py`.
- **Files affected:** `modeling/*`, `examples/*`, `app/`, (A only) a new `pricing/` or `blending/` module.

## D2 — Keep or converge the two ZIP→zone vocabularies? (see ADR 0002)
- **Context:** A coarse "static" vocabulary (`assign_regional_cost_zone`) and the provisional four-zone Sarasota set (`assign_zip_to_initial_zone`) intentionally coexist; the same ZIP can map differently by function. Both are pinned by `test_zones.py`. The canonical resolver uses geo-reference `zone_id`, not these maps.
- **Options:** (A) keep both, documented; (B) converge onto one canonical vocabulary.
- **Recommendation:** **A now; defer B to a data-driven decision.** Convergence is value-changing and needs support-count/holdout evidence first.
- **Consequences:** A = no change, green. B = `test_zones.py` rewrite under sign-off + evidence appendix.
- **Tests affected:** `tests/test_zones.py` (pins both vocabularies).
- **Files affected:** `geo/zones.py`, dependent diagnostics/demos.

## D3 — Which estimator powers Aaron's K5-only demo?  *(DECIDED)*
- **Context:** The app can run on the grouped-median estimator (direct on K5) or the canonical resolver (needs a ZIP geo-reference with coordinates).
- **Decision:** **Grouped-median estimator** — reliable, transparent, no extra plumbing; matches the sparse data. The canonical resolver remains the long-term direction.
- **Consequences:** App is K5-only and synthetic-free today. Revisit if/when a geo-reference asset is built.
- **Tests affected:** `tests/test_demo_streamlit_app.py` (updated to K5-only + skip if data absent).
- **Files affected:** `app/demo_streamlit_app.py` (done).

## D4 — What is the canonical output contract?
- **Context:** The resolver returns a dict (`GeographicPricingResolution` fields + `fallback_trace` + `provider_geo_support_summary`). Downstream callers should rely on a documented, stable shape.
- **Options:** (A) freeze the current dict as the contract and version it; (B) wrap it in a typed result object; (C) leave informal.
- **Recommendation:** **A** — document and freeze the current keys as v1; add fields additively only. Gates any future adapter work for legacy callers.
- **Consequences:** Clear contract for integrations; additive evolution only.
- **Tests affected:** `test_pricing_resolution_models.py`, resolver tests.
- **Files affected:** `pricing/resolution.py`, `pricing/__init__.py`, docs.

## D5 — How long do the schema compatibility shims remain?
- **Context:** `data/schema.py` and `data/schemas.py` are now re-export shims pointing to `transaction_schema.py` / `reference_schemas.py`.
- **Options:** (A) remove next release; (B) keep one release with `DeprecationWarning`; (C) keep indefinitely.
- **Recommendation:** **B** — one deprecation release with a warning, migrate the three importers, then remove.
- **Consequences:** Smooth migration; eventual single import name.
- **Tests affected:** `test_schema.py`, `test_schemas.py` (currently import via old names).
- **Files affected:** `data/schema.py`, `data/schemas.py`, importers in `pipelines/`, `examples/`, tests.

## D6 — May synthetic data be used, and where?
- **Context:** The app previously defaulted to synthetic data; it has been removed so the demo uses only Aaron's K5 transactions.
- **Options:** (A) synthetic for unit tests/fixtures only, never for demos or support counts; (B) allow synthetic demo mode behind a clear label; (C) allow synthetic in training/support.
- **Recommendation:** **A.** Synthetic is fine for deterministic unit tests, but must never feed demos shown to stakeholders, nor inflate training data or support counts (which would corrupt credibility).
- **Consequences:** Stakeholder demos stay honest; credibility stays meaningful.
- **Tests affected:** none required (tests may still build synthetic fixtures internally).
- **Files affected:** `app/` (already synthetic-free), `examples/` (clearly labeled demos).

---

## Gaps — kickoff commitments not yet addressed (as of 2026-06-10)

Items from the 2026-05-27 kickoff with no implementation or decision yet.
None block the current MVP; listed so they don't silently drop.

- **G1 — Personalization (Tier 3 of S5).** The governed same-account research contract and adapter now exist, but qualifying real support is zero. No account factor, future evaluation, production application, automatic retraining, or promotion is authorized.
- **G2 — Angie's List data collection.** Schema and research exist (S6), but no scraped or manually collected dataset has been ingested. Scraping approach (Playwright/RPA) still a research conclusion, not an executed pipeline.
- **G3 — Expensify receipt OCR pipeline.** Aaron's ~1,400 historical receipts entered via an upstream curation step that produced the 1,169-row K5 workbook; that curation is not reproducible in-repo (`k5_historical_transactions_ingestion.md` flags the lineage gap). The `receipt_ocr` source type is reserved in the schema but no OCR ingestion exists.
- **G4 — AI recommendations / overspend tooltips.** Kickoff future capability ("you're spending 30% more on flooring than peers in your region"). No design or repo work; depends on Tiers 2–3 maturing.
- **G5 — Crowdsourced supplier shopping lists.** Kickoff future capability (cheapest-local-supplier sourcing from receipt SKU data). No repo work; depends on G3.
- **G6 — Georgia/Texas expansion.** Intentionally sequenced after Florida (S1); no repo work yet.
- **G7 — Rehab calculator spreadsheet integration.** *(IN PROGRESS 2026-06-10)* Workbook received (`BRRRS Calculator (1).xlsx`, private/gitignored). Additive seed layer built: `seed/` schema + CPI uplift ($50 round-up), extraction scripts, mapping template, proposed review-gated crosswalk, docs (`seed_pricing_ingestion.md`, `seed_pricing_assumptions.md`, `seed_to_live_blending.md`). Remaining: stakeholder review of the mapping template + crosswalk (per S3/A5), confirmed CPI rate, and the workbook-vintage discrepancy (file modified 2021-10 vs stated 12–18 months). Gatekeeper/dev credentials: owned by Michael, still to be received. Ask-list: `docs/archive/stakeholder_input_request_plan.md`.

## Cross-cutting (not blocking, recommended)
- **Add a lockfile + CI job** so "449 passing" is a reproducible check, not a single-machine assertion.
- **Refresh README** §14/§20 to match the built state and the K5-only app.
