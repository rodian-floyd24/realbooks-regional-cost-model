# K5 Feature Leakage Review

This review classifies fields by whether they are safe for deployable prediction. Fields known only after procurement, accounting, or transaction capture are potential leakage even if they improve retrospective fit.

| field                 | classification                        | reason                                                                                 |
|:----------------------|:--------------------------------------|:---------------------------------------------------------------------------------------|
| amount                | target                                | Response variable. Never use as a predictor.                                           |
| service_category      | safe at prediction time               | Safe when user selects or scopes the work category before estimating.                  |
| sub_category          | safe at prediction time               | Safe if user-provided; sparse levels need fallback.                                    |
| zip_code              | safe at prediction time               | Location-derived and needed for provisional region assignment.                         |
| city                  | safe at prediction time               | Safe when known from property location.                                                |
| county                | safe at prediction time               | Safe when known from property location.                                                |
| state                 | safe at prediction time               | Safe when known from property location.                                                |
| metro_area            | safe at prediction time               | Safe if derived from location; avoid manual leakage.                                   |
| region_zone_id        | safe at prediction time               | Safe if derived only from location using provisional mappings.                         |
| region_zone_name      | audit only                            | Human-readable zone label; use ID in models if needed.                                 |
| geo_assignment_method | audit only                            | Diagnostics for provisional mapping confidence, not a cost driver.                     |
| cost_unit             | possibly available at prediction time | Use only when the quote workflow knows the unit basis.                                 |
| property_type         | possibly available at prediction time | Likely known for target properties, but verify workflow.                               |
| transaction_date      | possibly available at prediction time | Use quote date/month carefully; one year is weak for trend estimation.                 |
| source_type           | potential leakage                     | May encode how the record entered the dataset rather than cost formation.              |
| vendor_id             | potential leakage                     | Use only if vendor is known before prediction; otherwise it leaks procurement outcome. |
| project_id            | potential leakage                     | Clusters records from the same job and can leak project identity.                      |
| property_id           | potential leakage                     | Clusters records from the same property and can leak property-specific history.        |
| notes                 | audit only                            | Raw notes must not enter deployable models or derived outputs.                         |
| notes_present         | audit only                            | Privacy-safe audit flag, not a deployable cost feature.                                |
| observation_id        | audit only                            | Record identifier only.                                                                |

Deployable MVP predictors should exclude `vendor_id`, `project_id`, `property_id`, `notes`, `source_type`, `observation_id`, `region_zone_name`, and `geo_assignment_method` unless the business workflow proves the field is known before the estimate is made and is not a proxy for post-outcome information.

No causal interpretation should be attached to any predictive association.

The current analysis is exploratory. It does not train a production machine-learning model, does not infer causal cost drivers, does not validate final regional pricing zones, and does not create a customer-facing pricing engine. Any model recommendations are provisional and must be validated using out-of-sample prediction error, grouped validation where appropriate, and human review from people familiar with renovation pricing and RealBooks business requirements.
