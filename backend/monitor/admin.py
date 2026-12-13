"""Django admin registrations."""

from django.contrib import admin

from .models import PingLog, Target


@admin.register(Target)
class TargetAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "url",
        "interval_minutes",
        "is_active",
        "last_ok",
        "last_status_code",
        "last_checked_at",
        "consecutive_failures",
    )
    list_filter = ("is_active", "last_ok")
    search_fields = ("name", "url")
    readonly_fields = (
        "last_checked_at",
        "last_ok",
        "last_status_code",
        "last_latency_ms",
        "last_error",
        "consecutive_failures",
        "created_at",
    )


@admin.register(PingLog)
class PingLogAdmin(admin.ModelAdmin):
    list_display = ("target", "created_at", "ok", "status_code", "latency_ms")
    list_filter = ("ok",)
    search_fields = ("target__name", "target__url", "error")
    readonly_fields = ("target", "created_at", "ok", "status_code", "latency_ms", "error")

    def has_add_permission(self, request) -> bool:
        return False
