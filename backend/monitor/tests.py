"""Tests for the monitor app."""

import os
from datetime import timedelta
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import Target
from .services import guess_name, normalize_url


class NormalizeUrlTests(SimpleTestCase):
    def test_adds_https_scheme(self):
        self.assertEqual(normalize_url("my-app.onrender.com"), "https://my-app.onrender.com")

    def test_keeps_http_scheme(self):
        self.assertEqual(normalize_url("http://example.com/health"), "http://example.com/health")

    def test_strips_surrounding_noise(self):
        self.assertEqual(normalize_url('  "https://example.com"  '), "https://example.com")

    def test_rejects_invalid_input(self):
        for value in ["", "   ", "not a url", "javascript:alert(1)", "ftp://example.com"]:
            self.assertIsNone(normalize_url(value), msg=value)

    def test_guess_name(self):
        self.assertEqual(guess_name("https://my-cool-app.onrender.com/x"), "My Cool App")
        self.assertEqual(guess_name("https://example.com"), "Example")

    def test_rejects_private_hosts_in_production(self):
        for value in [
            "http://127.0.0.1:8000",
            "http://localhost:3000",
            "http://192.168.1.10",
            "http://10.0.0.5",
            "http://169.254.169.254/latest/meta-data",
            "http://internal-service",
        ]:
            self.assertIsNone(normalize_url(value), msg=value)

    @override_settings(DEBUG=True)
    def test_allows_localhost_in_development(self):
        self.assertEqual(normalize_url("http://127.0.0.1:8000"), "http://127.0.0.1:8000")
        self.assertEqual(normalize_url("localhost:5173"), "https://localhost:5173")


class TargetApiTests(APITestCase):
    def test_bulk_create_from_pasted_text(self):
        response = self.client.post(
            "/api/targets/bulk/",
            {
                "text": (
                    "https://one.onrender.com\n"
                    "two.onrender.com\n"
                    "http://three.example.com/health, not-a-url"
                )
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["created_count"], 3)
        self.assertEqual(Target.objects.count(), 3)
        self.assertEqual(len(body["skipped"]), 1)
        self.assertTrue(Target.objects.filter(url="https://two.onrender.com").exists())

    def test_bulk_skips_duplicates(self):
        Target.objects.create(name="One", url="https://one.onrender.com")
        response = self.client.post(
            "/api/targets/bulk/",
            {"text": "https://one.onrender.com\nhttps://one.onrender.com"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Target.objects.count(), 1)
        self.assertEqual(len(response.json()["created"]), 0)

    def test_create_target_clamps_interval_and_derives_name(self):
        response = self.client.post(
            "/api/targets/",
            {"url": "https://clamp-me.onrender.com", "interval_minutes": 1},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        target = Target.objects.get()
        self.assertEqual(target.interval_minutes, 5)
        self.assertEqual(target.name, "Clamp Me")

    def test_ping_endpoint_records_result(self):
        target = Target.objects.create(name="Ping Me", url="https://pingme.onrender.com")
        fake = {"ok": True, "status_code": 200, "latency_ms": 123, "error": ""}
        with patch("monitor.services.fetch_target", return_value=fake):
            response = self.client.post(f"/api/targets/{target.pk}/ping/")
        self.assertEqual(response.status_code, 200)
        target.refresh_from_db()
        self.assertTrue(target.last_ok)
        self.assertEqual(target.last_status_code, 200)
        self.assertEqual(target.logs.count(), 1)

    def test_health_endpoint(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_stats_endpoint(self):
        Target.objects.create(name="A", url="https://a.example.com")
        down = Target.objects.create(name="B", url="https://b.example.com")
        Target.objects.filter(pk=down.pk).update(last_ok=False)
        response = self.client.get("/api/stats/")
        body = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["total"], 2)
        self.assertEqual(body["down"], 1)
        self.assertEqual(body["unknown"], 1)


class CronTokenTests(APITestCase):
    @override_settings(DEBUG=False)
    @patch.dict(os.environ, {"CRON_TOKEN": "secret-token"}, clear=False)
    def test_cron_requires_token(self):
        with patch("monitor.views.trigger_async_cycle") as trigger:
            response = self.client.post("/api/cron/")
        self.assertEqual(response.status_code, 403)
        trigger.assert_not_called()

    @override_settings(DEBUG=False)
    @patch.dict(os.environ, {"CRON_TOKEN": "secret-token"}, clear=False)
    def test_cron_accepts_correct_token(self):
        with patch("monitor.views.trigger_async_cycle", return_value={"started": True}) as trigger:
            response = self.client.post("/api/cron/", HTTP_X_CRON_TOKEN="secret-token")
        self.assertEqual(response.status_code, 202)
        trigger.assert_called_once_with(force=True)


class DueFlagTests(APITestCase):
    def test_is_due_logic(self):
        target = Target.objects.create(
            name="Due", url="https://due.example.com", interval_minutes=10
        )
        self.assertTrue(target_is_due(target))
        Target.objects.filter(pk=target.pk).update(last_checked_at=timezone.now())
        target.refresh_from_db()
        self.assertFalse(target_is_due(target))
        Target.objects.filter(pk=target.pk).update(
            last_checked_at=timezone.now() - timedelta(minutes=11)
        )
        target.refresh_from_db()
        self.assertTrue(target_is_due(target))


def target_is_due(target: Target) -> bool:
    from .serializers import TargetSerializer

    return TargetSerializer(target).data["is_due"]
