# AGENTS.md

## Project Context

This repository supports the RealBooks regional rehab-cost estimation prototype. The business problem is estimating property rehab costs by geography, material availability, labor market conditions, supplier proximity, and investor behavior.

The current phase is research/prototype work. Prefer simple, explainable, open-source-first solutions over heavyweight infrastructure.

## Coding Standards

- Use Python 3.11+.
- Prefer pandas, numpy, scikit-learn, pydantic, geopandas, shapely, and pytest.
- Keep functions small, typed, and testable.
- Avoid hard-coded absolute paths.
- Do not commit secrets, API keys, passwords, credentials, or private client data.
- Preserve ZIP codes as strings, including leading zeros.
- Write deterministic tests for all core logic.
- Use clear docstrings explaining inputs, outputs, and assumptions.

## Data Policy

- **Actively acquire external data.** Real project data is limited (~1.2k
  modeling rows), so live scraping and API pulls of public pricing, cost-guide,
  permit, wage, and housing data are allowed and encouraged. Prefer more
  sources over fewer; a thin source that adds regional coverage is worth
  ingesting.
- Scraped/pulled data must be legally accessible: respect robots.txt and site
  terms, use rate limiting and a descriptive User-Agent, and never bypass
  access controls, paywalls, or CAPTCHAs.
- Every scraped row gets provenance stamping (source name, URL, retrieval
  date) and enters as `benchmark_prior` — never as observed transaction truth
  without explicit promotion through validation.
- Build scrapers as resilient adapters (see `geo/providers/`,
  `external/cost_to_renovate_scraper.py`): warnings-not-exceptions on failure,
  recorded-fixture tests so the default suite stays offline.
- Use synthetic or manually created sample data in tests.
- Keep raw data in `data/raw/` and processed outputs in `data/processed/`.
- Store stable lookup/reference files in `data/reference/`.
- Treat external pricing data as benchmark or prior information, not ground truth.
- Treat RealBooks live transaction data as the eventual preferred source once sufficient sample size exists.

## Modeling Principles

- Start with interpretable baselines.
- Use geographic inheritance before overfitting ZIP-level models.
- Use credibility weighting to blend seed data, external benchmark data, and live transaction data.
- Document assumptions explicitly.
- Avoid premature dependency on paid services.

## Current Guardrails

- Live scraping IS allowed (see Data Policy) — rate-limited, provenance-stamped,
  benchmark-role only.
- Do not bypass access controls.
- Do not add real user data.
- Do not add credentials.
- Do not introduce paid infrastructure.
- Do not build a full production pipeline yet.
- Do not overfit the design to Sarasota only.
- Do not convert ZIP codes to integers.
- Do not claim provisional zones are final.

## Review Guidelines

When reviewing code, check for:

- ZIP-code string preservation.
- No accidental use of private credentials.
- Clear separation between raw, processed, and reference data.
- Tests for edge cases.
- Explainable model logic.
- No premature dependency on paid services.

## Testing Commands

Run:

```bash
pytest -q
python -m compileall src tests
```
