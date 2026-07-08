# Seed-Dependence Check — Summary

_Evaluation-only. Completes the sensitivity sweep: k and min_support
axes are covered in `reports/support_sensitivity_summary.md`
(STABLE NEGATIVE); this report covers the frozen seed._

Harness: 100 repeated stratified splits per seed, test size 0.20, k=25, min_support=5, seeds [7, 42, 123, 777, 2026].

## Conclusion

**STABLE NULL — no seed produces a CI-above-zero win for geography; the claim 'no geographic model beats the category baseline' holds under every seed. The *nominal* top model flips between ['credibility_weighted_geographic', 'service_category_median'] across seeds, which is what statistically-tied models are expected to do; nominal rank order between tied models should not be quoted as a finding.**

## Per-seed results

| seed | best model | MAE category | MAE geo fallback | MAE credibility | credibility-vs-baseline 95% CI | CI > 0 |
|---:|---|---:|---:|---:|---|---|
| 7 | credibility_weighted_geographic | 435.30 | 438.81 | 434.87 | [-0.72, 1.59] | False |
| 42 | credibility_weighted_geographic | 440.09 | 443.78 | 439.44 | [-0.43, 1.85] | False |
| 123 | service_category_median | 440.13 | 444.69 | 440.24 | [-1.29, 1.04] | False |
| 777 | service_category_median | 432.39 | 438.20 | 433.04 | [-1.69, 0.49] | False |
| 2026 | service_category_median | 437.08 | 441.74 | 437.43 | [-1.56, 0.78] | False |

## Notes

- The default seed (42) stays frozen in the protocol for
  comparability; this check exists to show conclusions do not hinge
  on that choice.
- `min_support` here is the uniform evaluation-layer threshold; the
  resolver keeps its own per-level thresholds (unchanged).
