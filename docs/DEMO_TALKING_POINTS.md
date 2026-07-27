# Demo Talking Points

> Historical pre-pilot script. Do not use its geographic-resolver commands as
> the current product walkthrough. The current presentation path is
> [`MVP_DEMO_GUIDE.md`](MVP_DEMO_GUIDE.md), which uses the frozen
> positive-billing service and geography weight `0.0`.

Audience: Aaron, Michael, Olga. Format: live screen-share of repo files and CLIs. Core time: 15-20 minutes plus Q&A.

Pre-flight checklist: from repo root, confirm `data/processed/k5_2023_historical_transactions_cleaned.csv` exists, run `python scripts/estimate_k5_cost.py --input data/processed/k5_2023_historical_transactions_cleaned.csv --service-category repairs_maintenance --zip-code 34231 --json`, `python scripts/enrich_location.py --address "1660 Ringling Blvd, Sarasota, FL 34236" --json`, and the provider-failure snippet in Beat 4; expect slow Python imports on first run.

## 1. The Problem & Thesis (~2 min)

What to show:

- `docs/CURRENT_STATE.md`
- `README.md`

What to say:

"The business problem is Florida-first rehab and repair cost estimation. The input is a service category plus a location; the output is a directional cost estimate with the evidence trail attached. The thesis of this repo is intentionally narrow: RealBooks transaction data and seed pricing priors can produce an auditable baseline today, while external geospatial APIs give us property and market context. They do not become validated pricing zones just because we can look them up."

"That separation is the main thing I want us to protect. The repo predicts cost from observed RealBooks evidence. Geography is a fallback structure and a candidate feature until out-of-sample validation proves it improves accuracy."

One message:

We are predicting rehab/repair cost from RealBooks evidence first; geography and external APIs are context until proven otherwise.

## 2. Architecture In One Breath (~2 min)

What to show:

```bash
find src/realbooks_cost_model -maxdepth 2 -type d | sort
```

Also show:

- `docs/ARCHITECTURE.md`
- `src/realbooks_cost_model/pricing/__init__.py`
- `src/realbooks_cost_model/geo/enrichment.py`
- `src/realbooks_cost_model/geo/providers/__init__.py`

What to say:

"The code is split into two lanes. `pricing/` is the canonical estimation lane. Its exported entry point is `resolve_price_for_location`, and it returns the estimate, support counts, credibility, fallback trace, warnings, and limitations. `geo/` is the location and context lane. It normalizes addresses and ZIPs, calls optional providers, and returns parcel, census, flood, and supplier context when available."

"The provider stack is adapter-based. The free default stack is Census Geocoder, Sarasota GIS, Manatee GIS, FEMA NFHL, and Overpass suppliers. Paid or keyed providers exist as env-gated adapters, but they are not required for the MVP path."

"There is no physical `cli/` directory in this repo. The actual CLI layer is `scripts/`, and the demo uses `scripts/estimate_k5_cost.py`, `scripts/enrich_location.py`, and `scripts/evaluate_grouped_validation.py`."

One message:

Pricing is load-bearing; enrichment is optional context; the boundary is explicit in code.

## 3. Live MVP (~4 min)

What to show:

```bash
python scripts/estimate_k5_cost.py \
  --input data/processed/k5_2023_historical_transactions_cleaned.csv \
  --service-category repairs_maintenance \
  --zip-code 34231 \
  --json
```

Observed output summary from dry run:

- `predicted_cost`: `104.04`
- `item_category`: `repairs_maintenance`
- `zip_code`: `34231`
- `observation_count` / `support_count`: `533`
- `credibility_score` / `credibility_weight`: `0.955`
- `credibility_label`: `high`
- `fallback_level_used`: `service_category`
- `fallback_path`: `service_zip`, `service_region`, `service_category`
- Warnings include provisional zone assignment, unseen/sparse ZIP fallback behavior, geographic grouping not improving grouped-validation error, and human review.

What to say:

"This is the MVP working path. I am giving it a real service category and a Florida ZIP. It returns a predicted cost of 104 dollars and 4 cents for `repairs_maintenance`. The important part is not just the number. It says the estimate is backed by 533 observations in this category, with a credibility score of 0.955 and a high credibility label."

"Now look at the fallback fields. It walked from `service_zip` to `service_region` to `service_category`, and it ended at the service-category level. That is why the output includes warnings about provisional zones and human review. The system is not pretending this ZIP has a validated local market price. It is saying: the category has support, the geography did not earn the estimate, and here is the exact fallback used."

"This is the behavior we want in front of stakeholders. The estimate works today, and the output tells us how much to trust it."

One message:

The MVP works today, and it exposes support, credibility, fallback level, and limitations instead of hiding them.

## 4. Live Enrichment (~3 min)

What to show:

```bash
python scripts/enrich_location.py \
  --address "1660 Ringling Blvd, Sarasota, FL 34236" \
  --json
```

Observed output summary from dry run:

- Canonical address: `1660 RINGLING BLVD, SARASOTA, FL, 34236`
- Match quality: `exact`
- Coordinates: latitude `27.334890682963`, longitude `-82.537222250615`
- County: `Sarasota`
- ZCTA: `34236`
- Census tract: `12115000102`
- Census block group: `121150001023`
- CBSA: `35840`
- Parcel ID: `2027070053`
- Zoning: `DTC`
- Nearest big-box supplier: `5.09` miles
- Suppliers within 5 miles: `4`
- Enrichment level: `partial`
- Providers used: `census_geocoder`, `sarasota_county_gis`, `overpass_suppliers`
- Warning: `fema_nfhl: no NFHL flood polygon at point`

Then show provider failure degrading to a warning:

```bash
PYTHONPATH=src python - <<'PY'
from realbooks_cost_model.geo.enrichment import enrich_location
from realbooks_cost_model.geo.providers.base import GeoProvider
from realbooks_cost_model.geo.schemas import LocationQuery, ProviderResult

class DemoDownProvider(GeoProvider):
    name = "demo_down_provider"
    def is_configured(self) -> bool:
        return True
    def enrich(self, query: LocationQuery) -> ProviderResult:
        raise RuntimeError("demo outage")

result = enrich_location(zip_code="34236", providers=[DemoDownProvider()])
print("enrichment_level:", result.enrichment_level)
print("zip_code:", result.canonical_location.zip_code)
print("warnings:", result.warnings)
PY
```

Observed output:

```text
enrichment_level: location
zip_code: 34236
warnings: ['demo_down_provider: unexpected error (demo outage); skipped']
```

What to say:

"This is the enrichment lane. The address resolves to a canonical Census location with county, ZCTA, tract, block group, and CBSA. It also attaches Sarasota parcel context and supplier proximity. FEMA did not return a flood polygon for this point, and that is recorded as a warning rather than treated as a failure."

"Now I am simulating a provider outage using the real enrichment orchestration. The provider raises an exception, and the result still comes back at ZIP/location level with a warning. That is the contract: enrichment can improve context, but it is optional. It does not have permission to break pricing, and it does not have permission to change the estimate until evaluation says the feature helps."

One message:

Enrichment is real, live, and useful, but it is never load-bearing for the MVP price.

## 5. What We Deliberately Don't Claim (~3 min)

What to show:

- `docs/DATA_SOURCES.md`
- `src/realbooks_cost_model/data/provenance.py`
- `docs/EVALUATION_PROTOCOL.md`

What to say:

"This section is not a disclaimer at the end. It is the core defensibility of the repo."

"First, no geography is currently a validated pricing zone. ZIP, county, CBSA, tract, block group, parcel, flood zone, and supplier proximity are all candidate features or context. The repo says that directly."

"Second, public guides are priors, not labels. Permit valuations, procurement awards, manual quote ranges, and public cost guides can be useful, but they are not the same thing as RealBooks transaction costs."

"Third, there is no broad free Florida residential line-item rehab-invoice database that solves this for us. The current source-of-truth doc says that plainly. The repo's answer is to keep provenance honest, start with RealBooks data, and let weaker sources earn weight only after evaluation."

"The enforcement is in code. `data/provenance.py` says only `realbooks_transaction` may carry `ground_truth_label`. It also says context sources must be `context_feature`, and non-RealBooks cost sources are capped at lower credibility. That is how the repo prevents accidental overclaiming."

One message:

The no-overclaim rules are a design feature: they make the estimates defensible.

## 6. How Something Earns Its Way In (~2 min)

What to show:

```bash
python scripts/evaluate_grouped_validation.py \
  --transactions data/processed/k5_2023_historical_transactions_cleaned.csv \
  --folds 2 \
  --random-splits 2 \
  --output-dir /tmp/realbooks_demo_eval
```

Then show:

- `/tmp/realbooks_demo_eval/grouped_validation_summary.md`
- `docs/EVALUATION_PROTOCOL.md`

Observed output summary from dry run:

- Reports written to `/tmp/realbooks_demo_eval/`
- 1,169 rows across 16 categories
- Modes: property-held-out, random 80/20, time-held-out, vendor-held-out, ZIP-held-out
- Property-held-out: category baseline MAE `$447.36`, subcategory `$427.69`, geographic `$468.56`
- Time-held-out: category baseline MAE `$507.31`, subcategory `$454.42`, geographic `$518.92`
- The summary keeps candidate geography experimental and non-canonical.

What to say:

"This is the promotion mechanism. A feature or source does not get adopted because it is intuitive. It has to beat the service-category baseline out of sample. The grouped validation is intentionally harder than a random split because it holds out whole properties, vendors, time periods, or ZIPs."

"In this dry run, subcategory usually helps more than geography. Geography is mixed and remains experimental. That is exactly the kind of result we should be willing to show: useful signal gets promoted later; null or weak signal stays fenced."

One message:

Nothing earns its way into pricing without out-of-sample lift against a conservative baseline.

## 7. Roadmap (~2 min)

What to show:

- `docs/DATA_SOURCES.md`
- `docs/CURRENT_STATE.md`
- `docs/adr/0004-job-scope-residualization.md`
- `docs/adr/0003-experimental-clustered-candidate-pricing-zones.md`

What to say:

"Everything in this beat is roadmap or next step, not a live capability."

"The next data wave is Sarasota and Manatee permit valuations, parcel/appraiser joins, and flood context through the provenance framework. Those sources still have to pass ingestion correctness and evaluation before they influence credibility."

"The structured candidate model is also next step. The repo already documents job-scope residualization, but on current K5 data it is a no-op because the numeric scope fields are not present yet. That means the correct next product/data move is better scope capture, not a more complicated model."

"Experimental clustered candidate zones exist as research, but the current result is null. They are not canonical, and no candidate zone is promoted."

One message:

The roadmap is sequenced: better provenance and scope data first, then evaluation, then promotion only if the evidence clears the bar.

## 8. Anticipated Q&A

Q: "Why not just use Zillow, HUD, or public datasets?"

A: "Those are context or benchmark priors, not RealBooks rehab invoice labels. `docs/DATA_SOURCES.md` classifies HUD as secondary benchmark/program context, and the provenance code prevents external context from becoming the target."

Q: "Isn't permit valuation a real cost?"

A: "It is cost-adjacent evidence, but it is owner- or contractor-declared and not line-item RealBooks transaction cost. The repo classifies it as `weak_cost_label`, not `ground_truth_label`, and caps non-RealBooks credibility until evaluation proves lift."

Q: "Why don't ZIP zones work yet?"

A: "Because administrative geography is not pricing validation. Current grouped validation does not show geography beating the conservative baseline strongly enough. The resolver can use fallback geography, but the output warns when the geography is provisional or sparse."

Q: "What happens with no transaction data for an item?"

A: "The resolver walks the fallback hierarchy and returns warnings. If no defensible baseline exists, it returns no estimate rather than inventing one. The current demo category `repairs_maintenance` has 533 supporting observations, which is why it resolves."

Q: "Can enrichment change the price today?"

A: "No. `docs/ARCHITECTURE.md` says enrichment attaches metadata and named warnings only. Parcel, flood, census, and supplier context are candidate features until evaluation shows they improve out-of-sample accuracy."

Q: "Are paid providers required?"

A: "No. The default enrichment stack is free/keyless providers. Regrid, ATTOM, Google, and Census Data API are env-gated optional adapters."

Q: "Are these estimates customer-facing?"

A: "No. The output itself says limitations include not a contractor quote, not a production ML model, and not customer-facing without validation."

Q: "What should Aaron, Michael, and Olga decide?"

A: "The decision is whether this is the right defensible architecture for the next research phase: RealBooks-first pricing, optional enrichment, strict provenance, and baseline-first promotion. The live repo supports that architecture today."
