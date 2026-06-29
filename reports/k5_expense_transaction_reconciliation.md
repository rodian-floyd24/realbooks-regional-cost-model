# K5 Expense-Report Transaction Reconciliation

Parsed expense rows: **88**, totaling **$18,525.16** (14 Expensify reports). Each row is classified exactly once below.

> **Scope note:** the canonical dataset is **multi-year (2022 + 2023)** — the appended extract-unique rows include nominal 2022 expenses, so this is no longer a 2023-only dataset. Amounts are preserved **nominal**; CPI/PPI normalization is a downstream modeling step, not done in reconciliation.

## Reconciliation status

| status | rows | dollars |
|---|---:|---:|
| `exact_existing` | 1 | $136.75 |
| `probable_existing` | 4 | $5,649.77 |
| `unique_to_current_k5_extract` | 77 | $11,076.36 |
| `aggregate_only` | 2 | $1,168.76 |
| `unresolved` | 4 | $493.52 |
| **total** | **88** | **$18,525.16** |

## Dollar accounting (do not conflate these)

- **Source-report dollars reconciled:** $18,525.16 (all 88 rows).
- **Existing dollars enriched (already in K5, NOT added):** $136.75 (1 exact matches → 1 K5 rows enriched).
- **Dollars unique to current K5 extract (appended):** $11,076.36 (77 rows).
- Held for review (probable): $5,649.77. Aggregate-only (reconciliation): $1,168.76. Unresolved: $493.52.

## Duplicate handling (kept separate)

- **Confirmed duplicates prevented:** 1 (exact matches, independently corroborated by date or vendor) — enriched the existing K5 rows, $136.75 not re-added.
- **Probable duplicates withheld (not yet prevented):** 4 ($5,649.77) — property+amount matches without independent date/vendor corroboration (incl. the $5,500 Aqua-Pro well, linked only by report fingerprint); excluded from training pending manual review, not counted as prevented.

## Canonical dataset impact (multi-year)

- Canonical rows before: **1169** (K5 base).
- Canonical rows after: **1202** (= 1169 + 33 appended; 44 extract-unique rows withheld as high-confidence duplicates).
- Existing K5 transactions enriched: **1**.
- Transactions unique to current extract (appended): **33**.
- Extract-unique rows withheld as duplicates (high-severity diagnostics): **44**.

## Counts and dollars by year (report before modeling)

| year    | match_status                 |   rows |   dollars |
|:--------|:-----------------------------|-------:|----------:|
| 2022    | probable_existing            |      1 |     42.78 |
| 2022    | unique_to_current_k5_extract |     22 |   3670.16 |
| 2022    | unresolved                   |      2 |    312.71 |
| 2023    | exact_existing               |      1 |    136.75 |
| 2023    | probable_existing            |      3 |   5606.99 |
| 2023    | unique_to_current_k5_extract |     55 |   7406.2  |
| 2023    | unresolved                   |      2 |    180.81 |
| undated | aggregate_only               |      2 |   1168.76 |

## Exact matches (enrich existing, not appended)

| expense row | property | $ | matched K5 | method |
|---|---|---:|---|---|
| R009kHpM1t0y-009 | prop_455_palm_creek_pl | $136.75 | k5_2023_0141 | exact_property_amount_date |

## Cases requiring manual review

| expense row | status | $ | matched K5 | why |
|---|---|---:|---|---|
| R00SHJPKyan8-005 | probable_existing | $42.78 | k5_2023_0780 | K5 k5_2023_0780 shares property+amount but date diff 302d; no fingerprint; not definitive. |
| R00Ynd4ozPzq-001 | unresolved | $261.23 | nan | Property alias unresolved; cannot match or confirm new. |
| R00Ynd4ozPzq-002 | unresolved | $51.48 | nan | Property alias unresolved; cannot match or confirm new. |
| R00Ynd4ozPzq-003 | unresolved | $40.64 | nan | Property alias unresolved; cannot match or confirm new. |
| R00Ynd4ozPzq-004 | unresolved | $140.17 | nan | Property alias unresolved; cannot match or confirm new. |
| R00f1IGpLU0y-001 | probable_existing | $76.83 | k5_2023_0827 | K5 k5_2023_0827 shares property+amount but date diff 85d; report amount fingerprint present but uncorroborated by date/vendor; not definitive. |
| R00f1IGpLU0y-002 | probable_existing | $30.16 | k5_2023_0828 | K5 k5_2023_0828 shares property+amount but date diff 70d; report amount fingerprint present but uncorroborated by date/vendor; not definitive. |
| R00f1IGpLU0y-003 | probable_existing | $5,500.00 | k5_2023_1168 | K5 k5_2023_1168 shares property+amount but date diff 125d; report amount fingerprint present but uncorroborated by date/vendor; not definitive. |

## Duplicate diagnostics (beyond exact matches)

Scan of the extract-unique rows for NON-exact duplicates of existing K5 charges — tax/rounding, split receipts, refunds, and many-to-one. **High**-severity findings (group-sum split receipts, tax/rounding, refunds) are **withheld from the canonical dataset** above as double-counts; **low**-severity findings (coincidence-prone pairwise sums, many-to-one contention) are flagged for review only. Each finding carries its own evidence string in the diagnostics CSV.

| diagnostic                         | severity   |   rows |   expense_dollars |
|:-----------------------------------|:-----------|-------:|------------------:|
| possible_split_receipt             | high       |     44 |           4967.1  |
| possible_tax_or_rounding_duplicate | high       |      1 |             28.69 |
| possible_split_receipt             | low        |      4 |            659.82 |

## Match coverage by report

- `R003g54KCewL`: unique_to_current_k5_extract:4
- `R0058rYSuo0w`: unique_to_current_k5_extract:17
- `R009kHpM1t0y`: unique_to_current_k5_extract:16, exact_existing:1
- `R00HFRd0WuiJ`: unique_to_current_k5_extract:5
- `R00JcAWTqN0a`: unique_to_current_k5_extract:17
- `R00JgxUeXQT1`: unique_to_current_k5_extract:2
- `R00Jwq73uelo`: unique_to_current_k5_extract:2
- `R00SHJPKyan8`: unique_to_current_k5_extract:5, probable_existing:1
- `R00VVBwYAjxk`: unique_to_current_k5_extract:3
- `R00X1EnJtJwE`: unique_to_current_k5_extract:1
- `R00Ynd4ozPzq`: unresolved:4
- `R00dJ4wxvUYn`: unique_to_current_k5_extract:5
- `R00f1IGpLU0y`: probable_existing:3

## Match coverage by property alias

- `1103_69thave`: unique_to_current_k5_extract:2
- `1327_piedmont`: unique_to_current_k5_extract:10, probable_existing:1
- `20_laurel`: unique_to_current_k5_extract:3
- `400_maraviya`: unique_to_current_k5_extract:3
- `4480_sr776`: unique_to_current_k5_extract:17
- `charlotte`: unique_to_current_k5_extract:5
- `englewood`: probable_existing:3
- `kenwood`: unique_to_current_k5_extract:4
- `odessa`: unique_to_current_k5_extract:17
- `palm_creek`: unique_to_current_k5_extract:16, exact_existing:1
- `sarasota`: unresolved:4
- `shamrock`: aggregate_only:2
