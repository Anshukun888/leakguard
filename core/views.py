from django.shortcuts import render

from guides.models import Service
from guides.services import popular_services
from subscriptions.dashboard import dashboard_context

from .decorators import staff_required

COLOURS = [
    ("ink", "Main text, primary buttons, navbar text, deadline line"),
    ("paper", "Page background"),
    ("surface", "Panels, forms, the deadline strip"),
    ("rule", "Borders and dividers"),
    ("muted", "Secondary text and form field borders"),
    ("safe", "More than 7 days left"),
    ("soon", "2 to 7 days left"),
    ("due", "1 day or less, or charge today"),
]


def home(request):
    """The dashboard, or the public landing page when logged out."""
    if request.user.is_authenticated:
        return render(request, "subscriptions/dashboard.html", dashboard_context(request.user))
    context = {
        "services": popular_services(),
        "service_count": Service.objects.filter(is_active=True).count(),
    }
    return render(request, "core/home.html", context)


def privacy(request):
    return render(request, "core/privacy.html")


@staff_required
def styleguide(request):
    return render(request, "core/styleguide.html", {"colours": COLOURS})
