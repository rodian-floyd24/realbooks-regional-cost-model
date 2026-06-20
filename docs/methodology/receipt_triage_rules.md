# Receipt Triage & External-Data Provenance — Rules & Methodology

Date: 2026-06-14
Status: **first-pass audit layer — flagged for human verification.**
Reviewers: Aaron, Michael, Olga (classification rules & promotion); **Sasha**
(the receipt → transaction → project → asset join questions).

This document is the human-editable companion to the ingestion code. The team
can adjust thresholds, keyword sets, and the vendor alias map **here and in
`src/realbooks_cost_model/ingestion/classification.py` (`TriageRules`)** without
reading the rest of the code. Nothing in this pipeline is loaded into the cost
model; it produces a reviewable **triage dataset** so a human decides what is
promotable.

---

## 1. Two sources, two roles — never merged into one cost pool

| Source | Role | Provenance forced | Triage ceiling |
|---|---|---|---|
| Cost To Renovate, Angi (cost guides) | **BENCHMARK** | `source_type=cost_guide`, `cost_role=benchmark`, `confidence_level=low`, `geography_precision=state`, `observed_or_benchmark=benchmark` | `usable_benchmark_only` (never `usable_rehab_cost`) |
| Expensify receipts | **OBSERVED** (contaminated) | `source_type=expensify_receipt`, `cost_role=observed`, `observed_or_benchmark=observed`, `geography_precision=zip` (or `unknown`) | per-line triage |

**Benchmark firewall (enforced in code, tested — `ingestion.provenance`):**
1. A benchmark row can **never** carry `triage = usable_rehab_cost`.
2. A benchmark row can **never** enter a ZIP-level validation path —
   `zip_validation_eligible()` structurally drops all benchmark rows, and
   benchmark geography is `state` precision (Cost To Renovate applies one state
   multiplier; Florida = 0.92 for every FL ZIP, so there is **no ZIP signal**).
3. `observed_cost_pool()` excludes benchmark rows, so they are never weighted
   like observed transactions.
`validate_triage_frame()` raises if any of these is violated before export.

Why this matters: **no broad free Sarasota-area residential line-item
rehab-invoice database exists.** Free public guides are weak/benchmark evidence
or context — never ground truth. Only RealBooks/observed receipts are observed
cost evidence, and even those require human review before promotion.

---

## 2. Triage buckets

`triage ∈ {usable_rehab_cost, usable_benchmark_only, exclude, needs_manual_review}`

**Conservative default:** when the classifier is not confident a receipt line is
clean observed rehab cost, it returns `needs_manual_review`. It never silently
includes a row in `usable_rehab_cost`.

---

## 3. Classification rules (receipts)

Order of evaluation is deterministic; the first applicable triage outcome wins.

### 3.1 `rehab_relevance ∈ {material, professional_service, tool_equipment, non_rehab}`

- **non_rehab** (→ `exclude`): meals & entertainment (Starbucks, Dunkin), auto
  parts (NAPA), networking/IT gear (eero mesh WiFi, xFi Pod) **even when
  mis-categorized as "Office Supplies"**, and pet/personal items (dog food, dog
  carrier). Editable: `exclude_merchants`, `exclude_item_keywords`,
  `exclude_categories`.
- **professional_service**: paid labor/trade services — e.g. JD's door repair
  ($595), ABC plumbing ($782), SOS septic. Editable:
  `professional_service_merchants`, `professional_service_keywords`.
- **tool_equipment**: durable tools — laser level, measuring wheel, drain auger,
  drill, ladder. **Kept distinct from `material`** because durable tools are not
  consumed material cost; they route to `needs_manual_review` (capitalize vs
  expense is a human call). Editable: `tool_keywords`.
- **material**: consumed materials — faucet, tile, paint, drywall, lumber,
  fixtures — and material merchants (Lowe's, The Home Depot, Ferguson,
  Sherwin-Williams, Amazon for material SKUs). Editable: `material_keywords`,
  `material_merchants`.

### 3.2 Triage decision

| Condition | Triage | Note |
|---|---|---|
| `non_rehab` (and not a mixed order) | `exclude` | confident drop |
| amount illegible | `needs_manual_review` | **never fabricate an amount** |
| mixed order (rehab + non-rehab on one receipt) | `needs_manual_review` | order total untrustworthy → line-item split |
| return / negative amount | `needs_manual_review` | do **not** silently net out material cost |
| failed service (no value delivered) | `needs_manual_review` | e.g. SOS septic "could not unclog, recommend a plumber" |
| cash entry, no receipt | `needs_manual_review` | lower evidence |
| `tool_equipment` | `needs_manual_review` | durable vs consumed |
| `material` / `professional_service`, clean, taxonomy-mapped | `usable_rehab_cost` | still subject to human review |
| anything else (unmapped category, residual uncertainty) | `needs_manual_review` | conservative default |

### 3.3 Other per-line signals

- **contamination_flag** (bool) + **contamination_reason** (short string): set for
  non-rehab, mixed order, return, failed service, OCR mismatch, cash-no-receipt,
  or a non-rehab item mis-filed under a rehab category.
- **ocr_warning**: set on an Expensify SmartScan mismatch ("expense amount
  greater than amount read by SmartScan") **or** an illegible amount.
- **receipt_present**: false for cash-no-receipt entries (lower evidence).
- **is_return**: true for negative amounts.
- **transaction_date**: the **receipt/line date**, not the Expensify
  create/submit timestamp (all reports were batch-entered retroactively in
  May 2023, so the submit date is meaningless for cost timing).
- **project_zip / project_zip_source**: attributed from the **shipping address /
  report property label, NOT billing**. The constant billing address
  (400 Maraviya / Nokomis **34275**) and its ZIP are filtered out of project
  attribution. `purchase_zip` (the store/purchase ZIP) is recorded separately
  and is distinct from the project ZIP.
- **normalized_cost_category**: maps `raw_category` to the backend rehab taxonomy
  (`category_to_taxonomy`) only where a clean mapping exists; otherwise it is
  left unmapped and the row routes to `needs_manual_review`.

---

## 4. Vendor alias map (`normalized_vendor`)

Deduplicates merchant variants (including OCR errors) to one canonical name.
Editable in `TriageRules.vendor_aliases`.

| Raw / OCR variants | Normalized |
|---|---|
| "Lowe's Home Centers LLC", "Lowe's", "Lowes", **OCR "Love's Home Centers"** | Lowe's |
| "The Home Depot", "Home Depot", "homedepot.com" | The Home Depot |
| "S.O.S. SEPTIC, Inc.", "S.O.S. Septic", "SOS Septic" | SOS Septic |
| "ABC Plumbing" | ABC Plumbing |
| "Amazon.com", "Amazon", "AMZN Mktp …" | Amazon |
| "NAPA Auto Parts", "Napa" | NAPA Auto Parts |
| "Starbucks" | Starbucks |
| "Dunkin", "Dunkin Donuts" | Dunkin |

> Note (Amazon): Amazon is a material merchant **and** a common source of mixed
> orders / non-rehab items. Amazon lines are only `usable_rehab_cost` when the
> line items are clearly rehab material and the order is not mixed; otherwise
> they fall to `needs_manual_review`.

---

## 5. Privacy

Stripped and never exported: card numbers (incl. last-4), auth/approval codes,
full cardholder names, bank/account numbers. Kept: merchant, item description,
amount, property label, store city/ZIP. Enforced by `ingestion.pii` and asserted
PII-free before export (`assert_no_pii`). Consistent with the platform's
no-raw-private-fields rule.

---

## 6. Data-model compatibility (for Sasha)

Output rows are compatible with the platform `Receipt (line_items JSON) →
Transaction → Project → Asset` chain but **assume no FK integrity** — those
cross-entity links are logical (plain Integer) per the data-model reference.
Open join questions for Sasha: how a triaged receipt line maps to a
`Transaction` (`Receipt.transaction_id` is logical), and how `property_label`
resolves to an `Asset` (`Project.asset_id` is logical). The triage table carries
`property_label`, `project_zip`, and `purchase_zip` as plain strings so a human
can perform that join deliberately.

---

## 7. Determinism & re-runnability

The classifier is a pure function of (entry, rules); the build is idempotent and
rows are sorted by a fixed key (`observed_or_benchmark`, `source_file`,
`report_name`, `transaction_date`, `merchant`, `amount`, `raw_category`) before
export. The PDF→entries extraction is captured once as a JSON intermediate; the
triage logic over that intermediate is fully deterministic.

---

## 8. Outputs

- `reports/triage/triage_dataset.csv` — canonical audit table (gitignored;
  receipt-derived).
- `reports/triage/triage_dataset.xlsx` — reviewer view, one sheet per triage
  bucket, contamination reasons shown.
- `outputs/tables/cost_to_renovate_project_taxonomy.csv` — the 239 project types
  (benchmark, non-private) for service-category/subcategory refinement.
- `outputs/tables/angi_service_taxonomy.csv` — Angi services taxonomy.
