"""Receipt-triage & external-data provenance ingestion (audit layer).

A first-pass ingestion/audit layer that turns raw external cost guides and raw
Expensify receipt exports into a **reviewable triage dataset** — explicitly
**not** model input. Nothing here is loaded into the cost model; this stage
classifies evidence so a human decides what is promotable.

Two sources, two roles, never merged into one cost pool:
  * external cost guides (Cost To Renovate, Angi) -> BENCHMARK only, firewalled;
  * Expensify receipts -> OBSERVED but contaminated -> triaged per line.

See ``docs/methodology/receipt_triage_rules.md`` for the rules + alias map and
``ingestion.provenance`` for the enforced benchmark firewall.
"""
