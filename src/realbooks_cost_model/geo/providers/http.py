"""Shared HTTP layer for geo provider adapters.

Standard library only (``urllib``) — a deliberate choice over ``httpx``/
``requests``: the default test suite is fully offline (this layer is mocked),
so the only consumer of real HTTP is the opt-in live suite and the CLIs, and
zero new dependencies keeps the repo smaller.

Behavior contract (every adapter relies on this):

- explicit timeout on every call;
- bounded retries with exponential backoff (server errors / network errors);
- a descriptive User-Agent on every request;
- per-provider rate limiting via ``min_interval`` (e.g. Overpass fair use);
- every successful response cached to a gitignored on-disk cache so repeated
  lookups never re-hit public endpoints;
- never raises: returns ``(payload, warnings)`` where payload is ``None`` on
  failure. Adapters convert warnings into partial results (Invariant 5).

Credentials and base-URL overrides come from environment variables only.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

USER_AGENT = (
    "realbooks-regional-cost-model/0.1 "
    "(research prototype; rehab-cost location enrichment; non-commercial)"
)
DEFAULT_TIMEOUT_SECONDS = 20.0
DEFAULT_RETRIES = 2
BACKOFF_BASE_SECONDS = 1.5
CACHE_ENV_VAR = "REALBOOKS_GEO_CACHE_DIR"
CACHE_DISABLE_ENV_VAR = "REALBOOKS_GEO_CACHE_DISABLE"

_last_call_at: dict[str, float] = {}


def cache_dir() -> Path:
    configured = os.environ.get(CACHE_ENV_VAR)
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[4] / ".cache" / "geo_providers"


def _cache_path(key: str) -> Path:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return cache_dir() / f"{digest}.json"


def _cache_read(key: str) -> Any | None:
    if os.environ.get(CACHE_DISABLE_ENV_VAR):
        return None
    path = _cache_path(key)
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return None


def _cache_write(key: str, payload: Any) -> None:
    if os.environ.get(CACHE_DISABLE_ENV_VAR):
        return
    try:
        path = _cache_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")
    except OSError:
        pass  # cache is best-effort; never block a lookup on cache I/O


def _respect_rate_limit(rate_key: str | None, min_interval: float) -> None:
    if not rate_key or min_interval <= 0:
        return
    elapsed = time.monotonic() - _last_call_at.get(rate_key, 0.0)
    if elapsed < min_interval:
        time.sleep(min_interval - elapsed)
    _last_call_at[rate_key] = time.monotonic()


def fetch_json(
    url: str,
    params: dict[str, Any] | None = None,
    *,
    method: str = "GET",
    form_data: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    retries: int = DEFAULT_RETRIES,
    rate_key: str | None = None,
    min_interval: float = 0.0,
    use_cache: bool = True,
) -> tuple[Any | None, list[str]]:
    """GET/POST a JSON endpoint. Returns ``(payload, warnings)``; never raises."""
    warnings: list[str] = []
    full_url = url
    if params:
        separator = "&" if "?" in url else "?"
        full_url = f"{url}{separator}{urllib.parse.urlencode(params)}"
    body = urllib.parse.urlencode(form_data).encode("utf-8") if form_data else None

    cache_key = f"{method} {full_url} {body or b''!r}"
    if use_cache:
        cached = _cache_read(cache_key)
        if cached is not None:
            return cached, warnings

    request_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        request_headers.update(headers)

    last_warning = "request not attempted"
    for attempt in range(retries + 1):
        _respect_rate_limit(rate_key, min_interval)
        request = urllib.request.Request(
            full_url, data=body, headers=request_headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
            payload = json.loads(raw.decode("utf-8"))
            if use_cache:
                _cache_write(cache_key, payload)
            return payload, warnings
        except urllib.error.HTTPError as exc:
            last_warning = f"{rate_key or url}: HTTP {exc.code}"
            if exc.code < 500 and exc.code != 429:
                break  # client error: retrying won't help
        except urllib.error.URLError as exc:
            last_warning = f"{rate_key or url}: network error ({exc.reason})"
        except (TimeoutError, OSError) as exc:
            last_warning = f"{rate_key or url}: timeout/connection error ({exc})"
        except json.JSONDecodeError:
            last_warning = f"{rate_key or url}: non-JSON response"
            break
        if attempt < retries:
            time.sleep(BACKOFF_BASE_SECONDS * (2**attempt))

    warnings.append(last_warning)
    return None, warnings
