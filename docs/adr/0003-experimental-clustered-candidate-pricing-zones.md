# ADR 0003: Experimental Cluster-Built Candidate Pricing Zones

- **Status:** Accepted
- **Decision date:** 2026-07-11
- **Implementation:** implemented
- **Promotion:** not promoted
- **Evidence:** the opt-in execution path is landed, but the latest evaluation is a null result and no constructed zone cleared the existing promotion bar.

## Context

The latest out-of-sample validation keeps the service-category median baseline as
the strongest conservative method. Raw geographic fallback was slightly worse
than the baseline, credibility-weighted geography was roughly flat, and the
administrative `zone` tier was the weakest geographic performer. No segment met
all statistical promotion criteria, so no pricing zone is promotable.

That result is consistent with the modeling risk already documented in the repo:
postal and administrative boundaries can help with fallback and diagnostics, but
they are not automatically cost-homogeneous markets. In the larger categories,
especially `contractor_labor` and `repairs_maintenance`, within-cell variance is
heavily driven by job scope. Treating ZIP, county, CBSA, state, or current
provisional zones as canonical pricing truth would overclaim the evidence.

The assignment roadmap is still ZIP-first, then dynamic clustering once data
supports it. This ADR adds an opt-in experiment for that second step without
changing the default resolver path.

## Decision

Add `realbooks_cost_model.geo.experimental_candidate_zones` as an additive,
experimental module. It does not alter the resolver, app, demos, or static
zone mappings.

The module implements two approaches:

1. Cost-behavior clustering: descriptive ZIP-category clusters using median
   observed cost, dispersion, and support. These clusters are diagnostic only and
   cannot be promoted.
2. Residual clustering: the primary experiment. It computes
   `actual - training service-category median`, optionally regresses out numeric
   job-scope proxies when present, and clusters ZIP-category cells on adjusted
   residual behavior. Geographic coordinates may be secondary features, but are
   never the sole basis for a cluster.

Only high-support categories are eligible by default:
`repairs_maintenance`, `landscaping`, `utilities`, and `contractor_labor`.
All other categories route to the service-category baseline in evaluation.

Sparse clusters are merged toward residual-homogeneous neighbors when possible.
If an adjacency map is supplied, adjacency is honored first; otherwise sparse
clusters merge by residual closeness and the limitation is reported. Remaining
low-support clusters are flagged, not treated as validated zones.

## Evidence Bar

The existing promotion bar is unchanged. A segment can receive only
`meets_statistical_criteria_pending_review` when all of the following hold:

- at least 25 held-out observations;
- average training support at least 25;
- at least 5% MAE improvement versus the service-category baseline;
- improvement in at least 70% of splits where the segment appears;
- bootstrap 95% CI lower bound strictly above zero.

Even then, the zone is not promoted. A separate evidence-backed promotion
decision must be recorded before the default resolver may use it. The existing
automated literal `meets_statistical_criteria_pending_review` records only that
the numerical screen passed; it is not a promotion or a multi-party sign-off
state. All constructed clusters carry experimental, non-canonical metadata.

## Evaluation

Candidate residual zones are rebuilt inside each training fold and scored on the
matching held-out fold using the existing repeated-split protocol:
100 splits, test size 0.20, random seed 42, `min_support=5`, `k=25`,
MAE-primary reporting, log-MAE alongside MAE, paired per-row improvement versus
the service-category median baseline, and bootstrap 95% confidence intervals.

A null result is valid. If no candidate clears the existing bar, the reportable
conclusion is that clustered zones remain experimental and should not influence
default pricing.

## Consequences

- The default resolver remains unchanged.
- No constructed zone may enter the default resolver without a separate,
  evidence-backed promotion decision.
- Administrative geography is not automatically treated as a pricing zone.
- Constructed clusters are opt-in, experimental, and non-canonical.
- No private fields such as notes, vendors, addresses, or invoice text are used
  as clustering inputs.
- Job-scope confounding is explicitly reported when no numeric scope proxy is
  available.
- Learning `k` is out of scope and remains a separate future experiment.

## Re-Evaluation Trigger

Named trigger: **K5 + RealBooks 2x Volume Recheck**.

Revisit this experiment when combined cleaned K5 plus RealBooks live transaction
volume reaches at least 2x the current cleaned K5 working dataset, with improved
coverage across ZIPs and the high-support categories above.

If that volume trigger has not fired by 2027-07-11, archive the execution path
unless it remains useful for diagnostics. Archiving the path does not erase its
reports or promote any result.
