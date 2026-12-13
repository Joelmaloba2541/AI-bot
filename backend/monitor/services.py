"""HTTP checking logic, URL normalization and persistence helpers."""

import ipaddress
import os
import re
import time
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.utils import timezone

from .models import PingLog, Target

USER_AGENT = "WakeKeeper/1.0 (Render keep-alive bot)"
MAX_LOGS_PER_TARGET = 200
URL_RE = re.compile(r"^https?://", re.IGNORECASE)
PRIVATE_SUFFIXES = (".local", ".localhost", ".internal", ".home.arpa")

_url_validator = URLValidator(schemes=["http", "https"])


def _is_non_public_url(url: str) -> bool:
    """Best-effort SSRF guard: block localhost/private/single-label hosts."""
    host = (urlparse(url).hostname or "").strip(".").lower()
    if not host or host == "localhost" or host.endswith(PRIVATE_SUFFIXES):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        # Block bare internal names such as Render's private service hostnames.
        return "." not in host
    return not address.is_global


def normalize_url(raw: str) -> str | None:
    """Turn user input into a clean http(s) URL, or return None if invalid."""
    if not isinstance(raw, str):
        return None
    value = raw.strip().strip("\"'<>()[]")
    if not value:
        return None
    if not URL_RE.match(value):
        value = f"https://{value}"
    if len(value) > 500:
        return None
    try:
        _url_validator(value)
    except ValidationError:
        return None
    if not settings.DEBUG and _is_non_public_url(value):
        return None
    parsed = urlparse(value)
    if parsed.path == "/" and not parsed.query and not parsed.fragment:
        value = value.rstrip("/")
    return value


def guess_name(url: str) -> str:
    """Derive a friendly name from a URL hostname (e.g. my-app.onrender.com)."""
    host = (urlparse(url).hostname or "").removeprefix("www.")
    label = host.split(".")[0] if host else ""
    label = re.sub(r"[-_]+", " ", label).strip()
    return label.title()[:120] or "Untitled app"


def ping_timeout() -> int:
    try:
        return max(5, int(os.environ.get("PING_TIMEOUT_SECONDS", "60")))
    except ValueError:
        return 60


def fetch_target(url: str, timeout: int | None = None) -> dict:
    """Perform a single HTTP GET and return a normalized result dict.

    Never raises for network errors; failures are returned in the result.
    """
    timeout = timeout or ping_timeout()
    started = time.monotonic()
    try:
        response = requests.get(
            url,
            timeout=(min(10, timeout), timeout),
            allow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
        )
        latency_ms = int((time.monotonic() - started) * 1000)
        ok = 200 <= response.status_code < 400
        return {
            "ok": ok,
            "status_code": response.status_code,
            "latency_ms": latency_ms,
            "error": "" if ok else f"HTTP {response.status_code}",
        }
    except requests.RequestException as exc:
        latency_ms = int((time.monotonic() - started) * 1000)
        return {
            "ok": False,
            "status_code": None,
            "latency_ms": latency_ms,
            "error": f"{type(exc).__name__}: {exc}"[:500],
        }


def apply_ping_result(target: Target, result: dict) -> PingLog:
    """Update a target with a ping result and store a log entry."""
    target.last_checked_at = timezone.now()
    target.last_ok = bool(result["ok"])
    target.last_status_code = result.get("status_code")
    target.last_latency_ms = result.get("latency_ms")
    target.last_error = (result.get("error") or "")[:500]
    target.consecutive_failures = 0 if target.last_ok else target.consecutive_failures + 1
    target.save(
        update_fields=[
            "last_checked_at",
            "last_ok",
            "last_status_code",
            "last_latency_ms",
            "last_error",
            "consecutive_failures",
        ]
    )

    log = PingLog.objects.create(
        target=target,
        ok=target.last_ok,
        status_code=target.last_status_code,
        latency_ms=target.last_latency_ms,
        error=target.last_error,
    )
    _prune_logs(target)
    return log


def ping_now(target: Target) -> dict:
    """Check one target immediately (used by the manual ping endpoint)."""
    result = fetch_target(target.url)
    apply_ping_result(target, result)
    return result


def _prune_logs(target: Target) -> None:
    """Keep only the most recent MAX_LOGS_PER_TARGET rows per target."""
    stale_ids = list(
        PingLog.objects.filter(target=target)
        .order_by("-created_at")
        .values_list("id", flat=True)[MAX_LOGS_PER_TARGET:]
    )
    if stale_ids:
        PingLog.objects.filter(id__in=stale_ids).delete()
