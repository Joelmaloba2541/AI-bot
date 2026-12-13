"""Views that are not part of the REST API."""

from django.conf import settings
from django.http import FileResponse, HttpRequest, HttpResponse


def spa(request: HttpRequest) -> HttpResponse:
    """Serve the built React single-page app for any non-API route."""
    index = settings.FRONTEND_DIST / "index.html"
    if not index.exists():
        return HttpResponse(
            "<h1>Frontend not built</h1>"
            "<p>Run <code>npm install &amp;&amp; npm run build</code> inside "
            "<code>frontend/</code>, or run <code>npm run dev</code> and open "
            "<a href='http://localhost:5173'>http://localhost:5173</a>.</p>",
            content_type="text/html",
            status=503,
        )
    response = FileResponse(index.open("rb"), content_type="text/html")
    response["Cache-Control"] = "no-cache"
    return response
