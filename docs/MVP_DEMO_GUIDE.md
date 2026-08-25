# Unified Pricing Calculator Demo Guide

Current as of 2026-08-25. This is the single supported walkthrough for the
RealBooks rehab-planning demo. The legacy `app/demo_streamlit_app.py`
positive-billing pilot is a frozen historical reference and is not part of
this demonstration.

## Product boundary to state before the demo

- Use **Internal research** mode. No pricing head is production-promoted, so
  **Governed recommendation** correctly abstains and exposes no monetary result.
- The 12 priority homeowner scopes currently use CPI-adjusted Faster Freedom
  planning priors, not observed contractor outcomes or validated local prices.
- State multipliers are an unapplied research comparison. ZIP resolution does
  not create a local price adjustment.
- The result is a planning estimate, not a bid, quote, or production-accuracy
  claim. A calibrated predictive interval is unavailable.
- The learning loop is `NOT_READY`: there are no eligible outcomes and its
  applied weight is `0.0`.
- Known-overlap protection rejects duplicate selections and 19 governed
  conflict pairs at both basket-addition and calculation boundaries. It is not
  a complete relationship graph for all 1,558 advanced technical scopes.
- All Insurance families were deterministically reconciled and governed; three
  are currently approved for pricing and the remaining 11,515 are safely
  quarantined pending review. Today’s review is limited to the 12 priority
  homeowner scopes, not the full quarantine.

## Secure private-asset handoff

The private model and row-level evidence must be supplied through an approved,
access-controlled artifact location outside Git. Do not email them, attach
them to an issue, add them to a release, or commit them. The required files are:

| Private asset | Default local path |
|---|---|
| Model | `artifacts/unified_pricing_estimator.v1.json` |
| Canonical evidence | `data/processed/pricing/canonical_pricing_evidence.v1.csv` |
| Dispositions | `data/processed/pricing/unified_pricing_dispositions.v1.csv` |
| Evaluation | `data/processed/pricing/unified_pricing_evaluation.v1.json` |

The tracked release manifest binds the expected hashes. The sender records the
secure location, authorized recipient, access-expiration date, and verification
result outside this repository. Delivery is not complete until Aaron retrieves
the files and preflight verifies them on his machine.

## Clean-machine setup and preflight

Use a clean checkout of the approved `main` commit and Python 3.11 or newer:

```bash
git clone https://github.com/RealBooks-Inc/realbooks-regional-cost-model.git
cd realbooks-regional-cost-model
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -c constraints/python-3.12.txt -e '.[dev]'
```

Place the four private files at the default paths above, with owner-only file
permissions. If a secure tool mounts them elsewhere, set these variables:

```bash
export REALBOOKS_UNIFIED_PRICING_MODEL=/secure/model.json
export REALBOOKS_CANONICAL_PRICING_EVIDENCE=/secure/evidence.csv
export REALBOOKS_UNIFIED_PRICING_DISPOSITIONS=/secure/dispositions.csv
export REALBOOKS_UNIFIED_PRICING_EVALUATION=/secure/evaluation.json
```

Then run the same fail-closed validation used by the launcher:

```bash
REALBOOKS_PRICING_ASSET_MODE=private_local \
  python scripts/preflight_unified_pricing_deployment.py --smoke
```

Proceed only when it returns `"preflight": "ready"`, an estimated Internal
research smoke result, a governed abstention with no monetary output, and
`"stale_result_invalidation": true`. Any missing file or hash mismatch blocks
the launch.

## One supported launch command

```bash
REALBOOKS_PRICING_ASSET_MODE=private_local \
  python scripts/run_unified_pricing_app.py -- --server.headless true
```

The launcher reruns preflight before it starts Streamlit. Do not bypass it with
`streamlit run`.

## Five-scope Internal research walkthrough

1. Confirm **Project** is selected, set pricing mode to **Internal research**,
   choose Florida, and enter ZIP `34236`.
2. Add these five explicit scopes and quantities:

| Homeowner project | Scope | Quantity | Controlled unit |
|---|---|---:|---|
| Roof replacement | Roof (tear off) | 2,000 | Square Foot |
| Flooring replacement or refinishing | Luxury Vinyl Plank | 1,200 | Square Foot |
| Interior painting | Ceilings & Walls | 3,000 | Square Foot |
| Full bathroom remodel | Full Bathroom Replacement | 1 | Job |
| Heating, cooling, and water heater | Water Heater | 1 | Job |

3. Review the basket, calculate once, and confirm all five rows remain visible.
4. Confirm Faster Freedom-only rows are labeled **Planning prior**, each has the
   source-aware warning, and the project result has a project-level prior
   warning. Do not describe these rows as candidate estimates or outcomes.
5. Open evidence details. Point out that the state benchmark is not applied,
   the learned market effect is `NOT_READY` with weight `0.0`, and the
   predictive interval is unavailable.
6. Download CSV, PDF, and the immutable project note. Confirm totals reconcile
   to line amounts plus the governed 10% contingency and that each export keeps
   the same prior labels, warnings, lineage, and output fingerprint.
7. Change one quantity and confirm the previous result and downloads disappear
   until recalculation.

## Aaron acceptance record

Approval is an explicit human action. Record Aaron’s name, timestamp, reviewed
commit, and artifact-manifest digest in the authorized project system—not in a
fabricated repository entry. Aaron must affirm all four statements:

- [ ] The displayed prices are Faster Freedom planning priors, not observed
  contractor outcomes.
- [ ] No validated state, county, or ZIP price adjustment is applied.
- [ ] The calculator makes no production-accuracy or contractor-quote claim.
- [ ] The learning loop is not functioning yet because eligible outcome support
  is zero and the applied weight is `0.0`.

Until all four are accepted, describe the build as demo-ready for internal
research—not product-approved or production-ready.

## If the demo blocks

- Preflight path or hash error: stop and obtain the exact authorized private
  artifact; never substitute, regenerate, or weaken the check during a demo.
- Governed mode shows no price: expected for the current unpromoted release;
  switch to Internal research only after explaining the boundary.
- ZIP/state conflict: correct the state or ZIP. Identity resolution never
  changes the price.
- A basket conflict is rejected: choose one of the named overlapping
  alternatives. Do not bypass the boundary through a direct calculation call.
