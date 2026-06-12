---
name: realbooks-stakeholder-update
description: Use when writing Slack/email updates to Aaron, Michael, Olga, or other RealBooks stakeholders about project progress, blockers, next steps, or demo status.
---

# RealBooks Stakeholder Update Skill

## Purpose

Use this skill to write clear stakeholder updates about the RealBooks regional cost model.

Updates should be concise, concrete, and honest. Avoid sounding like a research paper unless the user asks for technical detail.

## Tone

Use:

- Direct.
- Human.
- Professional.
- Specific.
- Not overhyped.

Avoid:

- Excessive jargon.
- Overclaiming.
- Long paragraphs.
- Vague progress statements.

## Standard Update Structure

Use:

```text
Hi [Name] — quick update on the RealBooks regional cost model.

[What was completed.]

[What the current system can do.]

[Important limitation or finding.]

[Next step.]
```

## Preferred Phrasing

Use:

- "I moved the project from X to Y."
- "The current MVP can..."
- "The main limitation is..."
- "The next step is..."
- "The zones should remain provisional for now..."
- "The model is now more auditable because..."

Avoid:

- "I finished the AI model."
- "The model is accurate."
- "The zones are validated."
- "This is production-ready."

## Technical Terms That Are Acceptable

Use sparingly:

- MVP
- fallback logic
- support count
- credibility weighting
- service-category baseline
- sparse ZIP
- provisional zone
- validation framework
- audit trail

## Update Types

### Daily Update

Include:

- Yesterday/today completed work.
- Current finding.
- Next action.

### Weekly Update

Include:

- Major completed milestones.
- Current system capability.
- Key risk/limitation.
- Next milestone.

### Blocker Update

Include:

- What is blocked.
- Why it matters.
- What is needed.
- What can continue meanwhile.

### Demo Update

Include:

- What is demo-ready.
- What is still provisional.
- What decision or input is needed.

## Example

```text
Hi Aaron — quick update on the RealBooks regional cost model.

I moved the pricing logic into a more auditable MVP structure. The current system can evaluate ZIP-level support, fall back through broader geographies when local data is sparse, and return support counts, credibility weights, and warnings instead of just a price.

The main finding is that service-category medians are still the strongest baseline, so the geographic zones should remain provisional until they have stronger support and validation.

Next, I’m tightening the geographic validation layer so the demo clearly shows which zones are supported, weak, or still under review.
```
