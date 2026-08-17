# Florida Zone Approval — 2026-08-17

## Signed disposition

Raymond Odian-Floyd approved the seven-zone county assignment on 2026-08-17
under decision `raymond-florida-zone-approval-2026-08-17`.

| Control | Result |
| --- | --- |
| Florida counties | 67/67 assigned exactly once |
| Governed zone IDs | 7/7 represented |
| County identity | Matches pinned Census identity reference |
| Active ZIP authority | HUD-USPS 2026 Q1 |
| Assignment status | Stakeholder approved |
| Local pricing evidence | Pending scope-aligned outcomes |
| Local zone multiplier | `1.00` for every county |

## Approved zones

- Miami/Fort Lauderdale
- Southwest Florida
- Tampa Bay
- Orlando/Central Florida
- Jacksonville/Northeast Florida
- Gainesville/North Central Florida
- Panhandle

## Guardrail

This approval authorizes the county grouping and its use in calculator
lineage. It does not authorize a claim of local price accuracy. Any non-neutral
zone factor requires a new version and evidence from comparable scopes across
the bid, approved-contract, and final-paid stages.

## Verification

- Approval artifact rebuild: current and byte-stable.
- Official state-pricing artifact rebuild: current and byte-stable.
- Scope-evidence products: idempotence check passed.
- Focused geography, pricing, estimator, and Streamlit suite: 124 passed.
- Full regression suite: 1,561 passed and 8 skipped in 17m33s.
- Presentation overflow and source-template fidelity checks: passed with zero
  issues.
