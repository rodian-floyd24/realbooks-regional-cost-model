# Property Calculation and Contingency Policy

For each line:

```text
median unit cost x normalized quantity x confirmed construction factor
x approved region factor = resolved allowance
```

An explicit manual override becomes the effective allowance without changing
the resolved allowance. The project contingency applies to every row except a
row with its own rate. Contingency is therefore applied exactly once.

Suggested contingency policy `transparent-contingency.v1` is deterministic:

- 10% for well-defined cosmetic work;
- 15% for a mixed renovation;
- 20% for an older property, major/structural systems, or incomplete/unknown
  inspection information.

The user may replace the suggestion. Missing inspection information is treated
as uncertainty, not inferred condition.

Project low and high equal the sums of available line P10/P90 allowances plus
their applicable contingency. If any row lacks a source range, the project
range is incomplete and the affected line IDs are returned. This is an
aggregated planning range, not a calibrated predictive interval.

