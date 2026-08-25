# Calculator maintenance debt

Status: accepted non-blocking technical debt for the 2026-08-25 governed
research-planning release.

The current calculator and evidence pipeline are tested and reviewable, but
three orchestration functions are larger than the desired maintenance boundary:

- `app/unified_pricing_calculator.py::_render_project_mode` is approximately
  583 lines. Split location, homeowner discovery, advanced-catalog selection,
  basket editing, calculation, and export rendering into typed helpers.
- `app/unified_pricing_calculator.py::_load_public_calculator_assets_cached` is
  approximately 539 lines. Split manifest trust, artifact loading, schema
  validation, geography binding, and final asset assembly.
- `src/realbooks_cost_model/pricing/canonical_evidence.py` contains an
  approximately 523-line canonical evidence builder. Split source adapters,
  target expansion, reconciliation, and final contract validation while
  preserving exact deterministic output bytes.

These splits must be behavior-preserving refactors: capture characterization
tests first, keep pricing and release fingerprints unchanged, and rerun the
full release, source-archive, and calculator suites after each extraction.
They are not prerequisites for the current merge.
