"""JSON API for the WakeKeeper dashboard."""

import hmac
import os
import re

from django.conf import settings
from django.db import DatabaseError, IntegrityError
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Target
from .scheduler import scheduler_status, trigger_async_cycle
from .serializers import PingLogSerializer, TargetSerializer
from .services import guess_name, normalize_url, ping_now

MAX_BULK_URLS = 200


class HealthView(APIView):
    """Cheap liveness endpoint for external cron jobs and uptime monitors."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        database_ok = True
        target_count = None
        try:
            target_count = Target.objects.count()
        except DatabaseError:
            database_ok = False

        payload = {
            "status": "ok" if database_ok else "degraded",
            "service": "wakekeeper",
            "version": "1.0.0",
            "database": database_ok,
            "targets": target_count,
            "scheduler": scheduler_status(),
        }
        return Response(payload, status=200 if database_ok else 503)


class StatsView(APIView):
    def get(self, request: Request) -> Response:
        targets = Target.objects.all()
        active = targets.filter(is_active=True)
        payload = {
            "total": targets.count(),
            "active": active.count(),
            "paused": targets.filter(is_active=False).count(),
            "up": active.filter(last_ok=True).count(),
            "down": active.filter(last_ok=False).count(),
            "unknown": active.filter(last_ok__isnull=True).count(),
            "scheduler": scheduler_status(),
        }
        return Response(payload)


class TargetListCreateView(generics.ListCreateAPIView):
    queryset = Target.objects.all()
    serializer_class = TargetSerializer


class TargetDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Target.objects.all()
    serializer_class = TargetSerializer


def _cron_token_ok(request: HttpRequest) -> bool:
    expected = os.environ.get("CRON_TOKEN", "").strip()
    if not expected:
        # No token configured: only allow in local development.
        return settings.DEBUG
    provided = (
        request.headers.get("X-Cron-Token") or request.query_params.get("token") or ""
    ).strip()
    return hmac.compare_digest(provided, expected)


class CronView(APIView):
    """Endpoint for external schedulers (cron-job.org, GitHub Actions, ...).

    Triggering this endpoint both wakes the bot and asks it to ping every
    active target immediately.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def _handle(self, request: HttpRequest) -> Response:
        if not _cron_token_ok(request):
            return Response(
                {"detail": "Invalid or missing cron token."},
                status=status.HTTP_403_FORBIDDEN,
            )
        outcome = trigger_async_cycle(force=True)
        return Response(outcome, status=status.HTTP_202_ACCEPTED)

    def get(self, request: HttpRequest) -> Response:
        return self._handle(request)

    def post(self, request: HttpRequest) -> Response:
        return self._handle(request)


class PingAllView(APIView):
    def post(self, request: Request) -> Response:
        outcome = trigger_async_cycle(force=True)
        return Response(outcome, status=status.HTTP_202_ACCEPTED)


class PingTargetView(APIView):
    def post(self, request: Request, pk: int) -> Response:
        target = get_object_or_404(Target, pk=pk)
        result = ping_now(target)
        target.refresh_from_db()
        return Response(
            {"result": result, "target": TargetSerializer(target).data},
            status=status.HTTP_200_OK,
        )


class TargetLogsView(APIView):
    def get(self, request: Request, pk: int) -> Response:
        target = get_object_or_404(Target, pk=pk)
        try:
            limit = int(request.query_params.get("limit", 50))
        except (TypeError, ValueError):
            limit = 50
        limit = max(1, min(limit, 200))
        logs = target.logs.all()[:limit]
        return Response(
            {
                "target": TargetSerializer(target).data,
                "logs": PingLogSerializer(logs, many=True).data,
            }
        )


class BulkCreateView(APIView):
    """Create targets from a pasted list of URLs or a line-separated block."""

    def post(self, request: Request) -> Response:
        raw_text = request.data.get("text", "")
        raw_urls = request.data.get("urls", [])
        if not isinstance(raw_text, str):
            raw_text = ""
        if isinstance(raw_urls, str):
            raw_urls = [raw_urls]
        if not isinstance(raw_urls, list):
            raw_urls = []

        candidates = [str(item) for item in raw_urls]
        candidates += [part for part in re.split(r"[\s,;]+", raw_text) if part]

        created: list[dict] = []
        skipped: list[dict] = []
        seen: set[str] = set()

        for raw in candidates[:MAX_BULK_URLS]:
            url = normalize_url(raw)
            if not url:
                skipped.append({"url": raw[:200], "reason": "Not a valid http(s) URL"})
                continue
            if url in seen:
                skipped.append({"url": url, "reason": "Duplicate in this request"})
                continue
            seen.add(url)
            if Target.objects.filter(url=url).exists():
                skipped.append({"url": url, "reason": "Already being monitored"})
                continue
            try:
                target = Target.objects.create(name=guess_name(url), url=url)
            except IntegrityError:
                skipped.append({"url": url, "reason": "Already being monitored"})
                continue
            created.append(TargetSerializer(target).data)

        return Response(
            {"created": created, "skipped": skipped, "created_count": len(created)},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )
