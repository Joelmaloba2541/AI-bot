"""Database models for monitored apps and their ping history."""

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Target(models.Model):
    """A Render (or any HTTP) app that the bot keeps awake."""

    name = models.CharField(max_length=120, blank=True)
    url = models.URLField(max_length=500, unique=True)
    interval_minutes = models.PositiveSmallIntegerField(
        default=10,
        validators=[MinValueValidator(5), MaxValueValidator(60)],
        help_text="How often to ping. Keep below 14 minutes so Render never idles.",
    )
    is_active = models.BooleanField(default=True)

    last_checked_at = models.DateTimeField(null=True, blank=True)
    last_ok = models.BooleanField(null=True, blank=True)
    last_status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    last_latency_ms = models.PositiveIntegerField(null=True, blank=True)
    last_error = models.CharField(max_length=500, blank=True, default="")
    consecutive_failures = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "url"]

    def __str__(self) -> str:
        return self.name or self.url


class PingLog(models.Model):
    """One recorded ping attempt."""

    target = models.ForeignKey(Target, on_delete=models.CASCADE, related_name="logs")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    ok = models.BooleanField()
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    error = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["target", "-created_at"])]

    def __str__(self) -> str:
        state = "ok" if self.ok else "failed"
        return f"{self.target_id} {state} @ {self.created_at:%Y-%m-%d %H:%M:%S}"
