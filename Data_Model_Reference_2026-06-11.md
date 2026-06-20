# RealBooks Platform — Data Model Reference

**Date:** 2026-06-11
**Scope:** All Python services. Canonical schema = `commons/commons/models.py` (shared SQLAlchemy layer imported by every service) + two service-local models.
**Purpose:** A clean, reusable description of the platform's persistent data model — entities, fields, types, and relationships — for reporting, AGL/GL design, AI/schema injection, and migration planning.

> **How the data layer is organized.** There is **one shared MariaDB** (RDS). `commons` is a pip-installed package holding the SQLAlchemy `Base` + ~40 model classes; every microservice imports the models it needs from `commons.models` rather than redefining them. Two services define their **own** table outside commons (`expenseapi` → `Expense`, `vendor-api` → `Vendor`). So "18 microservices" share **one physical schema**, not 18 databases.

---

## 1. Source inventory (what was accessed)

| Source                                  | Models found                                                                 | Notes                                                                                                                                                       |
| --------------------------------------- | ---------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `commons/commons/models.py` (987 lines) | **40** model classes + 1 assoc table (`role_permission`) + `SoftDeleteMixin` | The canonical schema.                                                                                                                                       |
| `commons/commons/custom_enums.py`       | 17 enums                                                                     | Status/type vocabularies (not DB enum columns — stored as strings).                                                                                         |
| `expenseapi/app/impl.py`                | `Expense`                                                                    | Service-local table; pre-dates AGL. Overlaps heavily with `Transaction`.                                                                                    |
| `vendor-api/app/impl.py`                | `Vendor`                                                                     | Service-local **store/merchant** CRUD (store_name/address/eid) — **NOT** the AGL vendor-master (no normalization, no `account_id`, last commit 2025-08-05). |

All other Python services (account-api, transaction-api, assetapi, entity-api, project-api, loan-api, bank-api, receipt-api, the 5 PAPIs, etc.) operate on the **commons** tables — no separate model definitions.

---

## 2. Conventions (read before using the tables)

- **Primary keys:** mostly `uid` — `Integer, autoincrement`. **Exceptions:** HUD tables use `String(36)` UUID PKs (`HUDStatement.hud_id`, `HUDLine.line_id`, `HUDFunding.uid`); `VideoHelper.id` is `String(50)`.
- **Timestamps:** near-universal `create_timestamp` / `update_timestamp` (`DateTime`, server-defaulted `CURRENT_TIMESTAMP(6)`). A few use `created_at`/`updated_at` (Permission, VideoHelper, Report, AuditLog).
- **Soft delete:** `SoftDeleteMixin` adds `delete_timestamp` (nullable) + `is_archived` (bool, default 0) to ~33 of 40 tables. Queries are expected to filter `delete_timestamp IS NULL` and `is_archived = 0`. **Not on:** Permission, UserInvitation, SubscriptionLevel, AccountAiUsage, FileStorage, AmbassadorPromoCode, AuditLog, HUDFunding, Onboarding.
- **Multi-tenancy:** almost every table carries `account_id` (tenant key → `account.uid`). ⚠️ **It is a DB-enforced FK on only ~16 tables; on the rest it's a bare `Integer`** (see §9). Tenant isolation is application-enforced, not always DB-enforced.
- **Logical vs physical FKs:** the microservice split means many cross-entity links are **plain `Integer` columns with no DB `ForeignKey`** (e.g. `Asset.entity_id`, `Project.asset_id`, `Receipt.transaction_id`). Treat these as logical joins — see §9 for the full list. Only `Transaction`, `Loan`, the HUD tables, and the rehab tree use real DB FKs broadly.
- **External system IDs:** Stripe (`Subscription.stripe_*`, `BankAccount.stripe_*`, `Transaction.stripe_transaction_id`, `SubscriptionLevel.stripe_*`), Cognito/Auth0 (`User.cognito_sub`/`auth0_id`).
- **JSON columns:** used liberally for semi-structured data (`Asset.asset_metadata`, `RehabCalculation.holding_costs`, `Receipt.line_items`, `Report.settings/data`, `Onboarding.goals`, `HUDStatement.ocr_raw_data`, etc.).

---

## 3. Entity-relationship overview (core)

```mermaid
erDiagram
    ACCOUNT ||--o{ USER : has
    ACCOUNT ||--o{ ROLE : defines
    ACCOUNT ||--o{ SUBSCRIPTION : bills
    ACCOUNT ||--|| SUBSCRIPTION_LEVEL : on_plan
    ACCOUNT ||--|| ACCOUNT_AI_USAGE : meters
    ACCOUNT ||--o{ ASSET : owns
    ACCOUNT ||--o{ ENTITY : owns
    ACCOUNT ||--o{ BANK_ACCOUNT : links
    ROLE }o--o{ PERMISSION : grants
    USER }o--|| ROLE : assigned
    ENTITY ||..o{ ASSET : "logical (entity_id)"
    ASSET ||--o{ ASSET_NOTE : annotated_by
    ASSET_NOTE ||--o{ NOTE_COMMENT : threads
    ASSET ||..o{ PROJECT : "logical (asset_id)"
    ASSET ||--o{ LOAN : financed_by
    PROJECT ||--o{ REHAB_CALCULATION : estimates
    REHAB_CALCULATION ||--o{ REHAB_CALCULATION_ITEM : contains
    ASSET ||--o{ TRANSACTION : posts
    ENTITY ||--o{ TRANSACTION : posts
    PROJECT ||--o{ TRANSACTION : posts
    LOAN ||--o{ TRANSACTION : services
    BANK_ACCOUNT ||--o{ TRANSACTION : sources
    ASSET ||--o{ HUD_STATEMENT : closes
    HUD_STATEMENT ||--o{ HUD_LINE : itemizes
    HUD_STATEMENT ||--o{ HUD_FUNDING : funds
    HUD_STATEMENT ||--o{ LOAN : originates
    TRANSACTION }o--o| HUD_FUNDING : reconciles
```

---

## 4. Domain A — Identity, Access & Onboarding

### Account — `account` _(soft-delete)_ · the tenant root

`uid` PK · `email` (req) · `organization_domain` · `address` · `phone` · `name` · `subscription_level_id`→`subscription_levels.uid` · `payment_token` · `account_status` · `registration_complete` (bool) · `asset_status_ordering` (JSON list) · `project_status_ordering` (JSON list) · `current_s3_space_usage` (BigInt) · `bank_account_linked` (bool) · timestamps.
**Rel:** subscription_level, ai_usage (1:1), status_types, metadata_items, subscriptions, assets, bank_accounts, roles, permissions, report_prompts.

### User — `users` _(soft-delete)_

`uid` PK · `auth0_id` (uniq) · `cognito_sub` (uniq) · `account_id` (Integer, **no FK**) · `first_name` (req) · `last_name` (req) · `email` (uniq, req) · `role_id`→`role.uid` (req) · `status` (`UserStatus`, default active) · `address` · `phone` · `file_ids` (JSON) · timestamps. **Rel:** role.

### Role — `role` _(soft-delete)_

`uid` PK · `is_default` (bool) · `key` (req) · `title` · `account_id`→`account.uid` (nullable; NULL = system role). **Rel:** users, permissions (M:M via `role_permission`), account.

### Permission — `permission`

`uid` PK · `key` (uniq, req) · `title` (req) · `description` · `type` (req) · `category` (req) · `account_id`→`account.uid` · `created_at`. **Rel:** roles (M:M), account.

### role_permission — assoc table

(`role_id`→`role.uid`, `permission_id`→`permission.uid`) UNIQUE(role_id, permission_id).

### UserInvitation — `user_invitations`

`uid` PK · `email` (req) · `first_name` · `last_name` · `account_id` (Integer, no FK) · `invited_by_user_id`→`users.uid` · `role_id`→`role.uid` · `invitation_token` (uniq) · `status` (`InvitationStatus`, default pending) · `expires_at` · `send_date` · `accepted_at` · timestamps.

### Onboarding — `onboarding`

`uid` PK · `account_id`→`account.uid` (uniq, req) · `goals` (JSON, req) · `source` (req) · `role` (req) · `exp_level` (Int, req) · `hold_type` (req) · `num_entities` (Int) · timestamps.

---

## 5. Domain B — Billing & Subscriptions

### SubscriptionLevel — `subscription_levels`

`uid` PK · `name` (req) · `price` DECIMAL(8,2) · `stripe_product_id` · `stripe_price_id` · `max_entities` · `max_assets` · `max_s3_space` · `max_ai_receipts_per_month` · `is_custom` (bool) · `features` (JSON list). **Rel:** accounts, subscriptions. _(These are the plan caps Dollar-Bill MCP enforces.)_

### Subscription — `subscriptions` _(soft-delete)_

`uid` PK · `account_id`→`account.uid` (req, idx) · `subscription_level_id`→`subscription_levels.uid` · `stripe_subscription_id` (uniq, req) · `stripe_customer_id` (req) · `status` (active/trialing/canceled) · `current_period_start/end` · `cancel_at_period_end` (bool) · `last_invoice_id` · `last_invoice_status` · `last_invoice_amount` DECIMAL(14,2) · `last_invoice_currency` · `last_invoice_paid_at` · timestamps.

### AccountAiUsage — `account_ai_usage`

`uid` PK · `account_id`→`account.uid` (uniq, req) · `period_start`/`period_end` (Date) · `ai_tokens_used` DECIMAL(14,2) · `ai_receipts_count` · `last_reset_at` · `receipt_limit_email_sent_at`. **Rel:** account (1:1). _(AI billing meter; written by realbooks-agents `/ai-usage`.)_

### Ambassador — `ambassador` _(soft-delete)_

`uid` PK · `name` (req) · `email` (uniq, req) · `notes`. **Rel:** promo_codes.

### AmbassadorPromoCode — `ambassador_promo_code`

`uid` PK · `ambassador_id`→`ambassador.uid` · `promo_code_name` · UNIQUE(ambassador_id, promo_code_name).

---

## 6. Domain C — Real-Estate Core

### Entity — `entities` _(soft-delete)_ · the legal owner (LLC/S-Corp/…)

`uid` PK · `account_id` (Integer, **no FK**) · `ein` (uniq) · `name` (req) · `address_1` (req) · `address_2` · `city`/`state`/`zip` (req) · `phone_number` · `status` (`EntityStatus`) · `date_created` · `formation_date` · `closure_date` · `date_closed` · `entity_type` (`EntityType`, req) · `portfolio_type` (`PortfolioType`, req) · timestamps.

### Asset — `asset` _(soft-delete)_ · a property

`uid` PK · `address_1` (req) · `address_2` · `display_name` (req) · `city`/`state`/`zip` (req) · `purchase_price` (Float, req) · `purchase_date` (req) · `estimated_rehab_cost` · `arv` · `property_tax` · `in_service_date` · `insurance_amount` · `status_code_id` (Integer, logical→statuses_types) · `account_id`→`account.uid` (req) · `entity_id` (Integer, **no FK**, req) · `asset_type` (`AssetTypes`, req) · `file_ids` (JSON) · `asset_metadata` (JSON) · `property_type` (`PropertyTypeEnum`) · `year_built` · `square_footage` · `number_of_bedrooms` · `number_of_bathrooms` (Float) · `number_of_units` · `number_of_stories` · `garage_type` (`GarageTypeEnum`) · `garage_cars` · `acquisition_method` (`AcquisitionMethodEnum`) · **`land_value`** · **`building_value`** · **`personal_property_value`** · `not_allocated_separately` (bool) · timestamps. **Rel:** account, asset_notes. _(land/building/personal split + in_service_date are the depreciation/cost-seg/GL inputs.)_

### AssetNote — `asset_notes` _(soft-delete)_

`uid` PK · `asset_id`→`asset.uid` (cascade) · `content` (Text) · `user_id`→`users.uid` · `account_id`→`account.uid` · timestamps. **Rel:** asset, user, account, comments.

### NoteComment — `note_comments` _(soft-delete)_

`uid` PK · `asset_note_id`→`asset_notes.uid` (cascade) · `content` (Text) · `user_id`→`users.uid` · timestamps.

### Project — `project` _(soft-delete)_ · a rehab/job on an asset

`uid` PK · `project_name` (req) · `project_budget_total` (Float, req) · `project_room_breakout` (bool, req) · `asset_id` (Integer, **no FK**, req) · `account_id` (Integer, no FK, req) · `project_id` (Integer, self-ref parent → sub-projects) · `project_status_id` (Integer, logical) · `file_ids` (JSON) · timestamps. **Rel:** rehab_calculations.

### Metadata — `metadata` _(soft-delete)_ · per-account custom field definitions

`uid` PK · `account_id`→`account.uid` (req) · `display_name` (req) · `type` (req) · `is_shown` (bool). **Rel:** account.

### StatusType — `statuses_types` _(soft-delete)_ · per-account status/category vocab (self-nesting)

`uid` PK · `name` (req) · `key` (req) · `entity_model` (which model it applies to) · `type` · `description` · `account_id`→`account.uid` · `is_custom` (bool) · `is_default` (bool) · `parent_id`→`statuses_types.uid` (cascade). **Rel:** account, parent/children (self). _(Also used as transaction `sub_category_id`.)_

---

## 7. Domain D — Financials & Banking

### BankAccount — `bank_account` _(soft-delete)_ · Stripe Financial Connections

`uid` PK · `account_id`→`account.uid` (req) · `stripe_financial_connection_account_id` (uniq, req) · `stripe_account_holder_id` · `institution_name` · `display_name` · `last4` · `account_type` · `subcategory` · `balance_current`/`balance_available` DECIMAL(20,2) · `balance_currency` · `balance_as_of` · `status` (`BankAccountStatus`, default active) · `permissions` (JSON) · `supported_payment_method_types` (JSON) · `last_transactions_sync` · timestamps. **Rel:** account.

### Transaction — `transaction` _(soft-delete)_ · the central financial event

`uid` PK · `account_id`→`account.uid` (req, idx) · `entity_id`→`entities.uid` (idx) · `asset_id`→`asset.uid` (idx) · `project_id`→`project.uid` (idx) · `project_room_subtask` · `split_transactions_id` (Integer self-link, no FK; viewonly self-join) · `date` · `transaction_type` (`TransactionType`, req) · `bank_account_id`→`bank_account.uid` (idx) · `stripe_transaction_id` · `currency` · `bank_transaction_status` (`BankTransactionStatus`) · `flow_type` · `flow_category` · `sub_category_id`→`statuses_types.uid` · `vendor` (String) · `media_link_id` · `product_sku`/`product_name`/`product_price`/`product_quantity` · `project_amount` · `description` (Text) · `amount` DECIMAL(20,2) (req) · `custom_metadata` (JSON) · `escrow_payment` · `fees_late_charges` · `interest_payment` · `loan_id`→`loan.uid` · `pmi_payment` · `principle_payment` · `status` · **`hud_funding_id`→`hud_funding.uid`** (reconciliation link) · timestamps. **Rel (viewonly, eager):** asset, entity, project, loan, sub_category, bank_account, split_children.

### Loan — `loan` _(soft-delete)_

`uid` PK · `loan_number` (req) · `loan_position` · `loan_type` (`LoanTypeEnum`, default standard) · `loan_term` DECIMAL(4,2) (req) · `loan_amortization` · `loan_rate` DECIMAL(4,2) (req) · `rate_period` DECIMAL(4,2) (req) · `principle_amount` Numeric(12,2) (req) · `payment_amount` Numeric(12,2) (req) · `origination_date` (req) · `asset_id`→`asset.uid` (cascade, req) · `account_id` (Integer, no FK, req) · `lender` (req) · **`hud_id`→`hud_statements.hud_id`** (SET NULL) · timestamps. **Rel:** hud_statement.

### LoanPayment — `loan_payment` _(soft-delete)_

`uid` PK · `loan_id` (String, **no FK**) · `principle_payment` · `interest_payment` · `insurance` · `taxes` · `taxes_2` · `pmi` · `org_fee` · `service_fee` (all DECIMAL(8,2) req) · `account_id` (Integer, no FK, req) · timestamps. ⚠️ `loan_id` is a String here but Loan PK is Integer — inconsistent typing.

### Receipt — `receipt` _(soft-delete)_ · OCR'd receipt

`uid` PK · `date` · `vendor` · `line_items` (JSON) · `sub_total`/`sales_tax`/`receipt_total`/`discount` (Float) · `transaction_id` (Integer, logical) · `account_id` (Integer, no FK) · `media_storage_id` · `ocr_status` · `last_ocr_date` · `ocr_retries` · timestamps.

### Expense — _(service-local: `expenseapi`)_ _(soft-delete)_

`uid` PK · `split_expense_id` · `project_id` (req) · `vendor` (req) · `project_room_subtask` · `category` (req) · `date` · `total_cost` (Float, req) · `media_link_id` · `product_sku`/`product_name`/`product_price`/`product_quantity` · `project_amount` · `description` · `account_id` (req) · timestamps. ⚠️ **Overlaps `Transaction`** — legacy expense path; the platform-aware AGL analysis flagged expense data as already-covered.

### Vendor — _(service-local: `vendor-api`)_

`uid` PK · `store_name` (req) · `store_address_1` (req) · `store_address_2` · `store_phone_number` · `city` (req) · `store_state`/`store_zip` (req) · `email` (req) · `eid` (req) · timestamps. ⚠️ **Store/merchant record, not an AP vendor-master** — no `account_id`, no normalized_name, no tax/1099 fields. AGL-202 needs a different model.

---

## 8. Domain E — Cost Segregation & Rehab

### CostSegmentationQuestionnaire — `cost_segmentation_questionnaire` _(soft-delete)_

`uid` PK · `account_id`→`account.uid` (req) · `asset_id` (logical) · `data` (JSON) · `status` · timestamps.

### CostSegmentationCalculations — `cost_segmentation_calculations` _(soft-delete)_

`uid` PK · `account_id`→`account.uid` (req) · `asset_id` (logical) · `questionnaire_id`→`cost_segmentation_questionnaire.uid` · `data` (JSON) · `tax_year` · timestamps.

### Rehab cost-estimation tree (all soft-delete)

- **RehabRegion** `rehab_regions` — `uid` · `name` · `is_default`.
- **RehabCategory** `rehab_categories` — `uid` · `name` (uniq) · `display_name` · `description`. → properties.
- **RehabProperty** `rehab_properties` — `uid` · `category_id`→`rehab_categories.uid` (cascade) · `name` · `display_name` · `cost_type` (`CostType`) · `unit` · `typical_cost` Numeric(10,2).
- **RehabCalculation** `rehab_calculations` — `uid` · `project_id`→`project.uid` (cascade) · `account_id` · `calculation_name` · `region_id`→`rehab_regions.uid` (restrict) · `estimated_duration_months` · `misc_percentage` · `holding_costs` (JSON) · `finance_costs` (JSON). → items.
- **RehabCalculationItem** `rehab_calculation_items` — `uid` · `calculation_id`→`rehab_calculations.uid` (cascade) · `category_name` · `property_name`/`property_display_name` · `typical_cost` Numeric(10,2) · `quantity` · `notes`.

---

## 9. Domain F — HUD / AGL Ledger (the only built AGL slice)

### HUDStatement — `hud_statements` _(soft-delete)_ · **UUID PK**

`hud_id` PK (UUID) · `asset_id`→`asset.uid` (NULL for draft) · `account_id`→`account.uid` (req) · `closing_date` · `transaction_type` (req) · `purchase_price`/`loan_amount` Numeric(15,2) · `loan_id` (Integer, logical) · `total_closing_costs` · `net_cash_to_close` · `title_company` · `escrow_number` · `source_document_url` (Text) · `ai_confidence` Numeric(5,4) · `status` (default draft) · `journal_entry_id` (UUID string, **no FK** — GL not built) · `closing_funds_clearing_account` (default `closing_funds_in_escrow`) · `emd_asset_account` (default `earnest_money_deposit`) · `txn_closing_costs`/`txn_broker_commissions`/`txn_legal_fees`/`txn_title_insurance`/`txn_survey_costs`/`txn_environmental_reports`/`txn_appraisal_fees`/`txn_other_acquisition_costs` Numeric(15,2) · `ocr_status` · `ai_extraction_warning` (Text) · `ocr_raw_data` (JSON) · timestamps. **Rel:** asset, account, lines, loans, funding_records.

### HUDLine — `hud_lines` _(soft-delete)_ · **UUID PK**

`line_id` PK (UUID) · `hud_id`→`hud_statements.hud_id` (cascade, req) · `hud_line_number` · `description` · `line_type` · `buyer_debit`/`buyer_credit`/`seller_debit`/`seller_credit` Numeric(15,2) · `capitalize` (bool) · `gl_account` · `proration_type` · `sort_order` · timestamps. **Rel:** statement.

### HUDFunding — `hud_funding` · **UUID PK** (no soft-delete)

`uid` PK (UUID) · `hud_id`→`hud_statements.hud_id` (cascade, req, idx) · `hud_line_id`→`hud_lines.line_id` · `funding_type` (req: earnest_money_deposit/down_payment/closing_costs_wire/loan_proceeds/seller_credit/deposit_return/other) · `amount` Numeric(15,2) (req) · `funding_date` (req) · `payment_id` (UUID, **no FK** — payment-api not built) · `transaction_id` (UUID string, idx, no FK) · `journal_entry_id` (UUID, no FK) · `reference_number` · `notes` (Text) · `matched_by` · `matched_at` · timestamps. **Rel:** statement, line. _(This is the bank-reconciliation bridge — `Transaction.hud_funding_id` points back here.)_

---

## 10. Domain G — Platform / Misc

- **FileStorage** `file_storage` — `uid` · `account_id` · `created_by` · `filename` (uniq, req) · `folder` (req) · `file_metadata` (JSON) · `path` · `object_url` · `entity_model` (req, polymorphic owner type) · `entity_id` (logical) · timestamps. _(Polymorphic file index; `entity_model`+`entity_id` link to any owner.)_
- **VideoHelper** `video_helper` _(soft-delete)_ — `id` String(50) PK · `title` · `description` · `url` (req) · `page` · `topic` · created/updated.
- **Report** `reports` _(soft-delete)_ — `uid` · `name` · `pdf_link` (req) · `settings` (JSON) · `data` (JSON) · `type_report` · `account_id` (req) · created/updated.
- **ReportPrompts** `report_prompts` _(soft-delete)_ — `uid` · `prompt_text` (Text) · `account_id`→`account.uid`. **Rel:** account.
- **UserFeedback** `user_feedback` _(soft-delete)_ — `uid` · `title` · `description` · `screenshot_path` · `functional_element` · `feedback_type` · `platform` · `usability_rating` · `account_id` · `user_email` · `file_ids` (JSON).
- **AuditLog** `audit_log` — `uid` · `event_id` (uniq) · `created_at` · `user_id`→`users.uid` · `account_id`→`account.uid` · `action` · `resource_type` · `resource_id` · `sub_resource_type`/`sub_resource_id` · `after_state` (JSON). _(Asset-centric change log; "after-state only" — no before-state.)_

---

## 11. Enum catalog (`commons/custom_enums.py`)

Stored as **strings**, not DB enums. Values:

- **UserStatus:** active · pending · inactive
- **UserRole:** user · admin · owner · super_admin
- **InvitationStatus:** pending · sent · accepted · expired · cancelled
- **TransactionType:** manual · bank · automated
- **BankTransactionStatus:** pending · posted · void
- **BankAccountStatus:** active · inactive · disconnected
- **EntityStatus:** active · closed
- **EntityType:** s_corp · llc · c_corp · llp · sole_proprietor · individual
- **PortfolioType:** long_term_rental · short_term_rental · fix_and_flip · mixed
- **LoanTypeEnum:** standard · heloc · hard_money · portfolio · interest_only
- **CostType:** fixed · per_sqft · per_unit
- **OrcStatusesEnum:** failed · success
- **AssetTypes:** short_term_rental · long_term_rental · medium_term_rental · fix_and_flip · mixed
- **PropertyTypeEnum:** single_family_home · duplex · triplex · fourplex · small/medium/large_multifamily · condominium · townhouse
- **GarageTypeEnum:** none · carport · attached · detached
- **AcquisitionMethodEnum:** unrelated_party · related_party · inheritance (…)

---

## 12. Findings & caveats (important for "other purposes")

1. **`account_id` is a real FK on only ~16 tables.** Plain-`Integer` (no DB FK) on: User, UserInvitation, Entity, FileStorage, Loan, LoanPayment, Project, RehabCalculation, Receipt, Report, UserFeedback, Expense. `Vendor` has **no** `account_id` at all. → Don't rely on the DB to enforce tenant scoping; the app must.
2. **Cross-entity links are mostly logical.** `Asset.entity_id`, `Asset.status_code_id`, `Project.asset_id`, `Project.project_id` (self), `Project.project_status_id`, `Receipt.transaction_id`, `CostSeg*.asset_id`, `HUDStatement.loan_id`, `HUDFunding.transaction_id/payment_id` are plain Integers/Strings — no referential integrity. Real FK graphs exist only around **Transaction**, **Loan**, **HUD**, **rehab**, and the **account/role/permission** core.
3. **ID-type inconsistencies:** PKs are mostly `Integer uid`, but HUD tables are `String(36)` UUIDs and `VideoHelper.id` is `String(50)`. `LoanPayment.loan_id` is `String` while `Loan.uid` is `Integer`. `Transaction.hud_funding_id` is `String(36)` (matches HUD UUID). Mixed Int/UUID keys complicate cross-joins and any unified GL.
4. **Overlapping financial models:** `Transaction` and `Expense` (expenseapi) cover much of the same ground (vendor/category/product/project_amount). AGL's platform-aware pass treats `Expense` as legacy/covered.
5. **AGL is HUD-only in the schema:** `journal_entry_id` columns exist on HUD tables but there is **no `journal_entry`/`payment`/`invoice`/`gl_account` table** — those services aren't built (see `AGL_Reconciliation_2026-06-11.md`). `HUDStatement.journal_entry_id`, `HUDFunding.payment_id/journal_entry_id` are dangling string columns awaiting gl-api/payment-api.
6. **AuditLog stores after-state only** — no before/diff; limited for full audit trails.
7. **Soft-delete is convention, not constraint** — 7 tables opt out; mixing soft-deleted rows into joins without the `delete_timestamp IS NULL` filter will over-count.

---

_Generated by walking `commons/commons/models.py`, `commons/custom_enums.py`, `expenseapi/app/impl.py`, `vendor-api/app/impl.py`. For AGL gap context see `AGL_Reconciliation_2026-06-11.md`; for query-performance implications (missing indexes on `account_id`/soft-delete cols) see `Performance_Review_2026-06-11.md`._
