"""Django app configuration and scheduler bootstrap."""

import os
import sys

from django.apps import AppConfig
from django.db.backends.signals import connection_created

# Management commands that must not start the background scheduler.
_SKIP_COMMANDS = {
    "migrate",
    "makemigrations",
    "collectstatic",
    "test",
    "shell",
    "createsuperuser",
    "check",
    "dumpdata",
    "loaddata",
    "flush",
    "showmigrations",
}


class MonitorConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "monitor"

    def ready(self) -> None:
        connection_created.connect(
            _enable_sqlite_wal,
            dispatch_uid="monitor_enable_sqlite_wal",
        )

        if os.environ.get("DISABLE_SCHEDULER", "").strip().lower() in {"1", "true", "yes", "on"}:
            return
        if any(command in sys.argv for command in _SKIP_COMMANDS):
            return
        # Don't start twice under the runserver autoreloader (but do start when
        # runserver is used with --noreload).
        if (
            "runserver" in sys.argv
            and "--noreload" not in sys.argv
            and os.environ.get("RUN_MAIN") != "true"
        ):
            return

        from .scheduler import start_scheduler

        start_scheduler()


def _enable_sqlite_wal(sender, connection, **kwargs) -> None:
    """Use WAL mode so the scheduler and API requests can read/write together."""
    if connection.vendor == "sqlite":
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA journal_mode=WAL;")
