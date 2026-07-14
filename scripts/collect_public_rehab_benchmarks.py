#!/usr/bin/env python3
"""Collect approved public rehab benchmarks with Camoufox and full lineage."""

from __future__ import annotations

import argparse
import csv
import json
import time
import urllib.parse
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from realbooks_cost_model.external.public_web import (
    CollectionSkipped,
    RobotsDecision,
    adopt_verified_public_cache,
    discover_public_links_camoufox,
    download_public_resource,
    load_public_resources,
    receipt_dict,
    robots_policy,
)
from realbooks_cost_model.external.remdb import normalize_remdb_workbook, write_remdb_csv


DEFAULT_REGISTRY = Path("data/reference/public_rehab_web_sources.csv")
DEFAULT_CACHE = Path(".cache/public_rehab_web")
DEFAULT_OUTPUT = Path("data/external/remdb_retrofit_benchmarks.csv")
DEFAULT_REPORT = Path("outputs/reports/public_rehab_collection_run.json")
DEFAULT_SKIPS = Path("outputs/reports/public_rehab_collection_skips.csv")


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _write_skips(rows: list[dict[str, str]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ("timestamp", "source_id", "url", "stage", "reason", "action")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def collect(args: argparse.Namespace) -> dict[str, object]:
    resources = load_public_resources(args.registry)
    source_ids = sorted({resource.source_id for resource in resources})
    if args.source:
        source_ids = [source for source in source_ids if source in args.source]
    selected = [resource for resource in resources if resource.source_id in source_ids]
    if not selected:
        raise ValueError("no approved resources selected")

    skips: list[dict[str, str]] = []
    decisions: list[dict[str, object]] = []
    receipts = []
    discovered_by_source: dict[str, set[str]] = {}
    no_robots_origins: set[str] = set()
    landing_cache = args.cache_dir / "landing_pages"
    landing_cache.mkdir(parents=True, exist_ok=True)

    for source_id in source_ids:
        group = [resource for resource in selected if resource.source_id == source_id]
        landing_url = group[0].landing_url
        landing_decision = robots_policy(
            landing_url, default_delay_seconds=args.min_delay_seconds
        )
        decisions.append(asdict(landing_decision))
        if not landing_decision.allowed:
            skips.append(
                {
                    "timestamp": _timestamp(),
                    "source_id": source_id,
                    "url": landing_url,
                    "stage": "robots",
                    "reason": landing_decision.status,
                    "action": "skipped_without_bypass",
                }
            )
            continue
        if landing_decision.status == "not_published_404":
            no_robots_origins.add(landing_decision.robots_url)
        time.sleep(landing_decision.crawl_delay_seconds)
        domains = sorted({domain for resource in group for domain in resource.allowed_domains})
        try:
            html, links, final_url = discover_public_links_camoufox(
                landing_url, expected_domains=domains
            )
        except CollectionSkipped as exc:
            skips.append(
                {
                    "timestamp": _timestamp(),
                    "source_id": source_id,
                    "url": landing_url,
                    "stage": "camoufox_discovery",
                    "reason": str(exc),
                    "action": "skipped_without_bypass",
                }
            )
            continue
        (landing_cache / f"{source_id}.html").write_text(html, encoding="utf-8")
        discovered_by_source[source_id] = set(links)
        if final_url != landing_url:
            # Same-domain canonical redirects are recorded, not hidden.
            decisions.append(
                {
                    "url": landing_url,
                    "allowed": True,
                    "status": "same_domain_redirect",
                    "final_url": final_url,
                }
            )

    for resource in selected:
        discovered = discovered_by_source.get(resource.source_id, set())
        if resource.resource_url not in discovered:
            skips.append(
                {
                    "timestamp": _timestamp(),
                    "source_id": resource.source_id,
                    "url": resource.resource_url,
                    "stage": "link_allowlist",
                    "reason": "expected official resource link not present on rendered landing page",
                    "action": "skipped_without_bypass",
                }
            )
            continue
        parsed_resource = urllib.parse.urlparse(resource.resource_url)
        resource_robots_url = urllib.parse.urlunparse(
            (parsed_resource.scheme, parsed_resource.netloc, "/robots.txt", "", "", "")
        )
        if resource_robots_url in no_robots_origins:
            decision = RobotsDecision(
                url=resource.resource_url,
                robots_url=resource_robots_url,
                allowed=True,
                crawl_delay_seconds=args.min_delay_seconds,
                status="reused_not_published_404",
            )
        else:
            decision = robots_policy(
                resource.resource_url,
                default_delay_seconds=args.min_delay_seconds,
            )
        decisions.append(asdict(decision))
        if not decision.allowed:
            skips.append(
                {
                    "timestamp": _timestamp(),
                    "source_id": resource.source_id,
                    "url": resource.resource_url,
                    "stage": "robots",
                    "reason": decision.status,
                    "action": "skipped_without_bypass",
                }
            )
            continue
        time.sleep(decision.crawl_delay_seconds)
        try:
            import_path = (
                args.import_cache_dir / resource.artifact_name
                if args.import_cache_dir is not None
                else None
            )
            if import_path is not None and import_path.exists():
                receipts.append(
                    adopt_verified_public_cache(
                        resource,
                        source_path=import_path,
                        cache_dir=args.cache_dir,
                    )
                )
            else:
                receipts.append(
                    download_public_resource(
                        resource,
                        cache_dir=args.cache_dir,
                        refresh=args.refresh,
                    )
                )
        except CollectionSkipped as exc:
            skips.append(
                {
                    "timestamp": _timestamp(),
                    "source_id": resource.source_id,
                    "url": resource.resource_url,
                    "stage": "download",
                    "reason": str(exc),
                    "action": "skipped_without_bypass",
                }
            )

    records_written = 0
    remdb_receipt = next(
        (
            receipt
            for receipt in receipts
            if Path(receipt.path).name == "REMDB_2024.12.23.xlsx"
        ),
        None,
    )
    if remdb_receipt is not None:
        records = normalize_remdb_workbook(
            remdb_receipt.path,
            retrieved_at=remdb_receipt.retrieved_at,
            source_artifact_sha256=remdb_receipt.sha256,
        )
        records_written = write_remdb_csv(records, args.output)

    report = {
        "run_started_or_completed_at": _timestamp(),
        "collector": "Camoufox public-source lane",
        "camoufox_policy": {
            "headless": True,
            "browser_sessions": 1,
            "proxy_rotation": False,
            "challenge_solving": False,
            "authentication_bypass": False,
            "robots_bypass": False,
            "default_min_delay_seconds": args.min_delay_seconds,
        },
        "registry": str(args.registry),
        "selected_source_ids": source_ids,
        "robots_decisions": decisions,
        "downloads": [receipt_dict(receipt) for receipt in receipts],
        "download_count": len(receipts),
        "skips": skips,
        "skip_count": len(skips),
        "normalized_output": str(args.output),
        "normalized_record_count": records_written,
        "normalized_role": "benchmark_prior_only_not_training_truth",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _write_skips(skips, args.skips)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Collect explicitly approved public rehab benchmarks with Camoufox, "
            "robots checks, caching, provenance, and skip records."
        )
    )
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--skips", type=Path, default=DEFAULT_SKIPS)
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument(
        "--import-cache-dir",
        type=Path,
        help=(
            "Adopt exact-name prior official downloads after Camoufox rediscovers "
            "their registry URLs; intended for throttle recovery."
        ),
    )
    parser.add_argument("--min-delay-seconds", type=float, default=2.0)
    args = parser.parse_args()
    if args.min_delay_seconds < 1.0:
        parser.error("--min-delay-seconds must be at least 1.0")
    report = collect(args)
    print(json.dumps({
        "downloads": report["download_count"],
        "skips": report["skip_count"],
        "records": report["normalized_record_count"],
        "output": report["normalized_output"],
    }, sort_keys=True))
    return 0 if report["normalized_record_count"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
