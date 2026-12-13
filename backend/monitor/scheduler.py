"""In-process background scheduler.

The scheduler pings all *due* targets every few seconds. It runs inside the
web process, which keeps deployment to a single Render web service. Because a
sleeping Render free service cannot ping anything, an external cron must wake
this service (see docs/DEPLOYMENT.md).

Run the app with exactly one Gunicorn worker (the project's start command does
this) so only one scheduler exists per instance.
"""

import atexit
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta

import requests
from django.utils import timezone

from .models import Target
from .services import apply_ping_result, fetch_target

logger = logging.getLogger(__name__)

_cycle_lock = threading.Lock()
_stop = threading.Event()
_thread: threading.Thread | None = None
_self_ping_thread: threading.Thread | None = None

STATE: dict = {
    "started_at": None,
    "last_cycle_at": None,
    "last_cycle_pinged": 0,
    "last_self_ping_at": None,
}


def _now_iso() -> str:
    return timezone.now().isoformat()


def _due_targets(force: bool = False) -> list[Target]:
    targets = list(Target.objects.filter(is_active=True))
    if force:
        return targets

    now = timezone.now()
    due: list[Target] = []
    for target in targets:
        interval = timedelta(minutes=max(5, target.interval_minutes))
        if target.last_checked_at is None or now - target.last_checked_at >= interval:
            due.append(target)
    return due


def run_ping_cycle(force: bool = False, max_workers: int = 4) -> dict:
    """Ping every active (or every due) target once.

    HTTP requests run in parallel; database writes happen in this thread,
    which avoids SQLite write contention.
    """
    if not _cycle_lock.acquire(blocking=False):
        return {"started": False, "reason": "A ping cycle is already running."}

    try:
        targets = _due_targets(force=force)
        if not targets:
            STATE["last_cycle_at"] = _now_iso()
            STATE["last_cycle_pinged"] = 0
            return {"started": True, "pinged": 0, "reason": "No targets are due."}

        results: dict[int, dict] = {}
        with ThreadPoolExecutor(max_workers=min(max_workers, len(targets))) as pool:
            futures = {pool.submit(fetch_target, target.url): target for target in targets}
            for future in as_completed(futures):
                target = futures[future]
                try:
                    results[target.pk] = future.result()
                except Exception:  # pragma: no cover - defensive
                    logger.exception("Unexpected error while checking %s", target.url)

        pinged = 0
        # Re-fetch so we do not overwrite edits made while the HTTP calls ran.
        for target in Target.objects.filter(pk__in=results.keys()):
            apply_ping_result(target, results[target.pk])
            pinged += 1

        STATE["last_cycle_at"] = _now_iso()
        STATE["last_cycle_pinged"] = pinged
        if pinged:
            logger.info("Ping cycle complete: %s target(s) checked.", pinged)
        return {"started": True, "pinged": pinged}
    finally:
        _cycle_lock.release()


def trigger_async_cycle(force: bool = True) -> dict:
    """Start a ping cycle in a background thread (used by API endpoints)."""
    if _cycle_lock.locked():
        return {"started": False, "reason": "A ping cycle is already running."}

    threading.Thread(
        target=_run_cycle_safely,
        kwargs={"force": force},
        name="wakekeeper-manual-cycle",
        daemon=True,
    ).start()
    return {
        "started": True,
        "message": "Ping cycle started. Results appear in a few seconds.",
    }


def _run_cycle_safely(force: bool) -> None:
    try:
        run_ping_cycle(force=force)
    except Exception:  # pragma: no cover - never let a background thread die silently
        logger.exception("Background ping cycle failed")


def _scheduler_loop() -> None:
    interval = max(5, int(os.environ.get("SCHEDULER_INTERVAL_SECONDS", "20")))
    while not _stop.is_set():
        try:
            run_ping_cycle()
        except Exception:  # pragma: no cover - keep the thread alive
            logger.exception("Scheduler cycle failed")
        _stop.wait(interval)


def _self_ping_loop() -> None:
    """Optionally GET our own public health URL to discourage idling."""
    self_url = os.environ.get("SELF_PING_URL", "").strip().rstrip("/")
    if not self_url:
        return
    interval = max(60, int(os.environ.get("SELF_PING_INTERVAL_SECONDS", "540")))
    health_url = f"{self_url}/api/health/"
    logger.info("Self-ping enabled: %s every %ss", health_url, interval)
    while not _stop.wait(interval):
        try:
            requests.get(
                health_url,
                timeout=30,
                headers={"User-Agent": "WakeKeeper/1.0 (self-ping)"},
            )
            STATE["last_self_ping_at"] = _now_iso()
        except requests.RequestException as exc:
            logger.warning("Self-ping failed: %s", exc)


def start_scheduler() -> None:
    """Start the scheduler threads once per process."""
    global _thread, _self_ping_thread
    if _thread is not None and _thread.is_alive():
        return

    _stop.clear()
    STATE["started_at"] = _now_iso()

    _thread = threading.Thread(target=_scheduler_loop, name="wakekeeper-scheduler", daemon=True)
    _thread.start()
    logger.info(
        "Scheduler started (interval=%ss, cycle lock=%s).",
        os.environ.get("SCHEDULER_INTERVAL_SECONDS", "20"),
        _cycle_lock,
    )

    if os.environ.get("SELF_PING_URL", "").strip():
        _self_ping_thread = threading.Thread(
            target=_self_ping_loop, name="wakekeeper-self-ping", daemon=True
        )
        _self_ping_thread.start()

    atexit.register(stop_scheduler)


def stop_scheduler() -> None:
    _stop.set()


def scheduler_status() -> dict:
    """Serializable status info for the API."""
    return {
        "running": bool(_thread and _thread.is_alive()),
        "started_at": STATE["started_at"],
        "last_cycle_at": STATE["last_cycle_at"],
        "last_cycle_pinged": STATE["last_cycle_pinged"],
        "last_self_ping_at": STATE["last_self_ping_at"],
        "self_ping_enabled": bool(os.environ.get("SELF_PING_URL", "").strip()),
        "server_time": datetime.now(tz=UTC).isoformat(),
    }
