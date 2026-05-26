# RealBooks Regional Cost Model

Prototype repository for a regional adaptive rehab-cost estimation system for RealBooks.

This project supports the early design of a cost-estimation engine for real estate investors. The system is intended to estimate renovation, repair, and rehab costs using historical RealBooks transaction data, external regional pricing data, property context, and eventually investor-specific expense behavior.

The likely product connection is the Dollar Bill AI general contractor workflow inside RealBooks.

---

## 1. Project Purpose

RealBooks is an AI-native operating system for real estate investors. One important product need is the ability to generate realistic rehab and repair cost estimates by geography.

The central modeling problem is:

Given a property, location, project scope, and cost category, estimate the expected rehab or repair cost.

The long-term system should support:

1. Regional cost baselines
2. External seed-data ingestion
3. Historical transaction learning
4. Continuous retraining as new data arrives
5. Investor-specific personalization
6. Model monitoring and evaluation
7. Possible integration into the Dollar Bill agent workflow

This repository is the local prototype for building that system in a clean, testable, Codex-readable structure.

---

## 2. High-Level System Concept

The target architecture can be summarized as:

Historical RealBooks Transactions
+
External Regional Pricing Data
+
Property / Market Features
+
Investor Expense History
->
Cleaning and Validation
->
Region Assignment
->
Feature Engineering
->
Baseline Cost Model
->
Regional Evaluation
->
Personalized Adjustment Layer
->
Rehab Cost Estimate

Conceptually:

Final Estimate =
Regional Baseline
+ Project-Specific Features
+ Property-Specific Features
+ Investor-Specific Adjustment

The first version should be simple, measurable, and explainable. The goal is not to over-engineer the system before the data is understood.

---

## 3. Initial Business Context

The model should eventually help RealBooks investors answer questions such as:

- What should this renovation cost in this region?
- Is this contractor quote unusually high or low?
- How should I budget a rehab project before purchase?
- How does my actual spending compare to regional expectations?
- How do rehab costs vary across Florida markets?
- Can my historical expenses improve future estimates?

The initial geographic focus is likely Florida because it provides enough market variation while keeping the first version constrained.

---

## 4. Initial Technical Scope

The first milestone is to build a local prototype that can:

1. Load historical transaction data
2. Validate key fields
3. Clean cost and category fields
4. Assign each record to a region
5. Engineer simple categorical and regional features
6. Train a baseline regression model
7. Evaluate prediction error overall
8. Evaluate prediction error by region and category

The initial goal is a working baseline, not a final production model.

---

## 5. Core Data Sources

### 5.1 Historical RealBooks Transactions

These are expected to be the most valuable supervised learning records.

Likely useful fields include:

- transaction_id
- property_id
- investor_id
- amount
- category
- subcategory
- vendor
- project_id
- property location
- transaction date
- expense classification
- receipt or invoice metadata

The first task is to inspect the actual schema before making strong modeling assumptions.

### 5.2 External Regional Pricing Data

Potential seed-data sources may include:

- Angi-style contractor or service pricing
- Redfin market data
- ATTOM property data
- RentCast rental market data
- Other approved data vendors or public datasets

External data should be handled carefully. Do not assume a website can be scraped without legal, technical, or business approval.

### 5.3 Incoming Investor Expense Data

Long term, the system should learn from new expenses as investors use the platform.

This introduces data-quality concerns:

- incorrect categories
- outliers
- luxury upgrades
- DIY labor
- duplicated transactions
- incomplete projects
- inconsistent vendor names
- regional sparsity

Incoming data should not blindly update the model without validation.

---

## 6. Regionalization Strategy

Regionalization is one of the central design decisions.

The model needs to account for the fact that similar work can cost very different amounts in different locations.

### 6.1 Static Regions

The first version should likely use static regions because they are easier to explain and validate.

Candidate static region levels:

- state
- county
- ZIP code
- metropolitan area
- market cluster

Example region identifiers:

- FL_COUNTY_manatee
- FL_ZIP_34205
- FL_MSA_tampa_st_petersburg_clearwater

### 6.2 Dynamic Regions

Dynamic regions may be considered later after the baseline works.

Possible clustering variables:

- labor cost
- contractor pricing
- property values
- rental values
- material costs
- permit costs
- urban, suburban, or rural structure
- historical RealBooks expenses

Dynamic regioning should only be introduced if it improves predictive performance or product usability.

---

## 7. Modeling Strategy

The first models should be practical and interpretable.

Recommended sequence:

1. Naive baseline: average cost by category and region
2. Linear or regularized regression: useful for interpretability and sanity checking
3. Random forest baseline: useful nonlinear benchmark
4. Gradient boosting: likely strong for tabular prediction
5. XGBoost or LightGBM: add later if justified

Avoid starting with deep learning. The data volume is likely too small initially, and the product needs explainability.

---

## 8. Target Variable

The likely target variable is amount, or a cleaned version such as cleaned_cost_amount.

The model may eventually predict:

- line-item cost
- project category cost
- total project cost
- cost per square foot
- cost range
- confidence interval

The first version should focus on one clear target.

---

## 9. Evaluation Strategy

Model evaluation should not only report overall error. It should also measure where the model performs poorly.

Useful metrics:

- MAE: mean absolute error
- RMSE: root mean squared error
- MAPE: percentage error, only if safe with nonzero targets
- Median absolute error
- Error by region
- Error by category
- Error by project type
- Error by property type

Important evaluation questions:

- Does the model work better in high-data regions?
- Which categories have the largest errors?
- Are expensive projects dominating the error?
- Does the model systematically underpredict or overpredict?
- Is Florida performance acceptable before expanding geographically?

---

## 10. Personalization Layer

A future version should adapt to investor-specific behavior.

Two investors in the same region may spend differently because of:

- contractor quality
- material quality
- DIY labor
- luxury finishes
- project strategy
- property class
- risk tolerance

A simple long-term formulation:

Personalized Estimate = Regional Model Estimate + Investor Adjustment

The first version should not overbuild personalization, but the repository should be structured so this layer can be added later.

---

## 11. Continuous Learning

The long-term system should improve as more data enters RealBooks.

Future continuous-learning components may include:

- validated transaction ingestion
- outlier detection
- category correction feedback
- model retraining jobs
- model versioning
- drift monitoring
- region-level performance tracking
- rollback support

Key principle:

New data should improve the model only after passing validation.

Noisy user-entered expense data should not be allowed to degrade model quality.

---

## 12. Operational Context

RealBooks is moving toward:

- GitHub-based development
- Linear ticketing
- cleaner CI/CD workflows
- observability for AI systems
- layered backend architecture
- API separation
- subscription-tier feature gating

This prototype should therefore be:

- GitHub-ready
- easy to test
- easy to review
- modular
- suitable for future service integration
- compatible with task-based development in Linear

The prototype should not be a notebook-only experiment.

---

## 13. Possible Product Integration

The regional cost model may eventually support:

- Dollar Bill rehab estimates
- project budget generation
- budget vs. actual comparisons
- quote sanity checks
- investor onboarding
- regional market intelligence
- personalized expense learning

Potential service connection:

Frontend or Mobile
->
Experience API
->
Real Estate PAPI
->
Cost Estimation Service
->
Regional Cost Model

This repository does not implement the production service yet, but it should be structured with future service integration in mind.

---

## 14. Repository Structure

realbooks-regional-cost-model/

- data/
  - raw/                 immutable raw input data
  - interim/             intermediate cleaned data
  - processed/           final modeling datasets
  - external/            external seed data

- docs/
  - project_brief.md     project objective and planning notes
  - data_dictionary.md   field definitions
  - modeling_plan.md     modeling and evaluation plan

- notebooks/             exploratory analysis only

- src/realbooks_cost_model/
  - data/                loading, schemas, validation
  - features/            feature engineering
  - regions/             static and dynamic region logic
  - models/              training and prediction
  - evaluation/          metrics and reports
  - personalization/     future investor-specific adjustment layer

- tests/                 unit tests

- .codex/
  - instructions.md      Codex project instructions

- requirements.txt
- .gitignore
- README.md

---

## 15. Development Principles

Use the following principles throughout the project:

1. Start simple before adding complexity.
2. Keep raw data immutable.
3. Validate data before modeling.
4. Make every transformation reproducible.
5. Prefer explainable baselines first.
6. Evaluate by region and category, not only overall.
7. Keep functions small and testable.
8. Avoid hard-coded absolute paths.
9. Do not store credentials in the repository.
10. Do not scrape aggressively or without approval.

---

## 16. First Milestone

Build a local baseline pipeline that loads historical transaction data, cleans and validates the records, assigns region_id, creates simple features, trains a baseline regression model, and reports error metrics overall and by region.

Expected outputs:

- cleaned dataset
- region-assigned dataset
- trained baseline model
- evaluation metrics
- error breakdown by region
- error breakdown by category

---

## 17. Suggested Early Tasks

### Task 1: Define the canonical transaction schema

Create a flexible schema for historical rehab or expense records.

Questions:

- What fields are required?
- What fields are optional?
- What is the cost target?
- How are categories represented?
- Are locations attached to properties or transactions?

### Task 2: Build basic region assignment

Start with static logic:

1. ZIP if available
2. County if ZIP is missing
3. Metro if county is missing
4. State fallback

### Task 3: Create a baseline model

Start with:

- category
- subcategory
- region_id
- vendor, if clean enough
- property type, if available

Target:

amount

### Task 4: Evaluate by subgroup

Report metrics by:

- region_id
- category
- project type
- property type, if available

### Task 5: Document assumptions

Every assumption should be written down.

Examples:

- amount is assumed to be the target variable
- ZIP-level region is preferred when present
- negative amounts are excluded from first-pass modeling
- external seed data is not scraped until approved

---

## 18. Future Enhancements

Possible future work:

- external data ingestion
- Angi-style seed-data parser
- Redfin, ATTOM, or RentCast integration
- model versioning
- MLflow tracking
- confidence intervals
- investor personalization
- drift monitoring
- API endpoint prototype
- batch retraining pipeline
- feature store design
- observability logging
- Linear-ready implementation tickets

---

## 19. What This Project Is Not

This project is not:

- a final production RealBooks service
- a deep learning research project
- an uncontrolled scraper
- a notebook-only experiment
- a replacement for production architecture review
- a finished cost-estimation product

It is a structured prototype meant to clarify data, modeling, regionalization, and implementation strategy.

---

## 20. Current Status

Status: initial local prototype setup.

Immediate next steps:

1. Create project structure
2. Add starter schema and region logic
3. Add baseline feature pipeline
4. Add baseline model
5. Add tests
6. Add synthetic sample data if real data is not yet available
7. Prepare questions for Michael and Aaron about real schema and approved data sources