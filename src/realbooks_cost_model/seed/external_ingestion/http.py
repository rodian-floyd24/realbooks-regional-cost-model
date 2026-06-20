"""Polite, cached HTTP for explicitly enabled external-seed adapters."""

from __future__ import annotations

import hashlib
import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


USER_AGENT_TOKEN = "RealBooksExternalSeedResearchBot"
USER_AGENT = (
    "RealBooksExternalSeedResearchBot/0.1 "
    "(research prototype; contact: repository maintainers)"
)
DEFAULT_MIN_INTERVAL_SECONDS = 1.0

_last_call_at: dict[str, float] = {}


@dataclass(frozen=True)
class FetchResult:
    """Fetched or cached page plus its original retrieval timestamp."""

    text: str
    retrieved_at: datetime
    from_cache: bool


class FetchSkipped(RuntimeError):
    """Raised when robots or a non-retryable response blocks a page."""


def _cache_paths(cache_dir: Path, url: str) -> tuple[Path, Path]:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return cache_dir / f"{digest}.html", cache_dir / f"{digest}.json"


def _read_cache(cache_dir: Path, url: str) -> FetchResult | None:
    body_path, metadata_path = _cache_paths(cache_dir, url)
    try:
        if not body_path.exists() or not metadata_path.exists():
            return None
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        return FetchResult(
            text=body_path.read_text(encoding="utf-8"),
            retrieved_at=datetime.fromisoformat(metadata["retrieved_at"].replace("Z", "+00:00")),
            from_cache=True,
        )
    except (OSError, KeyError, ValueError, json.JSONDecodeError):
        return None


def _write_cache(cache_dir: Path, url: str, text: str, retrieved_at: datetime) -> None:
    body_path, metadata_path = _cache_paths(cache_dir, url)
    cache_dir.mkdir(parents=True, exist_ok=True)
    body_path.write_text(text, encoding="utf-8")
    metadata_path.write_text(
        json.dumps(
            {"url": url, "retrieved_at": retrieved_at.isoformat().replace("+00:00", "Z")},
            sort_keys=True,
        ),
        encoding="utf-8",
    )


def _wait(rate_key: str, minimum_seconds: float) -> None:
    elapsed = time.monotonic() - _last_call_at.get(rate_key, 0.0)
    delay = max(0.0, minimum_seconds - elapsed) + random.uniform(0.05, 0.25)
    if delay:
        time.sleep(delay)
    _last_call_at[rate_key] = time.monotonic()


def fetch_text(
    url: str,
    *,
    cache_dir: Path,
    rate_key: str,
    min_interval_seconds: float = DEFAULT_MIN_INTERVAL_SECONDS,
    timeout_seconds: float = 30.0,
    retries: int = 2,
) -> FetchResult:
    """Fetch text with cache, jitter, and retries only for transient failures."""
    cached = _read_cache(cache_dir, url)
    if cached is not None:
        return cached

    last_error = "request not attempted"
    for attempt in range(retries + 1):
        _wait(rate_key, max(DEFAULT_MIN_INTERVAL_SECONDS, min_interval_seconds))
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                charset = response.headers.get_content_charset() or "utf-8"
                text = response.read().decode(charset, errors="replace")
            retrieved_at = datetime.now(timezone.utc)
            _write_cache(cache_dir, url, text, retrieved_at)
            return FetchResult(text=text, retrieved_at=retrieved_at, from_cache=False)
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code} for {url}"
            if 400 <= exc.code < 500:
                raise FetchSkipped(last_error) from exc
        except urllib.error.URLError as exc:
            last_error = f"network error for {url}: {exc.reason}"
        except (TimeoutError, OSError) as exc:
            last_error = f"connection error for {url}: {exc}"
        if attempt < retries:
            time.sleep(1.5 * (2**attempt))
    raise FetchSkipped(last_error)


def robots_policy(url: str, *, cache_dir: Path, rate_key: str) -> tuple[bool, float]:
    """Return robots permission and crawl delay, using the same raw cache."""
    parsed = urllib.parse.urlparse(url)
    robots_url = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, "/robots.txt", "", "", ""))
    try:
        result = fetch_text(robots_url, cache_dir=cache_dir, rate_key=rate_key)
    except FetchSkipped:
        # A missing/unavailable robots file does not grant permission to bypass
        # site terms; it only supplies no machine-readable restriction.
        return True, DEFAULT_MIN_INTERVAL_SECONDS
    parser = urllib.robotparser.RobotFileParser()
    parser.set_url(robots_url)
    parser.parse(result.text.splitlines())
    delay = parser.crawl_delay(USER_AGENT_TOKEN) or parser.crawl_delay("*")
    return parser.can_fetch(USER_AGENT_TOKEN, url), max(
        DEFAULT_MIN_INTERVAL_SECONDS, float(delay or 0.0)
    )
