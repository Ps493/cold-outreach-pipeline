"""
utils.py — Shared helpers used across all pipeline stages.

Covers:
- HTTP session factory (consistent headers + timeout)
- Retry decorator with exponential back-off
- Rate-limit detection
- Deduplication helpers
- Safe JSON parsing
- Progress banner printer
"""

import time
import functools
import requests
from typing import Any, Callable, TypeVar

import config
from logger import get_logger

log = get_logger(__name__)

F = TypeVar("F", bound=Callable[..., Any])


# ─── HTTP Session ─────────────────────────────────────────────────────────────

def build_session(api_key: str, auth_header: str = "Authorization") -> requests.Session:
    """
    Returns a requests.Session pre-configured with:
    - Bearer token auth (or X-API-Key depending on auth_header param)
    - JSON content-type
    - Consistent timeout applied at call site via config.REQUEST_TIMEOUT
    """
    session = requests.Session()
    session.headers.update({
        auth_header: f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    })
    return session


# ─── Retry decorator ──────────────────────────────────────────────────────────

def retry(
    max_attempts: int = config.MAX_RETRIES,
    backoff: float = config.RETRY_BACKOFF,
    retryable_codes: tuple[int, ...] = (429, 500, 502, 503, 504),
):
    """
    Decorator that retries a function on network errors or retryable HTTP codes.

    Strategy:
    - On requests.exceptions.RequestException → always retry (network glitch)
    - On HTTP status in retryable_codes        → retry (server busy / rate-limited)
    - Backoff doubles each attempt: 2s, 4s, 8s …
    - After max_attempts the last exception is re-raised

    Usage:
        @retry(max_attempts=3, backoff=2.0)
        def call_api(...):
            ...
    """
    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            last_exc: Exception | None = None
            for attempt in range(1, max_attempts + 1):
                try:
                    result = func(*args, **kwargs)

                    # If the function returns a requests.Response, check status
                    if isinstance(result, requests.Response):
                        if result.status_code in retryable_codes:
                            wait = backoff * (2 ** (attempt - 1))
                            log.warning(
                                f"[Retry] {func.__name__} → HTTP {result.status_code}. "
                                f"Attempt {attempt}/{max_attempts}. Waiting {wait}s …"
                            )
                            time.sleep(wait)
                            continue  # retry
                    return result

                except requests.exceptions.RequestException as exc:
                    last_exc = exc
                    wait = backoff * (2 ** (attempt - 1))
                    log.warning(
                        f"[Retry] {func.__name__} → {type(exc).__name__}: {exc}. "
                        f"Attempt {attempt}/{max_attempts}. Waiting {wait}s …"
                    )
                    time.sleep(wait)

            log.error(f"[Retry] {func.__name__} failed after {max_attempts} attempts.")
            if last_exc:
                raise last_exc
        return wrapper  # type: ignore[return-value]
    return decorator


# ─── Rate-limit helper ────────────────────────────────────────────────────────

def handle_rate_limit(response: requests.Response, default_wait: float = 60.0) -> None:
    """
    Checks for HTTP 429 and sleeps for the duration specified in the
    Retry-After header (or default_wait seconds if header is absent).

    Call this inside API functions before raising on status.
    """
    if response.status_code == 429:
        retry_after = float(response.headers.get("Retry-After", default_wait))
        log.warning(f"[RateLimit] 429 received. Sleeping {retry_after}s …")
        time.sleep(retry_after)


# ─── Safe JSON ────────────────────────────────────────────────────────────────

def safe_json(response: requests.Response) -> dict | list | None:
    """
    Parse JSON from a requests.Response without raising ValueError.
    Returns None if the body is empty or not valid JSON.
    """
    try:
        return response.json()
    except (ValueError, requests.exceptions.JSONDecodeError):
        log.debug(f"[utils] Non-JSON response body: {response.text[:200]}")
        return None


# ─── Deduplication ────────────────────────────────────────────────────────────

def deduplicate(items: list, key: Callable) -> list:
    """
    Remove duplicate items using a key function.
    Preserves first occurrence; later duplicates are dropped.

    Example:
        contacts = deduplicate(contacts, key=lambda c: c.linkedin_url)
    """
    seen = set()
    unique = []
    for item in items:
        k = key(item)
        if k and k not in seen:
            seen.add(k)
            unique.append(item)
    return unique


# ─── Banner / progress printers ───────────────────────────────────────────────

def print_stage_banner(stage: str, message: str) -> None:
    """Prints a clearly formatted stage header to stdout."""
    print(f"\n{'─' * 60}")
    print(f"  [{stage.upper()}]  {message}")
    print(f"{'─' * 60}")


def print_summary_table(rows: list[tuple[str, int | str]]) -> None:
    """
    Prints a compact summary table.

    Args:
        rows: List of (label, value) tuples.
    """
    print(f"\n{'═' * 40}")
    print("  PIPELINE SUMMARY")
    print(f"{'═' * 40}")
    for label, value in rows:
        print(f"  {label:<28} {value}")
    print(f"{'═' * 40}\n")


# ─── Misc helpers ─────────────────────────────────────────────────────────────

def chunk(lst: list, size: int):
    """Yield successive `size`-length chunks from `lst`."""
    for i in range(0, len(lst), size):
        yield lst[i : i + size]
