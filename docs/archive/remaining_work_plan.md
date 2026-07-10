# Remaining Work Plan — RealBooks Regional Cost Model (2026-06-09)

Live plan for what's left, sequenced by risk. Companion to
`decision_register.md`, `adr/0001-...`, `adr/0002-...`, and
`code-audit-and-refactor-plan.md`. Baseline of record: **449 passing**. Demo-safe
framing throughout.

Rules: the test suite is the contract; no behavior-changing edits without
explicit approval; distinguish additive (safe) from contract-touching (sign-off).

## Already done (this engagement)
- Canonical path declared + surfaced (root `__init__`, `pricing/__init__`); `__version__`.
- `docs/methodology/CREDIBILITY.md`; RandomForest fenced as non-canonical.
- Two zone vocabularies documented in code (no value change).
- Resolver edge-case tests added (`test_resolver_edge_cases.py`).
- Schema naming collision resolved with compat shims (`transaction_schema.py`, `reference_schemas.py`).
- Promoted `models/` private helpers to public API; repointed `geo/zone_validation.py`.
- Non-canonical demo/layer banners added.
- App rebuilt **K5-only** (synthetic removed); its test updated.
- Step 0 reconciliation + caller inventory; ADRs 0001/0002; this review's five docs.

## Do now — additive, no sign-off
1. **Run `pytest -q`** on your machine; confirm 449 green after the app + doc changes.
2. **Add a lockfile + CI** (e.g. pin deps; GitHub Actions running `pytest`). Makes every gate reproducible.
3. **Refresh README** §14/§20: drop "synthetic by default," reflect the built structure and the K5-only app, point to these docs.
4. *(Optional)* finish schema-shim deprecation messaging (D5): add `DeprecationWarning` to `schema.py`/`schemas.py`, migrate the three importers.

## Then — contract-touching, needs green baseline + sign-off
5. **D1 / ADR 0001** — decide `modeling/` disposition. If retiring: build a canonical home for the 3-tier blend first, migrate `examples/`+`app/`, rewrite the four pinning tests, hold one deprecation release.
6. **D2 / ADR 0002** — decide the zone vocabularies. If converging: gather support-count + holdout evidence, choose one vocabulary, rewrite `test_zones.py` under sign-off.
7. **D4** — freeze + document the canonical output contract (v1); evolve additively only.

## Longer-horizon (aligned with README roadmap)
8. **Geo-reference asset** — assemble a Sarasota ZIP reference with coordinates so the app can optionally move onto the canonical resolver (enables the nearest-ZIP tier in the UI).
9. **Uncertainty bands** — add empirical residual / conformal intervals after the baseline is validated (per K5 suitability report).
10. **Zone validation loop** — use `geo/zone_validation.py` (now on public helpers) to test whether geography beats the category baseline; only then consider promoting any zone.
11. **Personalization layer** — investor-specific adjustment, after the regional baseline is stable.
12. **Continuous-learning guards** — validated ingestion, outlier handling, drift monitoring (future).

## Risk register (top items)
| Risk | Mitigation |
|------|------------|
| "Green" rests on one machine | Lockfile + CI (item 2) |
| Overclaiming zones/credibility in demos | Use demo-safe language; zones provisional; k=25 engineering prior |
| Breaking test-locked behavior | Treat tests as contract; sign-off + test rewrite for D1/D2 |
| Data sparsity limits geographic confidence | Keep service-category baseline as primary; zones provisional |
| Private data exposure | Keep cleaned K5 in gitignored `data/processed/`; only Aaron's own data on screen |

## Rollback notes
Every item above is either additive (revert the file) or, for D1/D2, lands as a
reviewed PR against a green baseline with the test rewrite in the same change —
so rollback is reverting that single PR. No big-bang migrations.
