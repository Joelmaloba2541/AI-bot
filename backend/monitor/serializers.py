"""DRF serializers."""

from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from .models import PingLog, Target
from .services import guess_name, normalize_url


class PingLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = PingLog
        fields = ["id", "created_at", "ok", "status_code", "latency_ms", "error"]


class TargetSerializer(serializers.ModelSerializer):
    # Declared explicitly so out-of-range values are clamped instead of
    # rejected (the UI only offers sane values, but API clients may not).
    interval_minutes = serializers.IntegerField(required=False, default=10)
    is_due = serializers.SerializerMethodField()

    class Meta:
        model = Target
        fields = [
            "id",
            "name",
            "url",
            "interval_minutes",
            "is_active",
            "last_checked_at",
            "last_ok",
            "last_status_code",
            "last_latency_ms",
            "last_error",
            "consecutive_failures",
            "created_at",
            "is_due",
        ]
        read_only_fields = [
            "last_checked_at",
            "last_ok",
            "last_status_code",
            "last_latency_ms",
            "last_error",
            "consecutive_failures",
            "created_at",
            "is_due",
        ]

    def get_is_due(self, obj: Target) -> bool:
        if not obj.is_active:
            return False
        if obj.last_checked_at is None:
            return True
        interval = timedelta(minutes=max(5, obj.interval_minutes))
        return timezone.now() - obj.last_checked_at >= interval

    def validate_url(self, value: str) -> str:
        normalized = normalize_url(value)
        if not normalized:
            raise serializers.ValidationError("Enter a valid http(s) URL.")
        return normalized

    def validate_interval_minutes(self, value: int) -> int:
        return max(5, min(int(value), 60))

    def validate_name(self, value: str) -> str:
        return value.strip()[:120]

    def create(self, validated_data: dict) -> Target:
        if not validated_data.get("name"):
            validated_data["name"] = guess_name(validated_data["url"])
        return super().create(validated_data)
