"""Compliant collection primitives for explicitly approved public sources.

This module deliberately does not contain proxy rotation, challenge solving,
credential handling, or access-control workarounds.  Camoufox is only a browser
engine here; permission still comes from the source registry and robots policy.
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Iterable


USER_AGENT = "RealBooksResearchBot/1.0 (public benchmark research; contact repository owner)"
APPROVED_TERMS_STATUSES = frozenset({"documented_public"})
BLOCKER_MARKERS = (
    "access denied",
    "captcha",
    "cf-chl-captcha",
    "g-recaptcha",
    "hcaptcha",
    "verify you are human",
    "turnstile-wrapper",
)


class CollectionSkipped(RuntimeError):
    """A source was intentionally skipped rather than bypassed."""


@dataclass(frozen=True)
class PublicResource:
    source_id: str
    source_name: str
    publisher: str
    landing_url: str
    resource_url: str
    artifact_name: str
    collection_action: str
    automation_allowed: bool
    requires_credentials: bool
    terms_status: str
    terms_url: str
    license_name: str
    license_url: str
    cost_role: str
    eligible_for_training_truth: bool
    allowed_domains: tuple[str, ...]
    last_verified_date: str
    notes: str

    @property
    def resource_domain(self) -> str:
        return (urllib.parse.urlparse(self.resource_url).hostname or "").lower()

    def validate(self) -> None:
        for url in (self.landing_url, self.resource_url, self.terms_url):
            if urllib.parse.urlparse(url).scheme != "https":
                raise ValueError(f"{self.source_id}: only HTTPS sources are allowed: {url}")
        if not self.automation_allowed:
            raise CollectionSkipped(f"{self.source_id}: registry does not approve automation")
        if self.requires_credentials:
            raise CollectionSkipped(f"{self.source_id}: credentials are required")
        if self.terms_status not in APPROVED_TERMS_STATUSES:
            raise CollectionSkipped(
                f"{self.source_id}: terms status {self.terms_status!r} is not approved"
            )
        if self.eligible_for_training_truth:
            raise ValueError(f"{self.source_id}: public benchmarks cannot be training truth")
        if self.resource_domain not in self.allowed_domains:
            raise ValueError(
                f"{self.source_id}: resource domain {self.resource_domain!r} is not allow-listed"
            )


@dataclass(frozen=True)
class RobotsDecision:
    url: str
    robots_url: str
    allowed: bool
    crawl_delay_seconds: float
    status: str


@dataclass(frozen=True)
class DownloadReceipt:
    source_id: str
    url: str
    path: str
    retrieved_at: str
    sha256: str
    byte_count: int
    content_type: str
    from_cache: bool


def _bool(value: str) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def load_public_resources(path: str | Path) -> tuple[PublicResource, ...]:
    """Load and validate the tracked allowlist/source registry."""
    with Path(path).open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    resources = tuple(
        PublicResource(
            source_id=row["source_id"].strip(),
            source_name=row["source_name"].strip(),
            publisher=row["publisher"].strip(),
            landing_url=row["landing_url"].strip(),
            resource_url=row["resource_url"].strip(),
            artifact_name=row["artifact_name"].strip(),
            collection_action=row["collection_action"].strip(),
            automation_allowed=_bool(row["automation_allowed"]),
            requires_credentials=_bool(row["requires_credentials"]),
            terms_status=row["terms_status"].strip(),
            terms_url=row["terms_url"].strip(),
            license_name=row["license_name"].strip(),
            license_url=row["license_url"].strip(),
            cost_role=row["cost_role"].strip(),
            eligible_for_training_truth=_bool(row["eligible_for_training_truth"]),
            allowed_domains=tuple(
                domain.strip().lower()
                for domain in row["allowed_domains"].split("|")
                if domain.strip()
            ),
            last_verified_date=row["last_verified_date"].strip(),
            notes=row["notes"].strip(),
        )
        for row in rows
    )
    if not resources:
        raise ValueError("public source registry is empty")
    for resource in resources:
        resource.validate()
    identities = [(resource.source_id, resource.artifact_name) for resource in resources]
    if len(identities) != len(set(identities)):
        raise ValueError("public source registry has duplicate source/artifact identities")
    return resources


def robots_policy(
    url: str,
    *,
    user_agent: str = USER_AGENT,
    default_delay_seconds: float = 2.0,
    timeout_seconds: float = 20.0,
    retries: int = 2,
) -> RobotsDecision:
    """Return an explicit robots decision; 404 means no published rules.

    Network failures fail closed.  This is intentionally more conservative
    than treating an unreachable robots file as permission.
    """
    parsed = urllib.parse.urlparse(url)
    robots_url = urllib.parse.urlunparse(
        (parsed.scheme, parsed.netloc, "/robots.txt", "", "", "")
    )
    request = urllib.request.Request(robots_url, headers={"User-Agent": user_agent})
    body = ""
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                body = response.read().decode("utf-8", errors="replace")
            break
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return RobotsDecision(
                    url=url,
                    robots_url=robots_url,
                    allowed=True,
                    crawl_delay_seconds=default_delay_seconds,
                    status="not_published_404",
                )
            if exc.code in {429, 500, 502, 503, 504} and attempt < retries:
                time.sleep(_retry_delay(exc, attempt))
                continue
            return RobotsDecision(
                url=url,
                robots_url=robots_url,
                allowed=False,
                crawl_delay_seconds=default_delay_seconds,
                status=f"http_{exc.code}_fail_closed",
            )
        except (OSError, urllib.error.URLError) as exc:
            if attempt < retries:
                time.sleep(min(30.0, 2.0 * (2**attempt)))
                continue
            return RobotsDecision(
                url=url,
                robots_url=robots_url,
                allowed=False,
                crawl_delay_seconds=default_delay_seconds,
                status=f"unreachable_fail_closed:{type(exc).__name__}",
            )

    parser = urllib.robotparser.RobotFileParser()
    parser.set_url(robots_url)
    parser.parse(body.splitlines())
    delay = parser.crawl_delay(user_agent) or parser.crawl_delay("*") or default_delay_seconds
    return RobotsDecision(
        url=url,
        robots_url=robots_url,
        allowed=parser.can_fetch(user_agent, url),
        crawl_delay_seconds=max(float(delay), default_delay_seconds),
        status="parsed",
    )


def blocker_reason(*, url: str, title: str, body_text: str, html: str) -> str | None:
    """Recognize access barriers that must be skipped, never solved."""
    haystack = " ".join((title, body_text[:20_000], html[:40_000])).lower()
    if any(marker in haystack for marker in BLOCKER_MARKERS):
        return "captcha_or_access_challenge"
    path = urllib.parse.urlparse(url).path.lower()
    if any(token in path for token in ("/login", "/sign-in", "/signin")):
        return "authentication_required"
    return None


def discover_public_links_camoufox(
    landing_url: str,
    *,
    expected_domains: Iterable[str],
    timeout_ms: int = 45_000,
) -> tuple[str, tuple[str, ...], str]:
    """Render one approved public landing page and return allow-listed links.

    Camoufox is imported lazily so ordinary model/test paths do not require the
    optional browser dependency.
    """
    try:
        from camoufox.sync_api import Camoufox
    except ImportError as exc:  # pragma: no cover - exercised by the live CLI
        raise RuntimeError(
            "Camoufox is not installed; install the web-collection optional dependency"
        ) from exc

    allowed = {domain.lower() for domain in expected_domains}
    with Camoufox(headless=True, enable_cache=True) as browser:
        page = browser.new_page()
        response = page.goto(landing_url, wait_until="domcontentloaded", timeout=timeout_ms)
        status = response.status if response is not None else 0
        if status >= 400:
            raise CollectionSkipped(f"landing page returned HTTP {status}")
        title = page.title()
        body = page.locator("body").inner_text(timeout=timeout_ms)
        html = page.content()
        reason = blocker_reason(url=page.url, title=title, body_text=body, html=html)
        if reason:
            raise CollectionSkipped(reason)
        page_host = (urllib.parse.urlparse(page.url).hostname or "").lower()
        landing_host = (urllib.parse.urlparse(landing_url).hostname or "").lower()
        if page_host != landing_host:
            raise CollectionSkipped(
                f"unexpected cross-domain landing redirect: {landing_host} -> {page_host}"
            )
        links = page.locator("a[href]").evaluate_all(
            "els => els.map(el => el.href).filter(Boolean)"
        )
        selected = tuple(
            sorted(
                {
                    href
                    for href in links
                    if (urllib.parse.urlparse(href).hostname or "").lower() in allowed
                }
            )
        )
        return html, selected, page.url


def _retry_delay(exc: urllib.error.HTTPError, attempt: int) -> float:
    retry_after = exc.headers.get("Retry-After") if exc.headers else None
    if retry_after:
        try:
            return min(30.0, max(2.0, float(retry_after)))
        except ValueError:
            try:
                parsed = parsedate_to_datetime(retry_after)
                return min(
                    30.0,
                    max(2.0, (parsed - datetime.now(parsed.tzinfo)).total_seconds()),
                )
            except (TypeError, ValueError):
                pass
    return min(30.0, 2.0 * (2**attempt))


def download_public_resource(
    resource: PublicResource,
    *,
    cache_dir: str | Path,
    refresh: bool = False,
    max_bytes: int = 25_000_000,
    retries: int = 2,
) -> DownloadReceipt:
    """Download one allow-listed public artifact with bounded retries/cache."""
    resource.validate()
    cache_path = Path(cache_dir) / resource.source_id / resource.artifact_name
    metadata_path = cache_path.with_suffix(cache_path.suffix + ".meta.json")
    if cache_path.exists() and metadata_path.exists() and not refresh:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        digest = hashlib.sha256(cache_path.read_bytes()).hexdigest()
        if digest != metadata.get("sha256"):
            raise ValueError(f"cached artifact hash mismatch: {cache_path}")
        return DownloadReceipt(
            source_id=resource.source_id,
            url=resource.resource_url,
            path=str(cache_path),
            retrieved_at=metadata["retrieved_at"],
            sha256=digest,
            byte_count=cache_path.stat().st_size,
            content_type=metadata.get("content_type", "application/octet-stream"),
            from_cache=True,
        )

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(
        resource.resource_url,
        headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
    )
    payload = b""
    content_type = "application/octet-stream"
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=60.0) as response:
                declared_size = int(response.headers.get("Content-Length", "0") or 0)
                if declared_size > max_bytes:
                    raise CollectionSkipped(
                        f"declared resource size {declared_size} exceeds cap {max_bytes}"
                    )
                payload = response.read(max_bytes + 1)
                if len(payload) > max_bytes:
                    raise CollectionSkipped(f"resource exceeds byte cap {max_bytes}")
                content_type = response.headers.get_content_type()
            break
        except urllib.error.HTTPError as exc:
            if exc.code not in {429, 500, 502, 503, 504} or attempt >= retries:
                raise CollectionSkipped(f"resource returned HTTP {exc.code}") from exc
            time.sleep(_retry_delay(exc, attempt))
        except (OSError, urllib.error.URLError) as exc:
            if attempt >= retries:
                raise CollectionSkipped(f"resource fetch failed: {type(exc).__name__}") from exc
            time.sleep(min(30.0, 2.0 * (2**attempt)))

    if not payload:
        raise CollectionSkipped("resource response was empty")
    cache_path.write_bytes(payload)
    retrieved_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    digest = hashlib.sha256(payload).hexdigest()
    metadata = {
        "source_id": resource.source_id,
        "url": resource.resource_url,
        "retrieved_at": retrieved_at,
        "sha256": digest,
        "byte_count": len(payload),
        "content_type": content_type,
        "license_name": resource.license_name,
        "license_url": resource.license_url,
        "terms_url": resource.terms_url,
    }
    metadata_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return DownloadReceipt(
        source_id=resource.source_id,
        url=resource.resource_url,
        path=str(cache_path),
        retrieved_at=retrieved_at,
        sha256=digest,
        byte_count=len(payload),
        content_type=content_type,
        from_cache=False,
    )


def adopt_verified_public_cache(
    resource: PublicResource,
    *,
    source_path: str | Path,
    cache_dir: str | Path,
    max_bytes: int = 25_000_000,
) -> DownloadReceipt:
    """Adopt a prior official download after registry/link verification.

    This exists for throttle recovery.  It accepts only the exact registry
    artifact filename and still records the official URL, hash, size, terms,
    and license in the collector cache.
    """
    resource.validate()
    source = Path(source_path)
    if source.name != resource.artifact_name:
        raise ValueError(
            f"cache artifact name {source.name!r} does not match registry "
            f"{resource.artifact_name!r}"
        )
    if not source.is_file():
        raise FileNotFoundError(source)
    byte_count = source.stat().st_size
    if byte_count <= 0 or byte_count > max_bytes:
        raise ValueError(f"cache artifact size {byte_count} is outside the allowed range")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    target = Path(cache_dir) / resource.source_id / resource.artifact_name
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() != target.resolve():
        shutil.copy2(source, target)
    retrieved_at = datetime.fromtimestamp(
        source.stat().st_mtime, tz=timezone.utc
    ).isoformat().replace("+00:00", "Z")
    content_type = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if target.suffix.lower() == ".xlsx"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    metadata = {
        "source_id": resource.source_id,
        "url": resource.resource_url,
        "retrieved_at": retrieved_at,
        "sha256": digest,
        "byte_count": byte_count,
        "content_type": content_type,
        "license_name": resource.license_name,
        "license_url": resource.license_url,
        "terms_url": resource.terms_url,
        "adopted_verified_cache": True,
    }
    metadata_path = target.with_suffix(target.suffix + ".meta.json")
    metadata_path.write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return DownloadReceipt(
        source_id=resource.source_id,
        url=resource.resource_url,
        path=str(target),
        retrieved_at=retrieved_at,
        sha256=digest,
        byte_count=byte_count,
        content_type=content_type,
        from_cache=True,
    )


def receipt_dict(receipt: DownloadReceipt) -> dict[str, object]:
    return asdict(receipt)
