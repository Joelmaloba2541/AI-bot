"""Root URL configuration for WakeKeeper."""

from django.contrib import admin
from django.urls import include, path, re_path

from .views import spa

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("monitor.urls")),
    # Everything that is not the API, admin or static files is the React app.
    re_path(r"^(?!api/|admin/|static/).*$", spa, name="spa"),
]
