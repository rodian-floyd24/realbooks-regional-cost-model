---
name: realbooks-demo-readiness
description: Use when preparing RealBooks demo material, stakeholder explanations, PDF/HTML summaries, project-status narratives, or talking points for Aaron, Michael, or the RealBooks team.
---

# RealBooks Demo Readiness Skill

## Purpose

Use this skill to prepare demo-ready explanations of the RealBooks regional cost model.

The demo should be honest, technical enough to be credible, and careful not to overclaim.

## Core Demo Narrative

The project has moved from raw historical transaction data toward an auditable MVP.

The MVP can:

- Ingest structured transaction data.
- Validate schema and costs.
- Preserve ZIP fields.
- Analyze sparsity.
- Estimate service-category baselines.
- Use geographic support when credible.
- Fall back when local data is sparse.
- Apply credibility weighting.
- Return warnings and confidence labels.
- Keep provider geography diagnostic only.
- Produce audit/report artifacts.

## What Not to Say

Do not say:

- "The zones are fully validated."
- "This predicts exact renovation cost."
- "The model is production-ready."
- "The AI learned market prices."
- "Geography is the strongest signal" unless evaluation supports it.

## What to Say Instead

Say:

- "This is an auditable MVP."
- "The current model uses credibility-weighted fallback logic."
- "The system avoids overclaiming when local support is sparse."
- "The current evidence suggests service-category baseline remains strong."
- "Geographic zones are provisional until support and error tests justify them."
- "Provider/listing geography is included only as a diagnostic signal."

## Demo Structure

Use this order:

1. Business problem.
2. Data available.
3. Data quality/audit work.
4. Baseline modeling.
5. Geographic support problem.
6. Fallback hierarchy.
7. Credibility weighting.
8. Example estimate.
9. Warnings and auditability.
10. Current limitations.
11. Next steps.

## Likely Stakeholder Questions

Prepare answers for:

- How much data do we need?
- Can we trust ZIP-level estimates?
- Why not use ML immediately?
- What happens when a ZIP is sparse?
- Are the zones real or provisional?
- Can provider geography affect prices?
- Can we use Angie’s List data?
- What is needed for production?
- What is the next milestone?

## Demo Readiness Checklist

Before demo, verify:

- All demo scripts run.
- No private data appears on screen.
- Outputs use synthetic or approved examples.
- Fallback traces are readable.
- Warnings are shown.
- The limitation language is explicit.
- Tests pass.
- README or docs explain the current state.

## Output Format

When asked for demo prep, return:

1. Demo summary.
2. Technical talking points.
3. Business value.
4. Limitations.
5. Next steps.
6. Likely Q&A.
