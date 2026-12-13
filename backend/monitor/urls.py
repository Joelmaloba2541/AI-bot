"""API routes for the monitor app."""

from django.urls import path

from . import views

urlpatterns = [
    path("health/", views.HealthView.as_view(), name="health"),
    path("stats/", views.StatsView.as_view(), name="stats"),
    path("cron/", views.CronView.as_view(), name="cron"),
    path("targets/", views.TargetListCreateView.as_view(), name="target-list"),
    path("targets/bulk/", views.BulkCreateView.as_view(), name="target-bulk"),
    path("targets/ping-all/", views.PingAllView.as_view(), name="target-ping-all"),
    path("targets/<int:pk>/", views.TargetDetailView.as_view(), name="target-detail"),
    path("targets/<int:pk>/ping/", views.PingTargetView.as_view(), name="target-ping"),
    path("targets/<int:pk>/logs/", views.TargetLogsView.as_view(), name="target-logs"),
]
