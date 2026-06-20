"""Explicit one-shot CLI for external renovation-cost seed priors."""

from __future__ import annotations

import argparse
import logging

from realbooks_cost_model.seed.external_ingestion.runner import ADAPTERS, run_enabled_sources


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fetch explicitly enabled external cost estimators into an auditable prior CSV."
    )
    parser.add_argument(
        "--enable",
        action="append",
        choices=sorted(ADAPTERS),
        default=[],
        help="Source to enable; repeat for multiple sources. No source runs by default.",
    )
    parser.add_argument(
        "--output", default="data/processed/external_seed_costs.csv"
    )
    parser.add_argument("--cache-dir", default=".cache/external_seed")
    parser.add_argument(
        "--target-state",
        help="Two-letter state for sources whose apparent ZIP lookup is actually state-level.",
    )
    parser.add_argument(
        "--source-url",
        action="append",
        default=[],
        metavar="SOURCE=URL",
        help="Override an enabled source with a saved/result-page URL.",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not args.enable:
        parser.error("no sources enabled; pass at least one --enable SOURCE")
    source_urls: dict[str, str] = {}
    for item in args.source_url:
        source, separator, url = item.partition("=")
        if not separator or source not in ADAPTERS or not url:
            parser.error("--source-url must use SOURCE=URL with a known source")
        source_urls[source] = url
    records, inserted, updated = run_enabled_sources(
        args.enable,
        output_path=args.output,
        cache_dir=args.cache_dir,
        source_urls=source_urls,
        target_state=args.target_state,
    )
    print(f"records={len(records)} inserted={inserted} updated={updated}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
