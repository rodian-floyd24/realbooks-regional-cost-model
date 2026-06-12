# RealBooks Regional Rehab-Cost Model Technology Evaluation

## Executive Recommendation

The RealBooks regional rehab-cost model is in the research/prototype phase. The technology stack should therefore be open-source-first, cost-conscious, and easy to test locally. The current bottleneck is not compute scale; it is problem definition, data quality, regional evidence, and explainable modeling.

Recommended MVP stack:

- Python 3.11+
- pandas
- Pydantic
- scikit-learn
- pytest
- DuckDB for local prototype analytics
- PostgreSQL/PostGIS later for production-oriented geospatial storage
- Playwright only after data-collection approval
- Markdown documentation
- optional Streamlit for internal demos

Paid infrastructure should be deferred until data volume, production integration, or operational complexity justifies it.

## 1. Data Collection

External benchmark data may help as a prior or benchmark, but it is not ground truth. Angie’s List-style homeowner pricing likely reflects retail homeowner behavior, not investor rehab execution. Any collection approach must respect legal, contractual, and technical access constraints.

Do not scrape live websites without approval. Do not bypass access controls. Do not scrape private, restricted, or authenticated data unless explicitly permitted.

| Tool | Best Use Case | Pros | Cons | Cost Profile | Recommendation |
| --- | --- | --- | --- | --- | --- |
| Python | General orchestration for data loading, validation, and template generation. | Flexible, open-source, strong ecosystem. | Requires disciplined code and tests. | Free/open-source. | Use as the core collection and processing language. |
| pandas | Reading and checking CSV/manual collection files. | Fast for tabular data, familiar, testable. | Not a database; can become messy without schemas. | Free/open-source. | Use for local files and prototype transformations. |
| Manual CSV collection | Early Angie’s List-style benchmark research. | Lowest compliance risk, simple, transparent. | Slow, limited scale, requires human review. | Free aside from staff time. | Use first for external benchmark research. |
| Playwright | Approved browser-assisted workflows. | Handles dynamic pages and repeatable browser actions. | Brittle, higher compliance risk, requires approval. | Free/open-source. | Defer until terms-of-service and access approval exist. |
| BeautifulSoup | Permitted static HTML parsing. | Lightweight and simple. | Not useful for dynamic pages; still subject to ToS. | Free/open-source. | Use only for approved static sources. |
| requests | Approved APIs, public files, or internal endpoints. | Simple and reliable. | Not appropriate for bypassing website controls. | Free/open-source. | Use where legally and technically permitted. |
| RPA/manual-assisted extraction | Human-reviewed extraction from approved sources. | Useful for inconsistent layouts and reviewer judgment. | Can be slow and operationally awkward. | Usually low to moderate. | Consider only after manual sampling proves value. |

## 2. Data Storage

The MVP should start with simple files and local analytical storage. Move to server-backed storage only when persistence, concurrency, geospatial query support, or product integration requires it.

| Tool | Best Use Case | Pros | Cons | Cost Profile | Recommendation |
| --- | --- | --- | --- | --- | --- |
| CSV files | Manual templates and small seed/reference files. | Transparent, easy to review, Git-friendly when empty or synthetic. | Weak validation, poor concurrency, not ideal for growing data. | Free. | Acceptable for initial manual collection templates. |
| SQLite | Simple local relational storage. | Built into Python, lightweight. | Limited analytics and geospatial capability. | Free/open-source. | Use for small local prototypes if relational structure is needed. |
| DuckDB | Local analytics and model-feature assembly. | Excellent for CSV/Parquet analytics, no server, fast. | Not a multi-user production database. | Free/open-source. | Strong choice for local prototype analytics. |
| PostgreSQL | Shared application or analytical storage. | Mature, production-friendly, open-source. | Requires setup, migrations, backups, and access control. | Free/open-source; hosting has cost. | Use when multi-user persistence or backend integration is needed. |
| PostGIS | Persistent geospatial storage and queries. | Strong spatial indexing and geospatial SQL. | Adds operational and schema complexity. | Free/open-source; hosting has cost. | Likely production-friendly path for geospatial cost data. |

Avoid Snowflake and Databricks for the MVP unless scale, governance, or company analytics integration justifies them.

## 3. Geospatial Analysis

Geospatial tooling supports ZIP centroids, supplier proximity, nearest-neighbor ZIP inheritance, drive-time/distance features, geographic clustering, and pricing-zone validation.

| Tool | Best Use Case | Pros | Cons | Recommendation |
| --- | --- | --- | --- | --- |
| GeoPandas | Shapefiles, ZIP/county boundaries, spatial joins. | Python-native, strong for prototype GIS work. | Heavier dependencies and CRS complexity. | Use when boundary data enters the prototype. |
| Shapely | Geometry operations such as containment, intersection, and distance. | Focused, mature geometry library. | Requires care with projections. | Use with GeoPandas for geometry logic. |
| geopy | Distance helpers and approved geocoding workflows. | Simple interface. | Provider limits/costs may apply; privacy review needed. | Use cautiously; do not send private data without approval. |
| OpenStreetMap / OSMnx | Road-network distance, supplier proximity, drive-time research. | Open data and open-source tooling. | Requires caching, assumptions, and careful geographic scope. | Consider after simple haversine distance and zones are insufficient. |
| PostGIS | Production geospatial persistence and query support. | Spatial indexes, durable storage, backend-friendly. | More operational complexity. | Use when geospatial layer needs persistence and production query support. |

Recommendation: use Python geospatial tools for prototype work. Move to PostGIS when geospatial data must be queried reliably by services or multiple users.

## 4. Modeling

The MVP should start with simple, explainable models because data will be sparse and business assumptions need validation.

| Tool | Best Use Case | Pros | Cons | Recommendation |
| --- | --- | --- | --- | --- |
| pandas/numpy | Feature assembly, grouping, baseline tables, calculations. | Open-source, flexible, mature. | Easy to create unstructured workflows without tests. | Use now. |
| scikit-learn | Baseline regressions, clustering, preprocessing, imputation, metrics. | Open-source, deterministic, broad algorithms. | Can overfit if used before data quality is proven. | Use for baselines and clustering utilities. |
| statsmodels | Interpretable regression and diagnostics. | Good statistical summaries and coefficients. | Less pipeline-oriented than scikit-learn. | Consider for explainable statistical baselines. |
| XGBoost / LightGBM | Strong tabular prediction if simple models underperform. | High-performing for structured data. | Adds tuning complexity and explainability work. | Defer until baseline evaluation justifies it. |
| PyMC / Bayesian tools | Formal credibility, hierarchy, partial pooling, uncertainty. | Strong fit for mature credibility modeling. | Higher implementation and communication complexity. | Defer until enough validated live data exists. |

Deep learning is not appropriate at this stage. The current problem is sparse, tabular, regional, and explanation-sensitive. Credibility weighting is the correct MVP answer to sparse live data because it directly answers when live observations should override seed assumptions. Clustering should remain exploratory until validated against actual RealBooks transaction error by region and category.

## 5. API And Validation

| Tool | Best Use Case | Pros | Cons | Recommendation |
| --- | --- | --- | --- | --- |
| Pydantic | Schema validation for transactions, benchmarks, ZIP records, and API models. | Clear contracts, strong validation, already in use. | Requires maintenance as schemas evolve. | Use now. |
| FastAPI | Eventual estimator service exposure. | Open-source, Pydantic-native, production-friendly. | Premature before estimator contract stabilizes. | Add when service integration is needed. |
| pytest | Deterministic unit and integration tests. | Lightweight, standard, excellent for prototype safety. | Requires discipline to keep tests meaningful. | Use now. |
| GitHub Actions | CI once repo workflow stabilizes. | Automates tests and compile checks. | Needs repo setup and maintenance. | Add once the repository is ready for shared development. |

Validation is central to this project. ZIP codes must remain strings, costs must be nonnegative, source types must be controlled, and assumptions should be tested whenever possible.

## 6. Reporting And Internal Tools

| Tool | Best Use Case | Pros | Cons | Recommendation |
| --- | --- | --- | --- | --- |
| Markdown documentation | Strategy, assumptions, research notes, execution plans. | Easy to review, version-control friendly, low overhead. | Not interactive. | Use first for Aaron/product review. |
| Streamlit | Internal interactive exploration. | Fast to build, good for demos. | Easy to overbuild before data model is stable. | Use only when interactive review is useful. |
| Plotly | Interactive charts and maps. | Good stakeholder exploration. | More moving parts than static reports. | Use selectively for exploration. |
| Altair | Clean statistical charts. | Concise and declarative. | Less familiar to some teams. | Consider for lightweight visuals. |
| Metabase | Shared BI over a database. | Useful for non-engineering dashboard access. | Requires database and operational setup. | Defer until repeated shared reporting is needed. |

Use Markdown first for strategy and review. Do not overbuild dashboards before the data model, source mix, and evaluation metrics are stable.

## 7. Tools To Defer

| Tool | Why Defer | When It May Become Useful |
| --- | --- | --- |
| Databricks | Too heavy for current data volume and prototype needs. | Large-scale pipelines, managed Spark, multi-team ML workflows. |
| Snowflake | Paid warehouse is premature before data volume and integration needs are clear. | Centralized company analytics and governed warehouse-scale workloads. |
| Paid scraping platforms | Compliance and cost risk before external data value is proven. | Only after legal approval, source approval, and clear ROI. |
| Heavy cloud ML services | Current models can run locally with open-source tools. | Production training/deployment needs exceed simple Python services. |
| Full MLOps platforms | Premature before multiple model versions and production monitoring exist. | Multiple production models, registry needs, rollback, and drift monitoring. |

These tools may become useful later. They are premature for the current MVP because the bottleneck is problem definition, data quality, and sparse regional evidence, not compute scale.

## 8. Recommended MVP Stack

Use this stack now:

- Python 3.11+
- pandas
- Pydantic
- scikit-learn
- pytest
- DuckDB for local prototype analytics
- PostgreSQL/PostGIS later for production-oriented geospatial storage
- Playwright only after data-collection approval
- Markdown documentation
- optional Streamlit for internal demos

This stack is open-source-first, testable, and compatible with the current repository. It supports the existing MVP building blocks: schemas, external benchmark templates, Sarasota zones, ZIP inheritance, clustering utilities, and credibility-weighted estimates.

## 9. Upgrade Triggers

Move beyond the MVP stack when specific operational needs appear:

- Move from CSV/DuckDB to PostgreSQL/PostGIS when multi-user persistence or geospatial querying becomes necessary.
- Move to a cloud warehouse when data volume or company analytics integration requires it.
- Move to scheduled pipelines when manual refreshes become unreliable.
- Move to model registry/MLOps when multiple model versions enter production.
- Move to stronger Bayesian or hierarchical models when enough validated live transaction data exists to support them.
- Move to interactive dashboards when stakeholders need repeated exploration beyond static reports.

Upgrade decisions should be tied to evidence, not preference for infrastructure.

## 10. Final Recommendation

Use an open-source-first stack now. Build the MVP with simple, testable Python modules and documented assumptions. Avoid paid infrastructure until data volume, production integration, or operational requirements justify it.

The next technical priority is not infrastructure. It is improving the quality and coverage of seed, external benchmark, ZIP/reference, and live transaction data while keeping the estimator explainable.
