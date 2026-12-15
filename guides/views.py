from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.http import require_GET
from django.views.static import serve

from .services import picker_context


@login_required
def service_list(request):
    """Shows the picker on its own page. Phase 3 reuses the picker to add a trial."""
    context = picker_context(request.GET.get("service", ""), request.GET.get("custom", ""))
    return render(request, "guides/service_list.html", context)


@require_GET
def uploaded_logo(request, file_name):
    """A logo that staff uploaded. WhiteNoise only serves files that existed when it started."""
    response = serve(request, file_name, document_root=settings.MEDIA_ROOT / "logos")
    # If someone opens an SVG by itself, the browser must not run anything inside it.
    response["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    response["Cache-Control"] = "public, max-age=3600"
    return response
