# Kitchen scope decomposition and discrepancy review

- **Report version:** `kitchen-scope-discrepancy-review.v1`
- **Scope:** `kitchen__full_replacement`
- **Decision:** `preserve_catalog_and_escalate_for_review`
- **Production price changed:** no

## Decision

Keep the frozen production allowance at **$8,000 per job**. The current source says only "Full Replacement" and does not define enough inclusions to establish an apples-to-apples market price. The discrepancy is therefore a mandatory scope-and-local-bid review, not an automatic repricing instruction.

## Reproduced discrepancy

The checked-in undated workbook prior's directional result reproduces exactly: $27,000 national × 0.92 Florida index = **$24,840**. Against the catalog allowance, the signed difference is **-$16,840 (-67.8%)**.

The separately governed Fixr range is adjusted with the same source-native Florida factor (0.92) and remains a `benchmark_prior`.

| Public range point | Florida-adjusted benchmark | Catalog minus benchmark | Catalog share of benchmark |
|---|---:|---:|---:|
| Low | $23,000 | -$15,000 (-65.2%) | 34.8% |
| Central | $36,800 | -$28,800 (-78.3%) | 21.7% |
| High | $55,200 | -$47,200 (-85.5%) | 14.5% |

**Range position:** `below_market_range`.

**Comparability status:** `insufficient_inclusion_evidence`; 11 of 11 proposed component inclusions remain unresolved.

## Scope decomposition

`explicit` means the public benchmark description names the component. `not_stated` does not mean excluded. Every current catalog inclusion is `unresolved` because a related child line is not proof that the parent bundle includes it.

| Component | Catalog inclusion | Benchmark expectation | Quantity driver | Related catalog scope(s) | Review question |
|---|---|---|---|---|---|
| Demolition and disposal | `unresolved` | `not_stated` | Cabinet run, countertop area, flooring area, access, and haul distance | — | Does the allowance include removal hauling and disposal of every replaced component? |
| Cabinet boxes doors hardware and installation | `unresolved` | `explicit` | Linear feet, box count, door and drawer count, and cabinet grade | `kitchen__paint_cabinets` | Does full replacement mean new cabinet boxes or only preparation and cabinet painting? |
| Countertops fabrication and installation | `unresolved` | `explicit` | Countertop square feet, edge length, cutouts, and material | `kitchen__countertops_laminate`<br>`kitchen__countertops_granite`<br>`kitchen__countertops_sprayed` | Which countertop material quantity edge treatment cutouts and removal work are included? |
| Appliance package delivery and installation | `unresolved` | `explicit` | Appliance count, equipment tier, utility type, delivery, and haul-away | `kitchen__appliance_package` | Which appliances connections delivery installation and haul-away are included? |
| Sink faucet disposal and plumbing connections | `unresolved` | `not_stated` | Fixture count, fixture tier, connection reuse, and plumbing relocation distance | — | Are fixtures connection work shutoffs disposal and any supply or drain relocation included? |
| Electrical devices circuits and lighting | `unresolved` | `not_stated` | Device and fixture count, circuit count, panel capacity, and relocation distance | — | Are code-required devices circuits lighting and service relocations included? |
| Kitchen flooring removal preparation and installation | `unresolved` | `explicit` | Floor area, material, demolition, substrate repair, and transitions | — | What floor area material demolition substrate preparation and transition work are included? |
| Backsplash drywall and wall finish | `unresolved` | `not_stated` | Backsplash square feet, material, substrate condition, and wall repair area | — | Are backsplash drywall repair and wall preparation included and at what quantities? |
| Painting caulk touch-up and final finish | `unresolved` | `not_stated` | Wall and ceiling area, trim length, preparation level, and coat count | — | Are painting preparation caulk touch-up and finish coats included? |
| Permits inspections and code compliance | `unresolved` | `not_stated` | Permit types, declared value, jurisdiction, and inspection count | — | Which permit inspection plan-review and code-upgrade costs are included? |
| Project management overhead profit and closeout | `unresolved` | `not_stated` | Trade count, schedule, supervision requirement, contractor delivery model, and warranty | — | Does the allowance include supervision contractor overhead profit protection and closeout? |

## Required evidence before repricing

1. Approve an investor-delivery kitchen scope card that answers every checklist question with explicit inclusions, exclusions, quantities, material tier, and contractor delivery model.
2. Collect at least three current Sarasota-area contractor bids against that identical card and retain component-level amounts, bid date, tax, permits, overhead, profit, and exclusions.
3. Decide whether the existing $8,000 line actually represents a cosmetic turn, a partial replacement, or the approved full-replacement card. Rename or split the scope if meanings differ.
4. Only then propose a new versioned catalog range through governance; never rewrite this historical catalog row or silently backfill prior estimates.

## Provenance and guardrails

- Catalog: `faster-freedom-scope-catalog.v2`, effective `2026-07-28`, source cell `A6:C6`, snapshot `7016e4c46d413d8cd8b644aa23f5a90ff8386b5dadcb97374baf918bcaee8533`.
- Catalog geography anchor: `north_port_sarasota_bradenton_florida_policy_anchor`.
- Decomposition: `kitchen-scope-decomposition.v1`; every row has `pricing_influence=none_review_only`.
- Directional reference: checked-in undated workbook prior from [Cost To Renovate](https://www.costtorenovate.com/cost-by-zip/); `directional_unversioned_prior`. It is not the live July 2026 multi-project calculator tier output.
- Range reference: [Fixr](https://www.fixr.com/costs/kitchen-remodeling), source year 2026, retrieved 2026-08-12, `rehab-scope-market-benchmarks.v1`.
- Geography adjustment: `CostToRenovate national-relative state benchmark index`.
- Guardrail: This is a scope-matching challenge test. Public homeowner-market priors are not observed RealBooks transactions, and the discrepancy does not authorize an automatic catalog or estimate change.
