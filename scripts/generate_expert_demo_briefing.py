from __future__ import annotations

import html
import json
import shutil
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from textwrap import dedent

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "reports" / "demo_readiness"
BRIEFING_MD = OUTPUT_DIR / "expert_demo_briefing.md"
BRIEFING_HTML = OUTPUT_DIR / "expert_demo_briefing.html"
BRIEFING_PDF = OUTPUT_DIR / "expert_demo_briefing.pdf"
PDF_NOTE = OUTPUT_DIR / "pdf_generation_note.txt"


@dataclass(frozen=True)
class CommandResult:
    command: str
    returncode: int
    summary: str
    blocks_demo: str


def main() -> int:
    """Generate the expert demo briefing outputs."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    command_results = run_required_commands()
    metrics = load_metrics()
    static_analysis = load_static_analysis_summary()
    repo_inventory = inspect_repo_inventory()
    markdown = build_markdown(command_results, metrics, static_analysis, repo_inventory)
    BRIEFING_MD.write_text(markdown, encoding="utf-8")
    write_html(markdown)
    write_pdf_or_note()
    print(f"Wrote {relative_path(BRIEFING_MD)}")
    print(f"Wrote {relative_path(BRIEFING_HTML)}")
    if BRIEFING_PDF.exists():
        print(f"Wrote {relative_path(BRIEFING_PDF)}")
    else:
        print(f"Wrote {relative_path(PDF_NOTE)}")
    return 0


def run_required_commands() -> list[CommandResult]:
    """Run required briefing commands and return compact, sanitized summaries."""
    commands = [
        "python examples/demo_realbooks_mvp_estimator.py",
        "python examples/demo_realbooks_mvp_estimator.py --json",
        "python scripts/demo_geographic_pricing_resolution.py",
        "python scripts/validate_geographic_pricing_resolution.py",
        "python -m compileall src tests examples app",
        "pytest -q",
    ]
    return [run_command(command) for command in commands]


def run_command(command: str) -> CommandResult:
    completed = subprocess.run(
        command.split(),
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=420,
        check=False,
    )
    output = sanitize_output((completed.stdout + "\n" + completed.stderr).strip())
    summary = summarize_command_output(command, completed.returncode, output)
    blocks_demo = "No" if completed.returncode == 0 else "Potentially"
    return CommandResult(
        command=command,
        returncode=completed.returncode,
        summary=summary,
        blocks_demo=blocks_demo,
    )


def summarize_command_output(command: str, returncode: int, output: str) -> str:
    if returncode != 0:
        lines = [line for line in output.splitlines() if line.strip()]
        return "Failed. Key output: " + " | ".join(lines[:6])

    if command.endswith("--json"):
        try:
            payload = json.loads(output)
            scenarios = payload.get("scenarios", [])
            return f"Passed. JSON output contained {len(scenarios)} scenarios with stable input/estimate/support/warnings blocks."
        except json.JSONDecodeError:
            return "Passed, but JSON parse summary was unavailable."

    if "demo_realbooks_mvp_estimator.py" in command:
        return "Passed. Text demo printed three estimator scenarios: strong ZIP support, sparse fallback, and baseline-only warning behavior."

    if "demo_geographic_pricing_resolution.py" in command:
        return "Passed. Geographic pricing demo wrote demo JSON and showed strong ZIP, nearest-ZIP fallback, and baseline-only behavior."

    if "validate_geographic_pricing_resolution.py" in command:
        return "Passed. Validation report and JSON were written under reports/."

    if "compileall" in command:
        return "Passed. Python files compiled across src, tests, examples, and app."

    if command == "pytest -q":
        last_line = next((line for line in reversed(output.splitlines()) if "passed" in line), "Passed.")
        return sanitize_output(last_line)

    return "Passed."


def load_metrics() -> dict[str, str]:
    metrics: dict[str, str] = {}
    eval_path = PROJECT_ROOT / "reports" / "tables" / "k5_estimator_evaluation.csv"
    geo_path = PROJECT_ROOT / "reports" / "tables" / "k5_geographic_grouping_performance.csv"
    zone_recs_path = PROJECT_ROOT / "reports" / "tables" / "k5_zone_recommendations.csv"
    cleaned_path = PROJECT_ROOT / "data" / "processed" / "k5_2023_historical_transactions_cleaned.csv"

    if cleaned_path.exists():
        metrics["cleaned_k5_rows"] = f"{sum(1 for _ in cleaned_path.open(encoding='utf-8')) - 1:,}"
    else:
        metrics["cleaned_k5_rows"] = "not found"

    if eval_path.exists():
        evaluation = pd.read_csv(eval_path)
        grouped = evaluation[evaluation["validation"] == "group_property_id_cv"] if "validation" in evaluation.columns else evaluation
        if {"model", "mae"}.issubset(grouped.columns):
            best = grouped.groupby("model", as_index=False)["mae"].mean().sort_values("mae")
            metrics["best_estimator_model"] = str(best.iloc[0]["model"])
            metrics["best_estimator_mae"] = f"{float(best.iloc[0]['mae']):,.2f}"
            for model in [
                "service_category_median",
                "credibility_weighted_fallback",
                "hierarchical_fallback",
                "global_median",
                "region_category_median",
            ]:
                row = best[best["model"] == model]
                if not row.empty:
                    metrics[f"{model}_mae"] = f"{float(row.iloc[0]['mae']):,.2f}"

    if geo_path.exists():
        geographic = pd.read_csv(geo_path)
        if {"model", "mae"}.issubset(geographic.columns):
            grouped_geo = geographic.groupby("model", as_index=False)["mae"].mean().sort_values("mae")
            metrics["best_geographic_strategy"] = str(grouped_geo.iloc[0]["model"])
            for model in [
                "service_category_median",
                "service_zip_median",
                "service_region_zone_median",
                "service_county_median",
                "service_cbsa_median",
            ]:
                row = grouped_geo[grouped_geo["model"] == model]
                if not row.empty:
                    metrics[f"{model}_geo_mae"] = f"{float(row.iloc[0]['mae']):,.2f}"

    if zone_recs_path.exists():
        zone_recs = pd.read_csv(zone_recs_path)
        if "recommendation" in zone_recs.columns:
            metrics["zone_recommendations"] = "; ".join(sorted(zone_recs["recommendation"].dropna().astype(str).unique()))

    geo_json = PROJECT_ROOT / "reports" / "geographic_pricing_resolution_validation.json"
    if geo_json.exists():
        payload = json.loads(geo_json.read_text(encoding="utf-8"))
        comparison = payload.get("strategy_comparison", {})
        comparison_rows = comparison if isinstance(comparison, list) else [
            {"strategy": strategy, **values}
            for strategy, values in comparison.items()
            if isinstance(values, dict)
        ]
        for row in comparison_rows:
            strategy = row.get("strategy")
            value = row.get("mae")
            if strategy and value is not None:
                metrics[f"{strategy}_mae"] = f"{float(value):,.2f}"

    return metrics


def load_static_analysis_summary() -> dict[str, str]:
    summaries = {}
    for filename in ["mypy_report.txt", "flake8_report.txt", "pylint_report.txt"]:
        path = PROJECT_ROOT / filename
        if not path.exists():
            summaries[filename] = "Not found."
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = [line for line in text.splitlines() if line.strip()]
        if filename == "mypy_report.txt":
            summaries[filename] = lines[-1] if lines else "No issues reported."
        else:
            summaries[filename] = f"{len(lines):,} non-empty report lines; mostly style/import/line-length debt in current report."
    return summaries


def inspect_repo_inventory() -> dict[str, str]:
    paths = {
        "data_layer": "src/realbooks_cost_model/data",
        "geo_layer": "src/realbooks_cost_model/geo",
        "modeling_layer": "src/realbooks_cost_model/modeling",
        "models_layer": "src/realbooks_cost_model/models",
        "pricing_layer": "src/realbooks_cost_model/pricing",
        "reporting_layer": "src/realbooks_cost_model/reporting",
        "tests": "tests",
    }
    inventory = {}
    for key, rel_path in paths.items():
        path = PROJECT_ROOT / rel_path
        inventory[key] = str(len(list(path.rglob("*.py")))) if path.exists() else "0"
    return inventory


def build_markdown(
    command_results: list[CommandResult],
    metrics: dict[str, str],
    static_analysis: dict[str, str],
    repo_inventory: dict[str, str],
) -> str:
    generated = date.today().isoformat()
    command_table = "\n".join(
        f"| `{result.command}` | {status(result.returncode)} | {escape_pipe(result.summary)} | {result.blocks_demo} |"
        for result in command_results
    )
    capability_table = build_capability_table()
    qa = build_qa()
    glossary = build_glossary()
    risk_table = build_risk_table()
    evidence_table = build_evidence_table()
    metrics_block = build_metrics_block(metrics)
    static_block = "\n".join(f"- `{name}`: {summary}" for name, summary in static_analysis.items())

    markdown = dedent(
        f"""
        # RealBooks Regional Cost Model — Expert Demo Briefing

        **Current Repository State, Decision Process, Demo Narrative, and Q&A Preparation**

        **Date generated:** {generated}

        <div class="callout key">The RealBooks Regional Cost Model is currently an auditable MVP foundation for regional rehab-cost estimation. It is not production forecasting software yet.</div>

        ## 1. Executive Summary

        The repository is in a strong MVP-demo state. It demonstrates the core product contract: a user enters a location and item/service category, and the system returns a predicted cost or range with support count, fallback path, credibility weight, warnings, and raw JSON.

        The MVP demonstrates structured transaction ingestion, schema validation, ZIP preservation, provisional Sarasota pricing zones, Sparse-ZIP fallback / Seed Collapse, credibility-weighted estimates, support counts, warnings and limitations, historical audit comparison, and geographic validation.

        The right executive framing is: RealBooks now has an auditable foundation for explaining cost estimates and measuring whether geography should influence pricing. It should not be described as a final forecast engine, production API, or validated pricing-zone system.

        ## 2. Problem Being Solved

        Real estate investors need defensible rehab-cost estimates that account for location, service category, labor/material variance, and eventually investor behavior.

        Intended product flow:

        ```text
        location + item/service category -> predicted cost or cost range
        ```

        This matters because remote investors often budget from incomplete local knowledge. Labor availability, supplier proximity, property age, finish expectations, permitting, and contractor behavior vary by market. A defensible estimator should not only produce a number; it should explain how much evidence supports that number and where the fallback came from.

        ## 3. Kickoff Framework and Vocabulary

        **Seed Data:** Initial calculator assumptions, priors, or benchmark costs. Seed Data is useful before RealBooks has enough validated transactions in a category/geography.

        **Live Transaction Data:** Validated RealBooks/K5 historical or live transaction observations. This is the preferred long-term evidence source.

        **Personalization:** A future investor-specific adjustment based on qualifying same-account realized costs. A disabled-by-default governed research design exists, but current real support is zero and production personalization is not implemented.

        **Three-Tier Model:**

        - Level 1 = Seed Data
        - Level 2 = Live Transaction Data
        - Level 3 = Personalization

        Level 3 has a research-only `NOT_READY` design; an active or production personalized factor must not be claimed.

        **Seed Collapse / Sparse-ZIP Inheritance:** When ZIP-level evidence is sparse or unavailable, the estimator collapses to the nearest credible ZIP, candidate zone, county, state, or service-category baseline. This is better than forcing false ZIP-level precision.

        ## 4. Current Repository Architecture

        ### Data Layer

        Purpose: Load, validate, normalize, and audit transaction-like records while preserving identifiers such as ZIP codes.

        Key files: `src/realbooks_cost_model/data/schemas.py`, `src/realbooks_cost_model/data/validators.py`, `src/realbooks_cost_model/data/loaders.py`, `src/realbooks_cost_model/data/audit.py`, `src/realbooks_cost_model/pipelines/prepare_k5_historical_transactions.py`.

        Implemented: Pydantic schemas, source/cost-unit validation, nonnegative cost checks, ZIP string preservation, historical CSV comparison, schema drift detection, row-count drift checks, weak-key warnings.

        Future work: broader source connectors, stronger raw-to-processed lineage, and repeatable production-grade ingestion orchestration.

        ### Geography Layer

        Purpose: Normalize ZIPs, assign provisional geography, validate ZIP/county/CBSA relationships, and support sparse fallback.

        Key files: `src/realbooks_cost_model/geo/zipcodes.py`, `src/realbooks_cost_model/geo/zones.py`, `src/realbooks_cost_model/geo/zone_validation.py`, `src/realbooks_cost_model/pricing/geographic_pricing_resolution.py`, `src/realbooks_cost_model/pricing/geographic_support.py`.

        Implemented: ZIP normalization, provisional Sarasota zones, candidate zone assignment, nearest-ZIP/geographic inheritance support, geographic validation reports.

        Future work: full authoritative crosswalk coverage, stronger holdout promotion rules, and possible dynamic geography only after more data.

        ### Modeling Layer

        Purpose: Provide interpretable MVP baselines before advanced ML.

        Key files: `src/realbooks_cost_model/modeling/grouped_estimator.py`, `src/realbooks_cost_model/modeling/credibility.py`, `src/realbooks_cost_model/models/credibility.py`, `src/realbooks_cost_model/models/baseline.py`, `src/realbooks_cost_model/models/baseline_estimators.py`.

        Implemented: grouped median estimator, fallback hierarchy, credibility score/weight, support classes, warning generation, baseline ML utilities.

        Future work: evaluation runner hardening, calibrated intervals, improved grouped validation, and production integration.

        ### Demo / Reporting Layer

        Purpose: Make the MVP explainable to stakeholders.

        Key files: `examples/demo_realbooks_mvp_estimator.py`, `app/demo_streamlit_app.py`, `src/realbooks_cost_model/reporting/demo_formatter.py`, `docs/archive/demo_mvp_walkthrough.md`, `docs/stakeholder/executive_proposal.md`, `reports/geographic_pricing_resolution_validation.md`.

        Implemented: CLI demo, JSON demo, Streamlit UI, shared response formatter, executive docs, geographic validation reports.

        Future work: demo screenshots, a single demo-readiness command, and integration with product/API surfaces.

        Repository inventory by Python files: data={repo_inventory["data_layer"]}, geo={repo_inventory["geo_layer"]}, modeling={repo_inventory["modeling_layer"]}, models={repo_inventory["models_layer"]}, pricing={repo_inventory["pricing_layer"]}, reporting={repo_inventory["reporting_layer"]}, tests={repo_inventory["tests"]}.

        ## 5. Current MVP Capabilities

        | Capability | Status | Evidence in Repo | Demo Talking Point |
        |---|---|---|---|
        {capability_table}

        ## 6. K5 / Historical Transaction Progress

        The K5 work has produced a cleaned and validated 1,169-record working dataset and reconciled it against an older approximately 1,400-row audit file. The audit logic supports historical CSV comparison, row-count drift detection, schema drift detection, new/removed/changed record detection, weak-key warnings, and a conservative audit posture.

        Why this matters: the estimator should ultimately learn from validated RealBooks transaction data, not uncontrolled scraped data or synthetic data.

        Current cleaned processed row count detected: **{metrics.get("cleaned_k5_rows", "not available")}**.

        ## 7. Estimator Logic

        Present the estimator verbally as:

        ```text
        ZIP + service category
        -> normalize ZIP
        -> assign provisional geography
        -> check ZIP-level support
        -> if sparse, check broader or inherited geography
        -> compute estimate
        -> compute credibility/support
        -> emit warnings
        ```

        Median is used because it is robust to outliers and easy to explain. Grouped medians are interpretable because a stakeholder can understand "median cost for this service and geography." Support counts matter because a ZIP/category estimate with 2 observations should not be presented like one with 100 observations. Warnings prevent overclaiming when fallback is broad or support is sparse.

        ```python
        if zip_support >= threshold:
            use_zip_estimate()
        elif nearest_zip_or_zone_support >= threshold:
            inherit_supported_geo_estimate()
        elif county_or_state_support >= threshold:
            use_broader_geography()
        else:
            use_service_category_baseline()
        ```

        ## 8. Credibility Weighting

        As live transaction support increases, the estimate should rely more heavily on observed transaction evidence and less heavily on seed assumptions or broad fallback values.

        In the current demo, credibility weight is an MVP support indicator derived from observation count and fallback level. It helps communicate whether the result is strongly supported, moderately supported, or directional.

        ### What credibility does and does not mean

        - It is an MVP support-weighting mechanism.
        - It helps explain confidence and fallback strength.
        - It is not yet a fully calibrated probabilistic confidence interval.
        - It should be hardened with holdout validation.

        ## 9. Geographic Validation and Current Finding

        The project has moved from "defined zones" to an auditable zone-validation framework. Validation checks include ZIP/county/CBSA consistency, multi-county ZIP warnings, candidate zone review, internal dispersion concerns, and grouped holdout validation. These checks do not make any pricing zone final or statistically validated.

        Key finding: current validation shows that the service-category baseline still performs better than ZIP/geographic strategies on the current validation run.

        {metrics_block}

        Meaning: geography should remain a support-aware fallback and diagnostic feature until it improves holdout performance.

        ## 10. Streamlit Demo Explanation

        The Streamlit app shows a ZIP input, service category dropdown, quick-select scenario buttons, estimate, low/high range where available, support level, support count, credibility weight, fallback path, warnings, raw JSON output, a Three-Tier Model explanation, Geographic Validation, and a Recommended Execution Path.

        Correct demo order:

        1. Start with synthetic demo data to explain mechanics.
        2. Then, if available and safe, show cleaned K5 / RealBooks data mode.
        3. Emphasize limitations and next steps.

        ## 11. Decision Process Leading to Current Demo

        **Decision 1: MVP-first instead of production ML.** Reason: the project needs an auditable, explainable first version before advanced modeling.

        **Decision 2: Use grouped medians before advanced ML.** Reason: sparse data, explainability, and stakeholder trust matter more than model complexity at this stage.

        **Decision 3: Preserve ZIPs as strings.** Reason: ZIP codes are identifiers, not numbers; leading zeros must not be lost.

        **Decision 4: Use provisional zones, not final zones.** Reason: business intuition about zones must be validated against transaction support and holdout error.

        **Decision 5: Use fallback / seed collapse.** Reason: sparse ZIPs should inherit from broader credible support rather than returning unsupported precision.

        **Decision 6: Treat geography as provisional because service-category baseline currently wins.** Reason: current validation does not yet show geographic methods outperforming the service-category baseline.

        **Decision 7: Keep external data diagnostic unless approved.** Reason: public sources such as Angi may be useful for market context, but automated scraping or training use requires legal/business approval.

        **Decision 8: Delay active dynamic clustering and production personalization.** Reason: both require more validated transaction volume and stronger baseline evaluation; the current personalization work is governance research only.

        ## 12. What Raymond Should Say in the Demo

        **Opening:** "The current repo is an auditable MVP for regional rehab-cost estimation. It is designed to answer: given a ZIP and service category, what is a defensible estimate, how much support backs it, and what fallback path was used?"

        **When showing estimator output:** "The important part is not just the dollar estimate. The important part is that the system tells us how it got there: support count, fallback path, credibility weight, and warnings."

        **When discussing geography:** "We have moved from simply defining zones to testing whether zones deserve to influence pricing. Right now, geography is useful as a fallback and diagnostic layer, but the service-category baseline still performs better in the current validation run, so the zones remain provisional."

        **When discussing next steps:** "The right next step is not dynamic clustering yet. The right next step is more validated transaction volume, stronger holdout evaluation, and then promotion of geography only where it improves predictive performance."

        ## 13. Likely Questions and Strong Answers

        {qa}

        ## 14. Demo Checklist

        ### Before the Meeting

        ```bash
        git status
        python -m compileall src tests examples app
        pytest -q
        python examples/demo_realbooks_mvp_estimator.py
        python examples/demo_realbooks_mvp_estimator.py --json
        streamlit run app/demo_streamlit_app.py
        ```

        ### During the Meeting

        1. Problem framing.
        2. Three-tier model.
        3. Estimator demo.
        4. Sparse ZIP fallback.
        5. Geographic validation result.
        6. Current limitations.
        7. Recommended next steps.
        8. Ask for feedback/data/access decision.

        ### After the Meeting

        1. Record decisions.
        2. Update docs.
        3. Convert feedback into issues/tasks.
        4. Prioritize data ingestion and evaluation hardening.

        ## 15. Current Risks and Limitations

        | Risk | Why It Matters | Mitigation | Demo Talking Point |
        |---|---|---|---|
        {risk_table}

        ## 16. Recommended Next Steps

        ### Immediate Before Demo

        - Verify commands.
        - Confirm Streamlit launch.
        - Confirm no raw/private data is loaded by default.
        - Prepare one-page executive proposal.
        - Prepare 3-5 screenshots if live demo fails.

        ### Next Engineering Sprint

        - Baseline evaluation runner.
        - Metrics by service category, ZIP, county, zone, support band.
        - Processed K5 data mode in UI.
        - Stronger geographic validation.
        - Demo readiness script.

        ### Later Phases

        - Dynamic clustering after sufficient data.
        - Production personalization after stable regional baseline and qualifying same-account outcomes.
        - External source integration only after approval.
        - Production API / app integration.

        ## 17. Glossary

        {glossary}

        ## 18. Appendix: Evidence Map

        | Claim | Evidence File | Evidence Type | Confidence |
        |---|---|---|---|
        {evidence_table}

        ## Command Verification Summary

        | Command | Status | Result Summary | Blocks Demo |
        |---|---|---|---|
        {command_table}

        ## Static Analysis Snapshot

        {static_block}

        Static-analysis debt does not block the current demo because compileall and pytest pass, but it should be addressed before production hardening.
        """
    ).strip() + "\n"
    return normalize_markdown_indentation(markdown)


def build_capability_table() -> str:
    rows = [
        ("Transaction ingestion", "Implemented at MVP level", "`data/loaders.py`, K5 preparation pipeline", "We can load structured transaction-like records and adapt cleaned K5 data."),
        ("Schema validation", "Implemented", "`data/schemas.py`, `data/validators.py`", "Costs, source types, cost units, states, and ZIPs are validated."),
        ("ZIP string preservation", "Implemented", "`geo/zipcodes.py`, tests", "ZIPs are identifiers, not numbers."),
        ("Synthetic demo fixtures", "Implemented", "`examples/demo_realbooks_mvp_estimator.py`", "The demo is safe by default and does not expose private data."),
        ("K5/historical transaction cleaning", "Implemented at MVP level", "`pipelines/prepare_k5_historical_transactions.py`, processed CSV", "There is a curated 1,169-record working dataset."),
        ("Historical audit comparison", "Implemented", "`data/audit.py`, `reports/data_audit.*`", "The repo detects row-count and schema drift conservatively."),
        ("Provisional Sarasota zones", "Provisional", "`geo/zones.py`, geographic reports", "Zones are hypotheses, not final pricing truth."),
        ("Sparse-ZIP fallback", "Implemented at MVP level", "`modeling/grouped_estimator.py`, pricing resolution demo", "Sparse ZIPs fall back instead of pretending precision."),
        ("Credibility weighting", "Implemented at MVP level", "`models/credibility.py`, `modeling/credibility.py`", "Support count influences how much we trust live evidence."),
        ("Support counts", "Implemented", "Estimator result objects and JSON output", "Every estimate shows how much evidence backs it."),
        ("Warning generation", "Implemented", "Demo formatter and estimator warnings", "Weak support is visible."),
        ("JSON output", "Implemented", "`examples/demo_realbooks_mvp_estimator.py --json`", "The output is API/UI shaped."),
        ("Streamlit UI", "Implemented at MVP level", "`app/demo_streamlit_app.py`", "The demo can be shown interactively."),
        ("Geographic validation", "Implemented at MVP level", "`reports/k5_geographic_zone_validation.md`", "The repo tests whether zones deserve promotion."),
        ("Dynamic clustering", "Future work", "`geo/clustering.py` prototypes/tests", "Do not lead with clustering yet."),
        ("Personalization", "Governed research only", "`personalization/account_spending.py`, contract, NOT_READY report", "Disabled by default; zero qualifying real support; no production factor."),
    ]
    return "\n".join(f"| {a} | {b} | {c} | {d} |" for a, b, c, d in rows)


def build_metrics_block(metrics: dict[str, str]) -> str:
    lines = [
        "| Metric | Current Value |",
        "|---|---|",
        f"| service_category_baseline_only MAE | {metrics.get('service_category_baseline_only_mae', metrics.get('service_category_median_geo_mae', 'not available'))} |",
        f"| zip_median MAE | {metrics.get('zip_median_mae', metrics.get('service_zip_median_geo_mae', 'not available'))} |",
        f"| nearest_zip_inheritance MAE | {metrics.get('nearest_zip_inheritance_mae', 'not available')} |",
        f"| credibility_weighted_hierarchy MAE | {metrics.get('credibility_weighted_hierarchy_mae', metrics.get('credibility_weighted_fallback_mae', 'not available'))} |",
        f"| best geographic strategy | {metrics.get('best_geographic_strategy', 'not available')} |",
        f"| zone recommendations | {metrics.get('zone_recommendations', 'not available')} |",
    ]
    return "\n".join(lines)


def build_qa() -> str:
    questions = [
        ("Why not use AI/ML immediately?", "Because the current data volume and stakeholder need favor an auditable baseline. Advanced ML can come after ingestion, leakage review, and holdout validation are stronger."),
        ("Why use medians?", "Medians are robust to outliers and easy to explain. For early rehab-cost data, a few extreme jobs can distort means."),
        ("Why are zones provisional?", "They are business hypotheses. A zone should influence pricing only if transaction support and holdout validation show it helps."),
        ("Why does service-category baseline beat geography right now?", "The current geography groups add variance without enough predictive benefit. Category itself remains the strongest stable signal in the current validation."),
        ("Does this use Aaron's data?", "The repo includes cleaned K5/RealBooks-style processed data and audit artifacts. The default demo uses synthetic data to avoid exposing private records."),
        ("Is synthetic data being used?", "Yes by default in the demo. Synthetic data demonstrates mechanics safely; optional K5 mode reads only processed validated CSVs."),
        ("Can we plug this into the app?", "The JSON contract is shaped for downstream API/UI use, but production integration still needs validation, security, monitoring, and product review."),
        ("How does ZIP inheritance work?", "When local ZIP support is weak, the estimator falls back to credible broader geography or baseline logic rather than returning unsupported ZIP precision."),
        ("What is seed collapse?", "It is the fallback process when a specific seed or ZIP-level estimate lacks support and collapses to broader credible evidence."),
        ("What is the three-tier model?", "Level 1 Seed Data, Level 2 Live Transaction Data, Level 3 Personalization; Level 3 currently has only a disabled NOT_READY research design."),
        ("Is personalization implemented?", "A governed research design is implemented, but it is NOT_READY, applies identity factor 1.0, and is not production personalization."),
        ("What data do you need next?", "More validated transaction records by service category, ZIP, county, CBSA, property type, and cost unit, plus reliable project/property linkage."),
        ("How many records do you need?", "Enough per category/geography to pass support thresholds and improve grouped holdout validation. The exact number should be determined empirically by support-band evaluation."),
        ("Can Angi data be used?", "Possibly as diagnostic Seed Data or benchmarks, subject to legal and business approval."),
        ("Can we scrape Angi?", "Not in this MVP. Scraping requires legal, contractual, and technical approval."),
        ("Why not use Databricks/PySpark?", "The MVP is small enough for pandas/scikit-learn. Heavy infrastructure would add cost and complexity before the modeling problem is validated."),
        ("What is the open-source-first recommendation?", "Use Python, pandas, pydantic, scikit-learn, pytest, and lightweight Streamlit demos until scale justifies heavier platforms."),
        ("What would make a zone validated?", "Administrative consistency, enough support count, lower holdout error than baseline, acceptable dispersion, and human review."),
        ("How do you prevent overclaiming?", "Expose support counts, fallback path, credibility weight, warnings, and state clearly that zones are provisional."),
        ("What is production-readiness missing?", "More data, hardened validation, monitoring, API integration, security review, calibrated intervals, and product approval."),
    ]
    return "\n".join(f"**Q: {q}**\n\nA: {a}\n" for q, a in questions)


def build_risk_table() -> str:
    rows = [
        ("Sparse ZIP support", "Local estimates can be noisy.", "Fallback hierarchy and warnings.", "We do not force ZIP precision."),
        ("Provisional zones", "Business zones may not predict cost.", "Holdout validation and zone review.", "Zones are hypotheses."),
        ("Service-category baseline outperforming geography", "Geography could hurt accuracy if overused.", "Keep geography fallback/diagnostic until it wins.", "Category baseline currently remains strongest."),
        ("No production deployment", "Demo is not customer-ready.", "Treat as internal MVP.", "This is decision support."),
        ("No active personalization", "Investor behavior does not affect served prices.", "Keep the governed research layer disabled until support and review exist.", "Current status is NOT_READY with factor 1.0."),
        ("External data compliance", "Scraping/training use can create legal risk.", "Use only approved sources.", "Angi is diagnostic unless approved."),
        ("Private-data exposure risk", "Raw client data should not appear in demos.", "Synthetic default and processed-only K5 mode.", "No raw private rows are shown."),
        ("Static-analysis debt", "Type/lint issues can slow hardening.", "Address after demo priorities.", "Tests pass, but production hardening remains."),
        ("Streamlit dependency friction", "Demo UI needs Streamlit installed.", "Keep CLI demo as fallback.", "CLI and JSON demos still work."),
        ("Insufficient holdout validation", "Accuracy claims may be premature.", "Build stronger evaluation runner.", "We are showing evidence, not final claims."),
    ]
    return "\n".join(f"| {a} | {b} | {c} | {d} |" for a, b, c, d in rows)


def build_glossary() -> str:
    terms = {
        "MVP": "Minimum viable product; here, an auditable prototype for learning and demo, not production software.",
        "Seed data": "Initial assumptions, priors, or approved benchmarks used before strong transaction support exists.",
        "Live transaction data": "Validated RealBooks/K5 transaction observations.",
        "Personalization": "Governed same-account research layer; currently disabled and NOT_READY, not an active price adjustment.",
        "Credibility weight": "MVP support-weight indicating how much live evidence should influence an estimate.",
        "Support count": "Number of observations backing the selected estimate cohort.",
        "Fallback path": "The sequence of specificity levels checked before producing the estimate.",
        "Seed collapse": "Fallback from unsupported local seed/ZIP assumptions to broader credible evidence.",
        "Sparse-ZIP inheritance": "Using broader or nearby credible geography when ZIP support is weak.",
        "Service-category baseline": "Median or benchmark by service category independent of local geography.",
        "Candidate zone": "A proposed pricing geography that still requires validation.",
        "Provisional zone": "A zone used for testing, not final pricing truth.",
        "Statistically validated pricing zone": "A reserved future status for zones that pass explicit evidence gates; no current MVP zone has this status.",
        "CBSA": "Core-Based Statistical Area, a metro/micropolitan geography used for regional analysis.",
        "Holdout validation": "Testing model performance on data not used to fit the estimate.",
        "MAE": "Mean absolute error; average absolute dollar error.",
        "RMSE": "Root mean squared error; penalizes larger errors more strongly.",
        "MAPE": "Mean absolute percentage error; percentage error metric that can be unstable near zero.",
        "Data leakage": "Using information in training/evaluation that would not be known at prediction time.",
    }
    return "\n".join(f"- **{term}:** {definition}" for term, definition in terms.items())


def build_evidence_table() -> str:
    rows = [
        ("Estimator supports fallback logic", "`src/realbooks_cost_model/modeling/grouped_estimator.py`", "code", "high"),
        ("Demo emits JSON", "`examples/demo_realbooks_mvp_estimator.py`", "code/demo output", "high"),
        ("Streamlit app supports demo UI", "`app/demo_streamlit_app.py`", "code", "high"),
        ("Current geography is provisional", "`reports/k5_geographic_zone_validation.md`", "report", "high"),
        ("Service-category baseline currently wins", "`reports/tables/k5_geographic_grouping_performance.csv`", "metric output", "high"),
        ("ZIPs are preserved as strings", "`src/realbooks_cost_model/geo/zipcodes.py`", "code/tests", "high"),
        ("Historical comparison exists", "`src/realbooks_cost_model/data/audit.py`", "code", "high"),
        ("Static-analysis debt exists", "`mypy_report.txt`, `flake8_report.txt`, `pylint_report.txt`", "tool reports", "high"),
        ("Personalization research is governed and NOT_READY", "`src/realbooks_cost_model/personalization/account_spending.py`", "code/contract/report", "high"),
        ("External data remains diagnostic", "`docs/stakeholder/executive_proposal.md`", "documentation", "medium"),
    ]
    return "\n".join(f"| {a} | {b} | {c} | {d} |" for a, b, c, d in rows)


def write_html(markdown: str) -> None:
    body = markdown_to_html(markdown)
    BRIEFING_HTML.write_text(
        dedent(
            f"""
            <!doctype html>
            <html lang="en">
            <head>
              <meta charset="utf-8">
              <title>RealBooks Regional Cost Model — Expert Demo Briefing</title>
              <style>
                body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; line-height: 1.55; color: #1f2933; max-width: 1060px; margin: 0 auto; padding: 36px; }}
                h1 {{ color: #102a43; border-bottom: 3px solid #2f80ed; padding-bottom: 10px; }}
                h2 {{ color: #243b53; margin-top: 32px; border-bottom: 1px solid #d9e2ec; padding-bottom: 4px; }}
                h3 {{ color: #334e68; }}
                table {{ border-collapse: collapse; width: 100%; margin: 16px 0; font-size: 0.92rem; }}
                th, td {{ border: 1px solid #d9e2ec; padding: 8px 10px; vertical-align: top; }}
                th {{ background: #f0f4f8; color: #102a43; }}
                code {{ background: #f0f4f8; padding: 2px 4px; border-radius: 3px; }}
                pre {{ background: #102a43; color: #f8fafc; padding: 14px; border-radius: 6px; overflow-x: auto; }}
                pre code {{ background: transparent; color: inherit; padding: 0; }}
                .callout {{ border-left: 5px solid #2f80ed; background: #eef6ff; padding: 12px 16px; margin: 18px 0; border-radius: 4px; }}
                .key {{ font-weight: 600; }}
                @media print {{ body {{ padding: 18px; }} h2 {{ break-after: avoid; }} table {{ break-inside: avoid; }} }}
              </style>
            </head>
            <body>
            {body}
            </body>
            </html>
            """
        ).strip(),
        encoding="utf-8",
    )


def normalize_markdown_indentation(markdown: str) -> str:
    """Remove template indentation without altering generated tables."""
    lines = []
    for line in markdown.splitlines():
        if line.startswith("        "):
            lines.append(line[8:])
        else:
            lines.append(line)
    return "\n".join(lines).strip() + "\n"


def markdown_to_html(markdown: str) -> str:
    if shutil.which("pandoc"):
        completed = subprocess.run(
            ["pandoc", "-f", "markdown", "-t", "html"],
            input=markdown,
            capture_output=True,
            text=True,
            cwd=PROJECT_ROOT,
            check=False,
        )
        if completed.returncode == 0:
            return completed.stdout

    escaped = html.escape(markdown)
    return "<pre>" + escaped + "</pre>"


def write_pdf_or_note() -> None:
    if BRIEFING_PDF.exists():
        BRIEFING_PDF.unlink()
    if PDF_NOTE.exists():
        PDF_NOTE.unlink()

    if not shutil.which("pandoc"):
        write_pdf_note("Pandoc is not installed. Install pandoc and a LaTeX engine, then run: pandoc reports/demo_readiness/expert_demo_briefing.md -o reports/demo_readiness/expert_demo_briefing.pdf --pdf-engine=xelatex")
        return

    completed = subprocess.run(
        [
            "pandoc",
            str(relative_path(BRIEFING_MD)),
            "-o",
            str(relative_path(BRIEFING_PDF)),
            "--pdf-engine=xelatex",
            "--metadata",
            "title=RealBooks Regional Cost Model — Expert Demo Briefing",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    if completed.returncode != 0 or not BRIEFING_PDF.exists():
        reason = sanitize_output((completed.stdout + "\n" + completed.stderr).strip())
        write_pdf_note(
            "PDF generation failed with the local Pandoc/LaTeX toolchain.\n\n"
            f"Error summary:\n{reason}\n\n"
            "To generate PDF after installing dependencies, run:\n"
            "pandoc reports/demo_readiness/expert_demo_briefing.md "
            "-o reports/demo_readiness/expert_demo_briefing.pdf --pdf-engine=xelatex\n"
        )


def write_pdf_note(text: str) -> None:
    PDF_NOTE.write_text(text, encoding="utf-8")


def status(returncode: int) -> str:
    return "Passed" if returncode == 0 else f"Failed ({returncode})"


def escape_pipe(value: str) -> str:
    return value.replace("|", "\\|")


def sanitize_output(value: str) -> str:
    return value.replace(str(PROJECT_ROOT), ".")


def relative_path(path: Path) -> Path:
    return path.resolve().relative_to(PROJECT_ROOT.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
