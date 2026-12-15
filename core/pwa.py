"""What makes LeakGuard installable: the manifest, the service worker and the offline page."""

import hashlib
import json
from functools import lru_cache

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET

# The same values as --petrol-600 and --grey-50 in tokens.css. A manifest cannot use variables.
THEME_COLOUR = "#00687C"
BACKGROUND_COLOUR = "#F4F7F8"

# Saved in the browser, so the offline page looks right. Never a page with someone's data.
SHELL_FILES = [
    "css/tokens.css",
    "css/components.css",
    "css/pages/app.css",
    "fonts/instrument-sans-latin.woff2",
    "icons/lucide.svg",
    "icons/app/icon-192.png",
    "icons/app/badge-96.png",
    "img/icon.svg",
    "js/ui.js",
    "js/pwa.js",
    "js/dashboard.js",
]


@require_GET
def manifest(request):
    def icon(name, size, purpose="any"):
        return {
            "src": static(f"icons/app/{name}.png"),
            "sizes": f"{size}x{size}",
            "type": "image/png",
            "purpose": purpose,
        }

    return JsonResponse(
        {
            "id": "/",
            "name": "LeakGuard",
            "short_name": "LeakGuard",
            "description": "Reminds you before a free trial ends.",
            "start_url": reverse("core:dashboard"),
            "scope": "/",
            "display": "standalone",
            "theme_color": THEME_COLOUR,
            "background_color": BACKGROUND_COLOUR,
            "icons": [
                icon("icon-192", 192),
                icon("icon-512", 512),
                icon("maskable-512", 512, "maskable"),
            ],
        },
        content_type="application/manifest+json",
    )


@lru_cache
def saved_version():
    """Changes when one of the saved files changes, so browsers replace their copies."""
    total = hashlib.sha256()
    for name in SHELL_FILES:
        total.update((settings.BASE_DIR / "static" / name).read_bytes())
    total.update((settings.BASE_DIR / "templates" / "core" / "offline.html").read_bytes())
    return total.hexdigest()[:12]


@cache_control(no_cache=True)
@require_GET
def service_worker(request):
    """Served from the root, because a service worker only controls the pages below it."""
    if settings.DEBUG:
        saved_version.cache_clear()
    context = {
        "version": saved_version(),
        "shell": json.dumps([reverse("core:offline"), *[static(name) for name in SHELL_FILES]]),
    }
    response = render(request, "core/sw.js", context, content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    return response


@require_GET
def offline(request):
    """The browser keeps this page, so it must be the same for everyone."""
    return render(request, "core/offline.html")
