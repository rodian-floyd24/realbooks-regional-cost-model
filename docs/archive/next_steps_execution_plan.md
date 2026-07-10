---
title: "RealBooks Regional Cost Model"
subtitle: "Next Steps & Execution Plan"
author: "RealBooks Project Team"
date: "June 2026"
geometry: margin=0.85in
fontsize: 11pt
mainfont: Helvetica
colorlinks: true
toc: false
---

# Executive Summary

Following the successful implementation of the Minimum Viable Product (MVP) architecture, the RealBooks Regional Cost Model now supports static geographic-based pricing, sparse-ZIP inheritance, and a credibility-weighted fallback logic. To progress toward a production-ready, data-rich forecasting engine, the following sequential phases are proposed. These steps prioritize accuracy, scale, and compliance while maintaining our open-source first procurement strategy.

# Phase 1: Evaluation Metrics & Baseline Hardening

The immediate priority is to solidify the existing pipeline and establish robust evaluation methodologies.

*   **Establish Granular Evaluation Metrics:** Develop robust error evaluation frameworks (MAE, RMSE, MAPE) that report performance not just globally, but segmented by specific region, project category, and property type.
*   **Develop a Baseline Runner Script:** Implement an end-to-end runner script that automatically trains the baseline model and evaluates it on synthetic and sample CSV inputs.
*   **Unify Synthetic Data Generation:** Centralize the sample-data generator to ensure that demos, tests, and future model iterations share consistent synthetic fixtures.

# Phase 2: Live Transaction Volume & Holdout Validation

Before transitioning to advanced clustering, the model requires a sufficient volume of validated live data.

*   **Continuous Transaction Ingestion:** Securely pipeline the structured historical RealBooks records (`K5_Investments_2023_historical_transactions.xlsx`) into the model's training flow, enforcing schema validations.
*   **Holdout Set Validation:** Implement a strict holdout validation process to ensure the model generalizes well to unseen properties and new expense categories.
*   **Monitor Credibility Shifts:** Track the transition of the credibility-weighting system as the sample size ($n$) grows, ensuring the model safely shifts from seed/external priors to live transaction data without destabilizing estimates.

# Phase 3: Transition to Dynamic Clustering

Once sufficient live transaction data is accumulated and validated, the system will shift from static boundaries to dynamic, data-driven pricing zones.

*   **Refine the Clustering Pipeline:** Activate and fine-tune the exploratory clustering algorithms currently staged in `src/realbooks_cost_model/geo/clustering.py`.
*   **Validate Geographic Zones:** Use live cost variances to confirm or adjust the provisional Sarasota candidate zones (Venice/Osprey, Lakewood Ranch, etc.).
*   **Expand Geographically:** Upon successful holdout validation in Sarasota and Florida at large, systematically roll out dynamic clustering methodologies to subsequent markets, starting with Georgia and Texas.

# Phase 4: Personalization Layer Integration

The final tier of the AI training model focuses on investor-specific expense behavior.

*   **Design Investor Profiles:** Architect data structures that capture an investor’s specific material preferences (e.g., standard vs. luxury finishes) and labor execution (e.g., DIY vs. general contractor).
*   **Implement Personalized Adjustments:** Introduce an adjustment layer to the final prediction equation: `Personalized Estimate = Regional Baseline + Property Features + Investor Adjustment`.
*   **Feedback Loops:** Enable a mechanism where investor corrections to AI estimates directly inform their future personalization weights.

# Ongoing: Compliance & External Data Sourcing

*   **Legal & Business Alignment for Scraping:** Finalize compliance decisions regarding automated data collection (e.g., Angie's List). Currently, external data is treated as diagnostic support and manually collected. If approved, automated RPA/Playwright pipelines can be cautiously integrated.

---
*Prepared for the RealBooks Leadership Team*
